# US original vs India port, skill by skill

Changes common to every skill:

| | US pack (`trader-*`) | India pack (`india-*`) |
|---|---|---|
| Market | NYSE / Nasdaq | NSE (EQ series) |
| Clock | New York, with DST, 9:30–16:00 | IST (UTC+5:30, no DST), 9:15–15:30 |
| Holidays | NYSE 2026–2027 plus 1 p.m. early closes | NSE 2026 (16 weekday holidays); add more in `trader-in/nse_holidays.json`; no half days |
| Bars a session | 78 | 75 |
| Opening range | 9:30–9:45 | 9:15–9:30 (first trigger at 9:35) |
| Entry window / flat by | 09:45–15:30 / 15:55 | 09:30–15:00 / **15:10** (StockGPT squares off MIS at 15:20 with a ₹50 + GST fee) |
| Money | `$`, `_usd` config keys | `₹`, `_inr` config keys |
| Price grid | cents | NSE ticks by price band, fixed for the month |
| Costs | ignored | Indian charges counted in every max loss |
| Symbols | `AAPL`, `BRK-B` | `RELIANCE`, `M&M`, `BAJAJ-AUTO` (sent to Yahoo as `.NS`, URL-escaped) |
| Broker | Alpaca paper (official MCP) | StockGPT paper (MCP server included) |
| Data folder | `trader/` | `trader-in/` (both packs can live side by side) |
| HTTP identity | browser-like UA | honest UA: `india-trader-skill/1.0 (personal research script; NSE data)` |

---

## 1. india-scanner (from trader-scanner)

**Changed**
- **Universe:** Nasdaq Trader symbol files (5,910 US stocks) replaced by NSE's `EQUITY_L.csv`, keeping the EQ series (2,428). BE/BZ (trade-for-trade, no intraday) are left out.
- **Defaults:** liquidity floor ₹50 and 2,00,000 shares; opening range 9:15–9:30.
- **Symbols:** `&` is now escaped. Unescaped, `M&M` cut Yahoo's spark request short, so only 2 of 8 charts came back.

**Improved**
- **Yahoo gap filled:** Yahoo leaves the newest NSE daily close empty in spark; it is now filled from the chart meta, so Friday's close is in a Saturday scan.
- **New `--index`:** nifty50, nifty100, nifty200, nifty500, niftymidcap150 or niftybank, taken from NSE's own index files. The Nifty 200 scans in 7 seconds instead of 91.

## 2. india-news (from trader-news)

**Changed**
- **Sources:** the SEC EDGAR 8-K feed (no Indian equivalent that scripts may read) was replaced by:
  - StockGPT's Stock News Finder: Indian sources plus official NSE/BSE items, exact-company matches only.
  - NSE's corporate announcements RSS, matched by company name.
  - StockGPT's stored NSE filings (`/api/filings/{symbol}`).
- **Yahoo:** headlines now use region IN, with the symbol URL-escaped (unescaped, `M&M` returned Macy's news).
- **Tags:** India keywords added (SEBI, RBI, QIP, OFS, bonus, ASM/GSM, pledge, repo rate, FII, GIFT Nifty…).

**Improved**
- **Filings flagged:** NSE filings that move stocks are marked `!`: results, board meetings, resignations, credit ratings, pledges, insolvency, fraud or forensic audits, buybacks, bonuses, splits, rights issues, QIPs, acquisitions, penalties.
- **Timeouts:** a slow source (StockGPT waking up) is now a failed source, not a crash.

## 3. india-analyst (from trader-analyst)

**Changed** (new script, `results.py`)
- **Source:** SEC XBRL company facts (years of quarters, EPS) replaced by StockGPT's fundamentals (Yahoo's copy of company filings, in ₹ crore).
- **Quarters:** labelled by Indian fiscal year (Q1 = June … Q4 = March).
- **Year-on-year:** only against a real year-ago quarter. Gaps are named, never filled.

