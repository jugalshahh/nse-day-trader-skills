# Data sources

Every request sends an honest User-Agent and pauses between calls. Nothing logs in to, impersonates a browser on, or works around the bot protection of any site.

## NSE public archive files (`nsearchives.nseindia.com`)

| File | Used by | What it gives | Freshness |
|---|---|---|---|
| `content/equities/EQUITY_L.csv` | scanner | every listed equity and its series | daily |
| `content/indices/ind_<index>list.csv` | scanner `--index`, timemachine `calibrate --index` | index members (Nifty 50, 100, 200, 500, Midcap 150, Bank) | when NSE rebalances |
| `content/equities/sec_list.csv` | risk (circuit / GSM), backend `/api/market/band` | price band (2/5/10/20 %, "No Band" = F&O) and GSM stage | daily |
| `products/content/sec_bhavdata_full_DDMMYYYY.csv` (bhavcopy) | exit and risk (ticks, circuit base), entry (official day range), backend | official OHLC, close, delivery % | after each session |
| `content/RSS/Online_announcements.xml` | news, backend collector | newest corporate announcements across the exchange (links to REG30 XBRL with the symbol) | live, but only the last few items |
| `content/RSS/Corporate_action.xml` | backend collector, news (stored) | dividends, splits, bonuses with ex-dates | live, last few items |
| `content/RSS/Financial_Results.xml` | backend collector | results filing notices | irregular (last item 3 Nov 2026 when checked) |
| `content/RSS/Insider_Trading.xml` + `corporate/xbrl/IT_*.xml` | insider, backend collector | SEBI PIT disclosures; each XBRL has every transaction | **stale: newest item 2 May 2026 when checked** |
| `content/circulars/CMTR67133.pdf` | the tick table in exit / risk | price-based tick sizes | reference |

## Yahoo Finance (free, unofficial, can lag)

| Endpoint | Used by | Notes |
|---|---|---|
| `v8/finance/chart/SYMBOL.NS` | entry, exit, timemachine, alerts, scanner stage 2 | 1m/5m bars; NSE 5m bars often have 1–3 empty bars near 15:15–15:20 |
| `v7/finance/spark` | scanner | 20 symbols a request; the newest NSE daily close is null in spark (taken from meta) |
| headline RSS (`region=IN`) | news | thin for Indian names |

## StockGPT API (the user's own backend)

| Endpoint | Used by | Notes |
|---|---|---|
| `/api/news/stock-search?symbol=` | news | Indian news plus official NSE/BSE items, exact-company matches |
| `/api/fundamentals/{symbol}` | analyst | Yahoo's copy of company filings, about 5 quarters, ₹ crore |
| `/api/earnings/upcoming` | analyst | results dates from NSE board-meeting intimations |
| `/api/market/quote/{symbol}` | alerts, entry cross-check | Yahoo underneath; `is_simulated` when there's no live feed |
| `/api/filings/{symbol}`, `/api/insider/latest`, `/api/fundamentals/{symbol}/quarters`, `/api/market/band/{symbol}`, `/api/market/tick/{symbol}` | news, insider, analyst | from the [backend patch](../stockgpt-backend/): collected and stored NSE data |
| account, orders and place-order endpoints | broker (MCP) | paper trading only |

## You, through your browser

NSE's Corporate filings pages (insider trading, announcements) need a browser session, so scripts don't read them.
Download the CSV there and import it with `insider.py import FILE`, or through the backend's admin import endpoints.

## Not used, and why

| Source | Why not |
|---|---|
| `www.nseindia.com/api/*` | needs browser cookies; getting around that would be circumventing NSE's bot protection |
| `api.bseindia.com` | returns HTTP 403 to scripts |
| SEC EDGAR | US-only |
| Stooq | poor NSE coverage; replaced by StockGPT's quote |
| ASM / ESM lists | published as circular PDFs, not a file a script can read reliably |
