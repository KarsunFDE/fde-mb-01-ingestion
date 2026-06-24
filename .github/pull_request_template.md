<!-- mb-01 ingestion submission PR. Fill EVERY section — Codex + an instructor review this. -->

## Scope
- [ ] `SCOPING.md` is filled (real numbers, no template/TODO text).
- One-line summary of the scope you settled on: ...

## Defend your design (3 bullets)
- **Biggest decision:** (e.g. chunk size/overlap/strategy, or the store) ...
- **Alternative you rejected** and why: ...
- **Cost you knowingly accepted:** ...

## Teach-back — explain the crux to a non-expert client
In your own words (no jargon dump): what is *chunking*, why does chunk size + overlap
matter for whether search finds the right answer, and what metadata rides on each chunk
and why? ...

## Mutation readiness
One sentence — **what breaks first** when the corpus jumps to 50M docs across 200 tenants?
(Sets up Phase 2.) ...

## Attestation
- [ ] `make test` passes offline (`BEDROCK_OFFLINE=1`).
- [ ] I confirmed retrieval quality with real Bedrock creds (known-answer query ranks
      `pto-policy` near the top).
- [ ] I wrote a new chunking ADR with alternatives + costs and edited both diagram views.
- [ ] I understand and can defend every line of the crux I submitted.
