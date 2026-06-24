# mb-01 — Document Ingestion Pipeline

**Build the ingestion pipeline for a multi-tenant AI search product.** Documents come in,
get chunked, embedded with AWS Bedrock Titan v2, indexed into a vector store, and served by
a `search` call. **Treat this as production** even though it runs on your laptop.

> ### The FDE bar
> You will be evaluated on whether you (a) **scoped before building** and (b) can **defend
> every decision with alternatives + costs**. A working happy path with no defensible
> reasoning is a **FAIL**.

## What's given vs what's yours

| Area | File | Status |
|------|------|--------|
| Env / settings loader | `app/config.py` | **GIVEN** (working) |
| Bedrock wrapper + offline fake mode | `app/bedrock.py` | **GIVEN** (working) |
| Local vector store (SQLite + cosine, `tenant_id`) | `app/store.py` | **GIVEN** (working) |
| Multi-format loader (txt/md/pdf) | `app/loader.py` | **GIVEN** (working) |
| Sample corpus | `data/sample/` | **GIVEN** |
| Contract tests | `tests/test_contract.py` | **GIVEN** (red until you build) |
| **THE CRUX** — `chunk`, `embed_chunks`, `index`, `ingest`, `search` | `app/ingest.py` | **YOURS** |

Everything except `app/ingest.py` is built for you so your effort lands on the single
hardest 20%: **chunking** (size, overlap, strategy, and the metadata each chunk carries).

## Setup

```bash
make setup                 # venv + pinned deps + seed .env from .env.example
source .venv/bin/activate
make test                  # contract tests, offline — red until you implement the crux
```

- **Bedrock:** set AWS creds in `.env` (see `.env.example`) for real embeddings. Region +
  model ids are pre-seeded. Model: `amazon.titan-embed-text-v2:0` (256|512|1024 dims).
- **`BEDROCK_OFFLINE=1`:** runs the whole pipeline + tests with **deterministic fake
  embeddings** — no creds, no token spend. The crux is fully exercisable offline; only the
  final retrieval-quality check needs real Bedrock.
- **Docker is optional.** The starter store is SQLite (no infra). `make infra` only stands
  up Qdrant/MinIO if you want to A/B them for the as-if-prod exercise.

## The day's loop (order is mandatory — scope before code)

1. **Scope** — fill `SCOPING.md` completely. *If you didn't scope, you don't pass.*
2. **Design** — write your **chunking ADR** (`docs/adrs/`, alternatives + costs) and edit
   both `docs/diagrams/architecture.md` views (local + as-if-prod AWS).
3. **Build the crux** — implement the five functions in `app/ingest.py`.
4. **Tests green** — `make test` passes offline; confirm the known-answer query with real
   Bedrock.
5. **Teach-back** — write the PR's teach-back + defend-your-design notes.

## Definition of done

See `docs/DELIVERABLES.md`. Mechanically: `make validate-submission` exits 0. Substantively:
you can defend "why this chunk size / why this store / what breaks at 50M docs" out loud.

## Reference

- `REQUIREMENTS.md` — Phase 1 ask + acceptance bar, Phase 2 follow-ups (scale + eval).
- `docs/adrs/0001-EXAMPLE-store-choice.md` — a worked ADR showing the bar (the store
  choice — adjacent to, not, your crux).
