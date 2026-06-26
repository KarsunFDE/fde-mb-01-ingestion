# SCOPING.md — filled BEFORE writing crux code

> Scope-first gate (SPEC §6). Concrete numbers + assumptions, not "TBD". All choices are
> defended at length in `docs/adrs/0002-chunking-strategy.md` and `docs/REPORT.md`.

## Data
- **Formats / size / language:** Internal knowledge-base docs — `.md`, `.txt`, `.pdf`
  (parser given). Sample corpus is English HR/security policy + FAQ prose, 150–190 words
  (~200–280 tokens) per doc. Typical real doc assumed 1–10 pages (~500–5,000 tokens); max
  bounded at Titan's **8,192-token** input limit (oversize docs are split, never dropped).
- **Structure:** Markdown with `#`/`##` section headings; each section is a self-contained
  topic or one FAQ Q→A. Mostly prose, minimal tables/code. **This biases chunking hard
  toward structure-aware splitting on headings** — a heading-section is the natural atomic
  answerable unit, so we chunk on heading boundaries rather than blind fixed windows.
- **Volume + growth:** Phase 1 ~10k docs (low-hundreds of thousands of chunks). Assumed
  growth ~1–5k docs/month. Phase 2 mutation jumps this to **50M docs / 200 tenants**, which
  is what forces the store + async re-architecture (out of scope for Phase 1 code).

## Volume / throughput
- **Ingestion:** Phase 1 is synchronous batch over a directory; latency-to-searchable is
  best-effort (minutes for the sample corpus). Embedding is the bottleneck — Titan v2 is one
  `inputText` per call, so cost/latency scale linearly with chunk count. Budget: re-index of
  the full Phase-1 corpus in well under an hour on one box.
- **Query side:** Phase 1 demo-scale, < 1 QPS. `search` p95 target < 300 ms at hundreds of
  chunks (brute-force O(n) cosine is fine here). At 50M chunks O(n) dies → ANN (Phase 2).

## Security / tenancy
- **Tenants:** Multi-tenant SaaS. Phase 1 = 1 demo tenant (`karsun-demo`); model assumes
  many small tenants. Isolation: **pool pattern** — shared index, `tenant_id` column filtered
  *first* on every query. Cheapest model, right default for many small tenants. Phase 2 (200
  tenants) revisits pool vs silo vs bridge for noisy-neighbor isolation.
- **Secrets / PII:** Bedrock creds via env / `.env` (gitignored), never in code; prod →
  Secrets Manager + instance role. Policy docs assumed low-sensitivity internal content;
  customer PII would raise the isolation bar toward silo and require encryption-at-rest review.

## Quality bar
- **Target:** recall@5 ≥ 0.9 on a labeled query→doc set, seeded by the known-answer pair
  (`"How many PTO days?"` → `pto-policy`) and extended in Phase 2. Measured with real Titan
  (offline embeddings are deterministic but **not semantic**, so offline only proves wiring).
- **Good enough (Phase 1):** the known-answer query ranks `pto-policy` at/near top-1 with
  real Bedrock + all contract tests green. **Production:** add reranking, a real labeled eval
  set, and per-query recall/latency monitoring.

## Constraints / cost
- **$ ceiling:** Titan v2 embed cost ≈ $0.00002 / 1k tokens. Sample corpus ~1k tokens total
  ⇒ ~$0.00002 to embed; 10k docs × ~1k tokens ⇒ ~$0.20 per full re-index. Negligible Phase 1;
  the lever that matters at 50M docs is **re-embedding on every chunk-strategy change**, so we
  version the strategy (`strategy_version` metadata) to re-embed selectively.
- **Embedding dimension:** **1024** in prod (`BEDROCK_EMBED_DIMS=1024`, Titan default, best
  quality); tests pin **256** for speed. 256/512 are the cost/quality levers — smaller dims =
  smaller index + faster cosine for marginal recall loss.
- **Region / residency:** `us-east-1` default; data residency would pin region per tenant.

## Assumptions + open questions
- **Assumptions:** docs are clean text post-loader; English; headings are meaningful section
  boundaries; one logical tenant in Phase 1; retrieval feeds an LLM answer step downstream.
- **Questions for the client:** real doc size distribution + formats (PDF tables/scans?);
  true tenant count + isolation/compliance requirements (SOC2? PII?); target recall + latency
  SLA; expected QPS + growth; budget ceiling; freshness requirement (how fast must a new doc
  become searchable?).

---

### Your chunking decision (the crux — defended fully in ADR-0002)
- **Unit + size:** tokens, estimated as chars/4. **Target ~400 tokens**, hard cap 1,500
  (well under Titan's 8,192). Target is a *ceiling that triggers splitting*, not a fixed
  width — actual chunk size tracks the section.
- **Overlap:** **~12%**, sentence-aligned, applied only when a long section is split into
  multiple pieces (kept modest — recent evals show large overlap mostly adds index cost).
- **Strategy:** **structure-aware recursive** — split on markdown headings → paragraphs →
  sentences → hard cut, packing finer units back up to the target. Chosen over fixed-size
  (cuts mid-sentence/heading, weak on this corpus) and semantic (~10× slower for marginal
  gain). Small sections are kept whole and **not** merged — each `##` section is a distinct
  answerable topic; merging would dilute relevance.
- **Metadata per chunk:** `tenant_id` (isolation filter), `doc_id` + `chunk_index` (locate
  within document / ordering), `source` (citation provenance), `heading` (citation breadcrumb
  + section-scoped filtering), `strategy_version` (audit: which strategy produced a result).
