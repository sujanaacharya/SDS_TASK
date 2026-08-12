# Progress Log

Running log, appended to after each Phase 2 increment. Each entry: what was built, what worked, what
surprised me, what changed vs. the plan and why. Docs are updated before code whenever reality forces
a deviation from `01-architecture.md` or `03-build-plan.md` — this log records when and why that
happened, it does not itself define the design.

## Phase 1 — Document analysis and planning (2026-08-12)

Downloaded/located the PDF, inspected it with `pymupdf` (page text, images, metadata) and
`pdfplumber` (table detection) in a scratch virtualenv. Key findings that shaped the architecture:

- 28 pages, native text (EDGAR HTML→PDF conversion), zero charts/figures, one small decorative image.
- 31 tables detected via ruling-line (`find_tables()`); raw pdfplumber column counts are inflated by
  currency-symbol cells and need normalization — true semantic column counts are much smaller.
- Table period/date headers sit **outside** the detected table bounding box (verified directly on the
  page 4 Statements of Operations table) — extraction must explicitly walk upward to capture them, or
  every table chunk loses its period labeling.
- Footnote markers `(1)(2)(3)` are inline in table cells but the footnote text is a separate paragraph
  after the table's bbox — same "capture the surrounding context" problem in the other direction.
- No table spans a page break; the constraint that matters is not cross-page stitching, but not
  letting a size-based splitter cut a same-page table.
- Pages 9 and 11–16 pack 2–3 distinct notes/tables onto a single page — a fixed-size splitter would
  fuse or bisect them; verified concretely on page 9 (Note 1 tail + Earnings Per Share table).
- Three distinct table header shapes exist in this one document (period-comparison 4-column,
  point-in-time 2-column, monthly-bucket) — the fiscal-period parser has to handle all three, not
  just the dominant pattern.
- Confirmed genuinely unanswerable questions exist (e.g. full FY2022 revenue — fiscal year not yet
  over; headcount — not disclosed) to ground category (d) of the gold set honestly rather than
  inventing them.

Wrote `docs/00-document-analysis.md` through `docs/04-progress.md` (this file). No implementation
code written yet, per the Phase 1 scope. Everything above was verified against the actual file, not
assumed from general 10-Q knowledge — the two places I was tempted to assume (whether tables ever
span pages, whether the balance sheet uses the same period-comparison header as the income statement)
were both checked directly and one of them (balance sheet) turned out to differ from the default
assumption, which is exactly why this phase existed.

**Status: Phase 1 complete, awaiting review before Phase 2 begins.**

---

## Increment 0 — Repo scaffolding (2026-08-12)

Built the package layout (`ingestion/`, `indexing/`, `retrieval/`, `generation/`, `evaluation/`,
`config/`, `tests/`, thin `cli.py`), `requirements.txt` (pinned, versions checked against actual
PyPI availability rather than guessed), `.gitignore`, and `config/settings.py` — a single
`pydantic-settings` `Settings` class holding every tunable (paths, embedding/LLM provider+model,
chunk size, top-k, RRF constant, `use_reranker` flag, Chroma collection name). `OPENAI_API_KEY` is
read unprefixed (standard name) via a `validation_alias`, while every other setting uses an `RAG_`
prefix — so "set API key" in the README will be exactly `export OPENAI_API_KEY=...`.

Created a real project `.venv` (separate from the Phase-1 scratch venv used only for PDF
inspection) and installed `requirements.txt` — all pins resolved cleanly on the first try.

`cli.py` has both subcommands (`ingest`, `query` with `--retrieve-only` and `--k`) wired to stub
handlers that read `Settings` and print what they'll do — confirms argument parsing and config
loading work before any real pipeline logic exists.

**Runnable check:** `python cli.py --help`, `python cli.py ingest`, and
`python cli.py query "..." --retrieve-only` all run without error.

**Deviation from plan:** none. One decision made that wasn't fully specified in
`01-architecture.md`: the embedding-provider swap (openai/local) is represented as a config field
now so the promise in the architecture doc ("swappable... so the system can run fully offline")
stays true once increment 5 implements both branches; only the `openai` branch will actually be
implemented then unless there's a concrete reason to build the local one too.

---

*(Further Phase 2 entries — one per increment from `03-build-plan.md` — will be appended below as
they happen.)*

