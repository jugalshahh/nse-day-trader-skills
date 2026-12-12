---
name: india-exit
description: >-
  Exit Planner for NSE stocks. Sets the stop and the target before you
  enter. Reads the entry from india-entry (or a rupee price you give), puts
  the stop at the opening-range midpoint by default (or the range low, your
  price, a percent, or a multiple of the ATR), rounds it DOWN to the ₹0.05
  tick, sets the target at 2R (or 1R, or your price) on the tick grid, and
  plans to be flat by 15:10 IST, ahead of the 15:20 MIS square-off. Refuses a
  stop at or above the entry, a target at or below it, or a stop too tight to
  survive the spread. Writes trader-in/plan.json. Long side only. Use when the
  user says "where's my stop", "set my stop and target", "plan the exit",
  "stop loss for RELIANCE", "what's my R", "risk reward", or right after
  /india-entry triggers.
argument-hint: "plan [--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R|price:X]"
---

# india-exit

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The stop is where the setup has failed. The target is where you take what you
came for. Both are set BEFORE the entry, written down and handed on. A stop is
a plan, not a guarantee: a gap or a fast market can fill past it.

```bash
py -3 "$HOME/.claude/skills/india-exit/exit.py" plan --write                     # trader-in/entry.json: midpoint stop, 2R target
py -3 "$HOME/.claude/skills/india-exit/exit.py" plan --stop or-low --target 1R --write
py -3 "$HOME/.claude/skills/india-exit/exit.py" plan --symbol RELIANCE --entry 1284.10 --or-high 1283.60 --or-low 1269.10
py -3 "$HOME/.claude/skills/india-exit/exit.py" plan --symbol TCS --entry 3450 --stop price:3420 --target price:3510 --setup level
py -3 "$HOME/.claude/skills/india-exit/exit.py" show
```

Other flags: `--flat-by 15:10`, `--json`, `--now "2026-12-11 10:00"` (IST),
`--entry PRICE` with a waiting entry.json to plan ahead.

## Stops, targets and ticks

| stop | where it goes |
| --- | --- |
| `or-mid` | the opening-range midpoint (default for a breakout) |
| `or-low` | the opening-range low: wider, fewer shares for the same max loss |
| `price:X` | your price |
| `pct:X` | X percent under the entry |
| `atr:K` | K x the 14-bar ATR under the entry |

- **Ticks.** NSE rejects a price off its tick grid. The stop rounds DOWN to
  the tick (away from the entry), the target half up. Since 15 Apr 2025 the
  tick depends on the price (NSE circular NSE/CMTR/67133):

  | price | tick |
  | --- | --- |
  | below ₹250 | ₹0.01 |
  | ₹250 to ₹1,000 | ₹0.05 |
  | above ₹1,000 to ₹5,000 | ₹0.10 |
  | above ₹5,000 to ₹10,000 | ₹0.50 |
  | above ₹10,000 to ₹20,000 | ₹1.00 |
  | above ₹20,000 | ₹5.00 |

  The tick is fixed for the month, set by the close on the last trading day
  of the previous month, not by today's price. The planner reads that close
  from NSE's official bhavcopy (Yahoo only if NSE's file cannot be read), caches it in `trader-in/state/ticks.json`, and prints the
  tick and where it came from. When the close is within 0.5% of a band
  edge, or no close was found, it says to check the stock's tick on NSE
  (NSE's daily security file is the official list). `"tick_size": "auto"` in
  `trader-in/config.json` is the default; a number there forces one tick for
  every stock. In December 2026: RELIANCE, TCS and M&M ₹0.10, ITC ₹0.05,
  YESBANK ₹0.01, BAJAJ-AUTO ₹1.00, MRF ₹5.00.
- **Refused, with the reason:** a stop at or above the entry, a target at or
  below it, risk under 0.05% of the price, an entry.json that has not
  triggered (unless you give `--entry`), a short.
- **Flat by** 15:10 IST by default (`flat_by`). StockGPT squares MIS
  positions off at market from 15:20 with a ₹50 + GST fee, so plan to be out
  before that.

## Steps

1. Run it right after `/india-entry` triggers (or `--entry PRICE` to plan ahead).
2. Default stop for a breakout unless the user names another; a level setup needs one: ask.
3. `exit.py plan --write`. Read back entry, stop and its rule, target, risk a
   share, reward:risk and flat by.
4. If it refuses, say the reason and the fix. Never loosen anything yourself.
5. Say once that the stop is a plan, not a guarantee.
6. Hand off to `/india-timemachine`, then `/india-budget`. Offer `/india-alerts`.

## Example (replay of Fri 2026-12-11)

```
Exit plan: RELIANCE long, Fri 2026-12-11, opening-range breakout on 5-minute bars
  Entry         ₹1,284.10 at 9:40 AM (bar 4)
  Stop          ₹1,276.30  opening-range midpoint: (₹1,283.60 + ₹1,269.10) / 2 = ₹1276.35, rounded down to the ₹0.10 tick
  Target        ₹1,299.70  2R (two times the risk)
  Risk a share  ₹7.80 (0.61% of the entry)
  Tick          ₹0.10  NSE's December tick for RELIANCE, set by the 2026-11-30 close Rs 1,383.40
  Flat by       15:10 IST, win or lose: no overnight hold
```

## Rules

- The stop and the target are set before the entry, never after.
- Never move a stop further from the entry once the trade is on.
- Plain numbers only; never a P&L or a return. Long side only.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
