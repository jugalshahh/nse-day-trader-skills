#!/usr/bin/env python3
"""Builds the india-* skill scripts from the trader-* (US) ones.

    py -3 port.py            # rewrite every india-*/<script>.py from its trader-* source

It copies each US script and swaps the US market clock for the NSE one:
IST (UTC+5:30, no daylight saving), 09:15 to 15:30, the NSE trading holidays,
no early closes, Yahoo symbols with the .NS suffix. Hand edits that are
specific to one script live in PATCHES below, so a re-run reproduces them.
Anything a pattern does not find is reported, never skipped silently.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.dirname(HERE)

# NSE equity segment trading holidays (weekdays only). Source: Zerodha's
# holiday calendar (zerodha.com/marketintel/holiday-calendar, read 2026-12-12),
# which mirrors NSE's circular. NSE had not published 2027 by then: add it to
# trader/nse_holidays.json ({"2027-01-26": "Republic Day", ...}) when it does.
NSE_HOLIDAYS_SRC = '''NSE_HOLIDAYS = {  # weekday trading holidays, NSE equity segment (zerodha.com/marketintel/holiday-calendar, read 2026-12-12)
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
    """trader/nse_holidays.json (optional): {"2027-01-26": "Republic Day", ...}.
    Each year it names counts as a known calendar year from then on."""
    global CALENDAR_YEARS
    path = os.environ.get("NSE_HOLIDAYS_FILE") or os.path.join("trader", "nse_holidays.json")
    try:
        with open(path, encoding="utf-8") as fh:
            extra = json.load(fh)
    except (OSError, ValueError):
        return
    if isinstance(extra, dict):
        years = set(CALENDAR_YEARS)
        for k, v in extra.items():
            if re.match(r"^\\d{4}-\\d{2}-\\d{2}$", str(k)):
                NSE_HOLIDAYS[str(k)] = str(v)
                years.add(int(str(k)[:4]))
        CALENDAR_YEARS = tuple(sorted(years))


_load_extra_holidays()
NYSE_HOLIDAYS = NSE_HOLIDAYS  # the name the code below uses
NYSE_EARLY_CLOSE = {}  # NSE has no scheduled half days (Muhurat is a separate evening session, not supported)
'''

OFFSET_SRC = '''def eastern_offset(utc):
    """Hours from UTC for India (IST): always +5:30, no daylight saving."""
    return 5.5
'''

TO_UTC_SRC = '''def eastern_to_utc(local):
    """IST wall-clock time -> naive UTC."""
    return local - datetime.timedelta(hours=5.5)
'''

YAHOO_SRC = '''def yahoo_symbol(sym):
    """NSE symbol -> Yahoo: RELIANCE -> RELIANCE.NS. An index (^NSEI) or a
    symbol that already has .NS or .BO is left as it is."""
    s = str(sym).strip().upper()
    if s.startswith("^") or s.endswith(".NS") or s.endswith(".BO"):
        return s
    return s + ".NS"
'''

UTF8_SRC = '''
try:  # print the rupee sign on a Windows console too
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass
'''


def block(src, start_re):
    """Span of a top-level dict or def that starts with start_re."""
    m = re.search(start_re, src, re.M)
    if not m:
        return None
    i = m.start()
    if src[m.end() - 1] == "{":
        depth, j = 0, m.end() - 1
        while j < len(src):
            if src[j] == "{":
                depth += 1
            elif src[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        end = src.index("\n", j) + 1
        return i, end
    # a def: until the next line that starts at column 0 and is not blank
    nxt = re.compile(r"^\S", re.M)
    m2 = nxt.search(src, src.index("\n", i) + 1)
    end = m2.start() if m2 else len(src)
    # keep the blank lines between defs out of the replaced span
    while end > i and src[end - 2:end] == "\n\n":
        end -= 1
    return i, end


def replace_block(src, start_re, new, name, report):
    span = block(src, start_re)
    if not span:
        report.append("  - not found: " + name)
        return src
    return src[:span[0]] + new + src[span[1]:]


def sub(src, pattern, repl, name, report, count=0, flags=re.M):
    new, n = re.subn(pattern, repl, src, count=count, flags=flags)
    if n == 0:
        report.append("  - no match: " + name)
    return new


def common(src, report, script):
    if re.search(r"^NYSE_HOLIDAYS = \{", src, re.M):
        src = replace_block(src, r"^NYSE_HOLIDAYS = \{", "", "NYSE_HOLIDAYS", report)
        src = replace_block(src, r"^NYSE_EARLY_CLOSE = \{", "", "NYSE_EARLY_CLOSE", report)
        src = re.sub(r"^CALENDAR_YEARS = \(2026, 2027\)\n", "", src, flags=re.M)
        # the holiday block goes right after the imports
        m = list(re.finditer(r"^(import|from) .*\n", src, re.M))
        at = m[-1].end()
        src = src[:at] + "\n" + NSE_HOLIDAYS_SRC + src[at:]
    elif re.search(r"^NYSE_EARLY_CLOSE = \{", src, re.M):
        src = replace_block(src, r"^NYSE_EARLY_CLOSE = \{", "NYSE_EARLY_CLOSE = {}  # NSE has no scheduled half days\n",
                            "NYSE_EARLY_CLOSE", report)
    if "def eastern_offset" in src:
        src = replace_block(src, r"^def eastern_offset\(", OFFSET_SRC, "eastern_offset", report)
    if "def eastern_to_utc" in src:
        src = replace_block(src, r"^def eastern_to_utc\(", TO_UTC_SRC, "eastern_to_utc", report)
    if "def _nth_sunday" in src:
        src = replace_block(src, r"^def _nth_sunday\(", "", "_nth_sunday", report)
    if re.search(r"^def yahoo_symbol\(", src, re.M):
        src = replace_block(src, r"^def yahoo_symbol\(", YAHOO_SRC, "yahoo_symbol", report)
    src = re.sub(r"^OPEN = datetime\.time\(9, 30\)", "OPEN = datetime.time(9, 15)", src, flags=re.M)
    src = re.sub(r"^CLOSE = datetime\.time\(16, 0\)", "CLOSE = datetime.time(15, 30)", src, flags=re.M)
    # make sure json and re are imported (the holiday loader uses them)
    for mod in ("json", "re", "os", "sys"):
        if not re.search(r"^import %s$" % mod, src, re.M):
            src = re.sub(r"^import datetime\n", "import datetime\nimport %s\n" % mod, src, count=1, flags=re.M) \
                if re.search(r"^import datetime\n", src, re.M) else re.sub(r"^(import \w+\n)", r"\1import %s\n" % mod, src, count=1, flags=re.M)
    # Yahoo symbols: RELIANCE -> RELIANCE.NS everywhere the US code made BRK.B -> BRK-B
    src = src.replace('sym.upper().replace(".", "-")', "yahoo_symbol(sym)")
    src = src.replace('msym != sym.replace(".", "-")', "msym != yahoo_symbol(sym)")
    # utf-8 console, and yahoo_symbol for the scripts that had none
    m = list(re.finditer(r"^(import|from) .*\n", src, re.M))
    at = m[-1].end()
    extra = UTF8_SRC
    if "yahoo_symbol(" in src and not re.search(r"^def yahoo_symbol\(", src, re.M):
        extra += "\n\n" + YAHOO_SRC
    src = src[:at] + extra + src[at:]
    # wording
    words = [
        (r"New York time", "IST"),
        (r"New York", "IST"),
        (r"\bnyse\.com\b", "nseindia.com"),
        (r"\bNYSE\b", "NSE"),
        (r"%s ET\b", "%s IST"),
        (r"(\d) ET\b", r"\1 IST"),
        (r"\bET\)", "IST)"),
        (r" ET\"", " IST\""),
        (r" ET'", " IST'"),
        (r" ET\. ", " IST. "),
        (r"US\$", "Rs "),
    ]
    for a, b in words:
        src = re.sub(a, b, src)
    # session times and the India defaults: first entry 09:30 (the 15-minute
    # range is 9:15 to 9:30), no new entries after 15:00, flat by 15:10 (ahead
    # of the 15:20 MIS square-off)
    times = [
        (r"the 9:30, 9:35 and 9:40", "the 9:15, 9:20 and 9:25"),
        (r"the 9:30 bar", "the 9:15 bar"),
        (r"9:30 to (%s|the cutoff|the close)", r"9:15 to \1"),
        (r"9:30 to 4:00", "9:15 to 3:30"),
        (r"9:30 to 16:00", "9:15 to 15:30"),
        (r"09:30 to 16:00", "09:15 to 15:30"),
        (r"opens at 9:30", "opens at 9:15"),
        (r'"%s 09:30"', '"%s 09:15"'),
        (r"9:30-9:45", "9:15-9:30"),
        (r"\b4:00 PM\b", "3:30 PM"),
        (r'"no_entries_before": "09:45"', '"no_entries_before": "09:30"'),
        (r'"no_entries_after": "15:30"', '"no_entries_after": "15:00"'),
        (r'"flat_by": "15:55"', '"flat_by": "15:10"'),
        (r'or "15:55"', 'or "15:10"'),
        (r"default 15:55", "default 15:10"),
        (r"\(09:45\)", "(09:30)"),
        (r"before 9:45", "before 9:30"),
        (r"\(15:30\), IST", "(15:00), IST"),
        (r"default 15:30\)", "default 15:00)"),
        (r"config no_entries_after, 15:30", "config no_entries_after, 15:00"),
    ]
    times += [
        (r"\b15:55\b", "15:10"),
        (r'"16:00"', '"15:30"'),
        (r"default 16:00", "default 15:30"),
        (r'"%s%\+03d:00" % \(to_eastern\(now_utc\)\.replace\(microsecond=0\)\.isoformat\(\), off\)',
         '"%s+05:30" % to_eastern(now_utc).replace(microsecond=0).isoformat()'),
        (r"10:15:00-04:00", "10:15:00+05:30"),
    ]
    for a, b in times:
        src = re.sub(a, b, src)
    return src


def dollars(src):
    """$ in printed strings -> ₹, but not in regexes or the ${VAR} of an env reference."""
    out = []
    for line in src.split("\n"):
        if re.search(r"re\.(compile|match|search|sub|findall|fullmatch)|\$\{|r\"|r'", line):
            out.append(line)
            continue
        out.append(re.sub(r"\$(?=[%{\d\-(])", "₹", line).replace('"$"', '"₹"').replace("'$'", "'₹'"))
    return "\n".join(out)


# ---------------------------------------------------------------- per script

def folder(src):
    """trader/ -> trader-in/: the India skills keep their own files (a rupee
    budget, its own plan, orders and state) next to the US ones."""
    src = re.sub(r'^UA = "Mozilla/5\.0 \(compatible; day-trader-skill/2\.0;[^"]*"',
                 'UA = "india-trader-skill/1.0 (personal research script; NSE data)"', src, flags=re.M)
    src = re.sub(r"(?<![\w-])trader/", "trader-in/", src)
    src = re.sub(r"\b(max_order|min_order|max_loss_per_trade|max_daily_loss)_usd\b", r"\1_inr", src)
    src = re.sub(r"\btrader-(scanner|news|entry|exit|timemachine|budget|risk|broker|alerts|analyst)\b",
                 r"india-\1", src)
    src = re.sub(r"\btrader-pelosi\b", "india-insider", src)
    src = re.sub(r"os\.path\.join\(\"trader\",", 'os.path.join("trader-in",', src)
    src = re.sub(r"os\.path\.join\('trader',", "os.path.join('trader-in',", src)
    return src


SCAN_UNIVERSE = r'''
# ---------------------------------------------------------------- universe

# NSE's list of every listed equity: SYMBOL, NAME OF COMPANY, SERIES, DATE OF
# LISTING, PAID UP VALUE, MARKET LOT, ISIN NUMBER, FACE VALUE.
EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
EQUITY_FILE = "EQUITY_L.csv"
TICKER = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")
KEEP_SERIES = ("EQ",)  # EQ trades intraday; BE / BZ are trade-for-trade (delivery only), SM / ST are SME boards


def parse_equity_list(text):
    """EQUITY_L.csv -> rows (dicts with stripped keys)."""
    import csv
    import io
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows or "SYMBOL" not in [k.strip() for k in rows[0].keys()]:
        raise ScanError("not NSE's EQUITY_L.csv (no SYMBOL column)")
    return [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]


def classify(row, series=KEEP_SERIES):
    sym = row.get("SYMBOL", "").upper()
    if not TICKER.match(sym):
        return "not a plain symbol"
    s = row.get("SERIES", "")
    if s not in series:
        return "series " + (s or "blank")
    return "keep"


def build_universe(texts, series=KEEP_SERIES):
    """{EQUITY_L.csv: text} -> (kept [(SYM, name)], counts, created)."""
    if EQUITY_FILE not in texts:
        raise ScanError("missing " + EQUITY_FILE)
    rows = parse_equity_list(texts[EQUITY_FILE])
    kept, counts = {}, {"rows": len(rows)}
    for r in rows:
        why = classify(r, series)
        counts[why] = counts.get(why, 0) + 1
        if why == "keep":
            kept[r["SYMBOL"].upper()] = " ".join(r.get("NAME OF COMPANY", "").split())
    return sorted(kept.items()), counts, None


# ---------------------------------------------------------------- daily setups
'''

SCAN_CMD_UNIVERSE = r'''def cmd_universe(a):
    t0 = time.time()
    series = tuple(s.strip().upper() for s in (a.series or "EQ").split(",") if s.strip())
    if a.offline:
        p = os.path.join(a.offline, EQUITY_FILE) if os.path.isdir(a.offline) else a.offline
        if not os.path.exists(p):
            raise ScanError("no %s at %s" % (EQUITY_FILE, a.offline))
        with open(p, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    else:
        try:
            text = http_get(EQUITY_URL, timeout=60)
        except urllib.error.HTTPError as e:
            raise ScanError("nsearchives.nseindia.com answered HTTP %d for %s" % (e.code, EQUITY_FILE))
        except (urllib.error.URLError, OSError) as e:
            raise ScanError("could not reach nsearchives.nseindia.com: %s" % getattr(e, "reason", e))
    kept, counts, _ = build_universe({EQUITY_FILE: text}, series)
    if not a.no_write:
        d = os.path.dirname(a.out)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            for sym, name in kept:
                fh.write("%s|%s\n" % (sym, name))
    dropped = {k: v for k, v in counts.items() if k not in ("keep", "rows")}
    if a.json:
        print(json.dumps({"count": len(kept), "rows": counts.get("rows", 0), "series": list(series),
                          "dropped": dropped, "out": None if a.no_write else a.out,
                          "seconds": round(time.time() - t0, 1)}, indent=2))
    else:
        print("NSE equity list (%s), read %s IST: %s rows." % (
            EQUITY_URL, to_eastern(utc_now_naive()).strftime("%Y-%m-%d %H:%M"), "{:,}".format(counts.get("rows", 0))))
        print("Kept %s NSE equities in series %s." % ("{:,}".format(len(kept)), ", ".join(series)))
        if dropped:
            print("Dropped: " + ", ".join("%s %s" % ("{:,}".format(v), k)
                                          for k, v in sorted(dropped.items(), key=lambda kv: -kv[1])) + ".")
        if not a.no_write:
            print("Wrote %s (one SYMBOL|Name a line)." % a.out)
    return 0 if kept else 1


def utc_now_naive():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None)


'''


def p_scanner(src, rep):
    span_a = src.find("\n# ---------------------------------------------------------------- universe")
    span_b = src.find("\n# ---------------------------------------------------------------- daily setups")
    if span_a < 0 or span_b < 0:
        rep.append("  - scanner: universe section not found")
    else:
        end = src.index("\n", span_b + 1) + 1
        src = src[:span_a] + "\n" + SCAN_UNIVERSE + src[end:]
    src = replace_block(src, r"^def cmd_universe\(", SCAN_CMD_UNIVERSE, "cmd_universe", rep)
    src = replace_block(src, r"^def to_yahoo\(", YAHOO_SRC.replace("def yahoo_symbol", "def to_yahoo"), "to_yahoo", rep)
    src = sub(src, r'^NASDAQ_FILES = .*\n^NASDAQ_URL = .*\n', "", "NASDAQ consts", rep)
    src = src.replace('"${:,.2f}".format(x)', '"₹{:,.2f}".format(x)')
    src = sub(src, r'p = sub\.add_parser\("universe", help=.*\)',
              'p = sub.add_parser("universe", help="download NSE\'s equity list -> trader-in/universe.txt")', "universe help", rep)
    src = sub(src, r'p\.add_argument\("--offline", metavar="DIR", help="a folder with nasdaqlisted\.txt and otherlisted\.txt"\)',
              'p.add_argument("--offline", metavar="PATH", help="a saved EQUITY_L.csv (or a folder holding one)")\n'
              '    p.add_argument("--series", default="EQ", help="NSE series to keep, comma-separated (EQ; add BE for trade-for-trade)")',
              "universe offline", rep)
    # M&M, BAJAJ-AUTO: escape the symbol list (an & would end the query string)
    src = sub(src, r'",".join\(to_yahoo\(s\) for s in symbols\), rng, interval\)',
              'urllib.parse.quote(",".join(to_yahoo(s) for s in symbols), safe=",.^-"), rng, interval)', "spark quote", rep)
    src = sub(src, r'return "/v8/finance/chart/%s\?range=%s&interval=%s" % \(to_yahoo\(sym\), rng, interval\)',
              'return "/v8/finance/chart/%s?range=%s&interval=%s" % (urllib.parse.quote(to_yahoo(sym), safe=".^-"), rng, interval)',
              "chart quote", rep)
    src = sub(src, r"^import urllib\.error\n", "import urllib.error\nimport urllib.parse\n", "urllib.parse", rep, count=1)
    # Yahoo leaves the latest NSE daily close null in spark; meta carries it
    src = sub(src, r'(    return \{"t": list\(t\), "c": col\("close"\) or \[None\] \* n, "o": col\("open"\), "h": col\("high"\),\n'
                   r'            "l": col\("low"\), "v": col\("volume"\), "meta": res\.get\("meta"\) or \{\}\})',
              '    c = col("close") or [None] * n\n'
              '    meta = res.get("meta") or {}\n'
              '    if n and c[-1] is None and meta.get("dataGranularity") == "1d" and meta.get("regularMarketPrice") \\\n'
              '            and (meta.get("regularMarketTime") or 0) >= t[-1]:\n'
              '        c[-1] = meta["regularMarketPrice"]  # NSE: the newest daily close sits only in meta\n'
              '    return {"t": list(t), "c": c, "o": col("open"), "h": col("high"),\n'
              '            "l": col("low"), "v": col("volume"), "meta": meta}',
              "spark last close", rep)
    # rupee thresholds: a ₹50 floor and 2 lakh shares a day
    src = src.replace("common(p, 5.0, 1000000)", "common(p, 50.0, 200000)").replace("common(p, 5.0, 0)", "common(p, 50.0, 0)")
    src = src.replace("/trader-news TICKER", "/india-news SYMBOL").replace("/trader-entry TICKER", "/india-entry SYMBOL")
    src = src.replace("Chart Scanner (trader-scanner)", "Chart Scanner for NSE (india-scanner)")
    return src


def p_timemachine(src, rep):
    src = sub(src, r"^OPEN_MIN = 9 \* 60 \+ 30", "OPEN_MIN = 9 * 60 + 15", "OPEN_MIN", rep)
    src = sub(src, r"^CLOSE_MIN = 16 \* 60", "CLOSE_MIN = 15 * 60 + 30", "CLOSE_MIN", rep)
    src = sub(src, r"^SESSION_BARS = 78 .*$", "SESSION_BARS = 75    # 9:15 to 15:30 in 5-minute bars", "SESSION_BARS", rep)
    src = src.replace("78 bars", "75 bars").replace("all 78 bars", "all 75 bars").replace(">= 390", ">= 375")
    return src


NSE_TICK_SRC = '''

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
'''

TICK_SRC = NSE_TICK_SRC + '''

TICK = Decimal("0.05")  # set per plan from nse_tick() in build_plan


def floor_tick(x):
    \"\"\"A long's stop: down to the tick, away from the entry.\"\"\"
    return (D(x) / TICK).to_integral_value(rounding=ROUND_FLOOR) * TICK


def tick(x):
    \"\"\"A target: half up to the tick.\"\"\"
    return ((D(x) / TICK).to_integral_value(rounding=ROUND_HALF_UP) * TICK).quantize(CENT)


def money('''


def p_exit(src, rep):
    src = sub(src, r"\n\ndef money\(", TICK_SRC, "money anchor", rep, count=1)
    src = sub(src, r"    stop = floor_cents\(raw\)\n    if stop != D\(raw\):\n"
                   r"        detail = \(detail \+ \", rounded down\" if detail else \"₹%s rounded down\" % num\(raw\)\)",
              '    stop = floor_tick(raw).quantize(CENT)\n    if stop != D(raw):\n'
              '        detail = (detail + ", rounded down to the ₹%.2f tick" % TICK if detail\n'
              '                  else "₹%s rounded down to the ₹%.2f tick" % (num(raw), TICK))',
              "stop tick", rep)
    src = sub(src, r"target = cents\(e \+ target_param \* risk\)", "target = tick(e + target_param * risk)", "target tick", rep)
    src = sub(src, r"target = cents\(target_param\)", "target = tick(target_param)", "own target tick", rep)
    src = sub(src, r"    c = compute\(info\[\"entry\"\], stop_rule",
              '    global TICK\n    TICK, tick_basis = nse_tick(info["symbol"], day, info["entry"])\n'
              '    c = compute(info["entry"], stop_rule', "set tick", rep, count=1)
    src = sub(src, r'"stop_detail": c\["stop_detail"\], ',
              '"stop_detail": c["stop_detail"], "tick": float(TICK), "tick_basis": tick_basis, ', "plan tick", rep, count=1)
    src = sub(src, r'    out.append\("  Reward:risk   %s" % ratio\(plan\["reward_risk"\]\)\)\n',
              '    out.append("  Reward:risk   %s" % ratio(plan["reward_risk"]))\n'
              '    if plan.get("tick"):\n'
              '        out.append("  Tick          ₹%.2f  %s" % (plan["tick"], plan.get("tick_basis") or ""))\n',
              "show tick", rep, count=1)
    return src


NSE_SYM = r"^[A-Z0-9][A-Z0-9&\-]{0,19}(\.(NS|BO))?$"

CHARGES_SRC = '''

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
'''


def add_charges(src, rep):
    m = re.search(r"^def money\(", src, re.M)
    if not m:
        rep.append("  - no money() to put the charges before")
        return src
    return src[:m.start()] + CHARGES_SRC.lstrip("\n") + "\n\n" + src[m.start():]


def p_budget(src, rep):
    src = add_charges(src, rep)
    src = sub(src, r'(    qty = max\(0, min\(l\["shares"\] for l in limits\)\)\n)',
              r'\1'
              '    product = str(c.get("product") or "MIS").upper()\n'
              '    charges = round_trip_charges(qty, ref, stop, product)\n'
              '    if max_loss:\n'
              '        trimmed = qty\n'
              '        while trimmed > 0 and trimmed * risk + charges > max_loss + 0.005:\n'
              '            trimmed -= 1\n'
              '            charges = round_trip_charges(trimmed, ref, stop, product)\n'
              '        if trimmed < qty:\n'
              '            for l in limits:\n'
              '                if l["name"] == "max loss":\n'
              '                    l["shares"] = trimmed\n'
              '                    l["how"] += " (fewer, to fit the charges)"\n'
              '            qty = trimmed\n',
              "budget charges", rep)
    src = sub(src, r'    loss = round\(qty \* risk_c / 100\.0, 2\)',
              '    loss = round(qty * risk_c / 100.0 + charges, 2)', "budget loss", rep)
    src = sub(src, r'("cost": cost, "max_loss": loss, )',
              r'\1"charges": charges, "price_loss": round(qty * risk_c / 100.0, 2), "product": product, ', "budget fields", rep)
    src = sub(src, r'lines\.append\("Size: %d shares of %s = %s at %s\. Max loss at the stop: %d x %s = %s\."\n'
                   r'\s+% \(s\["qty"\], s\["symbol"\], money\(s\["cost"\]\), _price\(s\["entry"\]\), s\["qty"\],\n'
                   r'\s+_price\(s\["risk_per_share"\]\), money\(s\["max_loss"\]\)\)\)',
              'lines.append("Size: %d shares of %s = %s at %s (%s). Max loss at the stop: %d x %s = %s, plus %s '
              'charges to buy and sell = %s."\n'
              '                 % (s["qty"], s["symbol"], money(s["cost"]), _price(s["entry"]), s["product"], s["qty"],\n'
              '                    _price(s["risk_per_share"]), money(s["price_loss"]), money(s["charges"]), money(s["max_loss"])))',
              "budget report", rep)
    src = sub(src, r'("risk_per_share": s\["risk_per_share"\], "max_loss": s\["max_loss"\], )',
              r'\1"charges": s["charges"], "product": s["product"], ', "budget order plan", rep)
    src = src.replace('"broker": "alpaca",', '"broker": "stockgpt",\n    "product": "MIS",')
    src = sub(src, r'why = \("%s on %s: %d shares, bound by your %s \(%d x %s = %s at the stop\)"',
              'why = (("%s on %s: %d shares, bound by your %s (%d x %s + " + money(s["charges"]) + " charges = %s at the stop)")',
              "budget why", rep)
    return src


def p_risk_loss(src, rep):
    src = add_charges(src, rep)
    src = sub(src, r'(                    max_loss = round\(shares \* risk_ps, 2\)\n)',
              '                    price_loss = round(shares * risk_ps, 2)\n'
              '                    charges = round_trip_charges(shares, ref, stop, plan.get("product") or c.get("product") or "MIS")\n'
              '                    max_loss = round(price_loss + charges, 2)\n',
              "risk charges", rep)
    src = sub(src, r'later\.append\("loss: %s shares x %s risk a share = %s at the stop, over your %s max loss "\n'
                   r'\s+"per trade" % \(_num\(shares\), _p\(risk_ps\), money\(max_loss\), money\(cap\)\)\)',
              'later.append("loss: %s shares x %s risk a share = %s, plus %s charges = %s at the stop, over your %s "\n'
              '                                     "max loss per trade" % (_num(shares), _p(risk_ps), money(price_loss),\n'
              '                                                          money(charges), money(max_loss), money(cap)))',
              "risk loss msg", rep)
    src = sub(src, r'info\.append\("max loss %s%s, reward:risk %s%s"\n\s+% \(money\(max_loss\), ',
              'info.append("max loss %s incl. %s charges%s, reward:risk %s%s"\n'
              '                            % (money(max_loss), money(charges), ', "risk info", rep)
    src = sub(src, r'^(\s+)max_loss = risk_ps = rr = stop = target = None\n',
              r'\1max_loss = risk_ps = rr = stop = target = None\n\1charges = 0.0\n', "risk charges init", rep, count=1)
    return src


def p_risk(src, rep):
    src = sub(src, r'^TICKER = re\.compile\(r"\^\[A-Z\]\{1,5\}\(\[\.\\-\]\[A-Z\]\{1,2\}\)\?\$"\)',
              'TICKER = re.compile(r"%s")  # NSE: RELIANCE, M&M, BAJAJ-AUTO, RELIANCE.NS' % NSE_SYM, "risk TICKER", rep)
    src = src.replace("does not look like a US stock or ETF ticker; ", "does not look like an NSE equity symbol; ")
    src = src.replace("this pack trades stocks and ETFs only", "this pack trades NSE cash equities only")
    return src


TM_FULL = '''MAX_FILL = 3   # Yahoo's NSE 5-min feed often leaves a bar empty near 15:15-15:20, even for RELIANCE
FILLED = []    # [(date, slots filled)] of the last full_sessions() call


def full_sessions(days, before):
    """Full sessions (all 75 bars) strictly before the plan's date, oldest first,
    and the short ones that were left out. A session missing at most MAX_FILL
    bars after its first one keeps them as flat bars at the close before (no
    move, no volume): a gap in Yahoo's NSE feed, not a halt. FILLED lists them."""
    del FILLED[:]
    full, short = [], []
    for d in sorted(days):
        if d >= before:
            continue
        s = days[d]
        missing = [i for i in range(SESSION_BARS) if i not in s]
        if missing and 0 not in missing and len(missing) <= MAX_FILL:
            for i in missing:
                prev = s[i - 1]
                s[i] = dict(prev, slot=i, o=prev["c"], h=prev["c"], l=prev["c"], v=0, filled=True,
                            start="%02d:%02d" % divmod(OPEN_MIN + 5 * i, 60))
            FILLED.append((d, len(missing)))
        if all(i in s for i in range(SESSION_BARS)):
            full.append((d, [s[i] for i in range(SESSION_BARS)]))
        else:
            short.append({"date": d, "bars": len(s)})
    return full, short