**Improved**
- **Stored quarters:** with the StockGPT backend patch, every quarter seen is kept, so history grows past Yahoo's five. Results-file imports fill the past and take priority over Yahoo.
- **EPS column:** shown even where Yahoo has none, as `~38.37` (net profit ÷ today's shares outstanding), clearly marked approximate.
- **Notes:** one-offs flagged (net profit above operating profit), and banks/NBFCs noted as different.

**Still weaker than the US:** fewer quarters out of the box; reported EPS needs an import.

## 4. india-insider (replaces trader-pelosi)

**Changed** (new script, `insider.py`)
- **Filings:** US Congress STOCK Act PDF reports replaced by SEBI PIT regulation 7(2) insider-trading disclosures (promoters, promoter group, directors, KMP, designated persons) from NSE's XBRL filings.

**Improved over the US version**
- **Exact numbers:** exact shares and ₹ value instead of a $50K–$100K range, with the average price worked out.
- **Holdings and lag:** holding before and after (shares and %), and days from trade to filing (about 2+2 trading days, against up to 45 in the US).
- **Contradictions flagged:** e.g. a filing that says "Buy" with mode "Market Sale".
- **More sources:** StockGPT's store first, then NSE's RSS, then `import` for the CSV you download from NSE's website, with `--upload` to store it in StockGPT.
- **Stale-feed warning:** said on every run.

## 5. india-entry (from trader-entry)

**Changed**
- **NSE session:** 9:15–9:30 opening range, IST, NSE holidays.
- **Symbols:** written bare (`.NS` stripped), and the chart symbol check fixed for NSE.

**Improved**
- **StockGPT check:** while the market is open, StockGPT's quote (where the paper order fills) is compared with Yahoo's last bar and flagged above 0.5%.
- **NSE check:** in replays, the trigger and the opening range must fit NSE's official high and low for that day (bhavcopy), or the signal is treated as bad data.

## 6. india-exit (from trader-exit)

**Changed**
- **Rounding:** prices round to NSE's tick grid instead of to the cent. The stop rounds down (away from the entry); the target rounds half up.
- **Flat by:** 15:10 IST.

**Improved**
- **Price-based ticks:** NSE's tick table (circular NSE/CMTR/67133), fixed for the month from the official close on the last trading day of the previous month. Read from NSE's bhavcopy, cached in `trader-in/state/ticks.json`, and printed with its basis.
  - Example: RELIANCE in December 2026 has a ₹0.10 tick (30 Nov close ₹1,383.40). The old ₹0.05 stop of ₹1,276.35 would have been rejected.

## 7. india-timemachine (from trader-timemachine)

**Changed**
- **Sessions:** 75 bars, 9:15–15:30, and the NSE symbol pattern.

**Improved**
- **Bar gaps:** Yahoo's NSE feed often leaves 1–3 bars empty near 15:15–15:20. Those are filled as flat bars (at most 3 a session, reported). Without this, only 4 of about 58 sessions were usable.
- **New `calibrate`:** a walk-forward test. Each past breakout is forecast from earlier sessions only, then compared with what happened, giving a Brier score against the plain past hit rate, a reliability table and the hit rate of each verdict. The US pack has no such test.

## 8. india-budget (from trader-budget)

**Changed**
- **Units:** ₹ and `_inr` keys; whole shares; StockGPT broker; MIS by default.

**Improved**
- **Charges counted:** round-trip charges come out of the max loss, and shares are trimmed until risk plus charges fit.
  - MIS: brokerage 0.03% or ₹20; STT 0.025% on the sell; stamp 0.003% on the buy.
  - CNC: STT 0.1% both sides; stamp 0.015%; DP ₹15.34 on the sell.
  - Both: NSE 0.00307%; SEBI ₹10 a crore; GST 18%.
  - Example: 64 shares became 54, which kept the loss at ₹492.88 instead of ₹584.

## 9. india-risk (from trader-risk)

**Changed**
- **Window and calendar:** IST entry window, NSE holidays.
- **Symbols and limits:** NSE symbol check; `_inr` limits.

**Improved**
- **Loss includes charges:** in the per-trade and daily limits.
- **Tick check:** a stop, target or limit off NSE's grid is a BLOCK.
- **Circuit check:** from NSE's `sec_list.csv` and the official close.
  - BLOCK: an entry within 1% of the upper circuit, or a target above it.
  - Warn: within 3%, narrow 2–5% bands, a stop below the lower circuit, an F&O stock 9%+ from its close.
- **Surveillance and series:** GSM stage I+ and the BE/BZ/BT trade-for-trade series are a BLOCK; GSM stage 0 is a warning.

## 10. india-alerts (from trader-alerts)

**Changed**
- **NSE clock:** NSE hours and holidays; flat-by alert at 15:10.
- **Quotes:** the Stooq source replaced by StockGPT's quote. A simulated StockGPT price is refused.

## 11. india-broker (from trader-broker)

**Changed**
- **Broker:** Alpaca replaced by the StockGPT paper broker, with its own stdlib MCP server (`stockgpt_mcp.py`, six tools).
- **Brackets:** a BUY carries `trigger_price` and `target_price`, which become an SL-M stop leg and a limit target leg.
- **Products:** MIS/CNC; flatten by 15:10 by cancelling the bracket legs first.

**Kept**
- **The three gates:** risk PASS by fingerprint, the word-for-word yes, and Allow once.
- **Order-time refusals:** the server refuses outside 09:15–15:30 IST (StockGPT would turn it into an after-market order) and any order without a matching recorded yes.
