---
name: india-budget
description: >-
  Budget Manager for NSE trades. Sizes every position to your rupee budget and
  your max loss per trade, counting Indian charges. Reads the plan from
  india-exit (entry, stop, target), finds the whole shares that fit four
  limits (max loss per trade, position cap, max order, cash after your
  buffer), then takes off shares until the loss at the stop PLUS the
  round-trip charges (brokerage, STT, NSE transaction, SEBI, stamp duty, GST,
  the same formula StockGPT charges) fit your max loss. Says which limit
  decided it and writes ONE bracket order to trader-in/orders.json for
  StockGPT (MIS by default). Nothing is placed. Use when the user says "how
  many shares", "size this trade", "I have ₹1 lakh", "I only want to risk ₹500
  a trade", "set my rules", "keep 10% in cash", or after /india-exit.
argument-hint: "[--limit [PRICE]] [--budget RUPEES]"
---

# india-budget

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The stop decides the size: the further away the stop, the fewer shares. For
India the charges matter too: on a ₹70,000 MIS round trip they are about ₹72,
so they come out of the max loss before the shares are counted. It writes a
proposal only; india-risk checks it and india-broker asks the user yes or no.

```bash
py -3 "$HOME/.claude/skills/india-budget/size.py"                 # trader-in/plan.json + trader-in/config.json
py -3 "$HOME/.claude/skills/india-budget/size.py" --write         # write trader-in/orders.json
py -3 "$HOME/.claude/skills/india-budget/size.py" --limit --write # a limit order at the plan's entry
py -3 "$HOME/.claude/skills/india-budget/size.py" --limit 1284.00 --json
```

`--now "2026-12-11 10:00"` pins the clock (IST). A plan for another day is refused.

## Step 1: set the rules once

If `trader-in/config.json` has no budget, start from `config.example.json` in
this folder and ask the user for each value in plain words. Every amount is in
rupees (the keys end in `_inr`):

- **budget**: how much money this is for. Only money they can afford to lose.
- **cash_buffer_pct** (10), **max_position_pct** (75), **max_order_inr**,
  **min_order_inr**.
- **max_loss_per_trade_inr**: the most one trade may lose at the stop, charges included.
- The day limits india-risk enforces: **max_daily_loss_inr**,
  **max_trades_per_day** (3), **min_reward_risk** (1.0), **require_stop**
  (true), **no_entries_before** / **no_entries_after** ("09:30" / "15:00")
  and **flat_by** ("15:10"), IST.
- **product**: "MIS" (intraday, default) or "CNC" (delivery: no brokerage,
  STT 0.1% both sides, a ₹15.34 DP charge on the sell).
- **tick_size** (0.05), **broker** ("stockgpt"), **blocked** symbols.
- Keep **paper** true. Never set **allow_margin** true on the user's behalf:
  MIS leverage multiplies the loss.

Never invent these numbers. The example's ₹1,00,000 / ₹500 are only an example.

## Step 2: size the trade

| limit | shares |
| --- | --- |
| max loss | `max_loss_per_trade_inr` / risk a share, then fewer until risk + charges fit |
| position cap | budget x `max_position_pct` / entry |
| max order | `max_order_inr` / entry |
| cash | (budget minus the cash buffer) / entry, never more than the cash in `trader-in/portfolio.json` |

Whole shares only. It sizes at the plan's entry, or a fresh higher price from
`trader-in/prices.json` (india-alerts). It refuses, and writes nothing, when
the size is zero, under the minimum order, reward:risk is under the minimum,
the stop is not below the entry, the target is not above it, the plan is for
another day, the symbol is blocked, or it is a short.

## Step 3: show the user

The four limits, which one decided it, the shares, the rupees, and the max
loss at the stop split into price loss and charges. A stop is an order, not a
promise: in a fast market it can fill below the stop. Then `/india-risk`.

## Example (replay of Fri 2026-12-11, ₹1,00,000 example budget, ₹500 max loss)

```
  max loss      ₹500 max loss / 7.80 risk a share (fewer, to fit the charges)  54 shares  <- binds
  position cap  75% of ₹100,000 = ₹75,000 / 1284.10                            58 shares
  max order     ₹75,000 / 1284.10                                              58 shares
  cash          budget ₹100,000 minus the ₹10,000 cash buffer = ₹90,000 / 1284.10  70 shares
Size: 54 shares of RELIANCE = ₹69,341.40 at 1284.10 (MIS). Max loss at the stop: 54 x 7.80 = ₹421.20,
plus ₹71.68 charges to buy and sell = ₹492.88.
```

Without the charges it would have been 64 shares and ₹499 + ₹85 = ₹584 at the stop, over the limit.

## Rules

- Proposals only. Never sizes money the user has not said is for this.
- No projections: never says what a trade will make.
- Free Yahoo prices are unofficial and can lag; StockGPT's fill is the real one.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
