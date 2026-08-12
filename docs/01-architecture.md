# Architecture

This design follows directly from the findings in `00-document-analysis.md`: the document is small
(28 pages, ~17.5k tokens), fully machine-readable (no OCR needed), has zero charts/figures, and its
main hazard is **31 tables with headers that live outside the table's own bounding box, densely
interleaved with narrative text on the same pages**. The architecture is built to survive that hazard
specifically, and to stay as simple as possible everywhere else.

## Guiding principle

Match the amount of engineering to the actual failure mode observed in Phase 1, not to a generic
"production RAG" checklist. This document is small enough that indexing correctness matters far more
than indexing scale — there is no need for distributed infra, async pipelines, or a reranker by
default. Complexity is added only where the document analysis showed it is required (table-aware
chunking, hybrid retrieval) and is optional/flag-gated everywhere else.

## Pipeline overview

```mermaid
flowchart TD
    A[PDF file] --> B[Ingestion:\npage + element extraction]
    B --> B1[Narrative text elements\n+ section heading]
    B --> B2[Table elements\n+ captured header lines\n+ trailing footnote text]
    B1 --> C[Chunking:\nsection/paragraph-aware,\nsize-bounded]
    B2 --> C2[Chunking:\none table = one chunk,\nnever split]
    C --> D[Metadata attach:\npage, section, element_type,\nfiscal_period]
    C2 --> D
    D --> E[Embedding\n(single model, config-driven)]
    E --> F[(Local vector store\nChroma, persistent)]

    Q[User question] --> QE[Embed query]
    Q --> QL[Lexical/BM25 index\nsame chunk store]
    QE --> R[Dense top-k]
    QL --> R2[Lexical top-k]
    R --> RF[Reciprocal Rank Fusion]
    R2 --> RF
    RF --> RR[Optional reranker\n(flag-gated, off by default)]
    RR --> G[LLM generation:\nanswer + page citations +\nsource figures shown]
    F -.retrieved chunks.-> RF
    G --> OUT[Answer to user]
```

## Stage-by-stage decisions

### 1. PDF extraction

**Chosen:** `pdfplumber` for both text and tables. It gives per-page text in correct reading order
(verified in Phase 1) and ruling-line-based table detection with cell-level `(row, col)` structure
(verified against the Statements of Operations and the Note 3 fair-value tables — row/column
association is correct even though raw column counts need normalization).

**Rejected alternatives:**
- *Fixed-size text splitter over raw `page.extract_text()` only, no table detection.* Would guarantee
  every hazard identified in the document analysis (tables split by character count, headers detached
  from data). Rejected outright — this is the one thing the task explicitly forbids.
- *`unstructured.io` / `camelot` / `LlamaParse`.* All viable and would likely also work on this
  document, but they add a dependency and, in the case of LlamaParse, an external API call for a task
  that a local, deterministic library already solves cleanly (verified in Phase 1 — pdfplumber's table
  boundaries were correct on every table checked). More moving parts for no verified benefit on this
  specific document.
- *Vision-LLM page parsing (e.g. render each page to an image, ask a multimodal model to transcribe
  tables).* Would work but is non-deterministic, slower, and costs an LLM call per page for a document
  that has zero charts/figures and fully extractable native text — there is nothing a vision model
  would recover that pdfplumber doesn't already get from the text layer. Rejected as unnecessary
  complexity for this document; would reconsider only for scanned/image-based filings.

### 2. Table-aware extraction: capturing headers and footnotes

The document analysis found that period headers (`Three Months Ended` / dates) sit **outside** the
table's detected bounding box, above it, and that footnote text sits **after** the table, also
outside the bbox. Extraction therefore does not treat `find_tables()`'s bbox as the whole table.

