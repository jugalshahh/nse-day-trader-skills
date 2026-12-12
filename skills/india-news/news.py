#!/usr/bin/env python3
"""News monitor for india-news. Standard library only.

Watches news and NSE filings for the NSE stocks you watch or hold and prints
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
  - StockGPT's stored NSE filings (announcements, corporate actions, results
    notices, insider trades) for 60 days: STOCKGPT_API_URL/api/filings/RELIANCE
  - NSE's corporate announcements feed, matched by company name:
    https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
  - Yahoo Finance headline RSS (thin for NSE names):
    https://feeds.finance.yahoo.com/rss/2.0/headline?s=RELIANCE.NS&region=IN&lang=en-IN
  - The move: Yahoo's chart endpoint, the last price against yesterday's close.

Times print in IST. State: trader-in/state/news.json remembers what you have
seen (30 days), so an item shows once. Headlines are leads, not facts: open
the story before acting, and treat nothing here as advice.
"""

import argparse
import datetime as _dt
import email.utils
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

try:  # print the rupee sign on a Windows console too
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

YAHOO = "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s&region=IN&lang=en-IN"
CHART = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m"
SEC_FEED = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=%s&type=%s"
            "&dateb=&owner=include&count=%d&output=atom")
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
PLACEHOLDER = "you@example.com"
BROWSER_UA = "india-trader-skill/1.0 (personal research script; NSE data)"
KEEP_DAYS = 30
MOVE_PCT = 3.0  # a stock this far from yesterday's close is flagged as moving

ITEMS_8K = {
    "1.01": "material agreement", "1.02": "agreement ended", "1.03": "bankruptcy",
    "1.05": "cybersecurity incident", "2.01": "acquisition or sale of assets",
    "2.02": "earnings results", "2.03": "new debt", "2.04": "debt acceleration",
    "2.05": "restructuring costs", "2.06": "impairment", "3.01": "delisting notice",
    "3.02": "unregistered share sale", "3.03": "shareholder rights change",
    "4.01": "auditor change", "4.02": "past financials no longer reliable",
    "5.01": "change in control", "5.02": "director or officer change",
    "5.03": "bylaws or fiscal year change", "5.07": "shareholder vote results",
    "7.01": "Regulation FD disclosure", "8.01": "other events", "9.01": "exhibits",
}
IMPORTANT_ITEMS = {"1.03", "1.05", "2.02", "2.04", "2.06", "3.01", "4.02", "5.01", "5.02"}
KEYWORDS = [
    ("earnings", r"\bearnings\b|\bresults\b|\bEPS\b|\bguidance\b|\bforecast\b|\bQ[1-4]\b|\bPAT\b|\bprofit\b|board meeting"),
    ("analyst", r"\bupgrade[sd]?\b|\bdowngrade[sd]?\b|price target|\boutperform\b|\bunderperform\b"),
    ("legal", r"\blawsuit\b|\bsued\b|\bprobe\b|\binvestigation\b|\bSEC charges\b|\bantitrust\b|\bjudge\b|\bcourt\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\bbuyout\b|\btakeover\b|\bdeal\b"),
    ("capital", r"\bdividend\b|\bbuyback\b|\brepurchase\b|\bstock split\b|\boffering\b|\bbonus\b|\brights issue\b|\bQIP\b|\bOFS\b|\bblock deal\b|\bpledge"),
    ("people", r"\bCEO\b|\bCFO\b|\bresign|\bsteps down\b|\bappoint"),
    ("risk", r"\brecall\b|\bbankrupt|\bdefault\b|\bdelist|\bhack|\bbreach\b|\boutage\b"),
    ("halt", r"\bhalt(?:s|ed)?\b|\btrading (?:pause|suspen)|\bsuspension\b|\bcircuit\b|\bASM\b|\bGSM\b"),
    ("regulatory", r"\bSEBI\b|\bRBI\b|\bCCI\b|\bUSFDA\b|\bFDA\b|\bapproval\b|\bapproves\b|\bshow cause\b|\bpenalty\b|\bNCLT\b"),
    ("macro", r"\bRBI policy\b|\brepo rate\b|\bMPC\b|\bCPI\b|\binflation\b|\bGDP\b|\bFII\b|\bFPI\b|\bBudget\b|\bFed\b|\btariffs?\b|\bGIFT Nifty\b"),
]


