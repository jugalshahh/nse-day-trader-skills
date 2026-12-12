# Setup

## 1. Install the skills

```powershell
git clone https://github.com/jugalshahh/nse-day-trader-skills.git
Copy-Item -Recurse nse-day-trader-skills\skills\india-* $HOME\.claude\skills\
```

On macOS or Linux: `cp -r nse-day-trader-skills/skills/india-* ~/.claude/skills/`.

- **Python:** Python 3, standard library only.
- **Windows:** use `py -3`. Some bundled Pythons (MSYS2) cannot verify TLS certificates.
- **Where to run them:** from your project folder. Every skill reads and writes `trader-in/` there.

## 2. Your rules, in rupees (`trader-in/config.json`)

Start from [`skills/india-budget/config.example.json`](../skills/india-budget/config.example.json) and save it as `trader-in/config.json`. The example values are examples, not advice.

1. **`budget`**: the money this is for. Only money you can afford to lose.
2. **`max_loss_per_trade_inr`**: the most one trade may lose at the stop, charges included. A common rule of thumb is 0.5–1 % of the budget.
3. **`max_daily_loss_inr`**: stop trading for the day after this. Often 2–3 times the per-trade loss.
4. **`max_trades_per_day`** (3), **`min_reward_risk`** (1.0), **`require_stop`** (true).
5. **Times, IST:**
   - `no_entries_before` "09:30": the opening range has to finish first.
   - `no_entries_after` "15:00".
   - `flat_by` "15:10": before StockGPT's 15:20 MIS square-off.
6. **`product`**: "MIS" (intraday) or "CNC" (delivery).
7. **`tick_size`**: "auto" (NSE's monthly tick per stock), or a number to force one.
8. **Safety settings:**
   - Keep `"paper": true`.
   - Keep `allow_margin`, `allow_short` and `allow_options` false. MIS leverage multiplies losses.
9. Run `/india-budget` on a plan and check that the share count makes sense.

`/india-budget` can also walk you through these questions in plain words.

## 3. Connect the StockGPT paper broker (india-broker)

1. **Set your login in your own terminal, never in a chat:**
   ```powershell
   setx STOCKGPT_USERNAME "your-username"
   setx STOCKGPT_PASSWORD "your-password"
   ```
   Or set `STOCKGPT_TOKEN` instead of the username and password.
2. **Register the MCP server.** Copy the `stockgpt-in` block from [`stockgpt_mcp.example.json`](../skills/india-broker/stockgpt_mcp.example.json) into `.mcp.json` (Claude Code) or `claude_desktop_config.json` (Claude Desktop). Fix the two paths, then restart.
3. **Set order tools to "Needs approval".** Put `stockgpt_place_order` and `stockgpt_cancel_order` under `"ask"` in `.claude/settings.json`. Never put them under "allow", and never click "Always allow".
4. **Check the account:** call `stockgpt_account` (read only) to confirm it is the account you expect.

Other options:
- `STOCKGPT_API_URL`: points the read-only skills at another StockGPT server, such as a local `http://127.0.0.1:8000`.
- `STOCKGPT_ADMIN_TOKEN`: only for `insider.py import --upload`. It is the backend's `ADMIN_TOKEN`; keep it in your terminal.

## 4. Optional: the StockGPT backend patch

The [`stockgpt-backend/`](../stockgpt-backend/) patch adds a background collector and new endpoints for stored filings, insider trades, quarterly history, price bands and ticks.
Without it, news, insider and analyst fall back to the live NSE feeds and StockGPT's existing endpoints.

## 5. Holidays

The 2026 NSE trading holidays are built in. NSE had not published 2027 when this was written.
When it does, add the dates to `trader-in/nse_holidays.json`:

```json
{"2027-01-26": "Republic Day"}
```
