---
name: india-news
description: >-
  News Monitor for NSE stocks. Tracks news and exchange filings on every stock
  you watch: StockGPT's Stock News Finder (Business Standard, Mint, Economic
  Times, Moneycontrol and other Indian sources plus official NSE/BSE items,
  matched to the exact company), NSE's own corporate announcements feed
  (board meetings, results, acquisitions, resignations, credit ratings,
  pledges: flagged "!"), Yahoo Finance headlines (thin for Indian names), and
  how far each stock is from yesterday's close. Shows only what is new since
  the last check, newest first, in IST, tags each item (earnings, analyst,
  deal, capital, people, legal, risk, halt, regulatory, macro) and never repeats
  one. Use when the user says "any news on RELIANCE", "why is TCS moving",
  "news on my NSE watchlist", "morning briefing India", "pre-market news",
  "did anything break", "check NSE announcements", or after /india-scanner.
argument-hint: "[--tickers SYMBOL ...] [--hours N]"
---

# india-news

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

A chart can look perfect and still be about to gap on a results date, a
pledge invocation or a SEBI order. Before a setup becomes a trade, this reads
the feeds that carry those first, and tells you only what is new.

```bash
py -3 "$HOME/.claude/skills/india-news/news.py"                            # watchlist + plan + portfolio
py -3 "$HOME/.claude/skills/india-news/news.py" --tickers RELIANCE M&M --hours 24
py -3 "$HOME/.claude/skills/india-news/news.py" --tickers TCS --all --hours 72
py -3 "$HOME/.claude/skills/india-news/news.py" --headlines-only --json
```

## Sources

| source | what |
| --- | --- |
| StockGPT `/api/news/stock-search?symbol=RELIANCE` | the user's own news engine: exact-company matches only (a sector fallback is ignored), with official NSE/BSE items marked |
| NSE `nsearchives.nseindia.com/content/RSS/Online_announcements.xml` | the newest corporate announcements of every listed company, matched to your stocks by company name (`trader-in/universe.txt`) |
| StockGPT `/api/filings/RELIANCE?days=60` | StockGPT's stored NSE filings: its collector polls NSE's announcements, corporate actions, results and insider feeds every 2 minutes (15 at night) and keeps every item, so the history is there after NSE's RSS window has moved on |
| Yahoo Finance headline RSS (`RELIANCE.NS`, region IN) | thin for Indian names, kept as a third source |
| Yahoo chart | the last price against yesterday's close |
| `trader-in/state/news.json` | what has been shown (30 days) |

**Is it 24/7?** The script runs when you run it (or on a `/loop` or a scheduled
task): it is not a service. StockGPT's collector is: once the backend branch
`feat/india-exchange-data` is deployed it polls NSE around the clock, every 2
minutes from 07:00 to 23:00 IST on weekdays and every 15 minutes otherwise, and
this script reads what it stored. Until that is deployed the stored source is
skipped quietly (404). The news finder and Yahoo are as fresh as their sources.

No key or User-Agent registration is needed. NSE's announcements feed only
holds the newest few filings across the whole exchange: it catches what was
filed in the last hours, not a company's history.

## The rules

- **Headlines are leads, not facts.** Before telling the user something
  happened, open the story or the filing and read it. Quote the source and
  link it. Never summarise a paywalled story you could not read: say so.
- **Filings beat headlines.** An NSE filing is what the company told the
  exchange.
- **"!" marks** an NSE filing about results, a board meeting, a resignation or
  appointment, a credit rating, a pledge, insolvency or default, a fraud or
  forensic audit, a delisting or suspension, a buyback, bonus, split, rights
  issue or QIP, an acquisition or merger, a search, a penalty or an order.
- **MOVING** marks a stock 3 % or more from yesterday's close (`--move-pct`).
  A move with no headline is worth saying out loud too.
- **No predictions.** Report what was published and how far the price is from
  yesterday's close. Never say what the stock will do next.

## Steps

1. `news.py --tickers SYMBOL` (or no flag for the watchlist). Exit 1 = nothing new.
2. Read first: every `!` filing, anything tagged earnings, halt, legal,
   regulatory or risk, and every MOVING stock.
3. Write a short brief per stock: what happened, the source and link, the
   move, and one line on why it matters to the setup (for example "results
   are on Thursday: an overnight gap can jump past any stop").
4. If a story changes the picture (a results date inside the trade, a
   surveillance or circuit, an OFS or QIP), say so before `/india-entry`.

## Example (Sat 2026-12-12, RELIANCE)

StockGPT's finder had the Dec 11 stories: "RIL settles ONGC gas migration
dispute, to pay ₹16,371 cr by April 2027" (Business Standard, tagged legal)
and "Why Reliance Industries shares plunged 3%?" (Mint, Dec 10). For NAZARA,
NSE's feed carried "Acquisition (including agreement to acquire)" at 00:05
IST, marked `!` and tagged deal.

## What it never does

- Never invents or embellishes a story, a quote or a number.
- Never trades on news, and never tells the user to buy or sell because of a headline.
- One request per feed per ticker, with a pause between calls.

## Safety

Education and tooling, not financial advice. This skill only reads and
reports. Nothing places an order except `/india-broker`, after `/india-risk`
passes and the user types an explicit yes for that order.
