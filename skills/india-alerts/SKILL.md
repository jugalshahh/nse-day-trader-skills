---
name: india-alerts
description: >-
  Price Alerts and the NSE clock. Turns the trade plan into three alerts in
  one go (the stop, the target and "flat by close" at 15:10 IST), plus
  above / below / stop / target levels, percent moves from the previous
  close, any time of day, and the NSE opening bell, each ringing once. Knows
  NSE hours (9:15 to 15:30 IST) and the 2026 NSE holidays, fetches delayed
  quotes from Yahoo (SYMBOL.NS) or StockGPT's own quote, and writes
  trader-in/prices.json for sizing and the risk check. Use when the user says
  "alert me when RELIANCE hits", "watch my stop", "remind me to close by
  3:10", "is NSE open", "when does the Indian market open", "get me a price
  for TCS", or right after /india-exit writes a plan.
argument-hint: "[clock | quote | check | add | list | reset]"
---

# india-alerts

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

```bash
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" clock                    # is NSE open, next open
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" quote RELIANCE M&M        # delayed quotes (Yahoo)
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" quote RELIANCE --source stockgpt --write
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" add --from-plan          # stop, target, flat-by 15:10
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" add --symbol TCS --above 3500
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" check                    # ring what hit
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" list
py -3 "$HOME/.claude/skills/india-alerts/alerts.py" reset RULE_ID
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader-in/alerts.json` | the rules |
| `trader-in/plan.json` | for `add --from-plan` |
| `trader-in/prices.json` | written by `quote --write` and `check`: read by india-budget and india-risk |
| `trader-in/state/alerts.json` | what has rung (each alert rings once) |

## Quotes

- **yahoo** (default): `query2.finance.yahoo.com/v8/finance/chart/RELIANCE.NS`,
  free, delayed, unofficial.
- **stockgpt**: your StockGPT API's `/api/market/quote/RELIANCE`
  (`STOCKGPT_API_URL` to point elsewhere). A price StockGPT marks as
  simulated (market closed or no feed) is refused: alerts ring on real
  prices only.

Quotes are for alerts, never for timing an order. StockGPT's fill is the real price.

## The clock

IST, 9:15 to 15:30, Monday to Friday, closed on the 2026 NSE trading holidays
(Republic Day, Holi, Ram Navami, Mahavir Jayanti, Good Friday, Ambedkar
Jayanti, Maharashtra Day, Bakri Eid, Moharram, Ganesh Chaturthi, Gandhi
Jayanti, Dussehra, Diwali Balipratipada, Guru Nanak Jayanti, Christmas, and
the Jan 15 Maharashtra municipal election). NSE had not published 2027 on
2026-12-12: add it to `trader-in/nse_holidays.json` when it does, until then
2027 weekdays show as open with a warning. Muhurat trading is not modelled.

## Steps

1. After `/india-exit`: `alerts.py add --from-plan`. Read back the three rules.
2. While the trade is open: `alerts.py check` every few minutes
   (`/loop 5m` or a scheduled task). Say what rang, in plain words.
3. At the flat-by alert, hand off to `/india-broker` to flatten (the user says yes).
4. The broker's bracket orders do the actual stopping. An alert is a reminder.

## Safety

- Education and tooling, not financial advice.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- Nothing in this pack places an order except india-broker, and only when all three hold: india-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card for `stockgpt_place_order` (set to "Needs approval").
- Never places an order from an alert or a scheduled task: nobody is there to say yes.