class NewsError(Exception):
    pass


# ---------------------------------------------------------------- time



def eastern_offset(utc):
    """Hours from UTC for India (IST): always +5:30, no daylight saving."""
    return 5.5


def to_eastern(utc):
    """Aware or naive UTC -> naive IST wall-clock time."""
    if utc.tzinfo is not None:
        utc = utc.astimezone(_dt.timezone.utc)
    return utc.replace(tzinfo=None) + _dt.timedelta(hours=eastern_offset(utc))


# ---------------------------------------------------------------- inputs

def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def watch_from_files(portfolio="trader-in/portfolio.json", watchlist="trader-in/watchlist.json",
                     plan="trader-in/plan.json"):
    """{ticker: name or None}: the scanner's hits, the planned trade and your holdings."""
    out = {}
    wl = load_json(watchlist) or {}
    for h in wl.get("hits", []):
        sym = h.get("symbol") or h.get("ticker")
        if sym:
            out[sym.upper()] = h.get("name")
    pl = load_json(plan) or {}
    if pl.get("symbol"):
        out.setdefault(pl["symbol"].upper(), pl.get("name"))
    pf = load_json(portfolio) or {}
    for p in pf.get("positions", []):
        sym = p.get("ticker") or p.get("symbol")
        if sym:
            out[sym.upper()] = p.get("name") or out.get(sym.upper())
    return out


def sec_user_agent(cli=None, config="trader-in/config.json"):
    ua = (cli or os.environ.get("SEC_USER_AGENT") or "").strip()
    if not ua:
        cfg = load_json(config) or {}
        ua = str(cfg.get("sec_user_agent") or "").strip()
    if not ua or "@" not in ua or PLACEHOLDER in ua:
        return None
    return ua


# ---------------------------------------------------------------- fetching

class Fetcher(object):
    def __init__(self, sec_ua=None, offline=None, pause=0.15):
        self.sec_ua = sec_ua
        self.offline = offline
        self.pause = pause
        self._last = 0.0

    def get(self, url, name, sec=False):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise NewsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        if sec and not self.sec_ua:
            raise NewsError("no SEC User-Agent set")
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        headers = {"User-Agent": self.sec_ua if sec else BROWSER_UA, "Accept-Encoding": "gzip"}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise NewsError("HTTP %s for %s" % (exc.code, url))
        except urllib.error.URLError as exc:
            raise NewsError("could not reach %s: %s" % (url, exc.reason))
        except (TimeoutError, OSError) as exc:      # a slow server (StockGPT waking up) is a failed source
            raise NewsError("no answer from %s: %s" % (url.split("/")[2], exc))


def yahoo_symbol(sym):
    """NSE symbol -> Yahoo: RELIANCE -> RELIANCE.NS. An index (^NSEI) or a
    symbol that already has .NS or .BO is left as it is."""
    s = str(sym).strip().upper()
    if s.startswith("^") or s.endswith(".NS") or s.endswith(".BO"):
        return s
    return s + ".NS"


def cik_map(fetcher, state):
    """ticker -> 10-digit CIK, from SEC's company_tickers.json (cached in state)."""
    cached = state.setdefault("ciks", {})
    if cached:
        return cached
    data = json.loads(fetcher.get(TICKERS_URL, "company_tickers.json", sec=True).decode("utf-8"))
    for v in data.values():
        cached.setdefault(v["ticker"].upper().replace("-", "."), str(v["cik_str"]).zfill(10))
    return cached


# ---------------------------------------------------------------- parsing

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _text(el, name):
    for c in el.iter():
        if _local(c.tag) == name:
            return (c.text or "").strip()
    return ""


