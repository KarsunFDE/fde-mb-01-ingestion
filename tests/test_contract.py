"""Contract tests — these DEFINE done for the crux.

They FAIL against the empty starter (every crux function raises NotImplementedError)
and turn GREEN only when the candidate implements chunk/embed_chunks/index/ingest/search
to spec. All run offline (BEDROCK_OFFLINE=1, set in conftest) — no AWS creds needed.

The given code (config/bedrock/store/loader) is exercised here too, so a candidate can
trust the scaffolding while they build the crux.
"""
from __future__ import annotations

import pytest

from app import ingest as crux
from app.config import get_settings

REQUIRED_META_KEYS = {"tenant_id", "doc_id", "source", "chunk_index"}
# Known-answer retrieval: this query's answer lives in pto-policy.md.
KNOWN_QUERY = "How many days of paid time off do employees get per year?"
EXPECTED_DOC_ID = "pto-policy"


# --- given-code smoke checks (these pass on the empty starter) ----------------------


def test_given_code_imports_and_offline_embeddings_are_normalized():
    from app.bedrock import BedrockClient

    client = BedrockClient()
    dims = get_settings().embed_dims
    [vec] = client.embed_text(["hello world"])
    assert len(vec) == dims
    # offline vectors are unit-normalized -> norm ~= 1.0
    norm = sum(v * v for v in vec) ** 0.5
    assert abs(norm - 1.0) < 1e-5
    # deterministic
    [vec2] = client.embed_text(["hello world"])
    assert vec == vec2


def test_loader_reads_sample_corpus(sample_dir):
    from app.loader import iter_corpus

    docs = list(iter_corpus(sample_dir))
    assert len(docs) >= 3
    assert any(d.doc_id == EXPECTED_DOC_ID for d in docs)
    assert all(d.text.strip() for d in docs)


# --- CRUX contract: these FAIL until the candidate implements ingest.py -------------


def test_chunk_produces_chunks_with_required_metadata():
    text = (
        "# PTO Policy\n\nEmployees receive 20 days of paid time off per year.\n\n"
        "Carryover is capped at 5 days. " * 20
    )
    chunks = crux.chunk(text, doc_id="pto-policy", source_meta={"source": "x.md"})
    assert isinstance(chunks, list) and len(chunks) >= 1
    for i, ch in enumerate(chunks):
        assert isinstance(ch, crux.Chunk)
        assert REQUIRED_META_KEYS.issubset(ch.metadata.keys()), (
            f"chunk {i} missing required metadata keys: "
            f"{REQUIRED_META_KEYS - set(ch.metadata.keys())}"
        )
        assert ch.metadata["doc_id"] == "pto-policy"
        assert ch.metadata["chunk_index"] == ch.chunk_index
    # chunk_index is 0-based and strictly increasing in document order
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_embed_chunks_match_configured_dimension():
    text = "Sentence one. " * 50
    chunks = crux.chunk(text, doc_id="d1", source_meta={"source": "d1.md"})
    embedded = crux.embed_chunks(chunks)
    assert len(embedded) == len(chunks)
    dims = get_settings().embed_dims
    for ec in embedded:
        assert isinstance(ec, crux.EmbeddedChunk)
        assert len(ec.embedding) == dims


def test_ingest_reports_consistent_counts(sample_dir):
    report = crux.ingest(str(sample_dir))
    assert isinstance(report, crux.IngestReport)
    assert report.docs >= 3
    assert report.chunks > 0
    # everything chunked got embedded + indexed
    assert report.chunks == report.embedded
    assert report.failed_docs == []


def test_search_returns_hits_sorted_and_end_to_end(sample_dir):
    crux.ingest(str(sample_dir))
    hits = crux.search(KNOWN_QUERY, k=5)
    assert isinstance(hits, list) and len(hits) >= 1
    assert len(hits) <= 5
    # sorted by score descending
    scores = [h.score for h in hits]
    assert scores == sorted(scores, reverse=True)
    # hits carry the metadata threaded through the whole pipeline
    for h in hits:
        assert isinstance(h, crux.Hit)
        assert h.metadata.get("tenant_id") == get_settings().default_tenant


def test_known_answer_doc_is_retrievable(sample_dir):
    """The expected doc must be reachable end-to-end.

    NOTE: offline (BEDROCK_OFFLINE=1) embeddings are deterministic but NOT semantically
    meaningful, so we do NOT assert top-1 ranking here — that requires real Bedrock and is
    checked in the submission/quality pass. We DO assert the known-answer document was
    chunked, embedded, indexed, and is returnable by search (full pipeline wired). With
    real Titan embeddings this same query should rank pto-policy at/near the top — make
    sure it does before you open your PR.
    """
    crux.ingest(str(sample_dir))
    hits = crux.search(KNOWN_QUERY, k=50)
    assert EXPECTED_DOC_ID in {h.doc_id for h in hits}, (
        "pto-policy not retrievable — ingest/index/search are not wired end to end"
    )


def test_search_respects_topk_limit(sample_dir):
    crux.ingest(str(sample_dir))
    hits = crux.search(KNOWN_QUERY, k=2)
    assert len(hits) <= 2
