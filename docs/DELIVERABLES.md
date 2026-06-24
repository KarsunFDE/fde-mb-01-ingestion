# Deliverables — what a complete mb-01 PR contains

Your PR is reviewed by Codex + an instructor. It is graded on the **FDE bar**: did you
scope before building, and can you defend every decision with alternatives + costs? A
green happy path with no reasoning is a FAIL.

Run `make validate-submission` (or `sh scripts/validate.sh --submission`) before opening
the PR. It mechanically checks most of the boxes below.

## Checklist

- [ ] **SCOPING.md filled** — every section answered with real numbers/assumptions, no
      template/TODO text. (If you didn't scope, you don't pass.)
- [ ] **Crux implemented** — `app/ingest.py`: `chunk`, `embed_chunks`, `index`, `ingest`,
      `search`. No `NotImplementedError` remains.
- [ ] **Contract tests green** — `make test` passes offline (`BEDROCK_OFFLINE=1`).
- [ ] **Real-Bedrock sanity** — with creds + `BEDROCK_OFFLINE` unset, the known-answer
      query (`How many PTO days?`) ranks `pto-policy` at/near the top. (Offline embeddings
      are not semantic, so this can only be confirmed with real Titan.)
- [ ] **≥1 new ADR** beyond the template + EXAMPLE — your **chunking decision** ADR with
      size, overlap, strategy, and metadata each defended via Alternatives + costs.
- [ ] **Architecture diagram** — both views edited: (1) local component flow, (2) the
      as-if-production AWS deployment with cost levers and tenancy pattern.
- [ ] **Teach-back notes** — in the PR: explain chunking to a non-expert client in your
      own words (the "explain the why" gate).
- [ ] **Defend-your-design** — PR template's 3 bullets: biggest decision, rejected
      alternative, accepted cost.
- [ ] **Mutation readiness** — one sentence: what breaks first when the constraint changes
      (sets up Phase 2).
- [ ] **Attestation** — tests pass; you understand and can defend the code you submitted.

## Definition of done

`scripts/validate.sh --submission` exits 0 **and** a human can ask you "why this chunk
size / why this store / what breaks at 50M docs" and get a defensible answer.
