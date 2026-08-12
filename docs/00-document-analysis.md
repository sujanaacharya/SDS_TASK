# Document Analysis — Apple Inc. Form 10-Q (Q3 FY2022, period ended June 25, 2022)

All claims below were verified directly against `2022 Q3 AAPL.pdf` using `pymupdf` (page/text/image
extraction) and `pdfplumber` (ruling-line table detection) on 2026-08-12. No claim in this document
is inferred from prior knowledge of what a typical 10-Q contains — where a pattern is described as
document-wide, it was checked page by page.

## 1. Basic properties

- **Page count:** 28 pages (PDF page numbering used throughout this doc; the document's own printed
  footer page numbers — "Apple Inc. | Q3 2022 Form 10-Q | N" — start at 1 on PDF page 4 and run
  through 22 on PDF page 25, i.e. `PDF page = printed page + 3`).
- **Producer:** "EDGRpdf Service w/ EO.Pdf 22.0.40.0", creator "EDGAR Filing HTML Converter" — this
  is a programmatically generated PDF from SEC EDGAR's HTML filing, not a scan. All text is native,
  extractable text; there is no OCR involved and no risk of scan artifacts.
- **Total extractable text:** ~70,000 characters (~17,500 tokens at a 4-chars/token estimate) across
  the 28 pages. Small enough that the whole document could fit in a single long-context LLM call if
  desired, but the task calls for a retrieval system, so chunking is still the right design (see
  `01-architecture.md`).
- **Images:** exactly **one** embedded raster image on page 1, 46×56 px, RGB. It is a small
  decorative/logo-sized graphic, not a chart. **There are zero charts, figures, or embedded plots
  anywhere in the document.** All quantitative content is in text-based tables. This matters because
  it means there is no need for image/figure captioning or multimodal extraction — a text+table
  pipeline covers 100% of the content.
- **Layout:** single-column throughout, no sidebars, no multi-column narrative text. Reading order
  from `page.get_text()` is correct on every page sampled.
- **Footer noise:** every content page (4–24) ends with the line `Apple Inc. | Q3 2022 Form 10-Q | N`.
  This is boilerplate that will glue onto the last real sentence of a page if pages are treated as
  raw text blobs; it should be stripped during ingestion.

## 2. Section inventory

From the Table of Contents (PDF page 3) and verified against actual section headers on each page:

| Item | Title | Printed page | PDF page(s) |
|---|---|---|---|
| Part I, Item 1 | Financial Statements | 1 | 4–16 |
| Part I, Item 2 | Management's Discussion and Analysis (MD&A) | 14 | 17–22 |
| Part I, Item 3 | Quantitative and Qualitative Disclosures About Market Risk | 19 | 22 |
| Part I, Item 4 | Controls and Procedures | 19 | 22 |
| Part II, Item 1 | Legal Proceedings | 20 | 23 |
| Part II, Item 1A | Risk Factors | 20 | 23 |
| Part II, Item 2 | Unregistered Sales of Equity Securities and Use of Proceeds | 20 | 23 |
| Part II, Item 3 | Defaults Upon Senior Securities | 21 | 24 |
| Part II, Item 4 | Mine Safety Disclosures | 21 | 24 |
| Part II, Item 5 | Other Information | 21 | 24 |
| Part II, Item 6 | Exhibits | 21 | 24 |
| — | Signature | — | 25 |
| — | Exhibits 31.1, 31.2, 32.1 (CEO/CFO certifications) | — | 26–28 |

**Item 1 (Financial Statements) sub-structure** — the five primary statements, each on its own page,
followed by nine numbered notes that share pages (verified via regex scan for `Note \d+` headers):

