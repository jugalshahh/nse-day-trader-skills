# What was tested, and the numbers

All tests below ran on 2026-12-12 against live data, replaying Friday 2026-12-11. No order was placed in any of them.
These are checks that the tools compute the right thing. None of them shows that a strategy makes money.

## Full-market scan

`scan.py daily` over the whole universe:
- **Fetched:** 2,428 of 2,428 charts, **0 failures**, 91 seconds.
- **Filtered:** 765 passed the liquidity filter (₹50+, 2,00,000+ shares); 752 had 30+ days of history.
- **Matched:** 170 a setup: 75 twenty-day breakouts, 41 bull flags, 47 reclaimed the 20-day average, 14 oversold, 4 oversold bounces.

`--index nifty200`: 200 symbols in 7 seconds, 41 matches.
`orb --index nifty50` at 10:00: 48 of 50 charts usable, 25 broke their opening range (it was an up day).

## The trade chain, replayed

BHARTIARTL, 2026-12-11:

| Step | Result |
|---|---|
| entry | triggered 9:35 at ₹2,006.70 (range high ₹1,996.60); fits NSE's official range (₹1,980.70–₹2,028.10) |
| exit | stop ₹1,989.10 (midpoint ₹1,989.15 rounded down to the ₹0.10 tick), target ₹2,041.90 (2R) |
| tick | ₹0.10 from the official 30 Nov close ₹2,146.30 (bhavcopy) |
| timemachine | target first 6.4 %, stop first 41.4 %: "Strongly toward the stop" |
| budget | 25 shares, ₹50,167.50; max loss ₹440 + ₹53.04 charges = ₹493.04 (limit ₹500) |
| risk | PASS |
| broker | READY ticket with the exact `stockgpt_place_order` JSON |
| alerts | stop, target and flat-by 15:10 added |

The same chain ran on RELIANCE, with a 9:40 trigger at ₹1,284.10, 54 shares and a max loss of ₹492.88, and on M&M.

## Ticks, circuits, surveillance

**December 2026 ticks** (official 30 Nov closes): YESBANK ₹0.01, ITC ₹0.05, RELIANCE / TCS / M&M ₹0.10, BAJAJ-AUTO ₹1.00, MRF / PAGEIND ₹5.00.
Band edges tested: 249.99, 250, 1000, 1000.01, 5000, 5000.5, 10000, 10000.5, 20000, 20000.5.

**Risk check:**

| Case | Result |
|---|---|
| RELIANCE stop of ₹1,276.35 on a ₹0.10 grid | BLOCK (tick) |
| NAZARA target ₹460 over its ₹452.20 upper circuit (20 % band) | BLOCK |
| NAZARA normal plan | PASS |
| BLUECHIP (GSM stage I, 2 % band) | BLOCK |
| RELIANCE (F&O, no fixed band) | PASS |

## Charges

Checked by hand against StockGPT's `taxes.py` (Zerodha's formula).
55 RELIANCE MIS at ₹1,284.10 → ₹1,276.35: ₹72.14 round trip.

## Time machine calibration (walk-forward)

`timemachine.py calibrate --index nifty50` covered **1,149 breakouts**: opening-range breakout, midpoint stop, 2R target, flat by 15:10. Each was forecast from earlier sessions only.

**Outcomes and Brier score:**
- What happened: target first 219, stop first 526, neither 404.
- Forecast vs actual: target first 16.9 % forecast vs 19.1 % actual; stop first 49.7 % vs 45.8 %.
- Brier (target first): **0.153**, against 0.162 for the plain past hit rate. Lower is better, so the time machine is about **6 % better**.

**Reliability:**

| forecast | trades | average forecast | happened |
|---|---|---|---|
| 0–10 % | 404 | 4.2 % | 11.4 % |
| 10–20 % | 275 | 14.9 % | 16.4 % |
| 20–30 % | 288 | 24.9 % | 27.4 % |
| 30–45 % | 180 | 35.1 % | 26.7 % |

**Verdicts:**
- "Toward the stop": 790 calls; right **71 %** of the 442 that hit a side.
- "Toward the target": 59 calls; right only **24 %** of the 55 that hit a side. **Do not trust these.**
- Coin flip: 296.

**The rule itself:** **+0.06 R a trade before charges**, roughly break-even.

**Reading:** low forecasts are too pessimistic and high forecasts too optimistic, which means the simulation's spread is too narrow. Yahoo keeps 60 days of 5-minute bars, so each symbol contributes about 40 sessions.

## Other checks

- **Entry against official prices:** the opening ranges and triggers for RELIANCE and M&M on 11 Dec, and INFY on 10 Dec, all fit NSE's official day ranges.
- **Insider parsing:** HCLTECH's April 2026 filing parsed correctly, including the flag for its contradiction (type "Buy", mode "Market Sale").
- **StockGPT MCP server:** initialize, tools/list (6 tools) and market_status all work.
- **Backend patch:** 11 offline unit tests pass. A live run stored 22 filings and 27 insider trades and served bands, ticks and approximate-EPS quarters.
