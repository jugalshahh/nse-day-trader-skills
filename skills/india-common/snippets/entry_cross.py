

# ---------------------------------------------------------------- second opinions on the price
# Yahoo's bars are the signal. Two checks against it:
#   StockGPT's quote: the price your paper orders fill at (live session only). StockGPT reads its prices from
#     Yahoo too, so this is a check that the broker sees the same market, not an independent feed.
#   NSE's bhavcopy: the official high and low of a finished day (replays): a trigger outside that range means
#     Yahoo's bars were wrong that day.

STOCKGPT_API = os.environ.get("STOCKGPT_API_URL", "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
CROSS_PCT = 0.5


def _get_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "india-trader-skill/1.0 (personal research script)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _official_day(sym, day):
    url = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_%s.csv" % day.strftime("%d%m%Y")
    req = urllib.request.Request(url, headers={"User-Agent": "india-trader-skill/1.0 (personal research script; NSE data)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            text = r.read().decode("utf-8", "replace")
    except Exception:
        return None
    for line in text.splitlines()[1:]:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) > 8 and parts[0].upper() == sym and parts[1] == "EQ":
            try:
                return {"high": float(parts[5]), "low": float(parts[6]), "close": float(parts[8])}
            except ValueError:
                return None
    return None


def cross_check(res, now_utc, live):
    """Plain lines (and a dict) comparing Yahoo's view with StockGPT's quote and NSE's official day range."""
    sym = str(res.get("symbol") or "").upper().replace(".NS", "")
    out, data = [], {}
    yahoo_px = (res.get("forming") or {}).get("price") if isinstance(res.get("forming"), dict) else None
    yahoo_px = yahoo_px or (res.get("last") or {}).get("close") or (res.get("trigger") or {}).get("price")
    if live and res.get("status") not in ("closed", "not_open"):
        try:
            q = _get_json("%s/api/market/quote/%s" % (STOCKGPT_API, urllib.parse.quote(sym)))
            ltp = q.get("ltp")
            data["stockgpt"] = {"ltp": ltp, "simulated": bool(q.get("is_simulated")), "timestamp": q.get("timestamp")}
            if q.get("is_simulated"):
                out.append("StockGPT check: StockGPT's quote is simulated right now (no live feed): not compared.")
            elif ltp and yahoo_px:
                gap = (float(ltp) / float(yahoo_px) - 1) * 100
                data["stockgpt"]["gap_pct"] = round(gap, 3)
                if abs(gap) > CROSS_PCT:
                    out.append("StockGPT check: DISAGREES. StockGPT (where your paper order fills) shows ₹%.2f, Yahoo's "
                               "last bar ₹%.2f (%+.2f%%). Look at the StockGPT chart before acting." % (ltp, yahoo_px, gap))
                else:
                    out.append("StockGPT check: agrees. StockGPT shows ₹%.2f, Yahoo ₹%.2f (%+.2f%%). Same Yahoo feed "
                               "underneath, so this confirms the broker sees this price, not a second market." % (ltp, yahoo_px, gap))
        except Exception as e:
            out.append("StockGPT check: could not read StockGPT's quote (%s)." % (getattr(e, "reason", None) or e))
    try:
        day = datetime.date.fromisoformat(str(res.get("date")))
    except (TypeError, ValueError):
        day = None
    today = to_eastern(utc_now()).date()       # the real date: a replay's day is finished
    if day and day < today:
        off = _official_day(sym, day)
        if off:
            data["nse_official"] = off
            px = (res.get("trigger") or {}).get("price")
            orr = res.get("opening_range") or {}
            bad = [("trigger", px) for _ in [0] if px and not (off["low"] - 0.01 <= px <= off["high"] + 0.01)]
            for k in ("high", "low"):
                v = orr.get(k)
                if v and not (off["low"] - 0.01 <= v <= off["high"] + 0.01):
                    bad.append(("opening-range " + k, v))
            if bad:
                out.append("NSE check: Yahoo's bars do NOT fit NSE's official range for %s (low ₹%.2f, high ₹%.2f): %s. "
                           "Treat this signal as bad data." % (day, off["low"], off["high"],
                                                               ", ".join("%s ₹%.2f" % b for b in bad)))
            else:
                out.append("NSE check: Yahoo's bars fit NSE's official range for %s (low ₹%.2f, high ₹%.2f, close ₹%.2f)."
                           % (day, off["low"], off["high"], off["close"]))
    return out, data