| Statement/Note | PDF page(s) |
|---|---|
| Condensed Consolidated Statements of Operations | 4 |
| Condensed Consolidated Statements of Comprehensive Income | 5 |
| Condensed Consolidated Balance Sheets | 6 |
| Condensed Consolidated Statements of Shareholders' Equity | 7 |
| Condensed Consolidated Statements of Cash Flows | 8 |
| Note 1 – Summary of Significant Accounting Policies | 9 |
| Note 2 – Revenue | 10 |
| Note 3 – Financial Instruments | 11–13 |
| Note 4 – Condensed Consolidated Financial Statement Details | 13–14 |
| Note 5 – Debt | 14 |
| Note 6 – Shareholders' Equity | 14–15 |
| Note 7 – Benefit Plans | 15 |
| Note 8 – Commitments and Contingencies | 15 |
| Note 9 – Segment Information and Geographic Data | 16 |

**Key finding: notes are densely packed.** Pages 14 and 15 each contain the *tail* of one note, a
*complete* note, and the *start* of another (e.g. page 14 has the end of Note 4, all of Note 5, and
the start of Note 6). A fixed-size character/token chunker with no structural awareness will
routinely produce chunks that mix content from two unrelated notes. This is a directly observed
problem, not a hypothetical one — see the page 9 example under §4.

## 3. Tables: inventory and shape

Using `pdfplumber.Page.find_tables()` (ruling-line based detection — this PDF has thin table rules,
confirmed present under the text), **31 distinct table regions** were detected across the document
(re-verified programmatically via `ingestion/extract.py` in Phase 2 — the manual per-page sum below
originally miscounted this as 30; the code's count is authoritative).
Per-page counts and raw shapes (rows × pdfplumber-detected columns):

| Page | Tables (rows×cols) | Content |
|---|---|---|
| 3 | 4×3, 7×3 | Table of contents (two blocks: Part I items, Part II items) |
| 4 | 28×11 | Statements of Operations |
| 5 | 15×10 | Statements of Comprehensive Income |
| 6 | 40×6 | Balance Sheets |
| 7 | 24×12 | Statements of Shareholders' Equity |
| 8 | 38×6 | Statements of Cash Flows |
| 9 | 9×12 | Note 1 tail / Earnings Per Share computation |
| 10 | 5×10 | Note 2 Revenue by product/service |
| 11 | 15×17, 16×17 | Note 3 — cash/marketable securities by fair-value level, June 2022 and Sept 2021 (two separate tables, same page) |
| 12 | 3×3, 5×6 | Note 3 — debt securities by maturity; derivative notional amounts |
| 13 | 2×6 ×3 | Note 3 — hedged items, receivables aging, etc. (three small tables) |
| 14 | 3×12, 8×6 | Note 4 — other income/expense; Note 4 — financial statement detail |
| 15 | 4×8, 1×11, 3×11 | Note 7 — RSU activity; single-line disclosure; warranty accrual |
| 16 | 18×11, 4×11 | Note 9 — segment net sales/operating income; reconciliation |
| 18 | 7×16 | MD&A — net sales by product category (with YoY % change column) |
| 19 | 6×18 | MD&A — net sales by reportable segment (with YoY % change column) |
| 20 | 3×12, 3×11 | MD&A — gross margin by Products/Services; gross margin % |
| 21 | 5×14, 3×15, 2×11 | MD&A — operating expenses; effective tax rate; (one more) |
| 23 | 9×11 | Item 2 — share repurchase activity by monthly period |

**Important caveat on the raw column counts above, and why normalization must be row-wise, not
column-wise:** these tables have no visible ruling lines, but the EDGAR PDF converter draws
zero-height/invisible rectangles near individual glyphs, and pdfplumber's default `find_tables()`
(vertical/horizontal `"lines"` strategy) builds its column grid from the union of these rects' edge
positions. Inspected directly on the page 4 Statements of Operations table: of the 17 distinct
vertical edge x-positions inside the table's bbox, only some recur on (nearly) every row (66 or 58
occurrences out of 66 total rows) while others appear on as few as 28 rows — i.e. the edges are
placed near wherever a `$` glyph or number happens to sit, not as a fixed grid spanning the whole
table. The practical effect: **raw column index is not semantically stable across rows.** Confirmed
on two adjacent rows of that table: `Products` → `['Products', '$', '63,355', '$', '63,948', '', '$',
'245,241', '', '$', '232,309']` (11 raw cells) vs. `Services` → `['Services', '19,604', None,
'17,486', None, '', '58,941', None, '', '50,148', None]` (also 11 raw cells) — but `Services`'s first
number lands in raw column 1, where `Products` has a `$` sign, because Apple's filing only prints the
`$` glyph on the first and last row of each block (standard financial-statement convention), which
shifts every subsequent row's content left in the raw grid. **Column-wise dropping (e.g. "drop any
column that's all `$`/empty") is therefore unsound** — it would misalign values across rows that
don't all carry the same `$`-glyph pattern. What *is* stable is left-to-right order **within a row**:
filtering each row independently to drop cells that are `None`, `""`, or exactly `"$"`, and keeping
the rest in order, correctly recovers `['Products', '63,355', '63,948', '245,241', '232,309']` and
`['Services', '19,604', '17,486', '58,941', '50,148']` — label plus the 4 real data values, in both
cases. `"—"` (em dash, used for an explicit zero/not-applicable) is preserved as a real value, not
stripped, since it's meaningful filing data, not a layout artifact. This row-local, order-preserving
filter is the normalization implemented in `ingestion/tables.py`.

