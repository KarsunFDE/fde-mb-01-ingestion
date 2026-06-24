"""THE CRUX — YOU implement this. Everything else in app/ is given and working.

Real-world framing: this is the document-ingestion pipeline for a multi-tenant AI search
product. Documents come in (txt/md/pdf, already parsed for you by app.loader), get chunked,
embedded via Bedrock Titan v2, indexed into the vector store, and served by `search`.

You own the single hardest 20%: turning raw document text into well-chunked, well-described,
retrievable vectors. The data types below are FIXED (tests depend on them). The five
functions raise NotImplementedError — replace each body with your implementation.

Read REQUIREMENTS.md (Phase 1 acceptance bar) and fill SCOPING.md BEFORE you write code.
You will be graded on whether you can DEFEND your chunking choices, not just pass tests.

Given building blocks you should use (do not reinvent):
    from app.config import get_settings, Settings
    from app.bedrock import BedrockClient        # .embed_text(texts, dims) -> list[vec]
    from app.store import VectorStore, StoredHit  # .upsert(...), .search(qvec, k, tenant_id)
    from app.loader import iter_corpus, LoadedDoc  # parsing is done for you
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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
# CRUX FUNCTIONS — implement all five. Leave the types above untouched.
# ----------------------------------------------------------------------------------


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
    raise NotImplementedError(
        "Implement chunk(): choose & DEFEND size, overlap, strategy, and metadata. "
        "See the docstring contract and REQUIREMENTS.md Phase 1."
    )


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
    raise NotImplementedError(
        "Implement embed_chunks() using BedrockClient.embed_text; preserve order; "
        "assert vector length == settings.embed_dims."
    )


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
    raise NotImplementedError(
        "Implement index(): upsert each EmbeddedChunk into VectorStore with its tenant_id."
    )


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
    raise NotImplementedError(
        "Implement ingest(): iterate corpus, chunk+embed+index each doc, build IngestReport, "
        "capture failures instead of crashing."
    )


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
    raise NotImplementedError(
        "Implement search(): embed the query, VectorStore.search within tenant, map to Hit."
    )
