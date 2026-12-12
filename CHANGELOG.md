# Changelog

## 1.1.0 (2026-12-12)

**Scanner**
- `--index nifty50|nifty100|nifty200|nifty500|niftymidcap150|niftybank` from NSE's index files.

**Ticks**
- NSE's price-based tick table (circular NSE/CMTR/67133), set monthly from the official month-end close (bhavcopy).
- Exit rounds to it; risk blocks off-grid prices.

**Risk**
- Circuit check from NSE's `sec_list.csv` plus the official close.
- GSM surveillance and trade-for-trade series blocks.

**Entry**
- StockGPT quote cross-check while the market is open.
- NSE official day-range check in replays.

**Time machine**
- `calibrate`: walk-forward test of whether the odds come true.

**News, analyst, insider**
- News: StockGPT stored NSE filings as a source; timeouts no longer crash a run.
- Analyst: stored quarters (history grows past Yahoo's five), an EPS column, `~` for approximate EPS.
- Insider: StockGPT's stored insider trades first; `import` for NSE website CSVs, with `--upload`.

**Backend**
- StockGPT backend patch: an NSE filings collector, insider trades, quarterly history, band/tick/bhavcopy endpoints, and admin CSV imports.

## 1.0.0 (2026-12-12)

- First port of the 11 US day-trader skills to the NSE.
- India market basics: IST, NSE holidays, 75-bar sessions, ₹, `_inr` keys, `trader-in/`.
- Data sources: NSE's universe, StockGPT news, quotes and fundamentals, NSE announcements, SEBI insider XBRL filings.
- Trading rules: Indian charges in every max loss, flat by 15:10.
- Broker: StockGPT paper broker with an MCP server.
- Yahoo fixes: `&` escaping, the null spark close, null 5-minute bars.
