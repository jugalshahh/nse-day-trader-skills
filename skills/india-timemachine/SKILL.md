---
name: india-timemachine
description: >-
  Time Machine for NSE day trades. Replays a plan before you risk a rupee:
  10,000 simulated sessions built from the stock's own 5-minute bars over the
  last 60 days (75 bars a day, 9:15 to 15:30 IST), plus every past session the
  same rule fired. Takes the plan from india-exit (entry, stop, target) and
  prints the odds of target first, stop first or neither by your flat-by time,
  where the price sits then, the average R, the history and one honest
  verdict. Use when the user says "run the time machine", "replay this
  trade", "what are the odds", "simulate this NSE trade", "backtest this
  setup", "is this a coin flip", or after /india-exit, before /india-budget.
argument-hint: "run [--until 15:10] [--seed N]"
---

# india-timemachine

> 🚧 **In development:** on 1,149 past Nifty 50 breakouts its odds were only about 6 % better than the plain hit rate, and "toward the target" verdicts were right 24 % of the time. Use it as a rough guide. See [Work in progress](../../README.md#-work-in-progress).

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

If today plays out like the stock's own last 60 days, how often does this
plan hit the target first, the stop first, or neither? It is a simulation, not
a prediction. Earnings, news, circuit limits and halts can do things those 60
days never did.

```bash
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" run --until 15:10          # trader-in/plan.json, seed 19
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" run --until 15:10 --write  # also trader-in/timemachine.json
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" run --symbol RELIANCE --date 2026-12-11 \
    --entry 1284.10 --stop 1276.35 --target 1299.60 --entry-time "9:40 AM" --until 15:10
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" chart --from
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" calibrate --symbols RELIANCE,M&M,TCS
py -3 "$HOME/.claude/skills/india-timemachine/timemachine.py" calibrate --index nifty50 --write
```

Other flags: `--replays N`, `--seed N` (19), `--window N` (2 bars), `--offline FILE`, `--now` (IST).

## How it works

1. **The pool:** full NSE sessions before the plan's date, 75 five-minute bars
   from 9:15 to 15:30 IST. Yahoo's NSE feed often leaves a bar or two empty
   near 15:15-15:20, even for RELIANCE: a session missing at most 3 bars after
   its first one keeps them as flat bars at the close before (no move, no
   volume), and the output says how many it filled. More gaps than that and
   the session is left out.
2. **One replay:** from the entry, for each bar left in the day, draw a past
   bar from the same time of day (plus or minus 2 bars), scaled to the current
   price. Stop first, then target; a bar touching both counts as the stop.
3. **10,000 replays:** target first, stop first, neither (still open at
   `--until`), green. R is +target R at the target, -1 at the stop, otherwise
   the distance at `--until` over the risk. A gap through the stop counts as
   -1R here; a real fill can be worse.
4. **History:** the plan's rule on every one of those past sessions.
5. **The verdict:** break-even for a target of R is 1 in (1 + R) of the
   replays that hit a side. Within 5 points: coin flip / close to break-even;
   5 to 15: leans; 15 or more: strongly.

Always pass `--until` with the plan's flat-by (15:10), so "neither" means
still open when you would get out. The plan needs an entry time: a plan made
before the open has none, so replay it on yesterday's date with
`--entry-time "9:35 AM"` as a clearly labelled preview.

## Does it work? `calibrate`

Walk-forward: on every past session where the opening-range breakout fired,
it forecasts from ONLY the sessions before that day, then checks what really
happened. It prints the Brier score against the plain past hit rate (the
number to beat), a reliability table (forecast odds vs how often it happened)
and how often each verdict was right. Tell the user these numbers before they
lean on a verdict.

First run, 2026-12-12, RELIANCE + M&M + TCS, 72 breakouts: the forecasts put
target-first at 12% on average and it happened 18% of the time; the Brier score
was 6% WORSE than the plain past hit rate; "toward the stop" verdicts were right
67% of the time when a side was hit. Small sample: run it on an index.

## Steps

1. Make sure `trader-in/plan.json` is today's plan from `/india-exit`.
2. `timemachine.py run --until 15:10 --write`.
3. Tell the user, in order: the four odds, the median and 5-95 range at the
   flat-by time, the average R, the history line, then the verdict and any
   line under it exactly as printed. Say the seed and the filled-bar note.
4. A coin flip is a coin flip: say so plainly. If history and replays disagree, say that too.
5. Say once that this is built from the last 60 days and is not a prediction.
6. If the user still wants the trade, hand off to `/india-budget`.

## Example (replay of Fri 2026-12-11, RELIANCE, seed 19)

```
10,000 replays of the rest of the session, 9:40 AM to 3:10 PM (66 five-minute bars), seed 19.
  target first   18.2 %
  stop first     61.5 %
  neither        20.3 %   still open at 3:10 PM
History: the same rule on each of those 58 real sessions fired 34 times: 9 target, 18 stop, 7 neither.
Leans toward the stop: at 2R the target has to come first in 33 % of the replays that hit one side; it did in 23 %.
```

## Rules

- Every number comes from the run; never round a coin flip into an edge.
- Repeat the verdict line as printed. Always say the seed.
- One plan per run. Never a P&L or a profit.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
