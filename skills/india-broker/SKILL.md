---
name: india-broker
description: >-
  Order Executor for NSE stocks on StockGPT (stock-gpt-six.vercel.app), the
  user's own paper-trading platform, never without their yes. Shows each order
  as a plain ticket (a bracket shows its SL-M stop-loss, limit take-profit,
  MIS or CNC, and the max loss at the stop including charges) plus the exact
  JSON for stockgpt_place_order, records the user's yes word for word, then
  Claude's own Allow once / Deny card asks again. Builds the sell ticket that
  closes a day trade by 15:10 IST (before StockGPT's 15:20 MIS square-off),
  records fills, and logs each trade's max loss so india-risk can hold the
  daily limit. Covers connecting StockGPT's MCP server (login in environment
  variables, never in chat) and setting its order tools to "Needs approval".
  Use when the user says "place the order", "buy it", "execute on StockGPT",
  "close my position", "flatten", "square off", "get me out", "connect
  StockGPT", "paper trade NSE", or after /india-risk passes.
argument-hint: "[order number]"
---

# india-broker

> **Python:** the commands below use `py -3` (Windows). On macOS or Linux, run them with `python3` instead. Standard library only, nothing to install.

The last step, and the only one that can place an order. Paper money on
StockGPT, and even then three gates, every time:

1. `/india-risk` passed that exact order today (matched by fingerprint),
2. the user typed an explicit yes for that one order in the chat
   (`ticket.py approve` records it word for word),
3. the user clicked **Allow once** on Claude's own card for
   `stockgpt_place_order`, which is set to "Needs approval".

```bash
py -3 "$HOME/.claude/skills/india-broker/ticket.py" show
py -3 "$HOME/.claude/skills/india-broker/ticket.py" approve --index 1 --reply "<the user's reply, word for word>"
py -3 "$HOME/.claude/skills/india-broker/ticket.py" result --index 1 --status placed --broker-id ID --filled-qty 54 --filled-price 1284.10
py -3 "$HOME/.claude/skills/india-broker/ticket.py" fill --symbol RELIANCE --side sell --qty 54 --price 1276.30
py -3 "$HOME/.claude/skills/india-broker/ticket.py" flatten --symbol RELIANCE --qty 54
py -3 "$HOME/.claude/skills/india-broker/ticket.py" log
```

Everything is in `trader-in/`: `orders.json`, `state/broker.json` (the log and
the recorded yes), `state/stockgpt_sent.json`, `portfolio.json`.

## Setup, once

`stockgpt_mcp.py` in this folder is a small MCP server (standard library) for
the StockGPT API (`https://jns-qwerty567-stockgpt-api.hf.space`, or
`http://127.0.0.1:8000` when the backend runs locally). It is the India copy
of trader-broker's server: same six tools, but it reads the yes from
`trader-in/`.

| tool | what | permission |
| --- | --- | --- |
| `stockgpt_market_status` | is NSE open (IST) | Always allow is fine |
| `stockgpt_quote` | last price, previous close, day range | Always allow is fine |
| `stockgpt_account` | cash, positions, P&L | Always allow is fine |
| `stockgpt_orders` | orders and bracket legs | Always allow is fine |
| `stockgpt_place_order` | places ONE paper order | **Needs approval**, never Always allow |
| `stockgpt_cancel_order` | cancels a pending order (a bracket leg too) | **Needs approval** |

`stockgpt_place_order` itself refuses outside 09:15 to 15:30 IST (StockGPT
would quietly turn it into an after-market order filling at the next open, a
different trade) and refuses any order without a yes recorded today in
`trader-in/state/broker.json` that matches it exactly.

1. In `trader-in/config.json`: `"broker": "stockgpt"`, `"product": "MIS"`
   (intraday, default) or `"CNC"` (delivery), `"paper": true`.
