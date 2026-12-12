#!/usr/bin/env python3
"""Pre-trade risk check for india-risk. Standard library only, no network.

Reads the proposed orders (trader-in/orders.json) and checks every one against
your rules (trader-in/config.json), your account (trader-in/portfolio.json),
prices (trader-in/prices.json) and what was placed today (trader-in/state/broker.json).
Each order gets PASS or BLOCK with the reasons. Orders are checked in file
order as if each PASS had filled, so buys that are fine one by one but break
a limit together are caught.

    python3 check.py                                 # the trader-in/ files, writes trader-in/state/risk.json
    python3 check.py --now "2026-10-19 10:15"        # pin the clock (IST)
    python3 check.py --orders trader-in/orders.json --json
    python3 check.py --no-write                      # check without recording the verdicts

Entries and exits. An ENTRY opens or adds to a position (a buy, or a sell
that would go short). An EXIT only reduces what you hold. Getting out must
always be possible: an exit is checked for format, asset and short sales
only; every other rule turns into a warning for it.

What blocks an order (every order):

  format        missing symbol or side, both or neither of qty / notional,
                notional on anything but a market day order (Alpaca's rule),
                a limit order without a limit price, unknown type; a bracket
                that is not whole shares, not day / gtc, or misses a leg
  asset         options (OCC symbols) unless "allow_options": true; crypto
                and anything that is not a stock or ETF
  short         selling more than you hold, unless "allow_short": true

What blocks an entry (on top):

  blocked       a ticker on your "blocked" list
  size          under min_order_inr, over max_order_inr
  position      the stock would be over max_position_pct of the account
  cash          the buy would dip into your cash buffer, or need margin
  duplicate     the same symbol and side twice in this batch, or already
                placed today (trader-in/state/broker.json)
  daily limit   max_orders_per_day orders placed today
  stop          no stop while "require_stop": true (a bracket stop_loss_stop_price
                or the order's plan stop); a stop on the wrong side of the entry
  loss          qty x (entry - stop) over max_loss_per_trade_inr. The entry is
                the limit price for a limit order, else the HIGHER of the plan's
                entry and a fresh price (under 15 minutes old), so a stale plan
                cannot understate the risk
  reward:risk   (target - entry) / (entry - stop) under min_reward_risk
  daily loss    the max losses at the stops of today's entries plus this one
                over max_daily_loss_inr (win or lose, each counts in full)
  trades        max_trades_per_day entries already placed today
  window        before no_entries_before or after no_entries_after (IST
                time), or the market is closed (weekend, NSE holiday, outside
                9:15 to the close; on a 1:00 p.m. early close the window ends
                3 hours earlier too)
  pdt           only with "pdt_guard": true: 3 day trades already in the last
                5 business days (a 4th would trip the old pattern-day-trader rule)

Exit code 0 when every order passes, 1 when any order is blocked.
The verdicts go to trader-in/state/risk.json with a fingerprint of each order,
so india-broker only shows an order as ready if THIS exact order passed today.
"""

import argparse
import datetime
import hashlib
import json
import time
import math
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
import os
import re
import sys

try:  # print the rupee sign on a Windows console too
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

NSE_HOLIDAYS = {  # weekday trading holidays, NSE equity segment (zerodha.com/marketintel/holiday-calendar, read 2026-12-12)
    "2026-01-15": "Municipal Corporation Elections in Maharashtra",
    "2026-01-26": "Republic Day",
    "2026-03-03": "Holi",
    "2026-03-26": "Shri Ram Navami",
    "2026-03-31": "Shri Mahavir Jayanti",
    "2026-04-03": "Good Friday",
    "2026-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2026-05-01": "Maharashtra Day",
    "2026-05-28": "Bakri Eid",
    "2026-06-26": "Moharram",
    "2026-09-14": "Ganesh Chaturthi",
    "2026-10-02": "Mahatma Gandhi Jayanti",
    "2026-10-20": "Dussehra",
    "2026-11-10": "Diwali-Balipratipada",
    "2026-11-24": "Prakash Gurpurb Sri Guru Nanak Dev",
    "2026-12-25": "Christmas",
}
CALENDAR_YEARS = (2026,)


def _load_extra_holidays():
    """trader-in/nse_holidays.json (optional): {"2027-01-26": "Republic Day", ...}.
    Each year it names counts as a known calendar year from then on."""
    global CALENDAR_YEARS
    path = os.environ.get("NSE_HOLIDAYS_FILE") or os.path.join("trader-in", "nse_holidays.json")
    try:
        with open(path, encoding="utf-8") as fh:
            extra = json.load(fh)
    except (OSError, ValueError):
        return
    if isinstance(extra, dict):
        years = set(CALENDAR_YEARS)
        for k, v in extra.items():
            if re.match(r"^\d{4}-\d{2}-\d{2}$", str(k)):
                NSE_HOLIDAYS[str(k)] = str(v)
                years.add(int(str(k)[:4]))
        CALENDAR_YEARS = tuple(sorted(years))


_load_extra_holidays()
NYSE_HOLIDAYS = NSE_HOLIDAYS  # the name the code below uses
NYSE_EARLY_CLOSE = {}  # NSE has no scheduled half days (Muhurat is a separate evening session, not supported)

