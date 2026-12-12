# NSE Day Trader Skills

**11 Claude Code skills for day trading Indian stocks on the NSE**: [The Day Trader skill](https://github.com/Jakeschincariol/day-trader-skill) by Jake Schincariol, fine-tuned for Indian markets and extended.
They cover IST hours and NSE holidays, prices in ₹, NSE's price-based tick sizes, circuit limits and GSM surveillance, and Indian brokerage, STT, stamp duty and GST.
They also add SEBI insider-trading disclosures and a paper broker (StockGPT) that trades NSE stocks with MIS brackets.

> **Education and tooling, not financial advice.** Paper trading by default. Most people who day trade lose money, and these tools do not change that.
> Nothing in this pack places an order unless three things hold: the risk check passed that exact order, you typed an explicit yes for it, and you clicked **Allow once** on Claude's own permission card.

---

> 🚧 **Work in progress.** 8 of the 11 skills are fully working for paper trading. Three still need development: **india-analyst**, **india-insider** and **india-timemachine**, mainly because of data limits. See [Work in progress](#-work-in-progress) below.

## The 11 skills

| # | Skill | Replaces (US) | What it does | Status |
|---|---|---|---|---|
| 1 | [`india-scanner`](skills/india-scanner/SKILL.md) | trader-scanner | Builds the NSE universe from NSE's `EQUITY_L.csv` (2,428 EQ stocks), runs daily setups and 9:15–9:30 opening-range breakouts; `--index nifty50/nifty200/...` | ✅ working |
| 2 | [`india-news`](skills/india-news/SKILL.md) | trader-news | StockGPT news finder + NSE corporate announcements + stored NSE filings + Yahoo, new-only, tagged, `!` on filings that move stocks | ✅ working |
| 3 | [`india-analyst`](skills/india-analyst/SKILL.md) | trader-analyst | Quarterly results in ₹ crore by Indian fiscal quarter (Q2 FY27…), YoY, margins, TTM, EPS, next results date | 🚧 [in development](#-work-in-progress) |
| 4 | [`india-insider`](skills/india-insider/SKILL.md) | trader-pelosi | SEBI PIT insider trades (promoters, directors, KMP) from NSE's XBRL filings, with exact ₹ amounts, holding before/after, filing lag | 🚧 [in development](#-work-in-progress) |
| 5 | [`india-entry`](skills/india-entry/SKILL.md) | trader-entry | Times the entry: first 5-minute bar to close above the opening range, checked against StockGPT's quote and NSE's official day range | ✅ working |
| 6 | [`india-exit`](skills/india-exit/SKILL.md) | trader-exit | Stop and target before the entry, on NSE's monthly tick grid, flat by 15:10 IST (before the 15:20 MIS square-off) | ✅ working |
| 7 | [`india-timemachine`](skills/india-timemachine/SKILL.md) | trader-timemachine | 10,000 replays from the stock's own 75-bar sessions plus history; `calibrate` tests whether its odds come true | 🚧 [in development](#-work-in-progress) |
| 8 | [`india-budget`](skills/india-budget/SKILL.md) | trader-budget | Sizes the trade so loss at the stop **plus round-trip Indian charges** fits your ₹ max loss | ✅ working |
| 9 | [`india-risk`](skills/india-risk/SKILL.md) | trader-risk | PASS/BLOCK gate: stop, ₹ limits with charges, IST window, NSE holidays, tick grid, circuit limits, GSM, T2T series | ✅ working |
| 10 | [`india-alerts`](skills/india-alerts/SKILL.md) | trader-alerts | NSE clock and holidays, stop/target/flat-by alerts, quotes from Yahoo or StockGPT | ✅ working |
| 11 | [`india-broker`](skills/india-broker/SKILL.md) | trader-broker | Order tickets for the StockGPT paper broker (MIS/CNC, SL-M + target brackets), word-for-word yes, MCP server included | ✅ working |

Plus [`india-common`](skills/india-common/): the build (`port.py`, `extras.py`, `snippets/`) that generates most of the scripts from the US pack.

**A day's flow:**
`/india-scanner` → `/india-news` → `/india-entry` → `/india-exit` → `/india-timemachine` → `/india-budget` → `/india-risk` → `/india-broker` (your yes) → `/india-alerts`.
`/india-analyst` and `/india-insider` can run at any time.

## Documentation

| Doc | What's in it |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | Install on Windows, macOS or Linux, first run, a trading day, updating, troubleshooting |
| [docs/SETUP.md](docs/SETUP.md) | Install, your ₹ limits step by step, connecting StockGPT, permissions |
| [docs/COMPARISON.md](docs/COMPARISON.md) | Every skill: what changed against the US original, and what was improved |
| [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) | Where each skill gets its data, how fresh it is, and what is not used and why |
| [docs/VALIDATION.md](docs/VALIDATION.md) | What was tested and the numbers: full-market scan, replays, charges, Nifty 50 calibration |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the port works, the `trader-in/` files, how to rebuild |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | What is not done yet, plainly |
| [CHANGELOG.md](CHANGELOG.md) | Version history |
| [stockgpt-backend/](stockgpt-backend/) | The StockGPT backend patch that stores NSE filings, insider trades, quarters, bands and ticks |

## Install on your own computer

**Step-by-step guide:** [docs/INSTALL.md](docs/INSTALL.md) (Windows, macOS and Linux, about 10 minutes).

**Short version:**

1. **Install:** Claude Code and Python 3. No `pip install`, no API keys.
2. **Download** the skills:
   ```powershell
   git clone https://github.com/jugalshahh/nse-day-trader-skills.git
   ```
3. **Copy them** into Claude's skills folder.

   Windows (PowerShell):
   ```powershell
   New-Item -ItemType Directory -Force "$HOME\.claude\skills" | Out-Null
   Copy-Item -Recurse -Force nse-day-trader-skills\skills\india-* "$HOME\.claude\skills\"
   ```

   macOS / Linux:
   ```bash
   mkdir -p ~/.claude/skills && cp -r nse-day-trader-skills/skills/india-* ~/.claude/skills/
   ```
4. **Open Claude Code in a folder for your trading**, for example `mkdir my-trading`, `cd my-trading`, then `claude`. Type `/india` and the 11 skills appear.
5. **Try it:**
   ```
   /india-scanner universe
   /india-scanner daily --index nifty50
   /india-budget set my rules
   ```
6. **Optional:** connect the StockGPT paper broker for orders; see [INSTALL.md, Step 6](docs/INSTALL.md#step-6-optional-connect-the-stockgpt-paper-broker).

Your settings, watchlist and plans live in `trader-in/` inside that folder.

## 🚧 Work in progress

This project is **still under development**. Every skill runs, but these three are not where they should be yet:

### india-analyst: short results history, approximate EPS
- Out of the box it sees only **about 5 quarters** (what Yahoo Finance gives through StockGPT), not the 8+ the US version reads from SEC EDGAR. Year-on-year growth is often missing for the older quarters.
- **EPS is usually approximate** (shown as `~38.37`): net profit ÷ today's shares outstanding. A buyback, bonus or split since then makes it wrong. India has no free, script-readable equivalent of the SEC's XBRL API.
- **Being worked on:** the [StockGPT backend patch](stockgpt-backend/) keeps every quarter it sees, so history grows by one quarter each results season. Reported results can be imported from results filings. Not deployed yet.

### india-insider: no live insider-trading feed
- **NSE's insider-trading RSS feed has not updated since 2 May 2026**, so the skill cannot see recent filings on its own.
- NSE's website and BSE's API block scripts, and this project does not work around that.
- **Workaround today:** download the CSV from NSE's *Corporate filings → Insider trading* page in your browser, then run `insider.py import FILE.csv`.
- **Being worked on:** the backend collector stores every filing it sees. A reliable live source is still needed.

### india-timemachine: the tool works, the forecasts are weak
- A walk-forward test on **1,149 Nifty 50 breakouts** ([details](docs/VALIDATION.md#time-machine-calibration-walk-forward)) found:
  - its odds beat the plain past hit rate by only about 6 % (Brier score);
  - **"toward the target" verdicts were right just 24 % of the time**;
  - the odds are too extreme: low ones too low, high ones too high.
- Only about **40 sessions per stock** of 5-minute history, because Yahoo keeps 60 days.
- **Treat its verdicts as a rough guide, not a signal.** Fixing the simulation's spread and getting longer bar history (for example from a broker data API) is the next step.

### Also not done yet (all skills)
- **The strategy itself is about break-even.** The opening-range breakout rule averaged **+0.06 R a trade before charges**. These are tools, not a proven edge.
- **No truly independent second price feed.** StockGPT's quotes also come from Yahoo.
- **Not checked yet:** NSE's ASM/ESM surveillance lists, F&O dynamic price bands, and the 2027 NSE holidays (not yet published).
- **Tested on Windows only** so far.

The full list is in [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

**Help wanted:** issues and pull requests are welcome, especially a free, allowed source for NSE/BSE insider trades or quarterly EPS, and better calibration for the Time Machine.

## Highlights

- **Correct for NSE:**
  - **Ticks:** the step depends on the price (₹0.01 / 0.05 / 0.10 / 0.50 / 1 / 5, circular NSE/CMTR/67133). It is set monthly from the official close on the last trading day of the previous month.
  - **Circuits:** bands from NSE's own files.
  - **Surveillance:** GSM-staged and trade-for-trade stocks are blocked.
  - **Hours:** 75 five-minute bars a session, 9:15–15:30 IST.
- **Costs included:** brokerage, STT, NSE transaction fee, SEBI fee, stamp duty and GST, using StockGPT's own formula.
  - On a ₹70,000 MIS round trip that is about ₹72, and it comes out of your max loss before shares are counted. The US pack ignores costs.
- **Second opinions on data:**
  - Entry signals are checked against NSE's official day high and low (the bhavcopy) and against the broker's quote.
  - Ticks and circuit limits use NSE's official close, not Yahoo's.
- **Honest numbers:** the time machine has a walk-forward `calibrate` test. On 1,149 Nifty 50 breakouts its forecasts beat the plain past hit rate by about 6% (Brier score). It also showed that its "toward the target" calls are unreliable. See [VALIDATION](docs/VALIDATION.md).
- **No scraping around protection:** only NSE's public archive files (`nsearchives.nseindia.com`), read with an honest User-Agent. Pages that need a browser session (NSE's `/api`, BSE's API) are not touched; for those, you download the CSV in your browser and import it.

## Safety model

- **Paper by default:** `"paper": true`. Going live is your decision, in your own config.
- **Three gates for every order:** the risk check PASS (matched by fingerprint), your explicit yes (recorded word for word), and **Allow once** on Claude's card.
- **Order tools stay on "Needs approval":** keep `stockgpt_place_order` and `stockgpt_cancel_order` set that way, never "Always allow".
- **Off by default:** F&O, MIS leverage, short selling.
- **Logins never go in the chat:** they live in environment variables you set in your own terminal.
- **Never prints a P&L** or a projection.

## Credits

### Huge thanks to [Jake Schincariol](https://github.com/Jakeschincariol) and [**The Day Trader skill**](https://github.com/Jakeschincariol/day-trader-skill)

This project would not exist without **[github.com/Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)**, the original 11 Claude skills for day trading US stocks: free, MIT-licensed, with no signup.

**Everything here stands on that work:**
- the idea of a full day-trading toolkit as Claude skills;
- the design of each skill: scanner, news, analyst, entry, exit, Time Machine, budget, risk, alerts, broker, and the Pelosi tracker that inspired `india-insider`;
- the plain-Python approach that runs on free public data;
- the safety model: risk PASS, your word-for-word yes, then Allow once;
- the Time Machine's 10,000-replay simulation.

Most `india-*` scripts are generated straight from Jake's `trader-*` scripts by [`india-common/port.py`](skills/india-common/port.py). This repository only adapts them to the NSE and adds the India-specific pieces listed in [docs/COMPARISON.md](docs/COMPARISON.md).

**If you trade US stocks, use the original:** https://github.com/Jakeschincariol/day-trader-skill. Give it a star.

### Also

- Paper broker: [StockGPT](https://stock-gpt-six.vercel.app/).
- Data: NSE public archives, Yahoo Finance (free and unofficial), and StockGPT's API.

## License

MIT, see [LICENSE](LICENSE).
The original Day Trader skill is © 2026 Jake Schincariol, MIT, and its copyright notice is kept as that license requires.
