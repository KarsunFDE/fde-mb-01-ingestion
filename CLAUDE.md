# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A teaching/interview exercise (`mb-01`): the document-ingestion pipeline for a multi-tenant
AI search product. Documents → chunk → embed (AWS Bedrock Titan v2) → index (vector store) →
`search`. **Everything is built except `app/ingest.py`** — that file is "the crux" the
candidate must implement, and it is the only file that should change for Phase 1.

This is graded on *defensible reasoning*, not just passing tests: the candidate must scope
first (`SCOPING.md`), write a chunking ADR (`docs/adrs/`), and edit both architecture-diagram
views. A green pipeline with no defensible reasoning is an explicit FAIL. Keep this framing in
mind — don't just make tests pass; the *why* behind chunk size/overlap/strategy/metadata is the
deliverable.

## Commands

The `Makefile` targets assume a **POSIX venv layout (`.venv/bin/`)** and `make`. On this Windows
machine, `make` and the `.venv/bin/` paths won't work directly — run the underlying commands via
the venv's `Scripts/` directory instead. Equivalents:

```bash
# Tests (the contract tests DEFINE done for the crux). Always offline by default.
BEDROCK_OFFLINE=1 python -m pytest -q
python -m pytest -q tests/test_contract.py::test_known_answer_doc_is_retrievable  # single test

# Run the pipeline end-to-end against the sample corpus (offline)
BEDROCK_OFFLINE=1 python -c "from app.ingest import ingest, search; r=ingest('data/sample'); print(r); print([(h.doc_id, round(h.score,3)) for h in search('How many PTO days?', k=3)])"

# Validation gates (POSIX sh)
sh scripts/validate.sh --starter      # asserts crux UNSOLVED + tests red (CI runs this)
sh scripts/validate.sh --submission   # asserts scoped + crux implemented + tests green + ADR + diagram
```

`conftest.py` forces `BEDROCK_OFFLINE=1`, `BEDROCK_EMBED_DIMS=256`, a throwaway `STORE_PATH`, and
`DEFAULT_TENANT=test-tenant` for every test — so tests never need AWS creds and never touch the
real `data/index.db`.

## Offline vs. real Bedrock

- `BEDROCK_OFFLINE=1` returns **deterministic, hash-seeded, unit-normalized** fake embeddings
  (`app/bedrock.py::_hash_seeded_vector`). The full pipeline + all contract tests run offline with
  zero creds and zero token spend.
- Offline vectors are deterministic but **not semantically meaningful**. The known-answer
  retrieval test (`test_known_answer_doc_is_retrievable`) therefore only asserts the doc is
  *returnable*, not top-ranked. Confirming `pto-policy` actually ranks at/near the top for the PTO
  query requires **real Bedrock creds** (set AWS creds in `.env`, leave `BEDROCK_OFFLINE` unset).

## Architecture

Pipeline stages, each a function in `app/ingest.py` the candidate implements:
`ingest(path)` → `iter_corpus` (loader) → `chunk` → `embed_chunks` → `index` → store; `search`
embeds the query the same way and ranks. Data flows through **fixed dataclasses** in `ingest.py`
(`Chunk`, `EmbeddedChunk`, `Hit`, `IngestReport`) — **do not rename their fields**; the contract
tests construct and inspect them.

GIVEN, working, **do not modify** (the crux is meant to land only on `ingest.py`):

- `app/config.py` — `Settings` dataclass + `get_settings()`. Centralizes every tunable
  (region, model ids, `embed_dims`, `store_path`, `default_tenant`). Deliberately **not cached** —
  tests mutate env between cases, so always call `get_settings()` fresh rather than caching it.
- `app/bedrock.py` — `BedrockClient.embed_text(texts, dims)`. Titan v2 embeds **one `inputText`
  per call**, so `embed_text` loops internally (relevant to Phase-2 cost/batching reasoning).
- `app/store.py` — `VectorStore`: SQLite + brute-force numpy cosine, with a `tenant_id` column
  (pool-pattern isolation). Assumes **unit-normalized** vectors so cosine == dot product. Tenant
  filter is applied FIRST, then ranking. O(n) per query — intentionally non-scaling; Phase 2
  forces the re-architecture.
- `app/loader.py` — `iter_corpus`/`load_file` parse txt/md/pdf into `LoadedDoc(doc_id, text,
  source_meta)`. `source_meta` carries `source`, `filename`, `ext`, `bytes`.

### Crux contract (what `ingest.py` must satisfy)

- Every `Chunk.metadata` must carry the 4 required keys: `tenant_id`, `doc_id`, `source`,
  `chunk_index`. `tenant_id` comes from `source_meta` if present, else `get_settings().default_tenant`.
  `chunk_index` is 0-based and strictly increasing within a document.
- `embed_chunks` preserves order; every vector length == `settings.embed_dims`.
- `ingest` must capture per-doc failures in `report.failed_docs` (one bad doc must not abort the
  corpus); `report.chunks == report.embedded`.
- Chunks must stay under Titan's **8192-token** input limit.
- `search` scopes to the tenant it indexed under and returns ≤ k `Hit`s sorted by score desc.

## Key reference files

- `REQUIREMENTS.md` — Phase 1 functional reqs (R1–R5) + acceptance bar; Phase 2 (scale to 50M
  docs/200 tenants, eval, observability).
- `SCOPING.md` — must be filled before coding; the `<!-- TEMPLATE -->` marker and any `TODO` cause
  `validate.sh --submission` to fail.
- `docs/DELIVERABLES.md` — the full PR checklist defining "done."
- `docs/adrs/0001-EXAMPLE-store-choice.md` — worked ADR showing the expected bar.
