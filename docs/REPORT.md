# mb-01 Ingestion Pipeline — Build Decision Report

**Author:** Charle Tenuta · **Date:** 2026-06-26 · **Scope:** Phase 1 crux (`app/ingest.py`)

This report records every build decision, the research behind it, the alternatives rejected,
and the costs knowingly accepted. It is the companion to `SCOPING.md` (scope),
`docs/adrs/0002-chunking-strategy.md` (the crux ADR), and `docs/diagrams/architecture.md`.

---

## 1. Summary

Implemented the five crux functions — `chunk`, `embed_chunks`, `index`, `ingest`, `search` —
turning a corpus of policy/FAQ documents into tenant-isolated, retrievable vectors. The one
hard decision is **chunking**; everything else is wiring the given building blocks
(`config`, `bedrock`, `store`, `loader`) correctly and resiliently.

**Result:** all 8 contract tests green offline (`BEDROCK_OFFLINE=1`); sample corpus ingests to
4 docs / 19 chunks / 0 failures; pipeline is idempotent on re-run.

---

## 2. The crux decision — chunking

**Choice:** structure-aware recursive chunking — split on markdown headings, keep small
sections whole, recurse oversize sections (paragraphs → sentences → hard cut) packed to a
**~400-token** target with **~12%** sentence-aligned overlap, hard cap **1,500 tokens**.

**Why, grounded in research:**
- Chunking configuration moves retrieval quality **as much as the embedding model itself** —
  the Chroma technical report (Jul 2024) measured ~10× variation in IoU across strategies. So
  this is worth getting right, not a default to accept blindly.
- **Recursive @ ~400–512 tokens, 10–20% overlap** is the evaluated best default across
  multiple 2024–2026 studies; NVIDIA's 2024 benchmark (7 strategies × 5 datasets) found
  structure/page-aware chunking won, with 15% overlap best on FinanceBench.
- **Structure-aware** specifically fits this corpus: markdown headers are explicit topic
  boundaries, so heading-splitting gives most of semantic chunking's coherence for ~**10× less
  cost** (recursive ~3.5 MB/s vs semantic ~0.33 MB/s; quality gap marginal on prose).
- **Smaller, focused chunks** beat large ones for retrieval because of *Lost in the Middle*
  (Liu et al. 2023): LLMs show a U-shaped attention curve and neglect mid-context content, so
  a chunk should be one topic, not a wall of text.

**Defended in full (alternatives + costs):** see ADR-0002. The headline rejections —
fixed-size (cuts mid-sentence/heading), semantic (10× slower, marginal gain here), whole-doc
(dilution + breaks the 8,192-token limit), and max-packing small sections (merges unrelated
topics, dilutes relevance).

**Cost accepted:** more/smaller chunks than max-packing → more Titan calls + bigger index.
Negligible at Phase-1 scale (~$0.20 to embed 10k docs); a real lever at 50M docs, mitigated by
`strategy_version`-gated selective re-embedding.

---

## 3. Supporting decisions

| Decision | Choice | Why / alternative rejected |
|---|---|---|
| **Token unit** | chars/4 estimate | Titan has no offline tokenizer; chars/4 is the standard English heuristic. Conservative 1,500-tok cap absorbs estimate error vs the 8,192 limit. |
| **Embedding dim** | 1024 prod / 256 test | 1024 = Titan default, best recall. 256/512 are the cost/quality lever (smaller index, faster cosine, marginal recall loss). Tests pin 256 for speed (set in conftest). |
| **Embed batching** | one `embed_text` call with all chunk texts, order preserved | Titan embeds one `inputText` per call regardless; batching at our layer keeps vectors aligned 1:1 and centralizes the dim assertion. |
| **Chunk id scheme** | `tenant_id::doc_id::chunk_index` (deterministic) | Re-ingest is **idempotent** via store `INSERT OR REPLACE` — no duplicate vectors on re-run. Alternative (random UUID) would duplicate on every re-ingest. |
| **Tenancy** | pool pattern, `tenant_id` filtered first | Cheapest model for many small tenants; isolation boundary stamped at `chunk()`, enforced at `search()`. Silo/bridge deferred to Phase 2 (200 tenants). |
| **Resilience** | per-doc try/except → `failed_docs` | Meets the "one bad doc must not abort the corpus" bar. Empty/whitespace docs are skipped (not counted as failures). |
| **Metadata** | required 4 + `heading` + `strategy_version` | Every key serves a named query (below). No unjustified metadata. |

### Metadata justification (each key earns its place)
- `tenant_id` — pool-pattern isolation filter (required).
- `doc_id` + `chunk_index` — locate a chunk within its document / preserve order (required).
- `source` — citation provenance shown to the user (required).
- `heading` — citation breadcrumb ("PTO Policy › Carryover") + section-scoped retrieval filter.
- `strategy_version` — audit trail: answers "which chunk strategy produced this result?" and
  enables selective re-embedding when the algorithm changes (Phase-2 observability/cost lever).

---

## 4. Verification

- **Contract tests:** 8/8 green offline (`BEDROCK_OFFLINE=1 python -m pytest -q`).
- **End-to-end:** `ingest('data/sample')` → `IngestReport(docs=4, chunks=19, embedded=19,
  failed_docs=[])`. `pto-policy.md` → 6 chunks, one per `##` section, each carrying its heading.
- **Idempotence:** re-running `ingest` leaves chunk count unchanged (deterministic ids +
  `INSERT OR REPLACE`).
- **Known limitation (offline):** offline embeddings are deterministic but **not semantic**, so
  offline `search` ranking is not meaningful — the known-answer test only asserts the doc is
  *retrievable* (k=50), which passes. **True ranking (pto-policy at/near top-1 for the PTO
  query) must be confirmed with real Bedrock creds** before the quality bar is met.

---

## 5. Mutation readiness — what breaks first at 50M docs / 200 tenants

The store. Brute-force O(n) cosine over single-file SQLite is the first thing to die at
millions of vectors; close behind, synchronous per-doc Titan embedding is too slow/expensive
without an async queue + worker pool + DLQ. Re-architecture (OpenSearch Serverless ANN +
per-tenant routing, async ingestion, audit log) is sketched in architecture View 2 and is the
Phase-2 ADR. Chunking logic itself carries over unchanged — that's the point of versioning it.

---

## 6. Sources

- [Evaluating Chunking Strategies for Retrieval — Chroma (Jul 2024)](https://research.trychroma.com/evaluating-chunking)
- [Finding the Best Chunking Strategy for Accurate AI Responses — NVIDIA (2024)](https://developer.nvidia.com/blog/finding-the-best-chunking-strategy-for-accurate-ai-responses/)
- [Best Chunking Strategies for RAG (and LLMs)](https://www.firecrawl.dev/blog/best-chunking-strategies-rag)
- [What is the optimal chunk size for RAG applications? — Milvus](https://milvus.io/ai-quick-reference/what-is-the-optimal-chunk-size-for-rag-applications)
- [A Systematic Analysis of Chunking Strategies for Reliable Question Answering (arXiv)](https://arxiv.org/html/2601.14123v1)
- [Lost in the Middle: How Language Models Use Long Contexts — Liu et al. 2023 (arXiv 2307.03172)](https://arxiv.org/abs/2307.03172)