def parse_time(value):
    """RFC 822 (RSS) or ISO 8601 (Atom) -> aware UTC datetime, or None."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def parse_rss(data, ticker):
    """Yahoo headline RSS -> items."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("RSS for %s is not valid XML: %s" % (ticker, exc))
    out = []
    for it in root.iter("item"):
        title = _text(it, "title")
        link = _text(it, "link")
        guid = _text(it, "guid") or link
        out.append({"id": "rss:" + guid, "source": "Yahoo Finance", "kind": "headline",
                    "ticker": ticker, "title": title, "summary": _text(it, "description"),
                    "link": link, "time": parse_time(_text(it, "pubDate"))})
    return out


def parse_sec_atom(data, ticker):
    """EDGAR company filings Atom -> items."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("SEC feed for %s is not valid XML: %s" % (ticker, exc))
    company = ""
    for el in root.iter():
        if _local(el.tag) == "conformed-name":
            company = (el.text or "").strip()
            break
    out = []
    for entry in root.iter():
        if _local(entry.tag) != "entry":
            continue
        form = _text(entry, "filing-type")
        acc = _text(entry, "accession-number")
        items = re.findall(r"\d+\.\d+", _text(entry, "items-desc"))
        labels = [ITEMS_8K.get(i, "item " + i) for i in items if i != "9.01"]
        link = ""
        for c in entry.iter():
            if _local(c.tag) == "link":
                link = c.get("href", "")
        title = "%s filed a %s" % (company or ticker, form)
        if labels:
            title += ": " + ", ".join(labels)
        out.append({"id": "sec:" + acc, "source": "SEC EDGAR", "kind": "filing", "form": form,
                    "ticker": ticker, "title": title, "summary": _text(entry, "form-name"),
                    "items": items, "important": bool(set(items) & IMPORTANT_ITEMS),
                    "link": link, "time": parse_time(_text(entry, "updated"))})
    return out


def parse_chart(data, ticker):
    """Yahoo chart JSON -> {"ticker", "price", "prev_close", "pct", "time"} or raise."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        meta = doc["chart"]["result"][0]["meta"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise NewsError("chart for %s is not usable" % ticker)
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if not price or not prev:
        raise NewsError("chart for %s has no price" % ticker)
    when = meta.get("regularMarketTime")
    return {"ticker": ticker, "price": round(float(price), 2), "prev_close": round(float(prev), 2),
            "pct": round((float(price) / float(prev) - 1) * 100, 2),
            "time": _dt.datetime.fromtimestamp(when, _dt.timezone.utc) if when else None}


def collect_moves(fetcher, watch, errors=None):
    errors = [] if errors is None else errors
    out = []
    for t in sorted(watch):
        name = "chart-%s.json" % t
        try:
            try:
                data = fetcher.get(CHART % ("query2", yahoo_symbol(t)), name)
            except NewsError as exc:
                if fetcher.offline or not re.search(r"HTTP (429|5\d\d)", str(exc)):
                    raise
                data = fetcher.get(CHART % ("query1", yahoo_symbol(t)), name)
            out.append(parse_chart(data, t))
        except NewsError as exc:
            if not (fetcher.offline and "no file" in str(exc)):
                errors.append("price for %s: %s" % (t, exc))
    return out


def mention_patterns(watch):
    pats = {}
    for t, name in watch.items():
        alts = [r"\(%s\)" % re.escape(t), r"\$%s\b" % re.escape(t),
                r"\b(?:NSE|BSE)\s*:\s*%s\b" % re.escape(t)]
        if name and len(name) >= 4:
            alts.append(r"\b%s\b" % re.escape(name).replace(r"\ ", r"[\s-]"))
        pats[t] = re.compile("|".join(alts))
    return pats


def tag(items, watch):
    """Which of your tickers each item touches, and why it matters."""
    pats = mention_patterns(watch)
    for it in items:
        hay = "%s %s" % (it["title"], it.get("summary") or "")
        touches = {it["ticker"]} if it["ticker"] in watch else set()
        for t, rx in pats.items():
            if rx.search(hay):
                touches.add(t)
        it["touches"] = sorted(touches)
        it["tags"] = [label for label, rx in KEYWORDS if re.search(rx, hay, re.I)]
        if it["kind"] == "filing" and "2.02" in it.get("items", []) and "earnings" not in it["tags"]:
            it["tags"].insert(0, "earnings")
    return items


