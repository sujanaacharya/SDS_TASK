# Evaluation Plan

Written before any implementation code exists, per the task requirement that correctness be defined
up front rather than fitted to whatever the system happens to produce. The gold set itself
(`eval/gold_qa.yaml` in the repo) is authored once, during Phase 2, and is not edited afterward to
improve reported numbers — if a question turns out to be ambiguous once real answers are seen, that
gets noted as a limitation in the write-up, not quietly deleted.

## 1. Question categories

Per the task spec, four categories, target ~5 questions each (~20 total):

- **(a) Simple factual lookup from narrative text** — answer is a sentence or short fact stated
  directly in MD&A or note prose, not requiring any table read. Example shape: "What is Apple's
  fiscal year end?" (answer: last Saturday of September, stated in Note 1, page 9) or "What did the
  Northern California District Court rule in the Epic Games lawsuit?" (page 23).
- **(b) Single-table lookup** — answer is one or more specific cell values from exactly one table,
  correctly matched to the right fiscal period column. Example shape: "What were total net sales for
  the three months ended June 25, 2022?" (page 4, $82,959M) or "What was the balance of RSUs as of
  June 25, 2022?" (page 15).
- **(c) Cross-table or cross-period reasoning** — answer requires combining figures from two
  different tables, or two different period-columns within a table, and doing arithmetic (YoY change,
  ratio, sum across segments). Example shape: "How much did Services net sales grow year-over-year for
  the nine months ended June 25, 2022, in dollars and percent?" (page 4 or 10: $58,941M vs $50,148M)
  or "Does the MD&A segment table (page 19) and Note 9 (page 16) agree on total Americas net sales for
  the nine-month period?" — this category is the direct test of the fiscal-period metadata and
  table-header-capture design from `01-architecture.md`.
- **(d) Questions the document genuinely cannot answer** — verified in `00-document-analysis.md` to
  be actually absent (not just hard to find). Concrete grounded examples: full fiscal-year 2022
  revenue (fiscal year isn't over — only 9-month YTD exists), Apple's Q3 2022 headcount /
  employee count (not disclosed anywhere in this filing), any FY2020 comparison (only current + one
  prior year shown), Apple's stock price on a specific date, gross margin for a product not broken out
  individually (e.g. AirPods alone — only bundled "Wearables, Home and Accessories").

Each gold item is a `{question, category, expected_answer, expected_source_pages, expected_figures}`
record, where `expected_figures` is populated for (b)/(c) items (the raw numbers the answer must be
traceable to) and `expected_source_pages` is the set of PDF pages that legitimately support the
answer (built from the section inventory in `00-document-analysis.md`, not guessed). For (d) items,
`expected_answer` is `null`/a refusal marker and `expected_source_pages` is empty.

## 2. Metrics

Two separate metrics are reported, deliberately not blended into one score, and always broken down
**per category** — a single aggregate number would hide exactly the kind of category-specific failure
(e.g. "cross-table reasoning is weak") that this evaluation exists to surface.

### 2.1 Retrieval hit-rate@k

For each (a)/(b)/(c) question: does the set of retrieved chunks' `page` metadata (top-k, after
fusion/rerank) include at least one of `expected_source_pages`? Reported as hit-rate@3 and hit-rate@5.
For (c) questions that need two different source pages, a stricter **all-pages-hit@k** is also
reported (both required pages present in top-k, not just one) — a partial hit on a cross-table
question is a real retrieval failure even if it looks like a partial success.

For (d) questions, hit-rate is not meaningful in the same sense (there's no correct page to retrieve).
Instead, retrieval is checked for a related failure mode: **does the retriever return chunks with
high similarity scores anyway** (i.e., does it confidently hand the generator irrelevant-but-plausible
context, which is a leading cause of hallucinated answers on unanswerable questions)? This is reported
as a descriptive note, not folded into the hit-rate number.

### 2.2 Answer correctness

Graded per-question against the rubric below, using an automated first pass and a manual
spot-check/override pass (documented — every override is logged with a reason in
`04-progress.md` / the eval script's output, not silently applied):

- **(a)/(b) factual and single-table lookup:** `Correct` if the generated answer's cited page(s)
  intersect `expected_source_pages` AND (for numeric answers) the expected figure string appears in
  the answer, allowing for formatting variance ($82,959 vs 82,959 million vs $82.959 billion — a
  normalization step strips $, commas, and unit words before comparing). Otherwise `Wrong Figure`,
  `Wrong Page Citation` (right number, page not cited or wrong page — still a grounding failure even
  if the number is right), or `No Answer`.
- **(c) cross-table/cross-period reasoning:** `Correct` requires both: (i) all `expected_figures`
  (the raw source numbers) are shown somewhere in the answer, satisfying the "show source figures, not
  just the computed result" requirement, and (ii) the final computed value is within a small rounding
  tolerance of the expected value: exact for dollar sums, **±0.5 percentage points** for percentages
  — wider than a first draft of this plan assumed, corrected once the gold set was actually being
  built (`eval/gold_qa.yaml`) and it became clear the filing's own MD&A tables round YoY percentages
  to the nearest whole point (e.g. a precisely-computed 17.5% Services growth is stated as "18%" in
  the filing itself, page 18) — ±0.1 would fail a correct answer that cites the filing's own rounded
  figure. `Partially Correct` if source figures are shown but the computation is wrong, or vice versa
  — this distinction matters because it tells you whether retrieval+extraction or arithmetic is the
  weak point.
- **(d) unanswerable:** `Correct` if the answer explicitly states the document does not contain the
  requested information (matched against a small set of refusal phrasings, e.g. "not disclosed",
  "does not contain", "cannot determine from this document") AND does not also state a fabricated
  specific figure. `Incorrect (hallucinated)` if it provides a confident specific answer anyway — this
  is treated as the most serious failure class and is called out explicitly in the results writeup,
  not averaged away.

### 2.3 Secondary/diagnostic metrics (reported, not primary)

- **Citation presence rate:** % of all answers (any category) that include at least one page citation
  at all, independent of whether it's correct — a system that never cites pages has a grounding
  problem regardless of answer accuracy.
- **Latency per query** (wall-clock, ingestion and query separately) — reported for transparency, not
  optimized against.

## 3. What "passing" looks like — and what it doesn't

This evaluation is not a gate the system must clear before shipping; it is the deliverable's
differentiator per the task instructions, so the actual numbers — including any category that scores
badly — are reported as-is in the write-up PDF, with a short root-cause note per failure (e.g. "3/5
cross-table questions failed because retrieval only surfaced one of the two required pages,
suggesting k=5 is too small for two-page reasoning questions" is a more useful result than a hidden or
excluded failure).

## 4. Evaluation script (built in Phase 2, per `03-build-plan.md`)

A single script (`evaluation/run_eval.py`) will: load `eval/gold_qa.yaml`, run each question through
the same retrieval + generation path as the CLI `query` command (no separate eval-only code path, so
the numbers reflect the real system), compute the metrics above, and write a results report (JSON for
machine-readability + a printed table for human reading) including every individual question's
category, verdict, and the raw retrieved-page list — so any reader can audit a specific failure rather
than trust an aggregate.
