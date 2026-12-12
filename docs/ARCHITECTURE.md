# How the port is built

Most `india-*` scripts are **generated** from the US pack, so the two stay in step and fixes on either side carry across.

```
skills/india-common/
  port.py      copies each trader-* script into its india-* folder and transforms it:
               NSE calendar and holidays, IST, OPEN/CLOSE times, .NS symbols, ₹, _inr keys,
               trader/ -> trader-in/, honest User-Agent, plus per-script patches
               (universe, ticks, charges, circuit checks, StockGPT sources, bar filling, ...)
  extras.py    later patches, applied after port.py's, that insert code kept in snippets/
  snippets/    plain Python inserted into the generated scripts:
               index_src.py      NSE index lists for --index
               nse_official.py   sec_list + bhavcopy: official closes, bands, circuit and GSM check
               entry_cross.py    StockGPT quote and NSE official-range checks for entries
               calibrate_src.py  the time machine's walk-forward calibration
               news_stored.py    StockGPT stored-filings source for news
```

**Rebuilding** needs the US `trader-*` skills installed next to the india ones:

```powershell
cd $HOME\.claude\skills\india-common
py -3 port.py
```

Edit `port.py`, `extras.py` or `snippets/`, never the generated files: a rebuild overwrites them.

**Written by hand, not generated:** `india-analyst/results.py`, `india-insider/insider.py` and every `SKILL.md`.

## Generated scripts

| Script | From |
|---|---|
| india-scanner/scan.py | trader-scanner/scan.py |
| india-entry/entry.py | trader-entry/entry.py |
| india-exit/exit.py | trader-exit/exit.py |
| india-timemachine/timemachine.py | trader-timemachine/timemachine.py |
| india-budget/size.py | trader-budget/size.py |
| india-risk/check.py | trader-risk/check.py |
| india-alerts/alerts.py | trader-alerts/alerts.py |
| india-news/news.py | trader-news/news.py |
| india-broker/ticket.py, stockgpt_mcp.py | trader-broker/ |

## The `trader-in/` folder (in your project, not in this repo)

| File | Written by | Read by |
|---|---|---|
| config.json | you | everything |
| universe.txt, index_*.txt | scanner | scanner, news, calibrate |
| watchlist.json | scanner | news, entry |
| entry.json | entry | exit |
| plan.json | exit | timemachine, budget, alerts, risk |
| timemachine.json, calibration*.json | timemachine | you |
| orders.json | budget, broker flatten | risk, broker |
| prices.json | alerts | budget, risk |
| alerts.json | alerts | alerts |
| portfolio.json | you / broker | risk, news, insider |
| nse_holidays.json | you | every clock |
| state/ | each skill | its own: risk verdicts, broker log, seen news and filings, ticks, NSE file cache |