def dedupe(items):
    """One item per story: same id, or same link, or same title the same day."""
    seen, out = {}, []
    for it in items:
        keys = [it["id"], it["link"],
                "%s|%s" % (re.sub(r"\W+", " ", it["title"].lower()).strip(),
                           it["time"].date() if it["time"] else "")]
        hit = next((seen[k] for k in keys if k and k in seen), None)
        if hit is not None:
            for t in it.get("touches", []):
                if t not in hit["touches"]:
                    hit["touches"].append(t)
            hit["touches"].sort()
            continue
        for k in keys:
            if k:
                seen[k] = it
        out.append(it)
    return out


def fingerprint(it):
    return hashlib.sha1(it["id"].encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- the check

STOCKGPT_API = (os.environ.get("STOCKGPT_API_URL") or "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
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


def parse_stored_filings(data, ticker):
    """StockGPT's stored NSE filings (/api/filings/SYMBOL): the history NSE's RSS window no longer shows."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except ValueError:
        raise NewsError("StockGPT filings for %s are not JSON" % ticker)
    out = []
    for f in (doc or {}).get("filings") or []:
        subject = f.get("subject") or ""
        kind = {"corporate_action": "corporate action", "results": "results notice",
                "insider": "insider trade"}.get(f.get("category"), "filing")
        link = f.get("link") or ""
        out.append({"id": "nse:" + link if link and f.get("category") == "announcement" else
                    "nsedb:" + str(f.get("published_raw")) + link + subject,
                    "source": "NSE filing", "kind": "filing", "ticker": ticker,
                    "title": "%s: %s" % (f.get("company") or ticker, subject if kind == "filing" else kind + ": " + subject),
                    "summary": f.get("details") or "", "link": link,
                    "important": bool(IMPORTANT_NSE.search(subject + " " + (f.get("details") or ""))),
                    "time": _nse_time(f.get("published_raw") or "") or parse_time(f.get("published_at"))})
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
    for t in sorted(watch):
        try:
            url = "%s/api/filings/%s?days=60" % (STOCKGPT_API, urllib.parse.quote(t, safe=""))
            items += parse_stored_filings(fetcher.get(url, "stockgpt-filings-%s.json" % t), t)
        except NewsError as exc:
            if "404" not in str(exc):    # 404: this StockGPT server does not store filings yet
                errors.append("StockGPT stored filings for %s: %s" % (t, exc))
    return items


def select(items, state, now, hours=48, show_all=False):
    """Items within the window; only unseen ones unless show_all."""
    seen = state.setdefault("seen", {})
    cutoff = now - _dt.timedelta(hours=hours)
    ahead = now + _dt.timedelta(minutes=10)  # a pinned --now: nothing from after it
    out = []
    for it in items:
        if it["time"] is not None and (it["time"] < cutoff or it["time"] > ahead):
            continue
        fp = fingerprint(it)
        it["new"] = fp not in seen
        if it["new"] or show_all:
            out.append(it)
    out.sort(key=lambda i: (i["time"] or now), reverse=True)
    return out


def remember(items, state, now):
    seen = state.setdefault("seen", {})
    stamp = now.isoformat()
    for it in items:
        seen.setdefault(fingerprint(it), stamp)
    cutoff = (now - _dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
    state["last_check"] = stamp


def render_moves(moves, move_pct=MOVE_PCT):
    out = []
    for m in moves:
        flag = "MOVING" if abs(m["pct"]) >= move_pct else ""
        when = (" at %s IST" % to_eastern(m["time"]).strftime("%H:%M")) if m.get("time") else ""
        out.append("%-6s %s %+.2f%% vs yesterday's close %s%s  %s" % (
            m["ticker"], "{:,.2f}".format(m["price"]), m["pct"], "{:,.2f}".format(m["prev_close"]),
            when, flag))
    return out


def render(items, errors, now, moves=None, move_pct=MOVE_PCT):
    out = render_moves(moves or [], move_pct)
    if out:
        out.append("")
    if not items:
        out.append("Nothing new.")
    for it in items:
        when = to_eastern(it["time"]).strftime("%Y-%m-%d %H:%M IST") if it["time"] else "time unknown"
        mark = "!" if it.get("important") else " "
        who = ",".join(it["touches"]) or it["ticker"]
        out.append("%s %s  %-11s %-13s %s" % (mark, when, who, it["source"], it["title"]))
        extra = []
        if it["tags"]:
            extra.append("tags: " + ", ".join(it["tags"]))
        extra.append(it["link"])
        out.append("      " + "  ".join(extra))
    for e in errors:
        out.append("note: %s" % e)
    out.append("Checked %s. Headlines are leads, not facts; open the story before acting. "
               "Not financial advice." % to_eastern(now).strftime("%Y-%m-%d %H:%M IST"))
    return "\n".join(out) + "\n"


def _json_ready(items):
    out = []
    for it in items:
        d = dict(it)
        d["time"] = it["time"].isoformat() if it["time"] else None
        out.append(d)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="*", help="default: watchlist + plan + portfolio")
    ap.add_argument("--portfolio", default="trader-in/portfolio.json")
    ap.add_argument("--watchlist", default="trader-in/watchlist.json")
    ap.add_argument("--plan", default="trader-in/plan.json")
    ap.add_argument("--state", default="trader-in/state/news.json")
    ap.add_argument("--hours", type=float, default=48, help="ignore items older than this")
    ap.add_argument("--all", action="store_true", help="show seen items too")
    ap.add_argument("--forms", default="8-K", help="SEC forms to watch, comma separated")
    ap.add_argument("--no-sec", "--headlines-only", action="store_true", help="Yahoo headlines only (skip StockGPT and NSE filings)")
    ap.add_argument("--no-moves", action="store_true", help="skip the price line per ticker")
    ap.add_argument("--move-pct", type=float, default=MOVE_PCT, help="flag a move this big (percent)")
    ap.add_argument("--user-agent", help="SEC User-Agent: \"Your Name you@example.com\"")
    ap.add_argument("--config", default="trader-in/config.json")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--now", help="ISO time, for reproducible runs")
    ap.add_argument("--dry-run", action="store_true", help="do not update the state file")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.tickers:
        watch = {t.upper(): None for t in args.tickers}
        known = watch_from_files(args.portfolio, args.watchlist, args.plan)
        watch.update({t: known[t] for t in watch if known.get(t)})
    else:
        watch = watch_from_files(args.portfolio, args.watchlist, args.plan)
    if not watch:
        print("news: no tickers. Pass --tickers, or run /india-scanner first (it writes "
              "trader-in/watchlist.json).", file=sys.stderr)
        return 2
    now = parse_time(args.now) if args.now else _dt.datetime.now(_dt.timezone.utc)
    state = load_json(args.state) or {}
    errors = []
    ua = None
    sec = not args.no_sec
    fetcher = Fetcher(ua, offline=args.offline)
    forms = [f.strip().upper() for f in args.forms.split(",") if f.strip()]
    items = collect(fetcher, watch, state, sec=sec, forms=forms, errors=errors)
    items = dedupe(tag(items, watch))
    shown = select(items, state, now, hours=args.hours, show_all=args.all)
    moves = [] if args.no_moves else collect_moves(fetcher, watch, errors)
    if args.json:
        mv = [dict(m, time=m["time"].isoformat() if m.get("time") else None,
                   moving=abs(m["pct"]) >= args.move_pct) for m in moves]
        print(json.dumps({"checked": now.isoformat(), "moves": mv, "items": _json_ready(shown),
                          "notes": errors}, indent=2))
    else:
        sys.stdout.write(render(shown, errors, now, moves, args.move_pct))
    if not args.dry_run:
        remember(items, state, now)
        folder = os.path.dirname(args.state)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.state, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
    return 0 if any(i["new"] for i in shown) else 1


if __name__ == "__main__":
    sys.exit(main())
