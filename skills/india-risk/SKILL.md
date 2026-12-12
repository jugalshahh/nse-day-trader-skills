---
name: india-risk
description: >-
  Risk Manager for NSE trades. Checks every proposed order against your rupee
  limits and stops anything over them before it can reach StockGPT. A stop is
  required; the loss at the stop PLUS the round-trip Indian charges must fit
  your max loss per trade (measured from the higher of the plan's entry and a
  fresh price); reward:risk must meet your minimum; the day's total risk must
  fit your daily loss limit; no more than your trades per day; no new entries
  outside 09:30 to 15:00 IST, on weekends or NSE holidays. It also checks the
  symbol is an NSE equity, order size, position cap, cash buffer, margin,
  shorts, F&O, duplicates and a daily order limit. Getting out is never
  blocked by a day limit. Prints PASS or BLOCK with the reason. Use when the
  user says "check my order", "is this safe", "risk check", "can I take this
  trade", "how much have I risked today", or before /india-broker, always.
---

# india-risk

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The gate between a proposal and the broker. A BLOCK is final for that order:
it does not go to the user for a yes and does not go to StockGPT.

```bash
py -3 "$HOME/.claude/skills/india-risk/check.py"                           # trader-in/ files; records the verdicts
py -3 "$HOME/.claude/skills/india-risk/check.py" --json
py -3 "$HOME/.claude/skills/india-risk/check.py" --no-write
py -3 "$HOME/.claude/skills/india-risk/check.py" --now "2026-12-11 10:00"  # pin the clock (IST)
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader-in/orders.json` | the proposed orders (india-budget, or india-broker's flatten) |
| `trader-in/config.json` | the limits, in rupees (`_inr` keys) |
| `trader-in/portfolio.json` | cash and holdings; if missing, a fresh account funded with the budget |
| `trader-in/prices.json` | a fresh price raises the entry it measures risk from |
| `trader-in/state/broker.json` | what was placed today: duplicates, trades per day, daily loss |
| `trader-in/state/risk.json` | the verdicts, with a fingerprint of each exact order |

## The checks that changed for India

- **loss:** qty x (entry minus stop) + the charges to buy at the entry and
  sell at the stop (MIS: brokerage 0.03% or ₹20 an order, STT 0.025% on the
  sell, NSE 0.00307%, SEBI ₹10 a crore, stamp 0.003% on the buy, GST 18%;
  CNC: no brokerage, STT 0.1% both sides, stamp 0.015%, DP ₹15.34 on the
  sell). It must fit `max_loss_per_trade_inr`. The daily loss counts the same
  total.
- **window:** IST, 09:30 to 15:00 by default; NSE closed on weekends and the
  NSE holiday list. In 2027 (no NSE list yet) it warns.
- **tick:** the stop, target and any limit price must sit on NSE's tick
  grid for that stock this month (the plan's tick, or worked out the same
  way india-exit does). Off the grid is a BLOCK, because NSE would reject it.
- **asset:** an NSE symbol (RELIANCE, M&M, BAJAJ-AUTO, RELIANCE.NS). F&O
  blocked unless `allow_options` is true.
- The rest is as before: format, short, blocked, size, position, cash, stop,
  reward:risk, trades, duplicate, daily order limit. An exit (a sell that only
  reduces what you hold) is checked for format and shorts only.

- **circuit** (from NSE's `sec_list.csv` and the official bhavcopy close): the
  day's band is yesterday's close plus or minus the stock's band (2, 5, 10 or
  20%). BLOCK: the entry within 1% of the upper circuit, or a target above it.
  Warn: within 3%, a 2-5% band, a stop below the lower circuit (a stock locked at
  the lower circuit has no buyers, so the stop may not fill). F&O stocks have no
  fixed band (NSE's dynamic 10% band): a warning past 9% from yesterday's close.
- **surveillance / series:** GSM stage I and up, and the BE/BZ
  trade-for-trade series: BLOCK (no intraday). GSM stage 0: a warning.

Not checked: ASM and ESM (NSE publishes those as circular PDFs, not a file a
script can read reliably). Look at the stock's NSE page if it is moving hard.

## Steps

1. If the price may have moved since the plan, refresh it:
   `alerts.py quote RELIANCE --write` (india-alerts).
2. Run `check.py`. Exit 0 = every order passed, 1 = at least one blocked.
3. Tell the user order by order: the max loss at the stop (charges
   included), reward:risk, and how much of today's limits it uses. For a
   BLOCK, the reason and the fix (fewer shares, a closer stop, wait for the
   window, or skip it). Never change a limit yourself.
4. If the order changes in any way, check it again: india-broker matches each
   order to its verdict by fingerprint.

## Example (replay of Fri 2026-12-11)

```
PASS  #1 buy RELIANCE 54 shares, entry
          entry 1284.10 (the plan's entry), stop 1276.30, target 1299.70: risk 7.80 a share
          max loss ₹492.88 incl. ₹71.68 charges (limit ₹500), reward:risk 2.00 (min 1)
          today before this: 0 of 3 trades, ₹0 of ₹1,500 daily loss
```

On a Saturday the same order is a BLOCK: "window: the market is closed".

## Rules

- A PASS only means the order may be shown to the user. It is not a yes.
- Never edits an order to make it pass, never loosens a limit, never blocks a sell that only gets the user out.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
