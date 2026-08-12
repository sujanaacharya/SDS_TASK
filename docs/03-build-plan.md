# Build Plan

Ordered increments for Phase 2. Each increment ends in something runnable — either a script producing
inspectable output, a CLI command, or a passing test suite. Increments are implemented strictly in
this order; if reality forces a deviation, `01-architecture.md` (or this file) is updated first, then
the code, per the project's working agreement. Progress and deviations are logged in
`04-progress.md` after each increment.

- [ ] **0. Repo scaffolding**
  Package layout (`ingestion/`, `indexing/`, `retrieval/`, `generation/`, `evaluation/`, `config/`,
  `tests/`, `docs/`, thin `cli.py`), `requirements.txt` with pinned versions, `.gitignore`
  (vector store data, `.env`), `config/settings.py` (single settings object reading env vars /
  a yaml file — embedding model, LLM model, chunk size limits, top-k, RRF constant, `use_reranker`
  flag, PDF path, vector store path — no other module hardcodes any of these), README stub.
  **Runnable check:** `python cli.py --help` shows the (still-empty) `ingest` and `query` subcommands.

- [ ] **1. Raw extraction**
  `ingestion/extract.py`: open the PDF with pdfplumber, walk pages, pull raw text and `find_tables()`
  results per page, dump to an intermediate JSON (`data/extracted_raw.json`) with page number, raw
  text, and raw table cell grids — no header-capture or normalization yet.
  **Runnable check:** `python -m ingestion.extract` produces the JSON; manually diff a couple of pages
  against the Phase 1 findings in `00-document-analysis.md` to confirm table count/shape matches.

- [ ] **2. Table header + footnote capture, column normalization**
  Extend extraction: for each table, capture the preceding lead-in/period-header lines and trailing
  footnote-marker lines (per the rule in `01-architecture.md` §2), and normalize raw columns (drop
  currency-symbol-only/empty columns, merge `$`+number). Serialize each table to a compact markdown
  text block.
  **Runnable check:** re-run extraction, print the serialized text for the page-4 Statements of
  Operations table and the page-11 Note 3 tables — confirm period labels and footnote text are present
  and the $-column inflation from Phase 1 is gone.

- [ ] **3. Section inventory + narrative chunking**
  Build the section map (Item/Note headings → page ranges) from Phase 1's inventory, implement
  heading-aware narrative chunking with a configurable max size and small overlap, strip page-footer
  boilerplate.
  **Runnable check:** script prints total chunk count and a sample of 5 narrative chunks with their
  assigned section; spot-check that no chunk crosses a Note boundary on pages 9, 11–16.

- [ ] **4. Metadata schema + fiscal-period parser + unit tests**
  Implement the `page` / `section` / `element_type` / `fiscal_period` metadata attachment (fiscal
  period parsed via the rule set in `01-architecture.md` §4). Add `tests/test_chunking.py` and
  `tests/test_metadata.py` covering: table chunks never split, every chunk has all four metadata
  fields, fiscal-period parser correctly classifies the three known header patterns (period-comparison,
  point-in-time, monthly-bucket) from real strings pulled out of the document.
  **Runnable check:** `pytest tests/` passes.

- [ ] **5. Embedding + vector store indexing**
  `indexing/embed.py` + `indexing/store.py`: embed all chunks with the configured model, write to a
  local persistent Chroma collection with full metadata. Wire up `cli.py ingest`.
  **Runnable check:** `python cli.py ingest` runs end-to-end from the PDF and produces a populated,
  persisted Chroma collection; print collection count at the end.

- [ ] **6. Lexical index + retrieval fusion (unit-testable without an LLM)**
  `retrieval/lexical.py` (BM25 over the same chunk text) and `retrieval/fusion.py` (Reciprocal Rank
  Fusion of dense + lexical top-k). Add `tests/test_retrieval.py`: given a small fixed set of fake
  chunks and known query/dense/lexical rankings, assert RRF produces the expected fused order — this
  is exactly the kind of logic the task calls out as checkable without an LLM call.
  **Runnable check:** `pytest tests/` passes (including new retrieval tests).

- [ ] **7. Retrieval CLI (no generation yet)**
  Wire fused retrieval into `cli.py query --retrieve-only "<question>"`, printing the top-k chunks
  with page/section/fiscal_period metadata and scores, no LLM call. Cheap to iterate on and lets
  retrieval quality be checked before spending API budget on generation.
  **Runnable check:** run a handful of manual test questions (one exact-figure, one conceptual) and
  visually confirm the right page shows up in top-k.

- [ ] **8. Generation + full query CLI**
  `generation/answer.py`: prompt template enforcing (i) answer only from provided chunks, (ii) explicit
  "not in this document" response when unsupported, (iii) page citations, (iv) source figures shown
  before any computed numeric result. Wire into `cli.py query "<question>"` for the full
  retrieve→generate path.
  **Runnable check:** run 3–4 manual questions spanning categories (a)–(d) and read the answers for
  sanity before building the formal eval harness.

- [ ] **9. Gold evaluation set**
  Hand-author `eval/gold_qa.yaml`, ~20 items across the four categories, each grounded in a page number
  actually verified in Phase 1 (no fabricated expected answers). Version the file (schema comment at
  top, e.g. `version: 1`).
  **Runnable check:** a small schema-check script confirms every item has the required fields and every
  `expected_source_pages` entry is within 1–28.

- [ ] **10. Evaluation script**
  `evaluation/run_eval.py`: run every gold question through the real `query` path, compute hit-rate@k
  (3 and 5), all-pages-hit@k for category (c), and per-category answer correctness per the rubric in
  `02-evaluation-plan.md`; write `eval/results.json` and print a per-category summary table.
  **Runnable check:** `python evaluation/run_eval.py` runs the full gold set and prints real numbers,
  including failing ones.

- [ ] **11. Reranker (optional, only if evaluation shows a gap)**
  Cross-encoder rerank step behind the existing `use_reranker` config flag. Only built if step 10's
  results show retrieval — not generation — is the bottleneck on a meaningful fraction of questions.
  Skipped entirely if not justified by real numbers (this is the one increment that may not happen —
  logged either way in `04-progress.md`).
  **Runnable check (if built):** re-run `evaluation/run_eval.py` with the flag on vs. off, report the
  delta.

- [ ] **12. README + clean-clone verification**
  Write the README end to end (install, API key setup, `ingest`, `query`, `run_eval.py`). Actually test
  it: fresh venv, follow the README exactly with no prior context, fix anything that doesn't work.
  **Runnable check:** the literal sequence "install deps → set API key → one ingest command → one
  query command" works from a clean clone.

- [ ] **13. Write-up**
  Author `docs/writeup.md` (document contents, design decisions + tradeoffs + rejected alternatives,
  evaluation methodology, real results including failures, known limitations, two-more-weeks plan),
  render to the deliverable PDF. Final pass over all `docs/*.md` to confirm nothing has gone stale
  relative to the shipped code.
  **Runnable check:** the write-up PDF exists and every claim in it is checked against the final code
  and eval results, not against an earlier plan.
