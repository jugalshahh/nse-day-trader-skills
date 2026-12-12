---
name: india-scanner
description: >-
  Chart Scanner for the Indian market (NSE). Builds the list of NSE equities
  from NSE's own EQUITY_L.csv (EQ series, the ones that trade intraday), runs a
  pre-market scan of daily closes (20-day closing-high breakout, bull flag,
  reclaimed the 20-day average, oversold, oversold bounce) and an intraday
  opening-range breakout scan on 5-minute bars (range 9:15 to 9:30 IST), then
  writes trader-in/watchlist.json for india-news and india-entry. Free Yahoo
  data (.NS), bar by bar, prices in rupees. Use when the user says "scan NSE",
  "scan the Indian market", "find me setups in India", "what is breaking out
  on NSE", "opening range breakouts Nifty", "oversold Indian stocks",
  "pre-market scan India", "build my NSE watchlist", or at the start of an
  Indian trading day before /india-news.
argument-hint: "[universe | daily | orb] [--at HH:MM]"
---

# india-scanner

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The first step of an NSE day trade. It reads thousands of free charts and
lists the ones that match a rule. A scan is a list of charts that match a rule,
not a list of stocks to buy, and a setup is not a prediction. Most people who
day trade lose money; the scanner does not change that.

Run them from the project folder:
every india-* skill reads and writes `trader-in/` there, next to the US
skills' `trader/`.

```bash
py -3 "$HOME/.claude/skills/india-scanner/scan.py" universe                  # -> trader-in/universe.txt
py -3 "$HOME/.claude/skills/india-scanner/scan.py" daily                     # before 9:15 or after 15:30 IST
py -3 "$HOME/.claude/skills/india-scanner/scan.py" daily --index nifty200    # only the Nifty 200 (7 s)
py -3 "$HOME/.claude/skills/india-scanner/scan.py" orb --index nifty50       # Nifty 50 breakouts after 9:35
py -3 "$HOME/.claude/skills/india-scanner/scan.py" daily --symbols RELIANCE,TCS,M&M --no-write
py -3 "$HOME/.claude/skills/india-scanner/scan.py" orb                       # after 9:35 IST
py -3 "$HOME/.claude/skills/india-scanner/scan.py" orb --at 10:00            # cut the clock at 10:00 IST
py -3 "$HOME/.claude/skills/india-scanner/scan.py" orb --now "2026-12-11 10:00" --symbols RELIANCE,M&M
```

Flags: `--index nifty50|nifty100|nifty200|nifty500|niftymidcap150|niftybank`
(the index's current members from NSE's own index files, cached for the day in
`trader-in/index_<name>.txt`), `--min-price 50` (rupees) and `--min-volume` (daily 2,00,000 shares,
orb 0), `--or-minutes 15`, `--max-confirm 200`, `--now "2026-12-11 10:00"`
(IST) to replay a day, `--series EQ,BE` (universe), `--no-write`, `--show N`,
`--json`. Exit 0 when it found something, 1 when nothing or it could not run.

## What it reads and writes

| file | what |
| --- | --- |
| `trader-in/universe.txt` | written by `universe`: one `SYMBOL\|Name` a line (plain NSE symbols: RELIANCE, M&M, BAJAJ-AUTO) |
| `trader-in/watchlist.json` | written by `daily` and `orb`: `mode`, `as_of`, `universe`, `scanned`, `failed`, `hits[]` |
| `trader-in/config.json` | read by `orb`: `no_entries_after` (15:00) |
| `trader-in/nse_holidays.json` | optional: extra holidays, `{"2027-01-26": "Republic Day"}` |

## The universe

`universe` downloads https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv
(NSE's list of every listed equity) and keeps the EQ series. BE and BZ are
trade-for-trade (delivery only, no intraday), so they are left out; add them
with `--series EQ,BE`. On 2026-12-12 the file had 2,648 rows and kept 2,428.

## The daily scan

A full scan on 2026-12-12 (Saturday, Friday's closes): 2,428 of 2,428 charts
fetched, none failed, in 91 seconds; 765 passed the liquidity filter, 752 had
30+ days and were scanned, 170 matched a setup (75 20-day breakouts, 41 bull
flags, 47 reclaimed the 20-day average, 14 oversold, 4 oversold bounces).
The Nifty 200 takes 7 seconds and found 41.


Yahoo's spark endpoint, 20 symbols a request: the whole universe takes about
122 requests. Yahoo leaves the newest NSE daily close empty in spark and puts
it in the chart's meta; the scanner reads it from there, so Friday's close is
in a Saturday scan. Setups are on closes only:

| setup | the rule on closes |
| --- | --- |
| `breakout_20d` | the last close is above every close of the 20 sessions before it |
| `bull_flag` | up more than 10 % over the 10 sessions before the last 5, then the last 5 closes inside a 5 % range |
| `reclaim_ma20` | the close before was under its 20-day average, the last close is above it |
| `oversold` | RSI 14 (Wilder) under 30 |
| `oversold_bounce` | RSI 14 was under 30 yesterday and today closed up |

## The opening-range breakout scan (ORB)

An opening-range breakout: the price range of the first 15 minutes
(9:15 to 9:30 IST) is the opening range. When a later 5-minute bar CLOSES above
that range's high, buyers have pushed through the morning's ceiling: that is
the signal /india-entry times and /india-exit puts the stop under (the
range's midpoint by default). It works best on liquid stocks: prefer
`--index nifty50` or `nifty200`.


The range is the first 15 minutes: the 9:15, 9:20 and 9:25 five-minute bars.
A hit is the first completed bar to CLOSE above the range high, at that bar's
close time (earliest 9:35 AM). Stage 1 reads closes for every symbol, stage 2
confirms with real highs and lows (at most `--max-confirm`, most traded
first, PARTIAL said out loud). Before 9:35, on a weekend or NSE holiday, after
15:30 or after `no_entries_after` it prints one plain line and writes nothing.

Replay of Fri 2026-12-11 at 10:00 IST over 8 large caps: 3 of 8 closed above
their range, BAJAJ-AUTO and M&M at 9:35, RELIANCE at 9:40 (₹1,284.10 against a
range high of ₹1,283.60).

## Steps

1. Once a week: `scan.py universe`.
2. Before 9:15 IST: `scan.py daily`. Tell the user the counts (fetched,
   liquid, scanned, hits) and the top few by setup.
3. After 9:35 IST (10:00 is a common check): `scan.py orb`. Say how many
   usable charts broke their range and when; a later hit is closer to the
   price now.
4. The user picks one chart. Hand it on: `/india-news SYMBOL`, then
   `/india-entry SYMBOL`. Never pick for them.

## Data and limits

- Yahoo's chart and spark endpoints are free, unofficial and can lag. 5-minute
  bars, never tick by tick. NSE symbols go to Yahoo as `SYMBOL.NS`, escaped
  (an unescaped `&` in M&M would cut the request short).
- NSE holidays: the 2026 list (16 weekday holidays, from Zerodha's copy of
  NSE's circular, read 2026-12-12). NSE had not published 2027 yet: 2027 dates
  are treated as open on weekdays with a warning until you add them to
  `trader-in/nse_holidays.json`. Muhurat trading is not supported.
- Say partial results as partial: "Fetched 2,380 of 2,428 charts".

## Rules

- Say what was scanned: how many symbols, how many came back, how many were
  usable, and the time of the data.
- Say "matched a rule", never "a buy", "a winner" or "a good trade".
- Never print a P&L, a return or a profit figure.
- A hit is stale once the price has moved on. Re-run before acting on it.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
- Logins live in environment variables, never in the chat.