## Increment 1 — Raw extraction (2026-08-12)

Built `ingestion/extract.py`: opens the PDF with pdfplumber, walks all 28 pages, pulls
`extract_text()` and `find_tables()` per page, writes `data/extracted_raw.json` (gitignored,
regenerable).

**Surprise:** the script found **31** raw tables, not the 30 stated in
`00-document-analysis.md`. Re-summed my own per-page table listing from that doc by hand and it
actually already added up to 31 — the "30" was a manual arithmetic slip when I first wrote the
summary sentence, not a real extraction discrepancy. Fixed `00-document-analysis.md` and
`01-architecture.md` to say 31 and note the code's count is authoritative going forward. This is
exactly the kind of thing Phase 2's "run it and check" step is for.

Spot-checked page 4 (Statements of Operations: 1 table, 28 rows, first row
`['Products', '$', '63,355', ...]`) and page 11 (Note 3: 2 tables) against the Phase 1 findings —
both match exactly.

**Runnable check:** `python -m ingestion.extract` → `Extracted 28 pages, 31 raw tables.`

**Deviation from plan:** none beyond the count correction above.

## Increment 2 — Table header/footnote capture + row normalization (2026-08-12)

Built `ingestion/tables.py`. Before writing code, inspected *why* the raw column counts looked
inflated (from increment 1's data) and found something more specific than "counts $ signs
separately": pdfplumber's `find_tables()` builds its column grid from invisible layout rects that
the EDGAR PDF converter places near individual glyphs, not from a real fixed grid — so **raw
column index is not stable across rows**. Confirmed directly: on the page 4 Statements of
Operations table, the `Products` row (`$` glyph present, since Apple only prints `$` on the
first/last row of each block) and the `Services` row (no `$` glyph) have the *same* raw cell count
but their real values land in *different* raw column indices. Column-wise normalization
("drop columns that are always `$`/empty") would silently misalign values. **Updated
`00-document-analysis.md` and `01-architecture.md` before writing any code** to describe the
correct approach: per-row, order-preserving filtering (drop `None`/`""`/bare `"$"` cells, keep
`"—"` as real data) — this is the "update docs first when reality forces a deviation" rule from the
project's working agreement, applied for the first time.

Implemented header capture (crop the page region between the previous table's bottom / page top
and this table's top, keep the trailing lines) and footnote capture (crop below the table, only
keep it if the first line matches a `(\d+)` marker — otherwise it's unrelated narrative, not a
footnote).

Verified output on page 4 (Statements of Operations — clean 4-column rows, e.g.
`Products | 63,355 | 63,948 | 245,241 | 232,309`, period header preserved) and page 11 (Note 3 —
both the June 2022 and September 2021 tables correctly separated, footnotes 1–3 correctly attached
to the *second* table since footnote capture is bounded by the next table's top).

**Surprise / known limitation found:** in both Note 3 tables (page 11), the very first data row
("Cash", e.g. `Cash $ 12,852 $ — $ — $ 12,852 $ 12,852 $ — $ —`) is **not** included in
`find_tables()`'s detected rows at all — confirmed via `table.extract()`, whose first row is
`Level 1 (1):`, not `Cash`. The `Cash` row's text is real and present in the page, just above the
table's detected bbox, so it gets swept into `header_text` as unstructured trailing text instead of
becoming a normalized pipe-delimited row. **The numeric data itself is not lost** — it's still in
the serialized chunk text, in a form an LLM can read — but it's not structurally consistent with
the rest of the table. Chose not to add heuristic patching for this (e.g. "does this header's last
line look like a data row?") since it's cosmetic for exactly one row of one table type, not an
information-loss bug, and matches the project's stated preference against speculative complexity.
Recorded here for the write-up's "known limitations" section rather than fixed silently.

**Runnable check:** `python -m ingestion.tables` prints correctly-structured serialized text for
the page 4 and page 11 tables; a full 28-page run (`extract_tables_for_page` over every page)
completes without error and finds 31 tables total, matching increment 1.

**Deviation from plan:** normalization approach changed from column-wise to row-wise, as described
above — docs updated first, then code, per the working agreement.

## Increment 3 — Section inventory + narrative chunking (2026-08-12)

Built `ingestion/models.py` (`Chunk` dataclass) and `ingestion/chunker.py`. Heading detection uses
strong structural regexes (Part/Item/Note/statement-title) plus a generic short-line fallback
heuristic (catches subsections like "iPhone", "Gross Margin", "COVID-19" that render as their own
line in this document). Narrative text is the page content outside every table's bbox, scanned
line by line; a heading flushes the buffer and starts a new section; a table boundary also always
flushes, so the returned chunk list is in true document reading order without needing a
post-hoc sort.

**Two real bugs found and fixed while building this, both by running the code and reading the
actual output — not caught by reasoning alone:**

1. **Ordering bug:** my first version collected narrative chunks and table chunks into two
   separate lists and merged them by sorting on `(page, chunk_id)`. Since narrative IDs contain
   `"n"` and table IDs contain `"t"`, string sort put every narrative chunk before every table
   chunk on a page regardless of true position. Fixed by flushing the narrative buffer at table
   boundaries too (not just headings) and appending everything to one list in production order —
   this also turned out to be the semantically better choice, since a table interrupting a
   narrative run is a reasonable place to break a chunk anyway.
2. **Missed section transition:** "Note 4 – Condensed Consolidated Financial Statement Details"
   sits within the last 6 lines before its first table — exactly the lines `tables.py` claims as
   that table's header text. My first version excluded those claimed lines from narrative
   scanning entirely (to avoid duplicating them into a separate chunk), which meant the heading
   was never seen and two Note 4 tables inherited the stale prior section label
   ("Vendor Non-Trade Receivables"). Fixed by still scanning claimed lines for headings (updating
   `section`) while excluding them from buffered chunk *content*. That in turn caused a second,
   narrower bug: scanning claimed lines with the *generic* heading heuristic produced false
   positives on table column-header text ("Three Months Ended Nine Months Ended", "Cost Gains
   Losses Value Equivalents Securities Securities") — short, capitalized, punctuation-free lines
   that look exactly like real headings by the generic heuristic's rules. Fixed by restricting
   claimed-line scanning to the *strong* structural patterns only (`detect_heading(...,
   strong_only=True)`) — real section headings always match one of those, so nothing is lost.

Verified the fix directly: printed every distinct section transition across the full 28-page
document in order (`p13 :: Note 4 – Condensed Consolidated Financial Statement Details` now
appears correctly, and no table lands under a stale section anywhere). Statement pages 4-8 each
get exactly one clean section label (no spurious internal fragmentation, since these pages are
pure tables with no generic-heading-matching narrative lines). Max narrative chunk length is 1767
chars, under the 1800-char config limit; average is 344 chars.

**Known, accepted noise (not fixed):** the cover page (1-2), table of contents (3), and exhibit
signature blocks (25-28) fragment into many small single-line "sections" (e.g. "UNITED STATES",
"By: /s/ Luca Maestri") because the generic heading heuristic matches short capitalized lines
common in this boilerplate. This doesn't lose or mis-attribute any financial content — it only
affects low-value front/back matter — so left as-is rather than adding more regex special-casing.

**Runnable check:** `python -m ingestion.chunker` → `Total chunks: 155 (124 narrative, 31 table)`;
spot-check output for pages 9, 11-16 confirms no cross-Note fusion anywhere.

**Deviation from plan:** none beyond the two bug fixes above, both resolved before moving on, per
the "run it and check" discipline this phase is built around.

## Increment 4 — Fiscal-period parser + metadata + unit tests (2026-08-12)

Before writing code, updated `01-architecture.md`'s `fiscal_period` description to match a
scoping decision made proactively (not forced by a bug): narrative chunks always get
`fiscal_period: None` rather than a partial narrative-prose extractor, since the load-bearing use
case (numeric/cross-period questions) is entirely table-sourced per `02-evaluation-plan.md`'s gold
categories. Also corrected a stale claim that `element_type` would include `toc`/`signature`
variants — the implementation only ever produces `narrative`/`table`, which turned out to be
sufficient.

Built `ingestion/fiscal_period.py`. Ran it against all 31 real table headers and found the
document actually has **five** header shapes, not the three anticipated in Phase 1 — found by
inspecting every `None` result rather than assuming the first pass was complete:

1. Period-comparison, 4 columns (income statement family) — as designed.
2. Point-in-time, 2 columns (Balance Sheet) — as designed.
3. Nine-months-only, 2 columns (Cash Flow Statement) — a narrower case of (1), same code path.
4. **New:** a single complete inline date with no paired year line, e.g. Note 3's two per-date
   fair-value tables (page 11) and the debt-maturity table's "as of June 25, 2022 (in millions):"
   lead-in — added an inline-date fallback that takes the *last* complete date found (needed
   because the shared two-table lead-in sentence on page 11 mentions both dates, and only the
   later one is this table's own).
5. **New:** single-period rollforward tables stating their one period in prose ("...for the nine
   months ended June 25, 2022 is as follows:") — the RSU activity table (page 15). This case had
   to be tried *before* the inline-date fallback: its captured header also contains an unrelated
   leaked date ("Balance as of September 25, 2021") from the same first-data-row-excluded-from-bbox
   quirk found in increment 2, which the naive "last inline date" rule would have picked up by
   mistake. An explicit "months ended" phrase match avoids it.

Also found, via inspection rather than assumption: page 20's "Gross margin percentage:" table is
pdfplumber splitting one logical table (dollar amounts + percentages) into two detected regions,
where the second has no header content of its own. Added a narrow, targeted fallback in
`chunker.py` (not `fiscal_period.py`, since it's an orchestration-level policy, not a parsing
rule): a table with no parsed period and a short (≤3 line) header inherits the immediately
preceding same-page table's fiscal_period.

Final coverage, verified by printing every one of the 31 table chunks' `fiscal_period`: 30/31
resolved correctly; the one `None` is the page 23 share-repurchase table, which genuinely has no
date-based column header (its period breakdown is in row labels) — confirmed as the intended,
honest behavior, not a gap.

Wrote `tests/test_chunking.py` (heading detection, table-never-split invariant, size-limit
enforcement, split_by_size overlap/content-preservation) and `tests/test_metadata.py` (every chunk
has valid page/section/element_type, narrative chunks always have `fiscal_period: None`, and one
test per real header shape above, using literal strings captured from the actual PDF rather than
synthetic examples — so a future regression in real extraction would be caught here, not just a
change in test fixtures).

**Runnable check:** `pytest tests/` → 20 passed.

**Deviation from plan:** none beyond the documented scoping decision (narrative fiscal_period
always None) made before writing code, and the header-shape/inheritance fixes above, all resolved
within this increment.

## Provider pivot: OpenAI → Gemini + Groq (2026-08-12)

Before starting increment 5 (embedding + indexing), confirmed with the user that no OpenAI key is
available — only Gemini and Groq keys. Groq is LLM inference only (no embeddings endpoint), so the
provider split is: **Gemini for embeddings** (`gemini-embedding-001`, the only option with an
embeddings API among the two available), **Groq or Gemini for generation** (config-switchable,
`llm_provider: groq | gemini`, default `groq`) — both keys are real for this project, so neither
should be hardcoded as the only choice.

Also dropped the previously-planned "local sentence-transformers" embedding fallback. It was
originally meant as a no-API-key offline hedge, but a real embeddings API (Gemini) is actually
available now, so carrying `torch` + a model download as a hedge against a constraint that no
longer applies would be exactly the kind of speculative complexity the project explicitly avoids.

**Docs updated before code** (per the working agreement): `01-architecture.md` sections 5
(Embedding) and 9 (Generation), and the Config section, rewritten to name the real providers
instead of OpenAI. `config/settings.py` updated to match: `embedding_provider: Literal["gemini"]`,
`llm_provider: Literal["groq", "gemini"]` (default `groq`), `gemini_api_key` /
`groq_api_key` read from unprefixed `GEMINI_API_KEY` / `GROQ_API_KEY`. `requirements.txt`:
`openai` swapped for `google-genai==1.75.0` and `groq==1.6.0`.

**Runnable check:** `python cli.py --help` and `pytest tests/` (20 passed) both still pass after
the swap — nothing in increments 0-4 depended on the provider choice.

## Increment 5 — Embedding + indexing (2026-08-12)

Built `indexing/embed.py` (Gemini `embed_content`, separate `embed_documents`/`embed_query`
functions using Gemini's asymmetric `RETRIEVAL_DOCUMENT`/`RETRIEVAL_QUERY` task types),
`indexing/store.py` (Chroma persistent collection, `upsert` so re-running ingest overwrites rather
than accumulates), `indexing/pipeline.py` (`run_ingest`: chunk → save to `chunks.jsonl` → embed →
index). Added `save_chunks`/`load_chunks` to `ingestion/models.py` so `chunks.jsonl` is the
on-disk source of truth for both the lexical index and dense-retrieval metadata lookups, meaning a
query never has to re-parse the PDF. Wired `cli.py ingest` to the real pipeline.

Removed the `bm25_index_path` setting added speculatively in increment 0 — decided against
persisting a pickled BM25 index once increment 6 made clear a fresh build from ~155 chunks is
milliseconds, so persisting it would only add pickle-version-compatibility risk for no real
benefit.

**Verified:** `python cli.py ingest` runs cleanly through PDF extraction, chunking, and writing
`data/chunks.jsonl` (155 lines, matches the chunk count from increment 3-4), then fails with a
clear `RuntimeError: GEMINI_API_KEY is not set` at the embedding call — confirming the whole
pipeline up to the actual API boundary is wired correctly. **Not yet verified:** the live Gemini
`embed_content` call itself and the resulting Chroma index, since no API key is available in this
session — the user will run `ingest` with their own key. If the exact Gemini SDK response shape
differs from what `embed.py` assumes (`response.embeddings[i].values`), that will need a small
fix once it's actually run.

## Increment 6 — Lexical index + RRF fusion (2026-08-12)

Built `retrieval/lexical.py` (`LexicalIndex`, wrapping `rank_bm25.BM25Okapi`, rebuilt from
`chunks.jsonl` on demand rather than persisted) and `retrieval/fusion.py`
(`reciprocal_rank_fusion`). Wrote `tests/test_retrieval.py` — fully offline, no API needed, exactly
the kind of logic the task calls out as unit-testable without an LLM call.

**Two real bugs found by running the tests, both about BM25's actual math, not about the RAG
design:**
1. `LexicalIndex([])` crashed with `ZeroDivisionError` inside `rank_bm25` (`avgdl = num_doc /
   corpus_size` with `corpus_size=0`). Fixed by skipping `BM25Okapi` construction entirely for an
   empty chunk list and short-circuiting `search()` to return `[]`.
2. A test using a synthetic 2-document corpus got zero results for an exact-match query. Root
   cause: BM25's IDF formula, `log((N - n + 0.5) / (n + 0.5))`, is *exactly* zero for a term
   appearing in precisely half a 2-document corpus — confirmed by printing `BM25Okapi.idf`
   directly (`0.0` for the query terms, `-0.057` for terms in both docs, floored from a negative
   raw value by `rank_bm25`'s own `eps * average_idf` clamp). This is correct, standard BM25
   behavior, not a bug in `LexicalIndex` — a 2-document corpus is just a degenerate case that
   doesn't arise in the real ~155-chunk index, where a rare term has strongly positive IDF. Fixed
   the *test*, not the implementation: added filler documents so the corpus size is realistic
   enough for BM25's math to behave normally, with a comment explaining why.

**Runnable check:** `pytest tests/` → 29 passed (8 chunking + 12 metadata + 9 retrieval).

## Increment 7 — Retrieval CLI, no generation (2026-08-12)

Built `retrieval/dense.py` (Chroma `.query()` against a Gemini query embedding, mapping results
back to `Chunk` objects — `fiscal_period` round-trips through Chroma's metadata as `""` → `None`,
matching the storage convention from increment 5) and `retrieval/pipeline.py` (`retrieve()`: both
dense and lexical search run out to `retrieval_candidate_pool_k` candidates, then RRF narrows to
the final `top_k`). Wired `cli.py query --retrieve-only` to it.

Also disabled Chroma's anonymized telemetry (`chromadb.config.Settings(anonymized_telemetry=False)`
on the `PersistentClient`) after noticing every CLI invocation printed a `Failed to send telemetry
event... capture() takes 1 positional argument but 3 were given` warning — a known chromadb/posthog
version-mismatch noise issue, unrelated to this project's code, but worth silencing for a clean CLI
experience.

**Verified:** `python cli.py query "..." --retrieve-only` runs through argument parsing and the
full retrieval call chain, failing with the same clear `GEMINI_API_KEY is not set` error at the
embedding call — confirms the wiring is correct up to the API boundary. **Not yet verified:** an
actual Chroma query against real embeddings (needs `ingest` to have populated the collection
first, which itself needs the key).

## Increment 8 — Generation + full query CLI (2026-08-12)

Built `generation/llm.py` (`complete(prompt, settings)`, dispatching on `settings.llm_provider` to
either Groq's OpenAI-compatible chat-completions API or Gemini's `generate_content` — a direct
`if/else`, not a provider-abstraction framework) and `generation/answer.py` (`build_prompt`:
formats each retrieved chunk with its page/type/section/fiscal_period tag, and instructs the model
to answer only from the excerpts, refuse explicitly when unsupported, cite pages, and show source
figures before any computed number — the task's non-negotiable grounding requirements written
directly into the prompt). Wired `cli.py query` (full path, no `--retrieve-only`) to call
`generate_answer` after retrieval.

Wrote `tests/test_generation.py` for `build_prompt` — pure string-construction checks (question
and chunk text present, page/period tags correct, citation/refusal instructions present, graceful
handling of zero retrieved chunks, no stray fiscal-period tag when a chunk has none) that need no
LLM call, per the task's guidance on what to unit test.

**Verified:** `python cli.py query "..."` (no flag) runs the full retrieve-then-generate call
chain and fails at the same expected `GEMINI_API_KEY` boundary (retrieval happens before
generation, so it never even reaches the Groq/Gemini generation call in this session). **Not yet
verified:** an actual LLM completion from either provider, or the real quality of grounded answers
— needs a populated index and a real key.

**Runnable check:** `pytest tests/` → 34 passed (8 chunking + 12 metadata + 9 retrieval + 5
generation).

**Status after increment 8:** the full pipeline (ingest and query, both CLI commands) is code-complete
and verified up to the external API boundary in every stage. What remains unverified is the live
behavior of the Gemini embeddings call, the Chroma-backed dense search, and both LLM providers —
all blocked on the user adding their own `GEMINI_API_KEY`/`GROQ_API_KEY` to `.env` and running
`ingest` once.

## Increment 9 — Gold evaluation set (2026-08-12)

Hand-authored `eval/gold_qa.yaml`: 20 questions, 5 per category (`narrative_lookup`,
`table_lookup`, `cross_reasoning`, `unanswerable`), `version: 1`. Every `expected_answer` /
`expected_figures` / `expected_source_pages` value is a fact already verified against the actual
extracted PDF content earlier in this project (income statement, balance sheet, RSU table, segment
tables, Epic Games litigation text, signature page, etc. — see the specific page numbers and
figures logged in this file's Phase 1 and increment 1-4 entries) — nothing in the gold set was
invented for this increment. The `unanswerable` category's five questions were each separately
confirmed absent from the document (full-FY2022 revenue, headcount, stock price, FY2020 figures,
AirPods-specific sales) rather than assumed absent.

Wrote `tests/test_gold_set.py` (schema validation: required fields present, IDs unique, all four
categories represented, every `expected_source_pages` value within 1-28, `unanswerable` items
correctly have no source pages while every other category does, `table_lookup`/`cross_reasoning`
items carry `expected_figures`) — the increment's own "runnable check" as a persistent regression
test rather than a one-off script.

**Doc fix made while building this** (before writing the eval script that depends on it):
`02-evaluation-plan.md`'s stated numeric tolerance for `cross_reasoning` questions, "±0.1 for
percentages," turned out unrealistic once real figures were checked — the filing's own MD&A tables
round YoY percentages to the nearest whole point (a precisely-computed 17.5% Services growth is
stated as "18%" on page 18). Widened to ±0.5 percentage points, with the reasoning recorded
directly in the doc.

**Runnable check:** `pytest tests/test_gold_set.py` → 8 passed.

## Increment 10 — Evaluation script (2026-08-12)

Built `evaluation/run_eval.py`: loads the gold set, runs every question through the *real*
`retrieve()` and `generate_answer()` functions (no separate eval-only code path, per
`02-evaluation-plan.md` section 4), computes hit-rate@3/@5 and `all_pages_hit@5` per category, and
grades each answer against the rubric in that doc. Retrieval pool is `max(5,
retrieval_top_k)` so hit@3 and hit@5 are both measurable from one retrieval call per question, and
generation uses exactly `settings.retrieval_top_k` chunks — matching what the real `query` CLI
command would feed the LLM.

Grading is implemented as an honest automated first pass, not a final verdict — matching the
rubric's own design (automated pass + manual spot-check/override, per `02-evaluation-plan.md`
2.2). `narrative_lookup`/`table_lookup` verdicts (Correct / Wrong Figure / Wrong Page Citation) are
checked via a normalized-number substring match and a `page N` citation regex extracted from the
free-text answer. `unanswerable` verdicts are checked against a small refusal-phrase list.
`cross_reasoning` questions only get an automated check that the source figures were shown (the
rubric's first requirement) — verifying the *computed* value in open-ended free text reliably is
not something this script attempts; those rows are explicitly flagged `needs_manual_review: true`
in the output rather than silently trusted, and the printed report calls out how many need a human
look.

Wrote `tests/test_eval_grading.py` — pure-function unit tests over the grading logic itself
(citation-page extraction, figure matching, per-category verdict assignment, summary hit-rate
computation), no retrieval or LLM call needed, using hand-built fake questions/answers rather than
the real gold set so the grading logic is tested in isolation.

**Verified:** `python -m evaluation.run_eval` loads the real gold set, iterates all 20 questions,
and fails at the same `GEMINI_API_KEY` boundary as every other live-API path in this session —
confirms wiring is correct end to end. **Not yet verified:** real hit-rate/correctness numbers,
which is the actual point of this script — blocked on the same missing key as increments 5-8.

**Runnable check:** `pytest tests/` → 53 passed (all tests across every increment so far).

## Increment 11 — Reranker: deferred

Per the build plan's own conditional wording, the reranker is "only built if step 10's results
show retrieval — not generation — is the bottleneck on a meaningful fraction of questions." No
real evaluation numbers exist yet (blocked on the API key), so there is no evidence either way.
Deferred rather than built speculatively; will revisit once `run_eval.py` has actually run against
a real index.

## Increment 12 — README + clean-clone verification (2026-08-12)

Wrote `README.md`: quickstart (clone → venv → install → set keys → ingest → query), other CLI
commands (`--retrieve-only`, `--k`, `pytest`, `run_eval`), a config table, the repo layout, and an
honest status section pointing at this progress log rather than claiming full verification.

Actually verified the clean-clone story rather than just writing it down: copied the repo (minus
`.venv`/`data/`, i.e. everything a `git clone` would actually produce) to a scratch directory,
created a fresh venv, ran `pip install -r requirements.txt`, `python cli.py --help`, and
`pytest tests/` — all three succeeded with zero dependence on anything from the working copy (all
53 tests passed). This is the literal "install deps, set API key, run ingest, run query" sequence
the task's design constraints require, verified up through everything that doesn't need the key
itself.

**Runnable check:** clean-clone install + test run passes end to end, as above.

**Remaining before this project is actually complete:** the user needs to add `GEMINI_API_KEY`
(and `GROQ_API_KEY` if using Groq for generation) to `.env` and run `python cli.py ingest` once.
After that, `python cli.py query "..."` and `python -m evaluation.run_eval` become live-verifiable,
and increment 13 (the write-up PDF, which needs *real* evaluation results including failures —
not fabricated ones) can be finished honestly.

## Live verification (2026-08-12)

User provided both keys. Verified live, in order:

1. **Embedding call** (`embed_query` against real Gemini API): succeeded, returned a real
   3072-dim vector for `gemini-embedding-001`.
2. **Generation call** (Groq): succeeded.
3. **Real `python cli.py ingest`**: hit a live `429 RESOURCE_EXHAUSTED` from Gemini's free-tier
   embed_content quota partway through the first batch — confirmed this is expected, not an edge
   case, on the free tier. Added retry-with-backoff to `indexing/embed.py`
   (`_embed_batch_with_retry`), parsing the API's own suggested `retryDelay` from the error when
   present rather than a blind fixed backoff. Re-ran: one rate-limit hit, retried automatically
   after 46s, indexed all 155 chunks successfully in ~63s total. Also confirmed `gemini-embedding-001`
   is a real, valid model id (the quota error itself named it: `model: gemini-embedding-1.0`).
4. **Real retrieval** (`--retrieve-only`): dense + BM25 + RRF fusion all executed against the live
   Chroma index and returned genuinely relevant chunks.
5. **Real full query**: correct grounded answer with an accurate citation.
6. **Real `python -m evaluation.run_eval`** against the live index, all 20 gold questions, both
   Gemini (embeddings) and Groq (generation) live:

   | category | n | hit@3 | hit@5 | verdicts |
   |---|---|---|---|---|
   | narrative_lookup | 5 | 100% | 100% | 5 Correct |
   | table_lookup | 5 | 80% | 80% | 4 Correct, 1 Wrong Page Citation |
   | cross_reasoning | 5 | 80% | 80% | 4 Source Figures Present, 1 Wrong/Missing Figures |
   | unanswerable | 5 | n/a | n/a | 5 Correct (zero hallucination) |

   Citation presence rate: 90%. Full detail in `eval/results.json`.

   **Manually reviewed all 5 cross_reasoning answers** (the automated grader only checks that
   source figures are shown, not the computed value — see increment 10): c1, c2, c3, c5 are all
   **fully correct** on manual check (right figures, right arithmetic, right conclusion) — the
   grader's "Source Figures Present" verdict undersells them. **c4 is a real failure**: asked for
   the change in cash and cash equivalents from Sept 25, 2021 to June 25, 2022 (correct answer:
   $34,940M → $27,502M, a $7,438M decrease, from the Balance Sheet on page 6). Retrieval never
   surfaced page 6 at all (`retrieved_pages: [11, 8, 11, 11, 14]`) — instead it kept returning
   Note 3's fair-value breakdown (page 11) and the Cash Flow Statement (page 8), neither of which
   states the Balance Sheet's "Cash and cash equivalents" line item directly. The model then
   computed a plausible-looking but **wrong** number ($3,091M decrease) by summing unrelated Note
   3 sub-components ("Cash" + "Money market funds") as a stand-in for the real line item, and
   presented it confidently rather than flagging the mismatch. This is a genuine, reportable
   weakness: a retrieval miss on a specific, unambiguous factual query, compounded by the LLM not
   recognizing its source data didn't actually answer the question.

   **b1's "Wrong Page Citation" is not really a system failure**: the answer ($82,959M) is
   correct, and it was cited to page 10 (Note 2's revenue table, whose last row is also literally
   "Total net sales $82,959...") rather than the gold set's expected page 4 (the primary Statements
   of Operations). Both pages legitimately state the same figure. This is a gold-set design
   observation, not a fixed error — several `cross_reasoning` questions similarly show
   `all_pages_hit_at_5: false` (only one of two listed expected pages retrieved) while still
   answering fully correctly, because one table alone already contained everything needed. The
   gold set's `expected_source_pages` were not loosened after seeing this — per
   `02-evaluation-plan.md`, results are reported as measured, with this explanation alongside them,
   not by editing the gold set to raise the score.

**Runnable check:** all of the above ran for real, end to end, with live API calls. This is the
first point in the project where every stage — extraction through generation through evaluation —
has been verified against reality rather than verified only up to an API boundary.

## Increment 13 — Write-up (2026-08-12)

Wrote `docs/writeup.md`: what the document contains, design decisions with rejected alternatives,
evaluation methodology, and — now that increment 5-10 have real numbers — the actual results
including the `c4` retrieval/generation failure, the `b1` gold-set-design observation, known
limitations, and a prioritized two-more-weeks plan grounded in what the real evaluation run
actually surfaced (not a generic wishlist).

Rendered to PDF via a one-off `weasyprint` + `markdown` script in the scratch directory (not added
to `requirements.txt` — this is a one-time deliverable-generation step, not something the
reproducible RAG pipeline itself depends on). Verified the rendered PDF directly: 5 pages, correct
heading hierarchy, the results table renders as a real table, code/pipeline-diagram blocks render
as monospace blocks — visually checked, not just "the script exited 0."

**Project status: complete.** Every build-plan increment (0–10, 12, 13) is done and verified live;
11 (reranker) was deliberately deferred per its own stated condition, with the `c4` failure now
giving it a concrete future justification instead of a speculative one. `docs/writeup.md` /
`writeup.pdf` is the final deliverable alongside the repo itself.
