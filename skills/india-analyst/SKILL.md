---
name: india-analyst
description: >-
  Earnings Analyst for NSE stocks. Reads a company's reported quarterly and
  annual numbers (revenue, operating profit and OPM, EBITDA, net profit and
  net margin, in ₹ crore) from StockGPT's fundamentals API, lines them up by
  Indian fiscal quarter (Q1 = June ... Q4 = March), compares each with the same
  quarter a year earlier, adds the trailing twelve months, flags one-offs and
  gaps in the data, and looks for the next results date in StockGPT's earnings
  calendar and NSE's announcements. Use when the user says "how were
  Reliance's results", "analyze TCS earnings", "what changed this quarter",
  "is revenue growing", "compare margins", "sum up the concall", "when are
  results", or before trading an NSE stock around its results.
argument-hint: "SYMBOL [SYMBOL ...] [--metrics FILE]"
---

# india-analyst

> 🚧 **In development:** only about 5 quarters out of the box, and EPS is usually approximate (`~`) unless results are imported. See the README's [Work in progress](../../README.md#-work-in-progress) section.

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

Results move Indian stocks more than anything else on the calendar, and the
press release is written to put the best number first. This lines up what the
company reported, quarter by quarter, and says plainly what changed. For a
day trader: what did the last result say, and is the next one inside this trade?

```bash
py -3 "$HOME/.claude/skills/india-analyst/results.py" RELIANCE
py -3 "$HOME/.claude/skills/india-analyst/results.py" TCS INFY HCLTECH --metrics trader-in/metrics.json
py -3 "$HOME/.claude/skills/india-analyst/results.py" HDFCBANK --quarters 4 --json
```

## Where the numbers come from

- **StockGPT `/api/fundamentals/SYMBOL`** (the user's own platform). It takes
  the numbers from Yahoo Finance, which carries what companies filed with NSE
  and BSE, and keeps about five quarters and four years. Amounts in ₹ crore.
- **StockGPT `/api/fundamentals/SYMBOL/quarters`** (backend branch
  `feat/india-exchange-data`): every quarter StockGPT has ever seen is kept,
  so the history grows by one quarter each results season past Yahoo's five.
  EPS is reported when Yahoo has it, otherwise net profit / today's shares
  outstanding, printed as `~38.37` and noted. Quarters imported from a
  results file (`/api/admin/import/quarters`: symbol, period_end, revenue_cr,
  operating_profit_cr, net_profit_cr, eps) win over Yahoo's and fill the past:
  that is how 8+ quarters with reported EPS get there today.
- **Next results:** StockGPT's `/api/earnings/upcoming` calendar (built from
  NSE board-meeting intimations) and NSE's announcements feed. Say where the
  date came from; when neither has one, say so and point to the company's NSE
  page.
- **Concall transcripts:** the tool does not fetch them. If the user pastes
  one (or the company's investor page has it), read it and sum up what
  management said changed: guidance, margins, demand, capex, anything they
  declined to answer.

## The rules

- **Reported numbers first.** Use the press release or the filing on NSE for
  context (segment numbers, guidance) and say which numbers came from where.
- **Compare like with like.** Growth is against the same quarter a year
  earlier. Many Indian businesses are seasonal (retail and autos around
  festivals, IT in Q3/Q4).
- **Say what is missing.** When a quarter is not in the data, the tool says so
  and gives no year-on-year growth for it, never an estimate. On 2026-12-12
  the data for RELIANCE and TCS lacked the September 2025 quarter, so the
  latest quarter (Q2 FY27) had no year-on-year comparison: read the company's
  results filing on NSE for it.
- **Flag one-offs.** Net profit above operating profit means other income or
  an exceptional gain is inside it. Banks and NBFCs report differently
  (interest income, NIM): say so instead of forcing their numbers into OPM.
- EPS is not in this source. Do not compute one.

## Steps

1. `results.py SYMBOL` (or the symbols on `trader-in/watchlist.json`).
2. Open the latest results filing on NSE when the numbers need context.
3. Write the summary: one line on the quarter (revenue, net profit, growth),
   one on margins, one on anything unusual (a gap, a one-off), the next results
   date and where it came from.
4. If the next results date falls inside the planned trade (an overnight hold,
   or results before the open), say it before `/india-exit`: a stop does not
   protect against a gap.

## What it never does

- Never says a stock is cheap, expensive, a buy or a sell. The ratios
  (P/E, ROE, ROCE, promoter holding) are context, not a verdict.
- Never invents a number or estimates a missing quarter.

## Safety

Education and tooling, not financial advice. This skill only reads. Nothing
places an order except `/india-broker`, after `/india-risk` passes and the
user types an explicit yes for that order.
