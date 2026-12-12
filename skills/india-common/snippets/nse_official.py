

# ---------------------------------------------------------------- NSE official daily files
# Plain public files on nsearchives.nseindia.com, read with an honest User-Agent:
#   sec_list.csv                   each security's price band (2/5/10/20 %, "No Band" = F&O) and GSM stage
#   sec_bhavdata_full_DDMMYYYY.csv the official OHLC and close of every security for one day (the bhavcopy)
# Cached in trader-in/state/nse/ (a bhavcopy never changes; sec_list is re-read each day).

NSE_ARCHIVE = "https://nsearchives.nseindia.com"
NSE_UA = "india-trader-skill/1.0 (personal research script; NSE data)"
NSE_CACHE = os.path.join("trader-in", "state", "nse")


def _nse_fetch(url, cache_name, max_age_days=None):
    path = os.path.join(NSE_CACHE, cache_name)
    try:
        if os.path.exists(path):
            age = (time.time() - os.path.getmtime(path)) / 86400.0
            if max_age_days is None or age < max_age_days:
                with open(path, encoding="utf-8") as fh:
                    return fh.read()
    except OSError:
        pass
    req = urllib.request.Request(url, headers={"User-Agent": NSE_UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            text = r.read().decode("utf-8", "replace")
    except Exception:
        return None
    try:
        os.makedirs(NSE_CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        pass
    return text


def nse_sec_list():
    """{SYMBOL: {"series", "band" (float, None for No Band), "band_text", "remark"}}, or {} if NSE is not reachable."""
    text = _nse_fetch(NSE_ARCHIVE + "/content/equities/sec_list.csv", "sec_list_%s.csv" % datetime.date.today().isoformat(), 1)
    out = {}
    if not text:
        return out
    import csv as _csv
    import io as _io
    for r in _csv.DictReader(_io.StringIO(text.lstrip("﻿"))):
        sym = (r.get("Symbol") or "").strip().upper()
        if not sym:
            continue
        band = (r.get("Band") or "").strip()
        remark = " ".join((r.get("Remarks") or "").split())
        try:
            b = float(band)
        except ValueError:
            b = None
        rec = {"series": (r.get("Series") or "").strip(), "band": b, "band_text": band,
               "remark": "" if remark in ("-", "") else remark}
        if sym not in out or rec["series"] == "EQ":
            out[sym] = rec
    return out


def nse_bhav(day):
    """{SYMBOL: {"close", "prev_close", "high", "low", "series"}} of one day's bhavcopy, or None (holiday / not out)."""
    text = _nse_fetch(NSE_ARCHIVE + "/products/content/sec_bhavdata_full_%s.csv" % day.strftime("%d%m%Y"),
                      "bhav_%s.csv" % day.isoformat())
    if not text or not text.lstrip().upper().startswith("SYMBOL"):
        try:
            os.remove(os.path.join(NSE_CACHE, "bhav_%s.csv" % day.isoformat()))
        except OSError:
            pass
        return None
    import csv as _csv
    import io as _io
    rows = _csv.reader(_io.StringIO(text.lstrip("﻿")))
    head = [h.strip().upper() for h in next(rows, [])]
    out = {}
    for row in rows:
        rec = {h: (row[i].strip() if i < len(row) else "") for i, h in enumerate(head)}
        sym = rec.get("SYMBOL", "").upper()

        def f(k):
            try:
                return float(rec.get(k, ""))
            except ValueError:
                return None
        item = {"series": rec.get("SERIES", ""), "close": f("CLOSE_PRICE"), "prev_close": f("PREV_CLOSE"),
                "high": f("HIGH_PRICE"), "low": f("LOW_PRICE"), "date": rec.get("DATE1", "")}
        if sym and (sym not in out or item["series"] == "EQ"):
            out[sym] = item
    return out


def nse_bhav_before(day, back=10):
    """(date, bhavcopy) of the last trading day strictly before `day`."""
    for k in range(1, back + 1):
        d = day - datetime.timedelta(days=k)
        if d.weekday() >= 5:
            continue
        data = nse_bhav(d)
        if data:
            return d, data
    return None, None


def _official_ref(symbol, day):
    """(date, official close) on the last trading day before the month of `day`: what sets NSE's tick."""
    first = datetime.date(day.year, day.month, 1)
    d, data = nse_bhav_before(first)
    rec = (data or {}).get(symbol.upper().replace(".NS", ""))
    if d and rec and rec.get("close"):
        return d, rec["close"]
    return None


def band_check(symbol, day, ref=None, stop=None, target=None):
    """(blocks, warns, info) for a long entry in `symbol` on `day`: NSE's price band and surveillance."""
    sym = symbol.upper().replace(".NS", "")
    blocks, warns, info = [], [], {}
    sl = nse_sec_list()
    if not sl:
        warns.append("circuit: NSE's security list (price bands, GSM) could not be read, so the circuit check was skipped")
        return blocks, warns, info
    rec = sl.get(sym)
    if rec is None:
        warns.append("circuit: %s is not in NSE's security list today (suspended, or not an NSE equity?)" % sym)
        return blocks, warns, info
    info.update(rec)
    if rec["series"] in ("BE", "BZ", "BT"):
        blocks.append("series: %s trades in the %s series (trade-for-trade): delivery only, no intraday" % (sym, rec["series"]))
    remark = rec["remark"]
    if remark:
        m = re.search(r"GSM STAGE\s*-\s*([0IV]+)", remark.upper())
        if m and m.group(1) != "0":
            blocks.append("surveillance: %s is under NSE's %s: trade-for-trade with extra margins, no intraday" % (sym, remark))
        else:
            warns.append("surveillance: %s is on NSE's list (%s): watched by the exchange, expect thin trading" % (sym, remark))
    d, data = nse_bhav_before(day)
    prev = ((data or {}).get(sym) or {}).get("close")
    info["prev_close"], info["prev_close_date"] = prev, d.isoformat() if d else None
    if rec["band"] is None:
        if prev and ref and abs(ref / prev - 1) >= 0.09:
            warns.append("circuit: %s is an F&O stock (no fixed band) and is %.1f%% from yesterday's close %.2f: "
                         "NSE's dynamic band starts at 10%% and pauses trading when it is hit"
                         % (sym, (ref / prev - 1) * 100, prev))
        return blocks, warns, info
    if not prev:
        warns.append("circuit: no official close for %s before %s, so its band could not be placed" % (sym, day))
        return blocks, warns, info
    band = rec["band"]
    t = float(nse_tick_for_price(prev))
    upper = math.floor(prev * (1 + band / 100.0) / t + 1e-9) * t
    lower = math.ceil(prev * (1 - band / 100.0) / t - 1e-9) * t
    info.update(upper=round(upper, 2), lower=round(lower, 2))
    where = "%s%% band around yesterday's close %.2f: %.2f to %.2f" % (rec["band_text"], prev, lower, upper)
    if band <= 5:
        warns.append("circuit: %s has a narrow %s (exchange-restricted, often illiquid)" % (sym, where))
    if ref:
        if ref >= upper - 0.01 * prev:
            blocks.append("circuit: the entry %.2f is within 1%% of the upper circuit (%s): the stock can freeze "
                          "there with no sellers, and a breakout into the band has no room" % (ref, where))
        elif ref >= upper - 0.03 * prev:
            warns.append("circuit: the entry %.2f is within 3%% of the upper circuit (%s)" % (ref, where))
    if target and target > upper + 1e-9:
        blocks.append("circuit: the target %.2f is above today's upper circuit %.2f (%s): it cannot fill today"
                      % (target, upper, where))
    if stop and stop < lower - 1e-9:
        warns.append("circuit: the stop %.2f is below today's lower circuit %.2f: if the stock locks at the lower "
                     "circuit nobody buys, so a stop may not fill at all" % (stop, lower))
    return blocks, warns, info