DEFAULTS = {
    "budget": None, "cash_buffer_pct": 10, "max_position_pct": 75, "max_order_inr": 4000,
    "min_order_inr": 5, "max_loss_per_trade_inr": 50, "max_daily_loss_inr": 150, "max_trades_per_day": 3,
    "max_orders_per_day": 10, "min_reward_risk": 1.0, "require_stop": True,
    "no_entries_before": "09:30", "no_entries_after": "15:00", "flat_by": "15:10",
    "paper": True, "blocked": [], "allow_options": False, "allow_margin": False, "allow_short": False,
    "pdt_guard": False,
}
ALPACA_FIELDS = ("symbol", "side", "qty", "notional", "type", "time_in_force", "limit_price",
                 "stop_price", "trail_price", "trail_percent", "extended_hours", "client_order_id",
                 "order_class", "take_profit_limit_price", "stop_loss_stop_price",
                 "stop_loss_limit_price", "advanced_instructions")
PRICE_FIELDS = ("qty", "notional", "limit_price", "stop_price", "take_profit_limit_price",
                "stop_loss_stop_price", "stop_loss_limit_price")
TYPES = {"market", "limit", "stop", "stop_limit", "trailing_stop"}
TIFS = {"day", "gtc", "opg", "cls", "ioc", "fok"}
OCC = re.compile(r"^[A-Z]{1,6}\d{6}[CP]\d{8}$")
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}(\.(NS|BO))?$")  # NSE: RELIANCE, M&M, BAJAJ-AUTO, RELIANCE.NS
HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
CENT = 0.005
FRESH_MINUTES = 15
REF_WORDS = {"plan": "the plan's entry", "price": "the latest price", "limit": "the limit price",
             "stop price": "the stop price", "stale price": "an old price"}

OPEN = datetime.time(9, 15)
CLOSE = datetime.time(15, 30)
EARLY = datetime.time(13, 0)


class RiskError(Exception):
    pass


# ---------------------------------------------------------------- time (IST, no tz files)



def eastern_offset(utc):
    """Hours from UTC for India (IST): always +5:30, no daylight saving."""
    return 5.5


def to_eastern(utc):
    return utc.replace(tzinfo=None) + datetime.timedelta(hours=eastern_offset(utc))


def eastern_to_utc(local):
    """IST wall-clock time -> naive UTC."""
    return local - datetime.timedelta(hours=5.5)


def parse_now(text):
    """ISO time -> naive UTC. A time without an offset is taken as IST."""
    if not text:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)
    t = text.strip().replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        raise RiskError("--now wants a time like \"2026-10-19 10:15\" (IST) or ...Z (UTC)")
    if dt.tzinfo is None:
        return eastern_to_utc(dt)
    return (dt - dt.utcoffset()).replace(tzinfo=None)


def parse_utc(text):
    if not text:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)
    return dt


def trading_day(d):
    """(is_trading_day, reason). Weekends and the NSE holiday list."""
    if d.weekday() >= 5:
        return False, "weekend"
    name = NYSE_HOLIDAYS.get(d.isoformat())
    if name:
        return False, "NSE holiday: " + name
    return True, ""


def hhmm(value, key):
    """"09:45" -> time(9, 45); None or "" -> None (that bound is off)."""
    if value in (None, "", False):
        return None
    m = HHMM.match(str(value).strip())
    if not m:
        raise RiskError("%s must be an IST time like \"09:45\", got %r" % (key, value))
    return datetime.time(int(m.group(1)), int(m.group(2)))


def _shift(t, hours):
    dt = datetime.datetime.combine(datetime.date(2000, 1, 1), t) - datetime.timedelta(hours=hours)
    return dt.time()


def window_check(now_et, c):
    """Reasons an entry cannot be placed now (IST). Empty when the window is off."""
    before = hhmm(c.get("no_entries_before"), "no_entries_before")
    after = hhmm(c.get("no_entries_after"), "no_entries_after")
    if before is None and after is None:
        return [], []
    warns = []
    d, t = now_et.date(), now_et.time().replace(second=0, microsecond=0)
    if d.year not in CALENDAR_YEARS:
        warns.append("the holiday list covers %s only: check nseindia.com for %s"
                     % (" and ".join(map(str, CALENDAR_YEARS)), d.isoformat()))
    ok, why = trading_day(d)
    stamp = now_et.strftime("%a %Y-%m-%d %H:%M")
    if not ok:
        return ["window: the market is closed today (%s, %s IST)" % (why, stamp)], warns
    close = EARLY if d.isoformat() in NYSE_EARLY_CLOSE else CLOSE
    if t < OPEN or now_et.time() >= close:
        return ["window: the market is closed (%s IST; the session is %s to %s)"
                % (stamp, OPEN.strftime("%H:%M"), close.strftime("%H:%M"))], warns
    if close == EARLY and after is not None:
        after = _shift(after, 3)
        warns.append("early close at 1:00 p.m. today (%s): no new entries after %s"
                     % (NYSE_EARLY_CLOSE[d.isoformat()], after.strftime("%H:%M")))
    if before is not None and t < before:
        return ["window: no new entries before %s IST (it is %s)" % (before.strftime("%H:%M"),
                                                                          t.strftime("%H:%M"))], warns
    if after is not None and t > after:
        return ["window: no new entries after %s IST (it is %s)" % (after.strftime("%H:%M"),
                                                                         t.strftime("%H:%M"))], warns
    return [], warns


def business_days(today, n=5):
    """The last n NSE trading days up to and including today, newest first."""
    out, d = [], today
    for _ in range(40):
        if trading_day(d)[0]:
            out.append(d.isoformat())
            if len(out) == n:
                break
        d -= datetime.timedelta(days=1)
    return out


# ---------------------------------------------------------------- files and helpers

