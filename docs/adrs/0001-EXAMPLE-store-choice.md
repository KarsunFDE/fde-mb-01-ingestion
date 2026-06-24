# ADR-0001 (EXAMPLE): Vector store for the local ingestion starter

> **THIS IS A WORKED EXAMPLE — READ IT, DON'T COPY IT.** It models the bar your own ADR
> must clear (real alternatives, real costs), on a decision **adjacent to** the crux. It
> decides the *store*, not your *chunking* strategy — that one is yours to defend in a new
> ADR. Notice the shape: a specific decision, 4 genuinely-considered alternatives each with
> a concrete rejection reason, and an honest "what we gave up."

- **Status:** Accepted
- **Date:** 2026-06-24
- **Deciders:** starter author (example)

## Context

mb-01 must run **fully offline on a laptop** (SPEC §2): no real cloud beyond Bedrock, tests
must pass with zero infra spin-up. The corpus is tiny (a handful of policy/FAQ docs, low
hundreds of chunks). The product is **multi-tenant**, so the store must at least express a
`tenant_id` isolation boundary. The store is given to candidates so their effort lands on
*chunking*, not infrastructure. Phase 2 explicitly blows this up (10k → 50M docs / 200
tenants), so the Phase-1 store does NOT need to scale — it needs to be the simplest thing
that is correct and teaches the tenancy concept.

## Decision

Use **SQLite (one `chunks` table) + brute-force cosine in numpy**, with a `tenant_id`
column implementing the **pool pattern** (shared index, filter-by-tenant at query time).
Vectors stored as float32 BLOBs; similarity is a dot product over unit-normalized vectors.

## Alternatives considered

- **Qdrant (in Docker)** — purpose-built vector DB with real ANN (HNSW), payload filtering,
  and a clean tenancy story.
  - Pros: production-shaped; the natural Phase-2 upgrade; metadata filters built in.
  - Cons / why rejected for Phase 1: requires Docker running for *tests* to pass, adding a
    moving part and ~hundreds of MB before a candidate writes a line of crux. Overkill for
    ~hundreds of chunks. (We ship the compose file anyway so candidates can A/B it.)
- **pgvector (Postgres + extension)** — SQL store with a real `vector` type and ANN indexes.
  - Pros: one familiar system does relational + vector; strong for hybrid filters.
  - Cons / why rejected: still a Docker service + extension install; SQL/DDL overhead buys
    nothing at this corpus size and distracts from the crux.
- **OpenSearch / Elasticsearch kNN** — heavyweight search engine with vector support.
  - Pros: mature, hybrid lexical+vector, what a large enterprise might already run.
  - Cons / why rejected: heaviest footprint of all; JVM + cluster semantics on a laptop is
    pure friction for a teaching corpus.
- **In-memory Python list / FAISS flat index** — keep vectors in a process list or FAISS.
  - Pros: zero persistence deps; trivial.
  - Cons / why rejected: a plain list loses the tenancy column and persistence we want to
    *teach*; FAISS adds a wheel and still no tenant/metadata model. SQLite gives durable,
    inspectable rows with a `tenant_id` for ~the same effort.

## Consequences / costs

- **Gained:** zero-infra tests, durable + inspectable index (`sqlite3 data/index.db`), an
  explicit `tenant_id` isolation column that teaches the pool pattern, and a vector space
  (unit-normalized) where cosine == dot product.
- **Accepted cost:** search is **O(n) brute force** — fine for hundreds of chunks, useless
  at millions. No ANN, no sharding, no concurrency story. Single-file SQLite is not a
  multi-writer production store.
- **Revisit trigger (→ Phase 2):** when the corpus crosses ~10^5 chunks or write throughput
  matters, this flips to Qdrant/pgvector with ANN + per-tenant sharding. That re-architecture
  is the Phase-2 mutation drill — write the follow-up ADR there.

## Status notes

This decision is intentionally Phase-1-only. The pool pattern (shared index + `tenant_id`
filter) is the cheapest tenancy model and the right default for many small tenants; the
silo/bridge alternatives (index-per-tenant) belong in the Phase-2 ADR when isolation and
noisy-neighbor effects start to bite.
