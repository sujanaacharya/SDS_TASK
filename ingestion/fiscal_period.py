"""Parse the fiscal period(s) a table's columns cover from its captured header text.

See docs/01-architecture.md ("4. Metadata schema", `fiscal_period`) for the three header shapes
this handles: period-comparison (Three/Nine Months Ended), point-in-time (Balance Sheet), and the
one table in this document (page 23, share repurchases) where period info lives in row labels, not
a date-based column header — that one correctly returns None rather than a guess.
"""

from __future__ import annotations

import re

# A run of one or more "Month Day," tokens, e.g. "June 25, June 26, June 25, June 26," or the
# 2-column point-in-time form "June 25, September 25,".
_DATE_FRAGMENT_RE = re.compile(r"^(?:[A-Z][a-z]+ \d{1,2},\s*)+$")
_MONTH_DAY_RE = re.compile(r"[A-Z][a-z]+ \d{1,2}")
_YEAR_TOKEN_RE = re.compile(r"\b\d{4}\b")

# A complete "Month Day, Year" date, already combined on one line/phrase.
_INLINE_DATE_RE = re.compile(r"[A-Z][a-z]+ \d{1,2},\s*\d{4}")

# Single-period rollforward tables (e.g. RSU activity, page 15) state their one period in prose:
# "...for the nine months ended June 25, 2022 is as follows:".
_MONTHS_ENDED_RE = re.compile(r"(three|nine) months? ended ([A-Z][a-z]+ \d{1,2},\s*\d{4})", re.IGNORECASE)

# This document's fiscal quarter (period ended June 25, 2022) and its comparison periods —
# hardcoded intentionally: this is a single-document system (see docs/01-architecture.md "What
# stays out of scope"), not a generic multi-filing parser.
_THREE_MONTH_LABELS = ("Q3 FY2022", "Q3 FY2021")
_NINE_MONTH_LABELS = ("9M FY2022", "9M FY2021")


def _extract_period_dates(header_text: str) -> list[str]:
    """Find a 'Month Day,' line and pair each token with the year from a nearby line.

    The header's date and year are always on two separate lines (e.g. "June 25, June 26," then
    "2022 2021" on the next line) — verified across every table shape in
    docs/00-document-analysis.md. The year line can carry extra tokens (MD&A tables add a "Change"
    column: "2022 2021 Change 2022 2021 Change") so years are pulled with `findall`, not matched
    as the whole line.
    """
    lines = header_text.split("\n")
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not _DATE_FRAGMENT_RE.match(stripped):
            continue
        month_days = [m.rstrip(",") for m in _MONTH_DAY_RE.findall(stripped)]
        for j in range(i + 1, min(i + 3, len(lines))):
            years = _YEAR_TOKEN_RE.findall(lines[j])
            if len(years) >= len(month_days):
                return [f"{md}, {yr}" for md, yr in zip(month_days, years)]
        break  # found a date line but no year line nearby; don't keep scanning past it
    return []


def parse_fiscal_period(header_text: str | None) -> str | None:
    """Classify a table's header text into a fiscal-period label, or None if it can't be
    determined (returned honestly rather than guessed — see the page-23 case above).

    Three strategies, tried in order, each verified against a real table in this document:
      1. Paired "Month Day," + year line — the dominant shape (income statement family, MD&A
         tables, point-in-time tables like the Balance Sheet).
      2. "(three|nine) months ended <date>" prose — single-period rollforward tables with no
         prior-year comparison column (e.g. the RSU activity table, page 15). Tried *before*
         strategy 3 because these tables' captured header text can also contain an unrelated
         inline date leaked from their first data row (see docs/04-progress.md's "first data row
         excluded from the table's bbox" finding) — the explicit phrase match avoids picking that
         leaked date up by mistake.
      3. The last complete inline date anywhere in the header text, with no period-comparison
         language — single-date point-in-time headers (Note 3's per-date fair-value tables, the
         debt-maturity table's "as of <date>" lead-in), where there's no separate year line to pair.
    """
    if not header_text:
        return None

    dates = _extract_period_dates(header_text)
    if dates:
        has_three = "Three Months Ended" in header_text
        has_nine = "Nine Months Ended" in header_text
        if has_three and has_nine and len(dates) == 4:
            labels = _THREE_MONTH_LABELS + _NINE_MONTH_LABELS
        elif has_three and not has_nine and len(dates) == 2:
            labels = _THREE_MONTH_LABELS
        elif has_nine and not has_three and len(dates) == 2:
            labels = _NINE_MONTH_LABELS
        elif not has_three and not has_nine:
            return "; ".join(f"as of {date}" for date in dates)
        else:
            return "; ".join(dates)  # unexpected shape: raw dates rather than a wrong label
        return "; ".join(f"{label} ({date})" for label, date in zip(labels, dates))

    months_ended = _MONTHS_ENDED_RE.search(header_text)
    if months_ended:
        period, date = months_ended.group(1).lower(), months_ended.group(2)
        label = _THREE_MONTH_LABELS[0] if period == "three" else _NINE_MONTH_LABELS[0]
        return f"{label} ({date})"

    inline_dates = _INLINE_DATE_RE.findall(header_text)
    if inline_dates:
        return f"as of {inline_dates[-1]}"

    return None