**Chosen:** for each detected table, walk upward from the table's top y-coordinate to capture
contiguous non-table text lines immediately above it (typically 1–4 lines: a "The following table
shows..." lead-in sentence and/or the period/date header) up to the previous heading or table, and
walk downward to capture footnote-marker lines (lines starting with `(1)`, `(2)`, etc., or under a
"Note X" footnote label) immediately after it, up to the next heading or table. Both are concatenated
with the table body when the chunk is built. Raw pdfplumber rows are normalized **row-by-row**
(not column-by-column — verified in `00-document-analysis.md` that raw column index is not stable
across rows in this document, since the PDF's invisible layout rects only appear near glyphs that are
actually present, e.g. Apple's convention of only printing `$` on the first/last row of a block shifts
every other row's raw cells left): each row is filtered to drop cells that are `None`, `""`, or
exactly `"$"`, keeping the remaining cells in left-to-right order. `"—"` (em dash / explicit zero) is
preserved as real data. The normalized rows are then serialized to a compact markdown-style text
block — this is what actually goes into the embedding and into the LLM's context.

**Rejected alternative:** treat only the `find_tables()` bbox as the table (default behavior of most
table libraries used out of the box). Verified in Phase 1 that this silently drops the period labels,
which would make every retrieved table chunk numerically correct but semantically unlabeled (a "63,355"
with no way to know if it's Q3 2022, Q3 2021, or nine-month figures) — unacceptable given the
numeric-question requirement.

### 3. Chunking strategy

**Chosen:** structural chunking, not fixed-size windows.
- **Table chunks:** one table (plus captured header + footnote, per above) = exactly one chunk,
  regardless of size. Verified no table spans a page break, so this never requires cross-page
  stitching. The single-line "tables" found on page 15 (e.g. the tax-benefit disclosure line) are
  merged into the nearest preceding real table/section rather than becoming their own chunk, to avoid
  over-fragmenting.
- **Narrative chunks:** split on section/sub-heading boundaries first (Item/Note/named sub-headings,
  identified from the known TOC structure plus heuristic heading detection — short lines, title case
  or bold-weight text preceding a paragraph). Within a section, if the text still exceeds a configured
  max chunk size, split on paragraph boundaries with a small overlap (config-driven, default ~150
  tokens) — never mid-sentence, never mid-table.
- Page-footer boilerplate (`Apple Inc. | Q3 2022 Form 10-Q | N`) is stripped before chunking.

**Rejected alternatives:**
- *Fixed-size character/token sliding window (e.g. LangChain `RecursiveCharacterTextSplitter` alone).*
  This is the default naive approach and is exactly what the document analysis shows would fail: it
  has no awareness of table boundaries or page-9-style note-narrative-then-table transitions, and
  would produce cut points based on character count alone.
- *Semantic chunking (embed sentences, cluster/split on embedding-distance discontinuities).* Adds
  meaningful complexity (an embedding pass just to decide chunk boundaries) for a document where the
  actual structure (Items, Notes, tables) is already explicit and extractable from the text/layout.
  Would be justified for unstructured prose with no headings; not justified here.
- *One chunk per page.* Simple, but the document analysis shows 2–3 logically distinct
  sections/tables often share one page (pages 9, 11–16) — this would still fuse unrelated content.

### 4. Metadata schema

Every chunk (table or narrative) carries:
- `page`: PDF page number (1-indexed, matching what citations will reference).
- `section`: the Item/Note heading the chunk belongs to (e.g. `"Note 3 – Financial Instruments"`,
  `"Item 2 MD&A – Segment Operating Performance"`), assigned from the section inventory built in
  Phase 1.
- `element_type`: `narrative` or `table` — lets retrieval/generation treat table hits differently
  (e.g. always show the full row, not a snippet). Front-matter content like the table of contents
  or exhibit signature blocks doesn't get a distinct element type; it becomes ordinary `narrative`
  chunks under a section label taken from whatever heading-like line precedes it (e.g.
  `"TABLE OF CONTENTS"`, `"SIGNATURE"`) — a separate `toc`/`signature` type would be complexity
  with no retrieval or generation behavior that actually depends on it.
- `fiscal_period`: for table chunks, the period(s) the table's columns cover, parsed from the
  captured header text via a small regex/rule set: pair each "Month Day," token with the
  corresponding year token from the following line (handles the header's two-line
  date-then-year layout), then label the pairs using whichever of "Three Months Ended" / "Nine
  Months Ended" is present (e.g. `Q3 FY2022 (June 25, 2022); Q3 FY2021 (June 26, 2021); 9M FY2022
  (...); 9M FY2021 (...)`), or `as of <date>` for point-in-time tables (Balance Sheet) with no
  "Months Ended" language. Returns `None` when the header doesn't match any known pattern — this
  happens for exactly one table in the document (the page 23 share-repurchase table, whose period
  breakdown is in its row labels, not a date-based column header) and is left `None` rather than
  guessed. **Narrative chunks always get `fiscal_period: None`** — the load-bearing use case
  (numeric/cross-period questions) is sourced from tables, verified in `02-evaluation-plan.md`'s
  gold-set categories, so a narrative-text period extractor was judged not worth the added
  complexity for this document.

This is stored as metadata on each vector-store record (Chroma supports arbitrary metadata dicts
natively), not inferred at query time — it's computed once during ingestion and is exactly the
grounding needed for page citation and numeric-question sourcing.

### 5. Embedding

**Chosen:** one embedding model, name set in the single config file, no ensembling. Given the
document's small size (31 tables, likely 80–150 total chunks), embedding model choice is not the
bottleneck — correctness of chunk boundaries is. Provider is Gemini (`gemini-embedding-001`) —
determined by which API keys are actually available for this project (Groq and Gemini; Groq does
not offer an embeddings endpoint, only LLM inference).

**Rejected:** multiple embedding models / ensembling, or a table-specialized embedding model — adds
complexity with no evidence it's needed for a 28-page single document. A local
`sentence-transformers` fallback (so the system could run fully offline with no API key at all) was
also considered and dropped: it would add a heavy dependency (`torch` + model download) purely as a
hedge, when a real embeddings API is actually available for this project — not worth the "clean
clone, install deps" friction for a hedge against a constraint that doesn't apply here.

### 6. Vector store

**Chosen:** Chroma, local persistent mode (`PersistentClient`, on-disk in the repo's `data/` or
similar, gitignored). Native metadata filtering, no server process, no Docker — matches the
"local filesystem, no infra" constraint directly. Small enough dataset that Chroma's default HNSW
index is more than adequate.

**Rejected:** FAISS (equally valid and also considered — rejected only because Chroma's metadata
storage/filtering API is more ergonomic for the `section`/`element_type`/`fiscal_period` filtering
this system needs, avoiding a hand-rolled parallel metadata store); any hosted vector DB (explicitly
excluded by the design constraints).

### 7. Retrieval: hybrid dense + lexical

The task requires handling both **exact-token queries** (specific dollar figures like "63,355",
proper nouns like "Epic Games", or the literal string "10-Q") and **conceptual queries** ("why did
gross margin change"). Dense embeddings are known to compress or normalize exact numbers and rare
tokens poorly — an embedding model does not reliably distinguish "63,355" from "63,948" as sharply as
lexical matching does, while conceptual queries have no exact keyword overlap with the answer text at
all.

**Chosen:** hybrid retrieval — a dense (embedding) search and a lexical (BM25, via `rank_bm25` over
the same chunk text) search run in parallel over the same chunk store, combined with Reciprocal Rank
Fusion (RRF), which needs no score normalization between the two signal types (dense cosine similarity
and BM25 scores are not on the same scale, so RRF's rank-based combination is simpler and more robust
than a weighted score sum). Top-k after fusion is config-driven (default k=5).

**Rejected alternatives:**
- *Dense-only retrieval.* Directly contradicts the requirement to handle exact-token queries;
  Phase-1 evidence (financial figures differing only in the last few digits, e.g. Q3 vs 9-month
  revenue numbers that share leading digits) makes this a real, not hypothetical, risk.
- *Lexical-only (BM25) retrieval.* Fails conceptual queries with no keyword overlap (e.g. "why did
  services revenue grow" vs. the document's actual phrasing).
- *Weighted score fusion (normalize+sum dense and BM25 scores).* Requires tuning a weight and a
  normalization scheme with no labeled data to tune it against at this stage; RRF is parameter-light
  and standard for this exact dense+lexical combination.

### 8. Reranker (optional, off by default)

A cross-encoder reranking pass over the fused top-k is implemented behind a single config flag
(`use_reranker: false` by default) so the system runs, by default, without it — per the design
constraint that any complexity-adding component must be default-safe. If evaluation (see
`02-evaluation-plan.md`) shows retrieval hit-rate is meaningfully worse without it, it can be enabled
without any code change, only a config flip.

### 9. Generation

**Chosen:** a single LLM call per query (config-driven provider + model name), given the
fused/reranked top-k chunks with their metadata (page, section, fiscal_period) inlined into the
prompt, and instructed to:
1. Answer using only the provided chunks — if the answer isn't in them, say so explicitly rather than
   guessing (directly testable — see the gold set's "document cannot answer" category).
2. Cite the page number(s) the answer came from.
3. For numeric questions, quote the exact source figures retrieved (with their fiscal period label)
   before giving any computed result (e.g. a YoY delta), so the computation is checkable against the
   shown source numbers rather than trusted blindly.

Provider is switchable via `llm_provider: groq | gemini` in config — both Groq (fast open-model
inference, e.g. Llama 3.3 70B) and Gemini keys are available for this project, and neither should be
hardcoded as *the* provider since either is a legitimate choice. A tiny `generation/llm.py`
abstraction (one function per provider, both taking/returning plain strings) keeps this swap a
config change, not a code change — this is not the same thing as a general multi-provider
framework: there is no auto-detection, fallback chain, or retries-across-providers, just a direct
`if provider == "groq": ... else: ...` dispatch on a config value.

**Rejected:** multi-step agentic query planning / tool-calling loops, or a separate "verifier" LLM
pass. Explicitly out of scope per the task's "no agent frameworks" constraint, and not needed — a
single well-grounded generation call over correctly-chunked context is sufficient for single-document
Q&A of this size.

## Config

One settings file (`config/settings.py`, a pydantic `Settings` class reading env vars) holds every
tunable: embedding/LLM provider and model name, chunk size/overlap limits, top-k, RRF constant,
`use_reranker` flag, vector store path, API key env var names (`GEMINI_API_KEY`, `GROQ_API_KEY`). No
module hardcodes a path, model name, or magic number — anything that varies is read from this one
file.

## What stays out of scope

- No agent framework, no multi-agent orchestration, no graph DB (explicitly excluded by the task).
- No support for documents other than this one PDF (single-document, not a general ingestion
  pipeline) — file path is a config value, not a multi-tenant document store.
- No fine-tuning of the embedding model or LLM.
- No UI beyond a CLI `ingest` command and a CLI `query` command.
