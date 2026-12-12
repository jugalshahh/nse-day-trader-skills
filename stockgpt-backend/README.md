# StockGPT backend patch: stored NSE data

An optional patch for the [StockGPT](https://stock-gpt-six.vercel.app/) FastAPI backend.
It gives the skills history that NSE's short RSS windows and Yahoo's ~5 quarters cannot.
Without it, the skills fall back to the live feeds.

- `0001-exchange-data.patch`: the whole change as one commit. Apply it with `git am` in the StockGPT repo.
- `files/`: the new files on their own (`exchange_feed.py`, `routers/exchange.py`, `test_exchange_feed.py`), for reading.

## What it adds

**Collector:** a background loop that polls NSE's public RSS feeds (announcements, corporate actions, results notices, insider trading). It runs every 2 minutes on weekdays from 07:00 to 23:00 IST, and every 15 minutes otherwise.
- Every item is stored once.
- Insider XBRL filings are parsed into rows, and announcement XBRLs give the NSE symbol.
- `EXCHANGE_POLL_SECONDS` changes the interval; `DISABLE_EXCHANGE_FEED=1` turns it off.

**Tables:**
- `exchange_filing`
- `insider_trade`
- `quarter_result`: every quarter seen. EPS is reported, or approximated as net profit ÷ shares outstanding and marked `approx`. Imported numbers win.

| Endpoint | Gives |
|---|---|
| `GET /api/filings/latest`, `/api/filings/{symbol}?days=&category=` | stored NSE filings |
| `GET /api/insider/latest?days=&symbol=&promoters=` | stored SEBI PIT insider trades |
| `GET /api/fundamentals/{symbol}/quarters` | quarterly history with EPS and its basis |
| `GET /api/market/band/{symbol}` | price band, circuit limits, GSM stage, tick (NSE `sec_list.csv` + official bhavcopy close) |
| `GET /api/market/tick/{symbol}?month=` | NSE's monthly tick (circular NSE/CMTR/67133) |
| `GET /api/market/bhavcopy/{symbol}?date=` | NSE's official OHLC for a day |
| `GET /api/exchange/status` | collector health |
| `POST /api/admin/exchange/sync` | run the collector now |
| `POST /api/admin/import/insider`, `/announcements`, `/quarters` | CSV imports, body `text/csv` |

The admin endpoints need the `X-Admin-Token` header to equal the server's `ADMIN_TOKEN` environment variable.

**Quarters template:**

```csv
symbol,period_end,revenue_cr,operating_profit_cr,net_profit_cr,eps,ebitda_cr,source
TCS,2024-09-30,64259,15465,11909,32.92,,import: results filing
```

## Deploying

- Set `ADMIN_TOKEN` to a long random value, kept in the host's secrets.
- Set `DATABASE_URL` to a Postgres database so history survives restarts. The SQLite default is wiped on free hosts.
- Collected history starts from deployment. Older history comes from the CSV imports.

**Tests:** `python -m unittest test_exchange_feed` runs 11 offline tests.
