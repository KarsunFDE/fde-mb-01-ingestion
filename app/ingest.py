"""THE CRUX — YOU implement this. Everything else in app/ is given and working.

Real-world framing: this is the document-ingestion pipeline for a multi-tenant AI search
product. Documents come in (txt/md/pdf, already parsed for you by app.loader), get chunked,
embedded via Bedrock Titan v2, indexed into the vector store, and served by `search`.

You own the single hardest 20%: turning raw document text into well-chunked, well-described,
retrievable vectors. The data types below are FIXED (tests depend on them). The five crux
functions are implemented below.

Chunking strategy and every supporting decision are defended in:
    docs/adrs/0002-chunking-strategy.md   (the crux ADR: alternatives + costs)
    docs/REPORT.md                        (full decision report + research sources)
    SCOPING.md                            (scope, volume, tenancy, cost)

Given building blocks you should use (do not reinvent):
    from app.config import get_settings, Settings
    from app.bedrock import BedrockClient        # .embed_text(texts, dims) -> list[vec]
    from app.store import VectorStore, StoredHit  # .upsert(...), .search(qvec, k, tenant_id)
    from app.loader import iter_corpus, LoadedDoc  # parsing is done for you
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.bedrock import BedrockClient
from app.config import get_settings
from app.loader import iter_corpus
from app.store import StoredHit, VectorStore

# ----------------------------------------------------------------------------------
# FIXED DATA TYPES — do not rename fields; the contract tests construct/inspect these.
# ----------------------------------------------------------------------------------


@dataclass
class Chunk:
    """One unit of text to be embedded, plus the metadata that rides with it.

    REQUIRED metadata keys (the contract test asserts every chunk carries these):
        - "tenant_id"   : str  -- pool-pattern isolation key (multi-tenant product)
        - "doc_id"      : str  -- which source document this came from
        - "source"      : str  -- provenance (path/filename) for citation
        - "chunk_index" : int  -- 0-based position of this chunk within its document
    You MAY add more keys IF you can name the retrieval-time query that uses each one.
    Unjustified metadata is a defend-your-design FAIL.
    """

    id: str                      # globally unique chunk id (you choose the scheme)
    text: str                    # the chunk's text payload
    doc_id: str
    chunk_index: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class EmbeddedChunk:
    """A Chunk plus its embedding vector. `embedding` length MUST equal settings.embed_dims."""

    chunk: Chunk
    embedding: list[float]


@dataclass
class Hit:
    """A search result. `score` is cosine similarity (higher == closer)."""

    doc_id: str
    chunk_index: int
    text: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class IngestReport:
    """Summary returned by `ingest()` — proves what happened, for the audit trail.

    The contract test checks `docs`, `chunks`, and `embedded` are positive and that
    `chunks == embedded` (every chunk got embedded and indexed).
    """

    docs: int = 0
    chunks: int = 0
    embedded: int = 0
    failed_docs: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------------------
# CHUNKING CONFIG — defended in docs/adrs/0002-chunking-strategy.md and SCOPING.md.
# Strategy: structure-aware recursive splitting (headings -> paragraphs -> sentences),
# greedily packed to a token target, with sentence-aligned overlap. Chosen over fixed-size
# (cuts mid-sentence/heading) and semantic (~10x slower for marginal gain on this corpus).
# ----------------------------------------------------------------------------------

# Bump this when the chunking algorithm/params change. Rides on every chunk so a stored
# result is explainable after the fact (audit-trail key; Phase-2 observability).
CHUNK_STRATEGY_VERSION = "recursive-structaware-v1"

# Unit is tokens, estimated as chars/4 (Titan has no offline tokenizer; chars/4 is the
# standard English heuristic). Target ~400 tokens balances retrieval precision (small,
# focused chunks dodge "lost in the middle") against context completeness and embed cost.
TARGET_TOKENS = 400
CHARS_PER_TOKEN = 4
TARGET_CHARS = TARGET_TOKENS * CHARS_PER_TOKEN  # ~1600 chars

# Hard ceiling per chunk. Far below Titan's 8192-token input limit, with margin for the
# chars/4 estimate being wrong on dense text.
MAX_TOKENS = 1500
MAX_CHARS = MAX_TOKENS * CHARS_PER_TOKEN

# ~12% sentence-aligned overlap: enough to keep an answer that straddles a boundary
# retrievable, small enough that index bloat / double-counting stays negligible.
OVERLAP_CHARS = int(TARGET_CHARS * 0.12)

_HEADING_RE = re.compile(r"^#{1,6}\s+\S", re.MULTILINE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _est_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def _split_into_sections(text: str) -> list[str]:
    """Split on markdown headings, keeping each heading attached to its body.

    A 'section' is a heading line plus everything up to the next heading. Text before the
    first heading (or heading-less docs like the .txt corpus) becomes its own section.
    Headings are the highest-priority separator: they mark topic boundaries, so a chunk
    that respects them is semantically self-contained.
    """
    starts = [m.start() for m in _HEADING_RE.finditer(text)]
    if not starts:
        return [text]
    sections: list[str] = []
    if starts[0] > 0:
        sections.append(text[: starts[0]])
    for i, s in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(text)
        sections.append(text[s:end])
    return sections


def _split_oversize(block: str) -> list[str]:
    """Break a too-big block down the separator hierarchy: paragraphs -> sentences -> hard.

    Greedily packs the finer units back up to TARGET_CHARS so we don't over-fragment, and
    only ever falls to a hard character cut if a single sentence exceeds MAX_CHARS.
    """
    units = [p for p in re.split(r"\n\s*\n", block) if p.strip()]
    if len(units) <= 1:
        units = [s for s in _SENTENCE_RE.split(block) if s.strip()]

    pieces: list[str] = []
    buf = ""
    for unit in units:
        if len(unit) > MAX_CHARS:
            if buf:
                pieces.append(buf)
                buf = ""
            for j in range(0, len(unit), MAX_CHARS):
                pieces.append(unit[j : j + MAX_CHARS])
            continue
        candidate = f"{buf}\n\n{unit}" if buf else unit
        if len(candidate) <= TARGET_CHARS or not buf:
            buf = candidate
        else:
            pieces.append(buf)
            buf = unit
    if buf:
        pieces.append(buf)
    return pieces


def _with_overlap(pieces: list[str]) -> list[str]:
    """Prepend a sentence-aligned tail of the previous piece to each subsequent piece."""
    if len(pieces) <= 1 or OVERLAP_CHARS <= 0:
        return pieces
    out = [pieces[0]]
    for prev, cur in zip(pieces, pieces[1:]):
        tail = prev[-OVERLAP_CHARS:]
        # snap the overlap to a sentence boundary so we don't start mid-word
        sents = _SENTENCE_RE.split(tail)
        if len(sents) > 1:
            tail = " ".join(sents[1:])
        out.append(f"{tail}\n\n{cur}".strip() if tail.strip() else cur)
    return out


# ----------------------------------------------------------------------------------
# CRUX FUNCTIONS — implement all five. Leave the types above untouched.
# ----------------------------------------------------------------------------------


def _heading_of(section: str) -> str | None:
    first = section.lstrip().splitlines()[0] if section.strip() else ""
    return first.lstrip("#").strip() if first.startswith("#") else None


def chunk(text: str, *, doc_id: str, source_meta: dict) -> list[Chunk]:
    """Split one document's `text` into a list of Chunk objects.

    THIS IS THE HARDEST DECISION IN THE BUILD. You must decide and be able to DEFEND,
    out loud, in an interview:

      1. CHUNK SIZE — how big is each chunk (characters? tokens? sentences?) and WHY.
         There is NO default handed to you. State your unit, your number, and the cost
         you accepted (too small -> context fragments + more embed calls + more $;
         too big -> diluted relevance, "lost in the middle", may exceed Titan's 8192-token
         input limit). Cite a concrete target (e.g. "~400-512 tokens") and justify it
         against THIS corpus, not a blog post.

      2. OVERLAP — how much consecutive chunks overlap, and WHY. Zero overlap risks
         splitting an answer across a boundary; large overlap inflates index size and
         double-counts text in retrieval. Pick a number (e.g. 10-20%) and defend it.

      3. STRATEGY — fixed-size vs recursive (respect paragraph/sentence boundaries) vs
         semantic. The corpus here is markdown/FAQ prose; a naive character split that
         cuts mid-word or mid-heading is a weak answer. Justify your strategy.

      4. METADATA — what rides on each chunk. You MUST populate at least the REQUIRED
         keys documented on `Chunk` (tenant_id, doc_id, source, chunk_index). Pull
         tenant_id from settings (get_settings().default_tenant) unless source_meta
         carries one. Add more ONLY if you can name the query that consumes it.

    Contract:
      - returns a NON-EMPTY list for non-empty `text`
      - each Chunk.metadata contains the four REQUIRED keys with correct values
      - chunk_index is 0-based and strictly increasing within the document
      - each chunk's text is short enough to embed (under Titan's input limit)

    Args:
        text:        full parsed document text (from app.loader).
        doc_id:      stable id of the source document.
        source_meta: provenance dict from the loader (has "source", "filename", ...);
                     may also carry a "tenant_id" you should honor.

    Returns:
        list[Chunk] in document order.
    """
    if not text or not text.strip():
        return []

    settings = get_settings()
    tenant_id = source_meta.get("tenant_id") or settings.default_tenant
    source = source_meta.get("source") or source_meta.get("filename") or doc_id

    # 1) structure-aware split on headings; 2) keep small sections whole, recurse oversize
    #    ones down paragraph/sentence separators; 3) add sentence-aligned overlap.
    raw_pieces: list[tuple[str | None, str]] = []
    for section in _split_into_sections(text):
        if not section.strip():
            continue
        heading = _heading_of(section)
        if _est_tokens(section) <= TARGET_TOKENS:
            raw_pieces.append((heading, section.strip()))
        else:
            for piece in _with_overlap(_split_oversize(section)):
                raw_pieces.append((heading, piece.strip()))

    chunks: list[Chunk] = []
    for idx, (heading, piece) in enumerate(p for p in raw_pieces if p[1]):
        metadata: dict[str, Any] = {
            # REQUIRED keys (contract). tenant_id = pool-pattern isolation; source =
            # citation provenance; doc_id/chunk_index = locate-within-document.
            "tenant_id": tenant_id,
            "doc_id": doc_id,
            "source": source,
            "chunk_index": idx,
            # JUSTIFIED extras — each serves a named retrieval/ops query:
            # heading -> citation breadcrumb + section-scoped filtering in the UI.
            "heading": heading,
            # strategy_version -> audit trail: "which strategy produced this result?"
            "strategy_version": CHUNK_STRATEGY_VERSION,
        }
        chunks.append(
            Chunk(
                id=f"{tenant_id}::{doc_id}::{idx}",
                text=piece,
                doc_id=doc_id,
                chunk_index=idx,
                metadata=metadata,
            )
        )
    return chunks


def embed_chunks(chunks: list[Chunk]) -> list[EmbeddedChunk]:
    """Embed each Chunk's text with Bedrock Titan v2 and pair it with its vector.

    Wire this to `app.bedrock.BedrockClient.embed_text(texts, dims)`. Works offline when
    BEDROCK_OFFLINE=1 (deterministic fake vectors) so you can iterate without creds.

    Contract:
      - returns one EmbeddedChunk per input Chunk, IN THE SAME ORDER
      - every embedding has length == get_settings().embed_dims
      - preserves each chunk unchanged on its EmbeddedChunk

    Think about: batching vs per-call cost (Titan embeds one inputText per call), what
    you do if a single chunk fails to embed, and how embed cost/doc scales (Phase 2).
    """
    if not chunks:
        return []
    settings = get_settings()
    client = BedrockClient(settings)
    # Titan embeds one inputText per call; embed_text loops internally. We hand it the whole
    # batch in document order so the returned vectors line up 1:1 with `chunks`.
    vectors = client.embed_text([c.text for c in chunks], dims=settings.embed_dims)
    if len(vectors) != len(chunks):
        raise RuntimeError(
            f"embed mismatch: {len(vectors)} vectors for {len(chunks)} chunks"
        )
    embedded: list[EmbeddedChunk] = []
    for c, vec in zip(chunks, vectors):
        if len(vec) != settings.embed_dims:
            raise RuntimeError(
                f"embedding dim {len(vec)} != configured {settings.embed_dims} "
                f"(chunk {c.id})"
            )
        embedded.append(EmbeddedChunk(chunk=c, embedding=vec))
    return embedded


def index(embedded: list[EmbeddedChunk]) -> None:
    """Persist embedded chunks into the vector store (app.store.VectorStore).

    Use `VectorStore.upsert(id=..., tenant_id=..., doc_id=..., chunk_index=..., text=...,
    metadata=..., embedding=...)`. Pull tenant_id from each chunk's metadata (the
    isolation key). Decide how you obtain the store handle (construct from
    get_settings().store_path) and whether ingestion is idempotent on re-run.

    Contract:
      - after this returns, store.count(tenant_id) reflects the newly indexed chunks
      - the tenant_id written matches the chunk's metadata["tenant_id"]
    """
    if not embedded:
        return
    store = VectorStore(get_settings().store_path)
    try:
        for ec in embedded:
            meta = ec.chunk.metadata
            store.upsert(
                id=ec.chunk.id,  # deterministic id -> re-ingest is idempotent (REPLACE)
                tenant_id=meta["tenant_id"],
                doc_id=ec.chunk.doc_id,
                chunk_index=ec.chunk.chunk_index,
                text=ec.chunk.text,
                metadata=meta,
                embedding=ec.embedding,
            )
    finally:
        store.close()


def ingest(path: str) -> IngestReport:
    """Orchestrate the full pipeline for a file or directory: parse -> chunk -> embed -> index.

    Use `app.loader.iter_corpus(path)` to get LoadedDoc objects (parsing is given). For
    each doc: chunk -> embed -> index, accumulating counts into an IngestReport. A doc
    that fails to process should be recorded in `report.failed_docs` (don't let one bad
    document abort the whole corpus — that's the resilience bar, not the happy path).

    Contract:
      - returns an IngestReport with docs/chunks/embedded > 0 for the sample corpus
      - report.chunks == report.embedded (everything chunked got embedded & indexed)
      - failed documents are captured, not crashed on
    """
    report = IngestReport()
    for doc in iter_corpus(path):
        try:
            chunks = chunk(doc.text, doc_id=doc.doc_id, source_meta=doc.source_meta)
            if not chunks:
                continue  # empty/whitespace doc: nothing to index, not a failure
            embedded = embed_chunks(chunks)
            index(embedded)
            report.docs += 1
            report.chunks += len(chunks)
            report.embedded += len(embedded)
        except Exception:
            # Resilience bar: one bad doc must not abort the corpus. Record + move on.
            report.failed_docs.append(doc.doc_id)
    return report


def search(query: str, k: int = 5) -> list[Hit]:
    """Embed `query` and return the top-k most similar chunks as Hit objects.

    This proves retrieval works end to end: embed the query the SAME way you embedded
    chunks, call `VectorStore.search(query_vec, k, tenant_id=...)`, and map StoredHit ->
    Hit. Use the same tenant scope you indexed under (get_settings().default_tenant
    unless you thread a tenant through).

    Contract:
      - returns a list of at most `k` Hit objects, sorted by score descending
      - for the sample corpus, the known-answer query returns the expected document in
        the top-k (see tests/test_contract.py)
    """
    settings = get_settings()
    client = BedrockClient(settings)
    # Query embedded the SAME way as chunks (same model, same dims) so vectors are comparable.
    query_vec = client.embed_text([query], dims=settings.embed_dims)[0]

    store = VectorStore(settings.store_path)
    try:
        # Tenant scope = the tenant we indexed under. Pool-pattern isolation boundary.
        stored: list[StoredHit] = store.search(
            query_vec, k, tenant_id=settings.default_tenant
        )
    finally:
        store.close()

    return [
        Hit(
            doc_id=sh.doc_id,
            chunk_index=sh.chunk_index,
            text=sh.text,
            score=sh.score,
            metadata=sh.metadata,
        )
        for sh in stored  # already sorted desc + limited to k by the store
    ]
