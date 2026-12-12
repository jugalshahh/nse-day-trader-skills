# Known limitations

> 🚧 This project is still under development. The three skills that most need work are **india-analyst** (short results history, approximate EPS), **india-insider** (no live insider feed) and **india-timemachine** (weak forecasts).

- **The strategy is about break-even.** On 1,149 Nifty 50 opening-range breakouts the rule averaged +0.06 R a trade *before* charges, and charges take most of that. These are tools, not an edge.
- **The time machine's "toward the target" verdicts are unreliable:** right 24 % of the time in calibration. Its spread is too narrow: low odds are too pessimistic and high odds too optimistic.
- **There is no independent second price feed.** StockGPT's quotes come from Yahoo too, so the entry cross-check confirms the broker sees the same price, not a second market. A real second source needs a broker data API (Upstox, Dhan, Kite…).
- **Yahoo is free, unofficial and can lag.** Its NSE 5-minute bars have gaps near the close; those are filled as flat bars (at most 3 a session).
- **Insider trades aren't live from NSE.** NSE's insider RSS had not updated since 2 May 2026 when checked. Until then, import the CSV you download from NSE's website.
- **Results history is short.** It is about 5 quarters out of the box, and EPS is approximate (`~`) unless you import results-file numbers.
- **ASM / ESM surveillance lists aren't checked.** GSM and trade-for-trade are.
- **F&O dynamic price bands aren't modelled.** Only a warning past 9 % from the previous close.
- **2027 NSE holidays aren't included** (not yet published). Muhurat trading isn't supported.
- **Long side only.** No shorts, F&O or leverage.
- **Calibration covers one setup:** opening-range breakout, midpoint stop, 2R. It uses about 40 sessions per symbol, because Yahoo keeps 60 days of 5-minute bars.