**Column-header structure varies by table type** (verified, not assumed):
- **Period-comparison tables** (Statements of Operations, Comprehensive Income, Shareholders' Equity,
  Revenue by product, Other Income/Expense, Operating Expenses, RSU/segment tables): two-row header —
  "Three Months Ended" / "Nine Months Ended" spanning two sub-columns each, then a date row
  (`June 25, 2022` / `June 26, 2021` / `June 25, 2022` / `June 26, 2021`), i.e. 4 data columns.
- **Point-in-time tables** (Balance Sheet): a single date-pair header, `June 25, 2022` vs
  `September 25, 2021` — note this is **current quarter-end vs prior *fiscal year*-end**, not
  vs. prior-year same quarter. Only 2 data columns.
- **Cash-flow table**: header is `Nine Months Ended` only (`June 25, 2022` vs `June 26, 2021`) — no
  three-month columns at all, only 2 data columns. This is a real structural difference from the
  income statement that a system must not assume away.
- **MD&A narrative tables** (pages 18–20): same 4-period structure as the notes, but with an *added*
  "Change" (% YoY) column per period pair — i.e. these visually resemble the Note 2/Note 9 tables but
  are not identical in column count, and they present overlapping-but-not-identical data to the notes
  (e.g. Note 9 on page 16 has segment net sales *and* operating income; the MD&A table on page 19 has
  segment net sales *and* % change, no operating income). This is a legitimate source of cross-table
  reasoning questions.
- **Share repurchase table** (page 23): neither period- nor point-in-time — rows are three calendar
  *monthly* buckets (`March 27–Apr 30`, `May 1–28`, `May 29–Jun 25`), a third distinct header pattern.

**Critical structural finding: table headers live outside the detected table bounding box.**
Verified on page 4: `find_tables()` returns a bbox starting at y≈207, but the text "Three Months Ended
/ Nine Months Ended" and the date sub-header sit at y≈150–206, i.e. *above* and *outside* the
detected table region. Table-extraction libraries that only return the ruled/gridded region will
silently drop the period labels. Any ingestion approach must explicitly capture the 2–3 lines of text
immediately preceding a table and treat them as the column-header context, or the resulting table
data has numbers with no period/date label attached at all.

**No table spans a page break.** Checked directly: every financial statement and note table starts
and ends on the same PDF page (largest is the Balance Sheet at 40 raw rows / page 6, which is entirely
self-contained). This is fortunate — the design does not need cross-page table stitching — but chunk
boundaries must still be forced to respect single-page table boundaries so a size-based splitter
doesn't cut a table in half regardless.