2. The user puts their StockGPT login in their own environment, typed in their
   own terminal, never in the chat: `setx STOCKGPT_USERNAME "..."` and
   `setx STOCKGPT_PASSWORD "..."` (or a token in `STOCKGPT_TOKEN`). Never ask
   for, read back or repeat them.
3. Register the server: the `stockgpt-in` block in `stockgpt_mcp.example.json`
   here (Claude Code: `.mcp.json` or `claude mcp add`; Claude Desktop:
   `claude_desktop_config.json`). Restart, then check with `stockgpt_account`
   (read only) that it is the right account.
4. Permissions: set `stockgpt_place_order` and `stockgpt_cancel_order` to
   Needs approval (Claude Code: `"permissions": {"ask": [...]}` in
   `.claude/settings.json`, never in `allow`).

**Brackets on StockGPT.** The ticket's stop and target become `trigger_price`
and `target_price` on a BUY. When the entry fills, StockGPT adds an SL-M
stop-loss leg (`bracket-sl`) and a limit take-profit leg (`bracket-target`);
when one fills, the other is cancelled. A sell with a stop or target would be
a short and is refused.

## Steps: the entry

1. `ticket.py show`. Only READY tickets go to the user; NOT READY or BLOCKED
   goes back to `/india-risk`.
2. Show ONE ticket and ask: "Place this order? Reply yes or no." One order per
   question. Never offer "yes to all".
3. `ticket.py approve --index N --reply "<reply word for word>"`. "Not
   recorded" means it was not an explicit yes for this order: ask again.
   Never turn a reply into a yes yourself.
4. Only after "Recorded your yes", call `stockgpt_place_order` with exactly
   the JSON the ticket printed. Claude's card appears: Allow once or Deny.
5. Record what happened: `ticket.py result --index N --status placed
   --broker-id <id> --filled-qty Q --filled-price P`, or `--status denied`, or
   `--status failed --note ...`. A failed order is not retried without a new
   check and a new yes.

## Steps: while it is open, and out by 15:10

- `stockgpt_orders` (status PENDING) shows the bracket legs, `stockgpt_account`
  the position. `/india-alerts` watches the stop, the target and 15:10.
- When a leg fills, record it with `ticket.py fill`.
- By `flat_by` (15:10 IST), anything still open gets closed:
  1. `stockgpt_account` for the shares held.
  2. `ticket.py flatten --symbol RELIANCE --qty 54` writes a market sell.
  3. `/india-risk` (an exit is never blocked by the day limits or the window).
  4. `ticket.py show`, then the user's yes for that one order.
  5. Cancel the open `bracket-sl` and `bracket-target` legs with
     `stockgpt_cancel_order` first (Needs approval), so they cannot fire after
     you are out; then `stockgpt_place_order` with the ticket, then `result`.
- If nothing is done, StockGPT squares MIS off at market from 15:20 with a
  ₹50 + GST fee, and refuses new MIS orders after 15:20.

## Example (replay of Fri 2026-12-11)

```
ORDER 1 of 1, PAPER account, StockGPT paper broker (NSE)
  BUY 54 RELIANCE, market, good for today
  stop-loss 1276.30
  take-profit 1299.70
  max loss about ₹492.88 if the stop fills at 1276.30 (it can fill worse in a fast market)
  READY: india-risk PASS, waiting for your yes
  Claude will call stockgpt_place_order with exactly:
    {"symbol": "RELIANCE", "order_type": "BUY", "quantity": 54, "product_type": "MIS",
     "category": "MARKET", "trigger_price": 1276.30, "target_price": 1299.7}
```

## What it never does

- Never places an order without all three gates, and never two orders on one yes.
- Never places orders from a scheduled or background task: nobody is there to say yes.
- Never asks for, reads, stores or repeats a password or token.
- Never switches `"paper"` to live, never turns on margin or F&O.
- Never promises a fill price: a market order and an SL-M fill at whatever the market gives.

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"paper": true` in `trader-in/config.json`).
- No F&O, margin (MIS leverage), short selling or leverage unless the config allows it and the user confirms.
