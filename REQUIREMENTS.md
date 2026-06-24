# REQUIREMENTS — mb-01 Ingestion Pipeline

Real-world framing: you are building the **document-ingestion pipeline for a multi-tenant
AI search product**. Treat it as production. Two phases — Phase 1 is this cycle's buildable
ask; Phase 2 is the deployment-readiness arc for those who advance. Read both now so you
see the whole shape.

---

## Phase 1 — buildable ask (this cycle, interview-prep)

Implement the crux in `app/ingest.py` so the pipeline ingests the sample corpus and serves
retrieval end to end. Production-grade *reasoning* is required even though execution is local.

### Functional requirements
- **R1 — Chunk.** `chunk(text, *, doc_id, source_meta)` splits a document into `Chunk`s.
  You choose and **defend** size, overlap, and strategy (fixed / recursive / semantic).
  Every chunk carries the required metadata: `tenant_id`, `doc_id`, `source`, `chunk_index`.
- **R2 — Embed.** `embed_chunks(chunks)` embeds each chunk via Bedrock Titan v2
  (`amazon.titan-embed-text-v2:0`). Every vector has length `settings.embed_dims`
  (256 | 512 | 1024). Order preserved.
- **R3 — Index.** `index(embedded)` persists embedded chunks into the store under the
  chunk's `tenant_id` (pool-pattern isolation).
- **R4 — Ingest.** `ingest(path)` orchestrates parse → chunk → embed → index over a file or
  directory and returns an `IngestReport` (docs / chunks / embedded / failed_docs). One bad
  document must not abort the corpus — capture it in `failed_docs`.
- **R5 — Search.** `search(query, k)` embeds the query and returns top-k `Hit`s sorted by
  cosine score, scoped to the tenant.

### Acceptance bar
- `make test` is green offline (`BEDROCK_OFFLINE=1`) — contract tests in
  `tests/test_contract.py` define done.
- With real Bedrock creds, the known-answer query (`How many PTO days?`) ranks the
  `pto-policy` document at or near the top of `search(..., k=5)`.
- **Defensible reasoning (graded):** a filled `SCOPING.md`, a **new chunking ADR** with
  alternatives + costs, and both architecture-diagram views (local + as-if-prod AWS). A
  working pipeline you cannot defend is a FAIL (SPEC §0).

### Constraints
- Local-only execution; the only cloud dependency is Bedrock. Python 3.11+. Pinned deps.
- Chunks must stay under Titan's 8,192-token input limit.

---

## Phase 2 — deployment-readiness (for those who advance)

The follow-ups, baked in now so you see the whole arc. Each names the artifact that proves it.

### Mutation drill — scale + tenancy re-architecture
> Mid-design constraint change: **the corpus jumps from 10k to 50M documents across 200
> tenants.** Re-architect ingestion + tenancy isolation for this.

Address: brute-force O(n) cosine over SQLite no longer works (→ ANN store: OpenSearch
Serverless / Aurora pgvector / Qdrant on EKS); synchronous per-doc embedding is too slow
and too expensive (→ async queue + worker pool + a **dead-letter queue** for failed docs);
and the pool pattern's noisy-neighbor risk at 200 tenants (→ choose pool vs silo vs bridge
and defend it). **Proves it:** a new ADR (store + tenancy re-architecture) + the updated
as-if-prod diagram with the async path, DLQ, and per-tenant sharding.

### Eval + observability
Add an **evaluation harness** and **instrumentation** to the Phase-1 system:
- **Ingestion metrics** (golden signals): chunks/sec, embed cost/doc, p95 ingest latency,
  failed-doc rate. **Proves it:** a metrics section + sample output.
- **Retrieval eval:** recall@k on a small labeled query→doc set (extend the known-answer
  pair). **Proves it:** an eval report with the score and method.
- **Audit trail:** an append-only record of what was ingested when, by which tenant, at
  which chunk strategy/version — so a result is explainable after the fact. **Proves it:**
  the audit record shape + where it's written.

### Phase-2 artifacts summary
| Item | Artifact that proves it |
|------|-------------------------|
| Scale/tenancy re-architecture | new ADR + updated as-if-prod diagram |
| Ingestion metrics | metrics list + sample output |
| Retrieval eval | recall@k report (score + method) |
| Audit trail | audit record schema + write location |
