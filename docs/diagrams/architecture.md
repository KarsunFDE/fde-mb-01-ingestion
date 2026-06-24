# Architecture — mb-01 Ingestion Pipeline

Two views are required from you. The skeleton below shows the fences and headers only.
Replace the marked blocks with your real design. **Both views must be edited to pass
`validate.sh --submission`.**

<!-- CANDIDATE: replace this skeleton -->

---

## View 1 — Local / logical component flow (Phase 1)

How a document moves through the system as you actually built it on the laptop. Show:
parse → chunk → embed (Bedrock Titan v2) → index (store) → search. Annotate where the
`tenant_id` isolation boundary sits and where the embedding dimension is fixed.

```mermaid
flowchart LR
  %% CANDIDATE: replace with your real component flow
  subgraph Ingest
    A[Documents<br/>txt/md/pdf] --> B[loader.parse]
    B --> C[chunk<br/>YOUR strategy]
    C --> D[embed_chunks<br/>Titan v2]
    D --> E[(VectorStore<br/>tenant_id)]
  end
  subgraph Query
    Q[user query] --> R[embed query] --> S[search top-k] --> E
  end
```

Notes (fill in):
- Chunk size / overlap / strategy: ...
- Where tenancy is enforced: ...
- Embedding dimension + why: ...

---

## View 2 — As-if-production on AWS (paper exercise, REQUIRED)

You will NOT provision this — but you must be able to defend it. Show what each local
component becomes on AWS, *why*, and the **cost lever** on each. At minimum address:
object storage for raw docs (S3), an async ingestion path (queue + workers + DLQ for
failed docs), the embedding call (Bedrock), the production vector store (e.g. OpenSearch
Serverless / Aurora pgvector / Qdrant on EKS), and the multi-tenant isolation pattern
(pool vs silo vs bridge — see ADR / research brief).

```mermaid
flowchart LR
  %% CANDIDATE: replace with your as-if-prod AWS deployment
  S3[(S3<br/>raw docs)] --> SQS[SQS<br/>ingestion queue]
  SQS --> W[Embed workers<br/>ECS/Lambda]
  W --> BR[Amazon Bedrock<br/>Titan v2]
  W --> VDB[(Vector store<br/>per-tenant isolation)]
  W -.failed.-> DLQ[(DLQ)]
  API[Search API] --> VDB
```

Defend (fill in):
- Why this store at 50M docs / 200 tenants: ...
- Isolation pattern chosen (pool/silo/bridge) and the tradeoff: ...
- The single biggest cost lever and how you'd pull it: ...