'''


def p_timemachine2(src, rep):
    src = p_timemachine(src, rep)
    src = replace_block(src, r"^def full_sessions\(", TM_FULL, "full_sessions", rep)
    src = sub(src, r'(    lines\.append\(doc\["note"\] \+ " Repeat this run with --seed %d\." % m\["seed"\]\))',
              '    if FILLED:\n'
              '        lines.append("Filled %d empty bar(s) in %d session(s) as flat bars at the close before '
              '(gaps in Yahoo\'s NSE feed, at most %d a session)." % (sum(n for _, n in FILLED), len(FILLED), MAX_FILL))\n'
              r'\1', "tm filled note", rep)
    src = sub(src, r're\.match\(r"\^\[A-Z\]\[A-Z0-9\.\\-\]\{0,9\}\$", sym\)',
              're.match(r"%s", sym)' % NSE_SYM, "tm symbol", rep)
    return src


ALERTS_STOCKGPT = '''def stockgpt_url(sym):
    """StockGPT's own quote (the user's paper broker): /api/market/quote/RELIANCE."""
    base = (os.environ.get("STOCKGPT_API_URL") or "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
    s = str(sym).upper()
    s = s[:-3] if s.endswith(".NS") else s
    return "%s/api/market/quote/%s" % (base, urllib.parse.quote(s, safe=""))
'''

ALERTS_PARSE = '''def parse_stockgpt(text, sym):
    """StockGPT quote JSON -> quote. A simulated price is refused: alerts ring on real prices only."""
    try:
        d = json.loads(text)
    except ValueError:
        raise AlertError("StockGPT sent no JSON for %s" % sym)
    if not isinstance(d, dict) or d.get("ltp") in (None, ""):
        raise AlertError("StockGPT has no quote for %s (check the NSE symbol)" % sym)
    if d.get("is_simulated"):
        raise AlertError("StockGPT's price for %s is simulated (market closed or no feed): not used for alerts" % sym)
    t = d.get("timestamp")
    when = to_eastern(utc_of(t)).strftime("%Y-%m-%d %H:%M") if isinstance(t, (int, float)) else ""
    return {"symbol": sym.upper(), "price": float(d["ltp"]), "open": d.get("open"), "high": d.get("high"),
            "low": d.get("low"), "prev_close": d.get("prev_close"), "time": when, "source": "stockgpt"}
'''


def p_alerts(src, rep):
    src = replace_block(src, r"^def stooq_url\(", ALERTS_STOCKGPT, "stooq_url", rep)
    src = replace_block(src, r"^def parse_stooq\(", ALERTS_PARSE, "parse_stooq", rep)
    src = src.replace('ext = "csv" if source == "stooq" else "json"', 'ext = "json"')
    src = src.replace('text = fetch(stooq_url(sym)) if source == "stooq" else fetch_yahoo(sym)',
                      'text = fetch(stockgpt_url(sym)) if source == "stockgpt" else fetch_yahoo(sym)')
    src = src.replace('quotes[sym] = parse_stooq(text, sym) if source == "stooq" else parse_yahoo(text, sym)',
                      'quotes[sym] = parse_stockgpt(text, sym) if source == "stockgpt" else parse_yahoo(text, sym)')
    src = src.replace('choices=["yahoo", "stooq"]', 'choices=["yahoo", "stockgpt"]')
    src = sub(src, r"  stooq   https://stooq\.com.*\n.*kept for when it is back\)\n",
              "  stockgpt  your StockGPT API's /api/market/quote/RELIANCE (STOCKGPT_API_URL to\n"
              "          point elsewhere; a simulated price is refused)\n", "alerts doc", rep)
    if "import urllib.parse" not in src:
        src = re.sub(r"^import urllib\.request\n", "import urllib.parse\nimport urllib.request\n", src, count=1, flags=re.M)
    if "def utc_of" not in src:
        src = src.replace(ALERTS_PARSE.split("\n")[0], "def utc_of(ts):\n"
                          "    return datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=int(ts))\n\n\n"
                          + ALERTS_PARSE.split("\n")[0], 1)
    return src


def p_entry(src, rep):
    # the files carry the plain NSE symbol (RELIANCE), not Yahoo's RELIANCE.NS
    src = sub(src, r'return \{"symbol": str\(meta\.get\("symbol"\) or sym\)\.upper\(\),',
              'return {"symbol": re.sub(r"\\.NS$", "", str(meta.get("symbol") or sym).upper()),', "entry symbol", rep)
    src = sub(src, r'if ch\["symbol"\] != yahoo_symbol\(sym\):',
              'if yahoo_symbol(ch["symbol"]) != yahoo_symbol(sym):', "entry symbol check", rep)
    return src


def p_mcp(src, rep):
    src = sub(src, r'os\.path\.join\(os\.getcwd\(\), "trader"\)', 'os.path.join(os.getcwd(), "trader-in")', "mcp dir", rep)
    src = src.replace("(default: ./trader)", "(default: ./trader-in)")
    src = src.replace("New York day", "IST day")
    return src


NEWS_COLLECT = r'''STOCKGPT_API = (os.environ.get("STOCKGPT_API_URL") or "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
NSE_ANN = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
# NSE announcement subjects that can move a stock the way an 8-K item does
IMPORTANT_NSE = re.compile(
    r"financial results|outcome of board meeting|board meeting intimation|resignation|cessation|appointment of"
    r"|credit rating|pledge|insolvency|default|fraud|forensic|delisting|suspension|buyback|bonus|split"
    r"|rights issue|qualified institutions placement|\bqip\b|acquisition|amalgamation|merger|scheme of arrangement"
    r"|search|raid|show cause|penalty|order passed|cyber", re.I)


def _names():
    """{SYMBOL: company name} from trader-in/universe.txt (india-scanner), to match NSE's feed by name."""
    out = {}
    try:
        with open(os.path.join("trader-in", "universe.txt"), encoding="utf-8") as fh:
            for line in fh:
                sym, _, name = line.strip().partition("|")
                if sym:
                    out[sym.upper()] = name
    except OSError:
        pass
    return out


def _norm_name(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = re.sub(r"\b(limited|ltd|the|india|co|company|corporation|corp)\b", " ", s)
    return " ".join(s.split())


def _nse_time(text):
    """'12-Dec-2026 01:04:37' (IST) -> aware UTC."""
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            d = _dt.datetime.strptime((text or "").strip(), fmt)
            return (d - _dt.timedelta(hours=5, minutes=30)).replace(tzinfo=_dt.timezone.utc)
        except ValueError:
            continue
    return parse_time(text)


def parse_nse_announcements(data, watch):
    """NSE's announcements RSS (every listed company, newest first) -> items for the watched names."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("NSE announcements feed is not valid XML: %s" % exc)
    names = _names()
    want = {}
    for t, name in watch.items():
        n = _norm_name(name or names.get(t, ""))
        if n:
            want[n] = t
    out = []
    for it in root.iter("item"):
        company = _text(it, "title")
        t = want.get(_norm_name(company))
        if not t:
            continue
        desc = _text(it, "description")
        subject = desc.split("|SUBJECT:")[-1].strip() if "|SUBJECT:" in desc else desc
        link = _text(it, "link")
        out.append({"id": "nse:" + link, "source": "NSE filing", "kind": "filing", "ticker": t,
                    "title": "%s: %s" % (company, subject), "summary": desc, "link": link,
                    "important": bool(IMPORTANT_NSE.search(desc)), "time": _nse_time(_text(it, "pubDate"))})
    return out


def parse_stockgpt(data, ticker):
    """StockGPT's Stock News Finder (exact company matches only) -> items."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except ValueError:
        raise NewsError("StockGPT news for %s is not JSON" % ticker)
    if not isinstance(doc, dict) or doc.get("result_type") != "EXACT_STOCK":
        return []  # sector fallback or no match: not news about this stock
    out = []
    for a in doc.get("articles") or []:
        official = bool(a.get("is_official"))
        out.append({"id": "sgpt:" + str(a.get("id") or a.get("link")), "kind": "filing" if official else "headline",
                    "source": (a.get("source") or "StockGPT")[:13], "ticker": ticker,
                    "title": a.get("title") or "", "summary": a.get("summary") or "", "link": a.get("link") or "",
                    "important": official and bool(IMPORTANT_NSE.search((a.get("title") or "") + " " + (a.get("summary") or ""))),
                    "time": parse_time(a.get("published_at_raw"))})
    return out


def collect(fetcher, watch, state, sec=True, forms=(), count=20, errors=None):
    """Yahoo headlines (thin for NSE names), StockGPT's news finder (news plus
    official NSE/BSE filings, matched to the company), and NSE's own
    announcements feed (the newest filings of every company, matched by name)."""
    errors = [] if errors is None else errors
    items = []
    for t in sorted(watch):
        try:
            # quote it: M&M unescaped would ask Yahoo for "M" (Macy's)
            items += parse_rss(fetcher.get(YAHOO % urllib.parse.quote(yahoo_symbol(t), safe=".^-"),
                                           "yahoo-%s.xml" % t), t)
        except NewsError as exc:
            errors.append("Yahoo headlines for %s: %s" % (t, exc))
    if not sec:
        return items
    for t in sorted(watch):
        try:
            url = "%s/api/news/stock-search?symbol=%s&limit=%d" % (STOCKGPT_API, urllib.parse.quote(t, safe=""), count)
            items += parse_stockgpt(fetcher.get(url, "stockgpt-%s.json" % t), t)
        except NewsError as exc:
            errors.append("StockGPT news for %s: %s" % (t, exc))
    try:
        items += parse_nse_announcements(fetcher.get(NSE_ANN, "nse-announcements.xml"), watch)
    except NewsError as exc:
        errors.append("NSE announcements feed: %s" % exc)
    return items
'''


def p_news(src, rep):
    src = replace_block(src, r"^def collect\(", NEWS_COLLECT, "news collect", rep)
    src = src.replace("&region=US&lang=en-US", "&region=IN&lang=en-IN")
    src = sub(src, r'^BROWSER_UA = .*$', 'BROWSER_UA = "india-trader-skill/1.0 (personal research script; NSE data)"', "news UA", rep)
    if "import urllib.parse" not in src:
        src = re.sub(r"^import urllib\.request\n", "import urllib.parse\nimport urllib.request\n", src, count=1, flags=re.M)
    # no SEC: the official feeds are NSE's and StockGPT's, no User-Agent needed
    src = sub(src, r"    ua = sec_user_agent\(args\.user_agent, args\.config\)\n    sec = not args\.no_sec\n"
                   r"    if sec and not ua and not args\.offline:\n.*?\n.*?\n        sec = False\n",
              "    ua = None\n    sec = not args.no_sec\n", "news main sec", rep, flags=re.S)
    src = src.replace('help="headlines only"', 'help="Yahoo headlines only (skip StockGPT and NSE filings)"')
    src = src.replace('ap.add_argument("--no-sec"', 'ap.add_argument("--no-sec", "--headlines-only"')
    src = src.replace(r'r"\b(?:NSE|NASDAQ|Nasdaq)\s*:\s*%s\b"', r'r"\b(?:NSE|BSE)\s*:\s*%s\b"')
    # India's words for the tags
    src = src.replace(r'("earnings", r"\bearnings\b|\bresults\b|\bEPS\b|\bguidance\b|\bforecast\b")',
                      r'("earnings", r"\bearnings\b|\bresults\b|\bEPS\b|\bguidance\b|\bforecast\b|\bQ[1-4]\b|\bPAT\b|\bprofit\b|board meeting")')
    src = src.replace(r'("capital", r"\bdividend\b|\bbuyback\b|\brepurchase\b|\bstock split\b|\boffering\b")',
                      r'("capital", r"\bdividend\b|\bbuyback\b|\brepurchase\b|\bstock split\b|\boffering\b|\bbonus\b|\brights issue\b|\bQIP\b|\bOFS\b|\bblock deal\b|\bpledge")')
    src = src.replace(r'("halt", r"\bhalt(?:s|ed)?\b|\btrading (?:pause|suspen)")',
                      r'("halt", r"\bhalt(?:s|ed)?\b|\btrading (?:pause|suspen)|\bsuspension\b|\bcircuit\b|\bASM\b|\bGSM\b")')
    src = src.replace(r'("regulatory", r"\bFDA\b|\bapproval\b|\bapproves\b|\bclinical\b|\bFTC\b|\bDOJ\b")',
                      r'("regulatory", r"\bSEBI\b|\bRBI\b|\bCCI\b|\bUSFDA\b|\bFDA\b|\bapproval\b|\bapproves\b|\bshow cause\b|\bpenalty\b|\bNCLT\b")')
    src = src.replace(r'("macro", r"\bFed\b|\bFOMC\b|\bCPI\b|\binflation\b|\bjobs report\b|\bpayrolls\b|\btariffs?\b|\bfutures\b")',
                      r'("macro", r"\bRBI policy\b|\brepo rate\b|\bMPC\b|\bCPI\b|\binflation\b|\bGDP\b|\bFII\b|\bFPI\b|\bBudget\b|\bFed\b|\btariffs?\b|\bGIFT Nifty\b")')
    return src


def p_ticket(src, rep):
    # with no "broker" in the config the India pack means StockGPT, never Alpaca
    src = src.replace('get("broker", "alpaca")', 'get("broker", "stockgpt")')
    return src


NEWS_DOC_OLD = re.compile(r"Watches headlines and SEC filings.*?nothing here as advice\.\n", re.S)
NEWS_DOC = '''Watches news and NSE filings for the NSE stocks you watch or hold and prints
only what is new since the last check, newest first, with how far each stock
has moved today and a flag on anything that touches your stocks.

    py -3 news.py                                  # watchlist + plan + portfolio
    py -3 news.py --tickers RELIANCE M&M
    py -3 news.py --tickers TCS --all --hours 72   # everything in the last 3 days, seen or not
    py -3 news.py --headlines-only                 # Yahoo only
    py -3 news.py --no-moves                       # skip the price line per stock

Your stocks, when --tickers is not given: every hit in trader-in/watchlist.json
(india-scanner), the symbol in trader-in/plan.json (india-exit) and the
positions in trader-in/portfolio.json.

Sources:
  - StockGPT's Stock News Finder (the user's own API, exact-company matches,
    official NSE/BSE items marked): STOCKGPT_API_URL/api/news/stock-search?symbol=RELIANCE
  - NSE's corporate announcements feed, matched by company name:
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
  - Yahoo Finance headline RSS (thin for NSE names):
    https://feeds.finance.yahoo.com/rss/2.0/headline?s=RELIANCE.NS&region=IN&lang=en-IN
  - The move: Yahoo's chart endpoint, the last price against yesterday's close.

Times print in IST. State: trader-in/state/news.json remembers what you have
seen (30 days), so an item shows once. Headlines are leads, not facts: open
the story before acting, and treat nothing here as advice.
'''


def p_news_all(src, rep):
    src = p_news(src, rep)
    if NEWS_DOC_OLD.search(src):
        src = NEWS_DOC_OLD.sub(lambda m: NEWS_DOC, src, count=1)
    else:
        rep.append("  - news docstring not found")
    return src


def p_budget_all(src, rep):
    src = p_budget(src, rep)
    src = src.replace("Whole shares only: Alpaca takes no fractions in a bracket.",
                      "Whole shares only: NSE cash equities trade in whole shares.")
    src = src.replace("Alpaca wants prices as strings", "orders.json keeps prices as strings")
    src = src.replace("Alpaca wants these as strings", "orders.json keeps these as strings")
    src = src.replace("Alpaca place_stock_order fields (strings)", "the order fields (strings; india-broker maps them to StockGPT)")
    return src


RISK_IMPORTS = "import urllib.parse\nimport urllib.request\nfrom decimal import Decimal, InvalidOperation\n"


def ensure_imports(src, rep, block):
    lines = [l for l in block.splitlines() if l and l not in src]
    if lines:
        src = sub(src, r"^import json\n", "import json\n" + "\n".join(lines) + "\n", "tick imports", rep, count=1)
    return src


def p_risk_tick(src, rep):
    src = ensure_imports(src, rep, RISK_IMPORTS)
    src = sub(src, r"\n\ndef money\(", NSE_TICK_SRC + "\n\ndef money(", "risk tick block", rep, count=1)
    src = sub(src, r"(            target = _f\(o.get\(\"take_profit_limit_price\"\)\) or _f\(plan.get\(\"target\"\)\)\n)",
              r"""\1            if sym:
                if plan.get("tick") and str(plan.get("symbol", "")).upper() == sym:
                    tk, tk_basis = Decimal(str(plan["tick"])), plan.get("tick_basis") or "the plan's tick"
                else:
                    tk, tk_basis = nse_tick(sym, datetime.date.fromisoformat(str(today)[:10]), ref)
                for what, px in (("stop", leg_stop), ("target", _f(o.get("take_profit_limit_price"))),
                                 ("limit", _f(o.get("limit_price"))), ("stop price", _f(o.get("stop_price")))):
                    if px and not on_tick(px, tk):
                        reasons.append("tick: the %s %s is not on NSE's Rs %s grid for %s (%s): NSE would reject it. "
                                       "Re-plan with india-exit" % (what, _p(px), tk, sym, tk_basis))
""", "risk tick check", rep, count=1)
    return src


def p_risk_all(src, rep):
    return p_risk_tick(p_risk_loss(p_risk(src, rep), rep), rep)


def p_exit_all(src, rep):
    src = ensure_imports(src, rep, "import urllib.parse\n")
    return p_exit(src, rep)



PATCHES = {"timemachine.py": p_timemachine2, "scan.py": p_scanner, "exit.py": p_exit_all, "check.py": p_risk_all,
           "size.py": p_budget_all, "alerts.py": p_alerts, "entry.py": p_entry, "stockgpt_mcp.py": p_mcp,
           "news.py": p_news_all, "ticket.py": p_ticket}

SCRIPTS = [
    ("trader-scanner", "india-scanner", ["scan.py"]),
    ("trader-entry", "india-entry", ["entry.py"]),
    ("trader-exit", "india-exit", ["exit.py"]),
    ("trader-timemachine", "india-timemachine", ["timemachine.py"]),
    ("trader-budget", "india-budget", ["size.py"]),
    ("trader-risk", "india-risk", ["check.py"]),
    ("trader-alerts", "india-alerts", ["alerts.py"]),
    ("trader-news", "india-news", ["news.py"]),
    ("trader-broker", "india-broker", ["ticket.py", "stockgpt_mcp.py"]),
]


def main(argv):
    only = set(argv[1:])
    for src_dir, dst_dir, files in SCRIPTS:
        for f in files:
            if only and f not in only and dst_dir not in only:
                continue
            path = os.path.join(SKILLS, src_dir, f)
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            rep = []
            if f != "stockgpt_mcp.py":
                src = common(src, rep, f)
                src = dollars(src)
            src = folder(src)
            src = re.sub(r"\ba IST\b", "an IST time", src)
            src = re.sub(r"IST \(IST\)", "IST", src)
            if f in PATCHES:
                src = PATCHES[f](src, rep)
            import extras
            for fn in extras.EXTRA.get(f, []):
                src = fn(src, rep)
            os.makedirs(os.path.join(SKILLS, dst_dir), exist_ok=True)
            out = os.path.join(SKILLS, dst_dir, f)
            with open(out, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(src)
            print("%s/%s%s" % (dst_dir, f, ("\n" + "\n".join(rep)) if rep else ""))


if __name__ == "__main__":
    main(sys.argv)
