---
name: india-entry
description: >-
  Entry Timer for NSE stocks. Watches a setup bar by bar and tells you the
  moment to get in. Reads free Yahoo 1-minute or 5-minute bars (SYMBOL.NS),
  builds the opening range (9:15 to 9:30 IST by default) and calls the entry on
  the first completed bar that CLOSES above the range high, or above a level
  you give it, with an optional volume check. Says waiting and how far,
  triggered with the time and the rupee price, expired, or not open yet, and
  writes trader-in/entry.json for /india-exit. Long side only, never places an
  order. Use when the user says "tell me when to get in on RELIANCE", "watch
  TCS", "has it broken out", "did it break the opening range", "entry signal
  NSE", "time my entry", or after /india-scanner and /india-news.
argument-hint: "[check | watch | watchlist] SYMBOL"
---

# india-entry

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The Entry Timer turns a setup into one moment: the bar that confirms it. A
price that pokes above the high in the middle of a bar is not an entry. A bar
that CLOSES above it is. It never buys anything.

```bash
py -3 "$HOME/.claude/skills/india-entry/entry.py" check RELIANCE             # 15-minute range, 5-minute bars
py -3 "$HOME/.claude/skills/india-entry/entry.py" check RELIANCE --write     # also save trader-in/entry.json
py -3 "$HOME/.claude/skills/india-entry/entry.py" check TCS --setup level --level 3450
py -3 "$HOME/.claude/skills/india-entry/entry.py" check M&M --interval 1m --min-volume-x 1.5
py -3 "$HOME/.claude/skills/india-entry/entry.py" watch RELIANCE --until 15:00
py -3 "$HOME/.claude/skills/india-entry/entry.py" watchlist                  # every hit in trader-in/watchlist.json
```

Other flags: `--or-minutes N`, `--json`, `--offline FILE`, `--now "2026-12-11 10:00"`
(IST) to replay a day (`watch` with `--now` replays it bar by bar).

## Second opinions on the price

`check` adds one or two lines under the status:

- **StockGPT check** (live session): StockGPT's quote, the price your paper
  order fills at, against Yahoo's last bar. More than 0.5% apart prints
  DISAGREES. StockGPT reads Yahoo too, so this confirms the broker sees the same
  price; it is not an independent market feed (that needs a broker data API).
- **NSE check** (replays of a finished day): the trigger and the opening range
  must sit inside NSE's official high and low for that day (the bhavcopy). If
  not, Yahoo's bars were wrong that day: treat the signal as bad data.

`--no-cross-check` skips both.

## The rule

- **Opening range:** the high and low of the 9:15, 9:20 and 9:25 five-minute
  bars (or fifteen 1-minute bars). The level to beat is the range high.
- **Level:** a price you give, like a 20-day high from `/india-scanner`.
- **The trigger** is the first completed bar after the range that CLOSES above
  the level. A close exactly at the level is not above it. Its time is the
  bar's close time (the 9:35 bar closes at 9:40 AM), its price that close.
- **Only closed bars count.** Yahoo's live tick is never a bar.
- **Time limits** (`trader-in/config.json`): no entries before 09:30 or after
  15:00 IST. MIS positions are squared off by the broker from 15:20, so a late
  entry has little room.
- Weekends and NSE holidays: the market is closed, with the next open.

## Steps

1. Get the symbol from the user, or run `entry.py watchlist` after
   `/india-scanner`. Check `/india-news` for it first.
2. `entry.py check SYMBOL`. Say the status in one line.
3. To wait for it, run `entry.py watch SYMBOL --until 15:00` in the
   background (keep the computer awake), or `check --write` on a `/loop 5m`.
4. When it triggers, say the time and the price, that nothing was placed,
   and if the trigger is more than a bar old, that a late entry is a
   different trade.
5. Hand off to `/india-exit` to set the stop and target BEFORE anything is bought.

## Example (replay of Fri 2026-12-11)

```
RELIANCE  Fri 2026-12-11 10:00 IST  opening-range breakout (15-minute range) on 5-minute bars
Opening range 9:15-9:30: high ₹1283.60, low ₹1269.10 (3 of 3 bars).
TRIGGERED 9:40 AM at ₹1284.10: the 9:35 bar (bar 4) closed above the range high ₹1283.60 (+0.04%).
```

## Rules

- Free Yahoo bars are unofficial and can lag; say so when a minute matters.
- One trigger per setup per day: the first close above.
- Never call an entry early because a bar looks like it will close above.
- Long side only.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- Never run india-broker from a background watch: nobody is there to say yes.
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
