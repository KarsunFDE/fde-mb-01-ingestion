# Architecture — mb-01 Ingestion Pipeline

Two views: (1) the local/logical flow as built in Phase 1, and (2) the as-if-production AWS
deployment for the Phase-2 scale target (50M docs / 200 tenants).

---

## View 1 — Local / logical component flow (Phase 1)

How a document actually moves through the system on the laptop. The `tenant_id` isolation
boundary is set at `chunk()` (written into chunk metadata) and **enforced at query time** by
the store's tenant-filtered search. The embedding dimension is fixed by `settings.embed_dims`
(prod **1024**, tests **256**) and is identical for chunk-embed and query-embed so vectors
are comparable.

```mermaid
flowchart LR
  A[Documents<br/>txt / md / pdf] --> B[loader.iter_corpus<br/>parse → text + source_meta]
  B --> C[chunk<br/>structure-aware recursive<br/>~400 tok target, 12% overlap<br/>+ tenant_id / heading metadata]
  C --> D[embed_chunks<br/>Bedrock Titan v2<br/>dims = settings.embed_dims]
  D --> E[index<br/>upsert by tenant_id]
  E --> F[(VectorStore<br/>SQLite + numpy cosine<br/>tenant_id column)]
  subgraph Query path
    Q[user query] --> R[embed query<br/>same model + dims]
    R --> S[store.search<br/>filter tenant_id FIRST → cosine top-k]
    S --> F
    S --> H[Hit list<br/>sorted by score desc]
  end
  C -. one bad doc captured in .-> X[IngestReport.failed_docs<br/>corpus does not abort]
```

Notes:
- **Chunk size / overlap / strategy:** structure-aware recursive — split on headings, keep
  small sections whole, recurse oversize ones (paragraphs → sentences → hard cut) to a ~400-
  token target with ~12% sentence-aligned overlap. Hard cap 1,500 tokens (< Titan's 8,192).
  Defended in `docs/adrs/0002-chunking-strategy.md`.
- **Where tenancy is enforced:** `tenant_id` is stamped onto chunk metadata at `chunk()` and
  written by `index()`; `search()` (and the store) **filter by `tenant_id` before ranking** —
  the pool-pattern isolation boundary.
- **Embedding dimension + why:** `settings.embed_dims` — **1024** in prod (Titan default, best
  recall), **256** in tests for speed. Query and chunk embeddings share the dimension; the
  store skips any row whose stored dim ≠ query dim, so a mixed-dim corpus degrades, not crashes.
- **Resilience:** `ingest()` try/excepts per document → a failed doc lands in
  `IngestReport.failed_docs` instead of aborting the whole corpus.

---

## View 2 — As-if-production on AWS (50M docs / 200 tenants)

Each local component mapped to its AWS counterpart, with the **cost lever** on each. The
brute-force SQLite store and synchronous per-doc embedding from Phase 1 are exactly what break
first at scale (see Phase-2 mutation), so this view adds an async path, a DLQ, and an ANN store.

```mermaid
flowchart LR
  UP[Doc upload] --> S3[(S3<br/>raw docs<br/>lever: lifecycle/IA tiering)]
  S3 -->|S3 event| SQS[SQS<br/>ingestion queue<br/>lever: batch size]
  SQS --> W[Embed/chunk workers<br/>ECS Fargate / Lambda<br/>lever: concurrency × right-size]
  W --> BR[Amazon Bedrock<br/>Titan v2<br/>lever: dims 256/512/1024 + batching]
  W --> VDB[(OpenSearch Serverless<br/>ANN/HNSW, per-tenant routing<br/>lever: OCU + shard strategy)]
  W -. poison/failed docs .-> DLQ[(SQS DLQ<br/>replay + alarm)]
  AUD[Audit log → DynamoDB / S3<br/>tenant, doc, strategy_version, ts] --- W
  subgraph Query
    API[Search API<br/>API Gateway + Lambda] --> EMB[embed query<br/>Bedrock]
    EMB --> VDB
  end
  SEC[Secrets Manager + IAM role<br/>Bedrock creds] -.-> W
  SEC -.-> EMB
```

Defend:
- **Why this store at 50M docs / 200 tenants:** O(n) brute-force cosine over SQLite is dead at
  millions of vectors. **OpenSearch Serverless** gives ANN (HNSW), metadata filtering, and
  managed scaling; per-tenant index routing addresses noisy neighbors. Aurora pgvector or
  Qdrant-on-EKS are viable alternatives (revisited in a Phase-2 ADR) — the requirement is ANN +
  tenant sharding, not the specific engine.
- **Isolation pattern (pool / silo / bridge):** start **pool** (shared index + `tenant_id`
  filter) for the long tail of small tenants; **bridge** (shared infra, dedicated index/shard)
  for large or compliance-sensitive tenants; reserve **silo** (fully separate store) for the
  few that contractually require it. Tradeoff: pool is cheapest but exposes noisy-neighbor and
  blast-radius risk; silo is safest but multiplies cost and ops by tenant count.
- **Biggest cost lever:** **embedding spend** — it scales with chunks × tokens × re-embeds.
  Pull it by (a) right-sizing `embed_dims` (256/512 vs 1024) per quality need, (b) batching +
  worker concurrency, and (c) **only re-embedding chunks whose `strategy_version` changed**
  instead of full re-index. Async queue + DLQ also decouples ingest latency from embed throughput.