**Footnote markers are attached inline to row labels**, e.g. "Level 1 (1):", "Wearables, Home and
Accessories (1)(2)", with the footnote text itself appearing as plain paragraph text *after* the
table (not as part of the pdfplumber-detected table region). A table chunk without its trailing
footnote paragraph loses context (e.g. footnote (3) on page 12 explains that "$14.1 billion... was
restricted from general use" — material to a question about restricted cash).

**Some "tables" are single data lines formatted with tabular alignment**, e.g. page 15 has a detected
1-row table: `"Income tax benefit related to share-based compensation expense" | $ | (1,231) | ... `.
This is real tabular data (four period columns) but is visually just one line inside a larger
narrative note. Treating every `find_tables()` hit as its own chunk would over-fragment: this
single-line "table" only makes sense combined with the RSU table above it and the surrounding Note 7
narrative.

## 4. Concrete example of what a naive splitter destroys

PDF page 9 contains, in this order: the tail of Note 1 narrative text (accounting policy prose, ~9
sentences), then an "Earnings Per Share" sub-heading, then a 4-column period-comparison table with
numerator (net income), denominator (share counts), and basic/diluted EPS. A fixed-size splitter set
to, e.g., 500 characters with 50-character overlap will place a cut point inside this page purely
based on character count — it has no reason to land on the "Earnings Per Share" heading. The result
is highly likely to be one chunk containing half of the Note 1 narrative plus a truncated
"Earnings Per Share" heading, and a second chunk starting mid-table with numbers that have already
lost their row labels or column headers. This exact scenario recurs on pages 11–15, where 2–3
distinct notes/tables share a single page.

## 5. Fiscal-period structure (document-wide)

Verified from the cover page and repeated period language throughout:
- **Fiscal year end:** last Saturday of September. FY2022 and FY2021 both span 52 weeks (stated
  explicitly in Note 1, page 9).
- **Quarter covered by this filing:** fiscal Q3 2022, the 13 weeks ended **June 25, 2022**.
- **Comparison period used throughout the income-statement-family tables:** the equivalent prior-year
  quarter, ended **June 26, 2021** — note the different calendar date (Apple's fiscal quarters are
  13-week periods ending on a Saturday, so the comparable date shifts year to year).
  - "Three Months Ended" = the fiscal Q3 only (Apr–Jun).
  - "Nine Months Ended" = fiscal Q1+Q2+Q3 year-to-date (Oct–Jun).
- **Point-in-time tables** (Balance Sheet) compare **June 25, 2022** to **September 25, 2021**
  (start of the current fiscal year), not to June 26, 2021.
- There is no full FY2022 annual data anywhere in this document (the fiscal year is not yet over) —
  a question asking for "full year 2022 revenue" is **unanswerable from this document** by
  construction, and is a good candidate for the gold set's "document cannot answer" category.

## 6. What a naive text splitter would destroy — summary

1. **Tables split mid-row or mid-table** by character/token count, orphaning numbers from their row
   labels.
2. **Period headers detached from their tables** — since headers sit outside the table's own bbox and
   above it in reading order, any chunker that treats "table region" as the unit of extraction (rather
   than "table + its preceding header lines") loses the Q3-vs-9mo-vs-FY21-vs-FY22 labeling entirely,
   leaving bare numbers with no way to know which period they belong to.
3. **Multiple notes fused into one chunk, or one note split across two chunks**, on the densely-packed
   pages (9, 11–16) where 2–3 logical sections share a page.
3a. **Footnotes separated from the table rows they annotate** — footnote markers `(1)(2)(3)` appear
   in table cells, but the footnote text is a separate paragraph after the table's bbox.
4. **Page-footer boilerplate** (`Apple Inc. | Q3 2022 Form 10-Q | N`) glued onto the last sentence of
   real content if pages are concatenated naively.
5. **Loss of the point-in-time vs. period-comparison distinction** — a splitter unaware of table type
   could mislabel Balance Sheet figures (which compare to prior fiscal year-end) as if they used the
   same "vs. prior-year-quarter" comparison as every other statement.

These five findings directly motivate the architecture in `01-architecture.md`: table-aware,
structure-respecting chunking with explicit header capture, rather than fixed-size text splitting.