def read_json(path, what, required=True):
    if not path or not os.path.exists(path):
        if required:
            raise RiskError("no %s at %s" % (what, path))
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as e:
        raise RiskError("%s is not valid JSON: %s" % (path, e))


def fingerprint(order):
    """Same function in india-broker/ticket.py: the exact order that was checked."""
    core = {k: order[k] for k in ALPACA_FIELDS if k in order and order[k] is not None}
    blob = json.dumps(core, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- Indian charges
# Zerodha-style equity charges, the same formula StockGPT's engine charges
# (backend/taxes.py): MIS brokerage 0.03% or Rs 20 an order (lower), STT 0.025%
# on the sell; CNC no brokerage, STT 0.1% both sides; NSE transaction 0.00307%;
# SEBI Rs 10 a crore; stamp duty 0.003% (MIS) or 0.015% (CNC) on the buy; GST
# 18% on brokerage + exchange + SEBI. A CNC sell adds the Rs 15.34 DP charge.

def order_charges(side, qty, price, product="MIS"):
    turnover = float(qty) * float(price)
    if turnover <= 0:
        return 0.0
    product = str(product or "MIS").upper()
    buy = str(side).lower() == "buy"
    if product == "CNC":
        brokerage = 0.0
        stt = turnover * 0.001
        stamp = turnover * 0.00015 if buy else 0.0
        dp = 0.0 if buy else round(13.0 * 1.18, 2)
    else:
        brokerage = min(20.0, turnover * 0.0003)
        stt = 0.0 if buy else turnover * 0.00025
        stamp = turnover * 0.00003 if buy else 0.0
        dp = 0.0
    exchange = turnover * 0.0000307
    sebi = turnover * 0.000001
    gst = (brokerage + exchange + sebi) * 0.18
    return round(brokerage + stt + stamp + exchange + sebi + gst + dp, 2)


def round_trip_charges(qty, entry, stop, product="MIS"):
    """Charges to buy qty at the entry and sell them at the stop."""
    if not qty:
        return 0.0
    return round(order_charges("buy", qty, entry, product) + order_charges("sell", qty, stop, product), 2)


# ---------------------------------------------------------------- NSE tick size
# NSE prices move in ticks and an order off the grid is rejected. Since
# 15 Apr 2025 the tick depends on the share price (circular NSE/CMTR/67133,
# 13 Mar 2025): below Rs 250 0.01; 250 to 1,000 0.05; above 1,000 to 5,000
# 0.10; above 5,000 to 10,000 0.50; above 10,000 to 20,000 1.00; above
# 20,000 5.00. The tick is fixed for a month, set by the closing price on the
# last trading day of the month before (not today's price). NSE's daily
# security file (nseindia.com/all-reports) is the official list; this works it
# out from Yahoo's daily closes and caches it in trader-in/state/ticks.json.
# "tick_size" in trader-in/config.json, a number, overrides it for every stock.

NSE_TICK_BANDS = ((250.0, "0.01", False), (1000.0, "0.05", True), (5000.0, "0.10", True),
                  (10000.0, "0.50", True), (20000.0, "1.00", True))
TICK_CACHE = os.path.join("trader-in", "state", "ticks.json")


def nse_tick_for_price(price):
    p = float(price)
    for edge, t, inclusive in NSE_TICK_BANDS:
        if p < edge or (inclusive and p == edge):
            return Decimal(t)
    return Decimal("5.00")


def _month_start(day):
    return datetime.date(day.year, day.month, 1)


def _ref_close(symbol, day):
    # (date, close) of the last daily bar before the month of `day`
    first = _month_start(day)
    p1 = int(datetime.datetime(first.year, first.month, 1).timestamp()) - 45 * 86400
    p2 = int(datetime.datetime(first.year, first.month, 1).timestamp())
    url = ("https://query2.finance.yahoo.com/v8/finance/chart/%s?period1=%d&period2=%d&interval=1d"
           % (urllib.parse.quote(symbol if symbol.endswith((".NS", ".BO")) else symbol + ".NS", safe=".^-"), p1, p2))
    req = urllib.request.Request(url, headers={"User-Agent": "india-trader-skill/1.0 (personal research script; NSE data)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        res = json.load(r)["chart"]["result"][0]
    best = None
    for ts, close in zip(res.get("timestamp") or [], ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []):
        d = (datetime.datetime.fromtimestamp(ts, datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).date()
        if close is not None and d < first:
            best = (d, float(close))
    return best


def nse_tick(symbol, day, fallback_price=None):
    # (tick, basis): NSE's tick for `symbol` in the month of `day`, and how it was found
    try:
        with open(os.path.join("trader-in", "config.json"), encoding="utf-8") as fh:
            forced = json.load(fh).get("tick_size")
        if forced not in (None, "", "auto"):
            return Decimal(str(forced)), "tick_size %s set in trader-in/config.json" % forced
    except (OSError, ValueError, InvalidOperation):
        pass
    sym = str(symbol or "").upper().replace(".NS", "")
    month = _month_start(day).strftime("%Y-%m")
    try:
        with open(TICK_CACHE, encoding="utf-8") as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        cache = {}
    hit = (cache.get(month) or {}).get(sym)
    if not hit:
        ref, src = None, "NSE bhavcopy"
        try:
            ref = _official_ref(sym, day) if "_official_ref" in globals() else None
        except Exception:
            ref = None
        if not ref:
            src = "Yahoo"
            try:
                ref = _ref_close(sym, day)
            except Exception:
                ref = None
        if ref:
            hit = {"tick": str(nse_tick_for_price(ref[1])), "close": round(ref[1], 2), "date": ref[0].isoformat(),
                   "src": src}
            cache = {k: v for k, v in cache.items() if k >= (_month_start(day) - datetime.timedelta(days=62)).strftime("%Y-%m")}
            cache.setdefault(month, {})[sym] = hit
            try:
                os.makedirs(os.path.dirname(TICK_CACHE), exist_ok=True)
                with open(TICK_CACHE, "w", encoding="utf-8") as fh:
                    json.dump(cache, fh, indent=1)
            except OSError:
                pass
    if hit:
        basis = "NSE's %s tick for %s, set by the %s close Rs %s (%s)" % (
            datetime.date.fromisoformat(month + "-01").strftime("%B"), sym, hit["date"], "{:,.2f}".format(hit["close"]),
            "official, NSE bhavcopy" if hit.get("src") == "NSE bhavcopy" else "Yahoo")
        c = hit["close"]
        if any(abs(c - edge) / edge < 0.005 for edge, _, _ in NSE_TICK_BANDS):
            basis += " (close to a band edge: check the stock's tick on NSE before trading)"
        return Decimal(hit["tick"]), basis
    if fallback_price is not None:
        return nse_tick_for_price(fallback_price), ("worked out from today's price Rs %s: no month-end close found, "
                                                    "so check the stock's tick on NSE" % "{:,.2f}".format(float(fallback_price)))
    return Decimal("0.05"), "Rs 0.05 assumed: no price to work it out from, check the stock's tick on NSE"


def on_tick(price, t):
    return (Decimal(str(price)) / Decimal(str(t))) == (Decimal(str(price)) / Decimal(str(t))).to_integral_value()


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


def money(x):
    return "₹" + "{:,.2f}".format(float(x)).replace(".00", "")


def _cent(x):
    """A price to the cent, half up (366.475 -> 366.48)."""
    return int(float(x) * 100 + 0.5 + 1e-9) / 100.0


def _p(x):
    return "%.2f" % float(x)


def account(cfg, portfolio, prices):
    """Starting account: cash and position values. No portfolio = a fresh
    account funded with the budget."""
    warnings = []
    if portfolio is None:
        budget = _f(cfg.get("budget"))
        if not budget:
            raise RiskError("no trader-in/portfolio.json and no budget in the config: "
                            "nothing to check the orders against")
        return {"cash": budget, "shares": {}, "values": {}}, warnings
    cash = _f(portfolio.get("cash"))
    if cash is None:
        raise RiskError("portfolio.json needs a \"cash\" number")
    shares, values = {}, {}
    for p in portfolio.get("positions", []):
        t = str(p.get("ticker") or p.get("symbol") or "").upper()
        if not t:
            continue
        n = _f(p.get("shares", p.get("qty")))
        if n is None:
            n = sum(_f(l.get("shares")) or 0 for l in p.get("lots", []))
        shares[t] = shares.get(t, 0) + n
        if prices.get(t):
            values[t] = shares[t] * prices[t]
        else:
            basis = sum(_f(l.get("cost")) or 0 for l in p.get("lots", []))
            values[t] = basis
            warnings.append("no price for %s: valued at its cost basis %s" % (t, money(basis)))
    return {"cash": cash, "shares": shares, "values": values}, warnings


def rec_day(rec):
    return str(rec.get("date") or str(rec.get("at", ""))[:10])


def rec_is_entry(rec):
    """india-broker logs the kind india-risk gave; older records: a buy is an entry."""
    k = rec.get("kind")
    if k:
        return k == "entry"
    return str(rec.get("side", "")).lower() == "buy"


def placed_today(state, today):
    """Orders recorded as placed today by india-broker."""
    out = []
    for rec in (state or {}).get("orders", []):
        if rec.get("status") == "placed" and rec_day(rec) == today:
            out.append(rec)
    return out


def day_trades(state, today):
    """Day trades in the last 5 business days: a (day, symbol) with both a buy
    and a sell placed or filled that day. An entry placed today counts too: it
    is meant to be flat by the close. Returns (count, sorted list of "day SYM")."""
    days = set(business_days(datetime.date.fromisoformat(today)))
    sides = {}
    for rec in (state or {}).get("orders", []):
        if rec.get("status") not in ("placed", "filled"):
            continue
        d = rec_day(rec)
        if d not in days:
            continue
        key = (d, str(rec.get("symbol", "")).upper())
        sides.setdefault(key, set()).add(str(rec.get("side", "")).lower())
        if d == today and rec.get("status") == "placed" and rec_is_entry(rec):
            sides[key].add("pending")
    hits = sorted("%s %s" % k for k, s in sides.items()
                  if ("buy" in s and "sell" in s) or (k[0] == today and "pending" in s))
    return len(hits), hits


# ---------------------------------------------------------------- the check

def check(orders, cfg, portfolio=None, prices=None, state=None, today=None, now=None, price_times=None):
    """Pure function. Returns {"results": [...], "pass": n, "block": n, "warnings": [...]}.

    now          naive UTC (default: the real clock); its IST date is "today"
    price_times  {SYM: naive UTC time of that price}; None = every price counts as fresh"""
    c = dict(DEFAULTS)
    c.update(cfg or {})
    prices = {str(k).upper(): float(v) for k, v in (prices or {}).items() if _f(v)}
    now_utc = now or parse_now(None)
    now_et = to_eastern(now_utc)
    today = today or now_et.date().isoformat()
    acct, top_warn = account(c, portfolio, prices)
    blocked = {str(b).upper() for b in c.get("blocked") or []}
    done_today = placed_today(state, today)
    count_today = len(done_today)
    entries_today = [r for r in done_today if rec_is_entry(r)]
    loss_today = 0.0
    for r in entries_today:
        ml = _f(r.get("max_loss"))
        if ml is None:
            top_warn.append("an entry placed today (%s %s) has no max loss in the log; not counted in "
                            "the daily loss" % (r.get("side"), r.get("symbol")))
        else:
            loss_today += ml
    placed_keys = {(str(r.get("symbol", "")).upper(), r.get("side")) for r in done_today}
    win_reasons, win_warns = window_check(now_et, c)
    pdt_n, pdt_list = day_trades(state, today) if c.get("pdt_guard") else (0, [])
    seen = set()
    results = []
    batch_entries, batch_loss = 0, 0.0
    if not c.get("paper", True):
        top_warn.append("LIVE account (\"paper\": false): these orders use real money")
    top_warn.extend(win_warns)

    def fresh(sym):
        if sym not in prices:
            return None
        if price_times is None:
            return prices[sym]
        t = price_times.get(sym)
        if t is None:
            return None
        age = (now_utc - t).total_seconds()
        return prices[sym] if -60 <= age <= FRESH_MINUTES * 60 else None

    for i, o in enumerate(orders, 1):
        reasons, warns, info = [], [], []
        later = []                       # entry-only reasons, turned into warnings for an exit
        sym = str(o.get("symbol", "")).strip().upper()
        side = str(o.get("side", "")).strip().lower()
        typ = str(o.get("type", "market")).strip().lower()
        tif = str(o.get("time_in_force", "day")).strip().lower()
        qty, notional = o.get("qty"), o.get("notional")
        plan = o.get("plan") if isinstance(o.get("plan"), dict) else {}
        oc = str(o.get("order_class") or "").strip().lower()
        legs = o.get("take_profit_limit_price") is not None or o.get("stop_loss_stop_price") is not None
        bracket = oc == "bracket" or (not oc and legs)
        value = None

        # format
        if not sym:
            reasons.append("format: no symbol")
        if side not in ("buy", "sell"):
            reasons.append("format: side must be buy or sell, got %r" % o.get("side"))
        if (qty is None) == (notional is None):
            reasons.append("format: give exactly one of qty or notional")
        for k in PRICE_FIELDS:
            if o.get(k) is not None:
                v = _f(o.get(k))
                if v is None or v <= 0:
                    reasons.append("format: %s must be a positive number, got %r" % (k, o.get(k)))
                elif not isinstance(o.get(k), str):
                    warns.append("send %s as a string (\"%s\"), the way place_stock_order types it"
                                 % (k, o.get(k)))
        if typ not in TYPES:
            reasons.append("format: unknown order type %r" % typ)
        if tif not in TIFS:
            reasons.append("format: unknown time_in_force %r" % tif)
        if notional is not None and (typ != "market" or tif != "day"):
            reasons.append("format: a notional (dollar) order must be a market order with time_in_force day")
        if typ in ("limit", "stop_limit") and o.get("limit_price") is None:
            reasons.append("format: a %s order needs a limit_price" % typ)
        if typ in ("stop", "stop_limit") and o.get("stop_price") is None:
            reasons.append("format: a %s order needs a stop_price" % typ)
        if o.get("extended_hours") and not (typ == "limit" and tif in ("day", "gtc")):
            reasons.append("format: extended hours needs a limit order with time_in_force day or gtc")
        if o.get("stop_loss_limit_price") is not None and o.get("stop_loss_stop_price") is None:
            reasons.append("format: stop_loss_limit_price needs a stop_loss_stop_price")
        if bracket:
            if notional is not None:
                reasons.append("format: a bracket order needs a whole-share qty, not a notional amount")
            elif _f(qty) is not None and abs(_f(qty) - round(_f(qty))) > 1e-9:
                reasons.append("format: a bracket order takes whole shares only, got qty %r" % qty)
            if tif not in ("day", "gtc"):
                reasons.append("format: a bracket order needs time_in_force day or gtc, got %r" % tif)
            if o.get("take_profit_limit_price") is None or o.get("stop_loss_stop_price") is None:
                reasons.append("format: a bracket order needs both take_profit_limit_price and "
                               "stop_loss_stop_price")
        elif oc or o.get("advanced_instructions"):
            warns.append("advanced order (%s): check every leg before you say yes"
                         % (oc or "advanced_instructions"))

        # asset
        if sym and OCC.match(sym.replace(" ", "")):
            if not c.get("allow_options"):
                reasons.append("asset: %s is an option contract; options are off "
                               "(\"allow_options\": false)" % sym)
            else:
                warns.append("option order: options can lose 100%% of what you pay")
        elif sym and ("/" in sym or not TICKER.match(sym)):
            reasons.append("asset: %s does not look like an NSE equity symbol; "
                           "this pack trades NSE cash equities only" % sym)

        # the reference price: what one share costs to get in
        plan_entry = _f(plan.get("entry"))
        live = fresh(sym)
        ref, ref_from = None, None
        if typ in ("limit", "stop_limit"):
            ref, ref_from = _f(o.get("limit_price")), "limit"
        elif typ == "stop":
            ref, ref_from = _f(o.get("stop_price")), "stop price"
        if ref is None:
            cands = [(p, w) for p, w in ((plan_entry, "plan"), (live, "price")) if p]
            if cands:
                ref, ref_from = max(cands, key=lambda x: x[0])
                ref = _cent(ref)
                if live and ref_from == "price" and plan_entry and live > plan_entry + CENT:
                    info.append("%s last %s is above the plan's entry %s: the risk is measured from %s"
                                % (sym, _p(ref), _p(plan_entry), _p(ref)))
            elif sym in prices:
                ref, ref_from = prices[sym], "stale price"
        if plan_entry and live is None and sym in prices and price_times is not None and typ == "market":
            warns.append("the %s price in trader-in/prices.json is older than %d minutes: not used"
                         % (sym, FRESH_MINUTES))
        q = _f(qty)
        if notional is not None and _f(notional):
            value = _f(notional)
        elif q:
            if ref:
                value = q * ref

        # entry or exit
        held = acct["shares"].get(sym, 0.0)
        held_value = acct["values"].get(sym, 0.0)
        exiting = False
        if side == "sell" and held > 1e-9:
            if q is not None:
                exiting = q <= held + 1e-9
            elif value is not None:
                exiting = value <= held_value + CENT
        elif side == "buy" and held < -1e-9 and q is not None:
            exiting = q <= -held + 1e-9
        kind = "exit" if exiting else "entry"
        if kind == "entry" and value is None and q:
            later.append("price: no price for %s to size a %s-share order; add it to "
                         "trader-in/prices.json (india-alerts: alerts.py quote %s --write)" % (sym, qty, sym))

        # blocked list and size
        if sym in blocked:
            later.append("blocked: %s is on your blocked list" % sym)
        if value is not None:
            if value < float(c.get("min_order_inr") or 0) - CENT:
                later.append("size: %s is under your %s minimum order"
                             % (money(value), money(c["min_order_inr"])))
            if c.get("max_order_inr") and value > float(c["max_order_inr"]) + CENT:
                later.append("size: %s is over your %s max order"
                             % (money(value), money(c["max_order_inr"])))

        # account effects, simulated in order
        cash = acct["cash"]
        total = cash + sum(acct["values"].values())
        buffer_usd = total * float(c.get("cash_buffer_pct") or 0) / 100.0
        if value is not None and side == "buy" and kind == "entry":
            after_cash = cash - value
            if after_cash < -CENT and not c.get("allow_margin"):
                later.append("cash: needs %s but only %s cash; that would be margin (borrowed money)"
                             % (money(value), money(cash)))
            elif after_cash < buffer_usd - CENT:
                later.append("cash: leaves %s cash, under your %s%% buffer of %s"
                             % (money(max(after_cash, 0)), _pct(c["cash_buffer_pct"]), money(buffer_usd)))
            pos_after = held_value + value
            limit = total * float(c.get("max_position_pct") or 100) / 100.0
            if total > 0 and pos_after > limit + CENT:
                later.append("position: %s would be %s, %.1f%% of the %s account, over your %s%% cap"
                             % (sym, money(pos_after), 100.0 * pos_after / total, money(total),
                                _pct(c["max_position_pct"])))
        if side == "sell" and sym and kind == "entry":
            if q is not None:
                over = q > held + 1e-9
            elif value is not None:
                over = value > held_value + CENT
            else:
                over = held <= 0
            if over and not c.get("allow_short"):
                reasons.append("short: selling more %s than you hold (%s shares); short selling is off. "
                               "If you bought it, record the fill first (ticket.py fill)" % (sym, _num(held)))

        # day-trade checks: stop, loss, reward:risk, daily loss, trades, window, pdt
        max_loss = risk_ps = rr = stop = target = None
        charges = 0.0
        if kind == "entry" and side in ("buy", "sell"):
            long = side == "buy"
            leg_stop, plan_stop = _f(o.get("stop_loss_stop_price")), _f(plan.get("stop"))
            stop = leg_stop if leg_stop else plan_stop
            target = _f(o.get("take_profit_limit_price")) or _f(plan.get("target"))
            if sym:
                if plan.get("tick") and str(plan.get("symbol", "")).upper() == sym:
                    tk, tk_basis = Decimal(str(plan["tick"])), plan.get("tick_basis") or "the plan's tick"
                else:
                    tk, tk_basis = nse_tick(sym, datetime.date.fromisoformat(str(today)[:10]), ref)
                for what, px in (("stop", leg_stop), ("target", _f(o.get("take_profit_limit_price"))),
                                 ("limit", _f(o.get("limit_price"))), ("stop price", _f(o.get("stop_price")))):
                    if px and not on_tick(px, tk):
                        reasons.append("tick: the %s %s is not on NSE's Rs %s grid for %s (%s): NSE would reject it. "
                                       "Re-plan with india-exit" % (what, _p(px), tk, sym, tk_basis))
            if sym and side == "buy":
                cb, cw, _ci = band_check(sym, datetime.date.fromisoformat(str(today)[:10]), ref, stop, target)
                later.extend(cb)
                warns.extend(cw)
            if leg_stop and plan_stop and abs(leg_stop - plan_stop) > CENT:
                warns.append("the bracket stop %s differs from the plan's stop %s: the bracket's is the one "
                             "the broker uses" % (_p(leg_stop), _p(plan_stop)))
            if stop and not leg_stop:
                warns.append("the stop %s is in the plan only, not at the broker: set a stop alert "
                             "(india-alerts: alerts.py add --from-plan)" % _p(stop))
            if not stop:
                if c.get("require_stop", True):
                    later.append("stop: no stop. Every entry needs one (\"require_stop\": true): a bracket "
                                 "stop_loss_stop_price, from india-exit and india-budget")
                else:
                    warns.append("no stop: the max loss is not capped, so it is not counted in the daily loss")
            elif ref:
                if (long and stop >= ref - CENT) or (not long and stop <= ref + CENT):
                    later.append("stop: the stop %s must be %s the entry %s for a %s"
                                 % (_p(stop), "below" if long else "above", _p(ref), side))
                else:
                    risk_c = int(round(abs(ref - stop) * 100))
                    risk_ps = risk_c / 100.0
                    shares = q if q is not None else ((value or 0) / ref)
                    price_loss = round(shares * risk_ps, 2)
                    charges = round_trip_charges(shares, ref, stop, plan.get("product") or c.get("product") or "MIS")
                    max_loss = round(price_loss + charges, 2)
                    cap = _f(c.get("max_loss_per_trade_inr"))
                    if cap and max_loss > cap + CENT:
                        later.append("loss: %s shares x %s risk a share = %s, plus %s charges = %s at the stop, over your %s "
                                     "max loss per trade" % (_num(shares), _p(risk_ps), money(price_loss),
                                                          money(charges), money(max_loss), money(cap)))
                    min_rr = _f(c.get("min_reward_risk"))
                    if target:
                        if (long and target <= ref + CENT) or (not long and target >= ref - CENT):
                            later.append("target: the target %s must be %s the entry %s"
                                         % (_p(target), "above" if long else "below", _p(ref)))
                        else:
                            rr = round(int(round(abs(target - ref) * 100)) / float(risk_c), 2)
                            if min_rr and rr < min_rr - 1e-9:
                                later.append("reward:risk: %.2f (target %s, entry %s, stop %s) is under your "
                                             "minimum %s" % (rr, _p(target), _p(ref), _p(stop), _num(min_rr)))
                    elif min_rr:
                        later.append("reward:risk: no target to measure it against (min_reward_risk %s)"
                                     % _num(min_rr))
            daily = _f(c.get("max_daily_loss_inr"))
            if daily and max_loss is not None:
                used = loss_today + batch_loss
                if used + max_loss > daily + CENT:
                    later.append("daily loss: %s already at risk today plus %s for this one = %s, over your %s "
                                 "daily loss limit" % (money(used), money(max_loss), money(used + max_loss),
                                                       money(daily)))
            cap_t = int(c.get("max_trades_per_day") or 0)
            if cap_t and len(entries_today) + batch_entries >= cap_t:
                later.append("trades: %d entries placed today plus %d passed earlier in this batch, your limit "
                             "is %d a day" % (len(entries_today), batch_entries, cap_t))
            later.extend(win_reasons)
            if c.get("pdt_guard") and pdt_n >= 3:
                later.append("pdt: %d day trades in the last 5 business days (%s); a 4th trips the "
                             "pattern-day-trader rule your broker applies (\"pdt_guard\": true)"
                             % (pdt_n, ", ".join(pdt_list)))
            if stop and ref and risk_ps:
                info.append("entry %s (%s), stop %s, target %s: risk %s a share"
                            % (_p(ref), REF_WORDS.get(ref_from, ref_from), _p(stop),
                               _p(target) if target else "none", _p(risk_ps)))
                info.append("max loss %s incl. %s charges%s, reward:risk %s%s"
                            % (money(max_loss), money(charges), (" (limit %s)" % money(c["max_loss_per_trade_inr"]))
                               if _f(c.get("max_loss_per_trade_inr")) else "",
                               ("%.2f" % rr) if rr is not None else "n/a",
                               (" (min %s)" % _num(c["min_reward_risk"])) if _f(c.get("min_reward_risk")) else ""))
            if daily or cap_t:
                info.append("today before this: %d of %s trades, %s of %s daily loss"
                            % (len(entries_today) + batch_entries, cap_t or "unlimited",
                               money(loss_today + batch_loss), money(daily) if daily else "no limit on"))

        # duplicates and the daily order limit
        key = (sym, side)
        if key in seen:
            later.append("duplicate: a second %s %s in this batch" % (side, sym))
        if key in placed_keys:
            later.append("duplicate: a %s %s was already placed today" % (side, sym))
        passed_so_far = sum(1 for r in results if r["verdict"] == "PASS")
        cap_n = int(c.get("max_orders_per_day") or 0)
        if cap_n and count_today + passed_so_far >= cap_n:
            later.append("daily limit: %d placed today plus %d passed earlier in this batch, "
                         "your limit is %d a day" % (count_today, passed_so_far, cap_n))
        seen.add(key)

        if kind == "entry":
            reasons.extend(later)
        else:
            warns.extend("exit, not blocked: " + x for x in later)

        verdict = "BLOCK" if reasons else "PASS"
        if verdict == "PASS":
            if kind == "entry" and side in ("buy", "sell"):
                batch_entries += 1
                batch_loss += max_loss or 0.0
            if side == "buy":
                if value is not None:
                    acct["cash"] -= value
                    acct["values"][sym] = acct["values"].get(sym, 0.0) + value
                if q is not None:
                    acct["shares"][sym] = held + q
                elif ref and value is not None:
                    acct["shares"][sym] = held + value / ref
            elif side == "sell":
                if value is not None:
                    acct["cash"] += value
                    acct["values"][sym] = max(acct["values"].get(sym, 0.0) - value, 0.0)
                if q is not None:
                    acct["shares"][sym] = held - q
                elif ref and value is not None:
                    acct["shares"][sym] = held - value / ref
        results.append({
            "index": i, "symbol": sym, "side": side, "kind": kind,
            "amount": money(_f(notional) or 0) if notional is not None else ("%s shares" % qty),
            "value_usd": round(value, 2) if value is not None else None,
            "entry_ref": round(ref, 2) if ref else None, "entry_ref_from": ref_from,
            "stop": stop, "target": target, "risk_per_share": risk_ps, "max_loss": max_loss,
            "reward_risk": rr, "fingerprint": fingerprint(o), "verdict": verdict,
            "reasons": reasons, "warnings": warns, "info": info,
        })

    return {
        "date": today,
        "now_new_york": now_et.strftime("%Y-%m-%d %H:%M"),
        "paper": bool(c.get("paper", True)),
        "results": results,
        "pass": sum(1 for r in results if r["verdict"] == "PASS"),
        "block": sum(1 for r in results if r["verdict"] == "BLOCK"),
        "warnings": top_warn,
        "cash_after": round(acct["cash"], 2),
        "today": {"orders_placed": count_today, "entries_placed": len(entries_today),
                  "loss_at_risk": round(loss_today, 2), "day_trades_5d": pdt_n if c.get("pdt_guard") else None},
    }


def _pct(x):
    x = float(x)
    return str(int(x)) if x == int(x) else ("%.2f" % x)


def _num(x):
    x = float(x)
    return str(int(x)) if x == int(x) else ("%.4f" % x).rstrip("0")


def report(res):
    lines = []
    for w in res["warnings"]:
        lines.append("WARNING: " + w)
    if res["warnings"]:
        lines.append("")
    for r in res["results"]:
        lines.append("%-5s #%d %s %s %s, %s" % (r["verdict"], r["index"], r["side"], r["symbol"], r["amount"],
                                                r["kind"]))
        for x in r.get("info", []):
            lines.append("          " + x)
        for x in r["reasons"]:
            lines.append("        - " + x)
        for x in r["warnings"]:
            lines.append("        ~ " + x)
    lines.append("")
    lines.append("%d passed, %d blocked at %s IST. Cash after the passed orders: %s (%s account)."
                 % (res["pass"], res["block"], res["now_new_york"], money(res["cash_after"]),
                    "paper" if res["paper"] else "LIVE"))
    if res["block"]:
        lines.append("Blocked orders do not go to the broker. Fix the order or your rules, then check again.")
    else:
        lines.append("Every order passed. india-broker still asks you yes or no for each one.")
    lines.append("Education and tooling, not financial advice.")
    return "\n".join(lines)


def load_prices(pdoc):
    """prices.json -> ({SYM: price}, {SYM: price time as naive UTC or None}).

    The price time is the quote's own time (detail.time), else when it was fetched
    (detail.fetched), else the file's as_of."""
    if not isinstance(pdoc, dict):
        return {}, {}
    prices = pdoc.get("prices", pdoc)
    if not isinstance(prices, dict):
        return {}, {}
    out, times = {}, {}
    as_of = parse_utc(pdoc.get("as_of"))
    detail = pdoc.get("detail") or {}
    for s, p in prices.items():
        if _f(p) is None:
            continue
        s = str(s).upper()
        out[s] = float(p)
        d = detail.get(s) or {}
        times[s] = parse_utc(d.get("time")) or parse_utc(d.get("fetched")) or as_of
    return out, times


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check proposed orders against your limits (india-risk).")
    ap.add_argument("--orders", default="trader-in/orders.json")
    ap.add_argument("--config", default="trader-in/config.json")
    ap.add_argument("--portfolio", default="trader-in/portfolio.json",
                    help="your account; if missing, a fresh account funded with the budget")
    ap.add_argument("--prices", default="trader-in/prices.json")
    ap.add_argument("--state", default="trader-in/state/broker.json", help="what india-broker placed today")
    ap.add_argument("--now", help="pretend it is this IST, e.g. \"2026-10-19 10:15\"")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today in IST)")
    ap.add_argument("--out", default="trader-in/state/risk.json", help="where the verdicts are recorded")
    ap.add_argument("--no-write", action="store_true", help="do not record the verdicts")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        now = parse_now(a.now)
        if a.today and not re.match(r"^\d{4}-\d{2}-\d{2}$", a.today):
            raise RiskError("--today wants a date like 2026-10-19")
        doc = read_json(a.orders, "orders file (run india-budget first)")
        orders = doc.get("orders", doc) if isinstance(doc, dict) else doc
        if not isinstance(orders, list) or not orders:
            raise RiskError("no orders in %s" % a.orders)
        cfg = read_json(a.config, "config", required=False) or {}
        portfolio = read_json(a.portfolio, "portfolio", required=False)
        pdoc = read_json(a.prices, "prices", required=False) or {}
        prices, times = load_prices(pdoc)
        state = read_json(a.state, "broker state", required=False)
        res = check(orders, cfg, portfolio, prices, state, a.today, now, times)
        if pdoc.get("as_of"):
            res["prices_as_of"] = pdoc["as_of"]
        if not a.no_write:
            d = os.path.dirname(a.out)
            if d:
                os.makedirs(d, exist_ok=True)
            rec = dict(res)
            rec["checked_at"] = datetime.datetime.now(datetime.timezone.utc).replace(
                microsecond=0, tzinfo=None).strftime("%Y-%m-%dT%H:%M:%SZ")
            rec["orders_file"] = a.orders
            tmp = a.out + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(rec, fh, indent=2)
                fh.write("\n")
            os.replace(tmp, a.out)
    except RiskError as e:
        print("check.py: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2) if a.json else report(res))
    return 1 if res["block"] else 0


if __name__ == "__main__":
    sys.exit(main())
