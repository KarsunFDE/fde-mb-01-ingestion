<!-- TEMPLATE --> <!-- delete this marker line once you have filled every section -->
# SCOPING.md — fill this BEFORE you write any crux code

> Scope-first gate (SPEC §6). The README says it plainly: **if you didn't scope, you don't
> pass.** Answer each prompt with concrete numbers and assumptions, not "TBD". Replace every
> `TODO`. `validate.sh --submission` checks this file is no longer template text.

## Data
- What documents flow in (formats, typical + max size, language)? TODO
- Structure: prose? tables? headings? code? How does that bias chunking? TODO
- Volume now and growth (docs today, docs/month, total in a year)? TODO

## Volume / throughput
- Ingestion: how many docs per batch, how often? Latency budget to "searchable"? TODO
- Query side: expected QPS, peak, p95 latency budget for `search`? TODO

## Security / tenancy
- Who are the tenants, how many, how isolated must they be (pool / silo / bridge)? TODO
- Where do secrets (Bedrock creds) live? Any PII in the documents? TODO

## Quality bar
- Retrieval target (e.g. recall@5)? How will you measure it (labeled set)? TODO
- What is "good enough" for Phase 1 vs what you'd raise for production? TODO

## Constraints / cost
- $ ceiling for embeddings (cost/doc × volume)? Embedding dimension choice + why? TODO
- Region / data-residency constraints? TODO

## Assumptions + open questions
- Assumptions you are making to move forward: TODO
- Questions you would ask the client before committing: TODO

---

### Your chunking decision (the crux — state it here, defend it in an ADR)
- Unit + size: TODO (e.g. ~450 tokens)
- Overlap: TODO (e.g. 15%)
- Strategy: TODO (fixed / recursive / semantic) and WHY for this corpus
- Metadata on each chunk: TODO (which keys, and the query each one serves)
