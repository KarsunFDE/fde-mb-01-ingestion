# ADR-0002: Chunking strategy for the ingestion pipeline (the crux)

- **Status:** Accepted
- **Date:** 2026-06-26
- **Deciders:** Charle Tenuta

## Context

`chunk()` is the crux of mb-01: turning raw document text into the unit that gets embedded,
indexed, and retrieved. Chunking quality dominates retrieval quality — the Chroma technical
report (Jul 2024) found chunking configuration can move retrieval scores **as much as the
embedding model choice itself**, with ~10× spread in IoU across strategies. So this is the
decision to defend.

Constraints from `SCOPING.md`:
- Corpus is **markdown / FAQ prose** with `#`/`##` section headings; each section is a
  self-contained topic or one Q→A. Docs are small now (~200–280 tokens) but the same code
  must handle multi-page production docs up to Titan's **8,192-token** input limit.
- Embedding is **Bedrock Titan v2**, one `inputText` per call → chunk count drives cost and
  latency linearly.
- Retrieval feeds a downstream LLM answer step, so chunks must be **focused** (precision) yet
  **complete** enough to contain an answer.

Research consulted (see REPORT.md for full citations): recursive/structure-aware splitting at
**~400–512 tokens with 10–20% overlap** is the evaluated default (NVIDIA 2024 benchmark across
5 datasets; multiple 2024–2026 surveys). *Lost in the Middle* (Liu et al. 2023) shows LLMs
exhibit a U-shaped attention curve — info in the middle of a long context is neglected —
which argues for **smaller, focused** chunks over large ones. Recursive chunking benchmarks
~10× faster than semantic chunking for a quality gain that is marginal on prose.

## Decision

**Structure-aware recursive chunking**, tokens as the unit (estimated chars/4, since Titan
has no offline tokenizer):

1. **Split on markdown headings first** (`#…######`), keeping each heading attached to its
   body. A heading-section is the atomic answerable unit.
2. **Keep a section whole** if it is ≤ **400-token target**. Each `##` section therefore
   typically becomes exactly one chunk. Small adjacent sections are **not merged** — each is
   a distinct topic and merging dilutes relevance.
3. **Recurse oversize sections** down a separator hierarchy: paragraphs → sentences → hard
   character cut, greedily packing finer units back up to the target so we don't
   over-fragment. Hard cut only fires if a single sentence exceeds the **1,500-token cap**
   (well under Titan's 8,192, with margin for the chars/4 estimate).
4. **Overlap ~12%**, sentence-aligned, applied **only between sub-pieces of a split
   section** (not between distinct sections, which are already semantically separated).
5. **Metadata** per chunk: required `tenant_id`, `doc_id`, `source`, `chunk_index`; plus
   `heading` (citation breadcrumb + section filtering) and `strategy_version` (audit trail).

Numbers in `app/ingest.py`: `TARGET_TOKENS=400`, `MAX_TOKENS=1500`, overlap `0.12`.

## Alternatives considered

- **Fixed-size character/token windows (e.g. 512 chars, 50 overlap).**
  - Pros: trivial, predictable chunk count, fastest.
  - Cons / rejected: cuts mid-sentence and mid-heading, splitting "20 days" from "PTO" and
    destroying the heading→body association that *is* the signal in this corpus. Lowest
    retrieval quality of the evaluated strategies on structured prose.
- **Semantic chunking (embed sentences, split on embedding-distance shifts).**
  - Pros: topically coherent boundaries; strongest on unstructured walls of text.
  - Cons / rejected: ~10× slower (extra embeddings *during* chunking → more Titan calls →
    more $ and latency) for a marginal gain when the document **already carries explicit
    topic boundaries as headings**. The structure gives us 90% of semantic's benefit for free.
- **Whole-document = one chunk.**
  - Pros: zero boundary risk; no answer ever split.
  - Cons / rejected: dilutes relevance (a query about carryover matches the entire policy),
    triggers *lost-in-the-middle* inside the chunk, and breaks on any doc over 8,192 tokens.
- **Heading-split but merge small sections up to the 400-token target (max packing).**
  - Pros: fewer chunks → fewer embed calls → lower cost.
  - Cons / rejected: packs unrelated topics ("Carryover" + "Sick Leave") into one vector,
    diluting the match and re-introducing lost-in-the-middle. On a tiny, cheap corpus the
    cost saving is negligible and not worth the precision hit. (Revisit if embed cost ever
    dominates — it's a one-line change to pack sections.)
- **Larger target (1,024–2,048 tokens), the FinanceBench sweet spot.**
  - Pros: more context per chunk; NVIDIA found 1,024 strong on financial filings.
  - Cons / rejected: those wins were on long, dense financial docs. Our sections are short
    Q→A units; a 1,024-token target would just merge sections (see above). 400 fits the
    actual section size while still being the splitting ceiling for big production docs.

## Consequences / costs

- **Gained:** chunks align to topic boundaries → high precision + clean citations
  (`heading` breadcrumb); robust to large docs (recursive split + hard cap keep every chunk
  under Titan's limit); fast (no embedding during chunking); idempotent re-ingest
  (deterministic chunk id `tenant_id::doc_id::index` + store `INSERT OR REPLACE`).
- **Accepted cost:** **more, smaller chunks** than a max-packing strategy → more Titan calls
  and a larger index. Negligible at Phase-1 scale (~$0.20 to embed 10k docs) but a real lever
  at 50M docs. The chars/4 token estimate is approximate — mitigated by a conservative cap
  far below the true limit.
- **Revisit trigger:** if embedding cost dominates at scale, switch step 2 to pack adjacent
  small sections up to the target. If a real tokenizer becomes available offline, replace
  chars/4. Either bump `strategy_version` so changed chunks re-embed selectively.

## Status notes

Overlap is deliberately small: a 2025–2026 systematic analysis found overlap can add indexing
cost for little measurable benefit on some retrieval methods, so 12% is a tunable floor, not
dogma. The known-answer ranking claim can only be confirmed with **real Titan** — offline
embeddings are deterministic but not semantic.
