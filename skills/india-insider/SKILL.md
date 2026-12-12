---
name: india-insider
description: >-
  Insider Trades Tracker for NSE stocks. Watches the insider-trading
  disclosures promoters, directors, key managerial people and other
  designated persons must file under SEBI's PIT Regulations (regulation 7(2)):
  reads NSE's insider-trading RSS feed, opens each filing's XBRL and turns it
  into rows (who, their category, buy or sell, shares, rupee value, average
  price, mode such as market, ESOP, off-market or pledge, holding before and
  after, and the days from trade to filing). Alerts once per filing, flags
  stocks you hold and filings that contradict themselves, and says when NSE's
  feed is stale. Use when the user says "insider trades", "promoter buying",
  "did the promoters sell", "insider buying in HCLTECH", "SEBI PIT
  disclosures", "track insider trading on NSE", or "who is buying their own
  company's shares".
argument-hint: "[new | list | read URL] [--symbol SYMBOL] [--promoters]"
---

# india-insider

> 🚧 **In development:** NSE's insider-trading feed has been stale since 2 May 2026, so recent filings need the CSV import (`insider.py import FILE.csv`). See [Work in progress](../../README.md#-work-in-progress).

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

India's closest thing to the US Congress trade tracker: when a company's own
insiders trade its shares, they have to say so. Within 2 trading days of
trading more than ₹10 lakh in a quarter they tell the company, and the company
tells the exchange within 2 more. This reads those disclosures fast. It is not
early: by the time anyone reads one, the trade is days old. Public filings
only, read quickly. Say that every time.

```bash
py -3 "$HOME/.claude/skills/india-insider/insider.py" new                         # filings not seen at the last check
py -3 "$HOME/.claude/skills/india-insider/insider.py" new --promoters             # promoters, directors, KMP, designated persons
py -3 "$HOME/.claude/skills/india-insider/insider.py" list --all --symbol HCLTECH --dry-run
py -3 "$HOME/.claude/skills/india-insider/insider.py" import Downloads/CF-Insider-Trading-equities.csv --promoters
py -3 "$HOME/.claude/skills/india-insider/insider.py" import FILE.csv --upload   # also store it in StockGPT
py -3 "$HOME/.claude/skills/india-insider/insider.py" read https://nsearchives.nseindia.com/corporate/xbrl/IT_..._WEB.xml
```

## Sources, in order

1. **StockGPT's store** (`/api/insider/latest`, backend branch
   `feat/india-exchange-data`): every insider filing its collector has seen on
   NSE's feed, parsed row by row, plus CSVs imported from NSE's website. Used
   when the server answers; `--feed-only` skips it.
2. **NSE's RSS feed** directly (below), when StockGPT has none.
3. **NSE's website, through you.** The live, complete list is NSE's Corporate
   filings > Insider trading page. NSE does not let scripts read it, so open it in
   your browser, pick the dates, click Download (.csv), and run `insider.py import
   FILE`. With `--upload` (and `STOCKGPT_ADMIN_TOKEN` set in your own terminal,
   never in chat) it is stored in StockGPT too, so `new` alerts on it from then on.
   BSE's API refuses scripts the same way and is not used.

## What it reads and writes

- Reads `https://nsearchives.nseindia.com/content/RSS/Insider_Trading.xml`
  (the newest disclosures, each a link to an XBRL file) and each XBRL.
- Writes `trader-in/state/insider.json` (filings already shown, 120 days).
- Reads `trader-in/portfolio.json` to flag "YOU HOLD THIS".

## The rules

- **Quote the filing.** Every row comes from the XBRL NSE posted, with its link.
- **Amounts are exact here**, not ranges: shares and the rupee value as
  filed. The average price is value / shares, worked out, and said as "about".
- **Category matters.** Promoters and promoter group, directors, KMP and
  designated persons are insiders; an ESOP trust or "Other" moving shares to
  employees is not a view on the stock. `--promoters` keeps only insiders.
- **Mode matters.** A market purchase is a choice; an ESOP allotment, a gift,
  an inheritance, a pledge, or an invocation of a pledge by a lender is not.
  A pledge invocation is a risk flag, not a sale by choice.
- **Check what disagrees.** When the type, the mode and the holding change do
  not agree (HCLTECH's April 2026 filing says Buy, mode "Market Sale", and
  the holding went up), the tool prints "Check the filing": say it, and trust
  the holding before and after over the words.
- **Say the delay:** days from the trade to the NSE filing.
- **Say when the feed is stale.** On 2026-12-12 the newest item in NSE's feed
  was from 2 May 2026. The tool prints that every run; the full, current list
  is on NSE's website (corporate filings > insider trading), which the user
  opens in their browser. If they paste a filing link, `read` it.

## What it never does

- Never says or implies an insider knows something, or that copying insiders beats the market.
- Never places an order, and never copies an insider's trade on its own.
- Never automates NSE's website or gets around its browser check.

If the user wants to act on a disclosure, it goes the long way: a disclosure
is days old, so it is a reason to look at a chart, not a setup.
`/india-scanner` and `/india-entry` decide if there is a trade today, then
`/india-exit`, `/india-budget`, `/india-risk`, and `/india-broker` only after their yes.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
