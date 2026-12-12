"""
NSE exchange data that NSE publishes as plain public files, collected and kept.

What NSE serves without a browser session (nsearchives.nseindia.com) and what this module does with it:

  RSS feeds        Online_announcements, Corporate_action, Financial_Results, Insider_Trading. Each holds only
                   the newest few items, so a background collector polls them every couple of minutes and stores
                   every item it sees (`exchange_filing`). The history starts the day the collector starts and
                   grows from there. Insider-trading items link an XBRL file: each one is parsed into rows
                   (`insider_trade`). Announcement items link a REG30 XBRL file, read for the NSE symbol.
  sec_list.csv     every security's price band (2/5/10/20 %, "No Band" for F&O stocks) and its GSM stage.
  bhavcopy         sec_bhavdata_full_DDMMYYYY.csv: the official OHLC and close of every security each day.
                   With the band it gives the day's circuit limits; the close on the last trading day of a
                   month sets NSE's tick for the next month (circular NSE/CMTR/67133).

NSE's www.nseindia.com/api pages need a browser session and are not used. History before the collector started
comes from files the user downloads from NSE's website and imports (`import_*`, admin endpoints).

Every request sends an honest User-Agent and the collector pauses between requests.
"""
import csv
import hashlib
import io
import logging
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import requests
from sqlmodel import Session, select

from models import ExchangeFiling, InsiderTrade, QuarterResult, engine

logger = logging.getLogger("stockgpt.exchange")

UA = os.environ.get("EXCHANGE_USER_AGENT", "StockGPT/1.0 (paper-trading research app; reads NSE public files)")
ARCHIVE = "https://nsearchives.nseindia.com"
FEEDS = {
    "announcement": ARCHIVE + "/content/RSS/Online_announcements.xml",
    "corporate_action": ARCHIVE + "/content/RSS/Corporate_action.xml",
    "results": ARCHIVE + "/content/RSS/Financial_Results.xml",
    "insider": ARCHIVE + "/content/RSS/Insider_Trading.xml",
}
SEC_LIST_URL = ARCHIVE + "/content/equities/sec_list.csv"
BHAV_URL = ARCHIVE + "/products/content/sec_bhavdata_full_%s.csv"     # DDMMYYYY
IST = timezone(timedelta(hours=5, minutes=30))
PAUSE = 0.7
TICK_BANDS = ((250.0, 0.01, False), (1000.0, 0.05, True), (5000.0, 0.10, True), (10000.0, 0.50, True),
              (20000.0, 1.00, True))
PROMOTER_RE = re.compile(r"promoter|director|key managerial|kmp|designated|immediate relative", re.I)


class ExchangeError(Exception):
    pass


# ------------------------------------------------------------------ http

_session = requests.Session()
_session.headers.update({"User-Agent": UA, "Accept": "*/*"})
_http_lock = threading.Lock()
_last_request = 0.0


def http_get(url: str, timeout: float = 25.0) -> bytes:
    global _last_request
    with _http_lock:
        wait = PAUSE - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.time()
    try:
        r = _session.get(url, timeout=timeout)
    except requests.RequestException as e:
        raise ExchangeError(f"could not reach {url.split('/')[2]}: {e}")
    if r.status_code != 200:
        raise ExchangeError(f"HTTP {r.status_code} for {url}")
    return r.content


# ------------------------------------------------------------------ parsing (pure functions, unit-tested)

def _uid(*parts) -> str:
    return hashlib.sha1("|".join(str(p or "") for p in parts).encode("utf-8")).hexdigest()


def parse_nse_time(text: str) -> Optional[datetime]:
    """'12-Dec-2026 01:04:37' or '02-May-2026 16:46' (IST) -> aware UTC datetime."""
    text = (text or "").strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def _clean(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def parse_feed(xml_bytes: bytes, category: str) -> List[Dict]:
    """An NSE RSS feed -> [{uid, company, subject, details, link, published_at, published_raw, category}]."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ExchangeError(f"NSE's {category} feed is not valid XML: {e}")
    out = []
    for it in root.iter("item"):
        title, link = _clean(it.findtext("title")), _clean(it.findtext("link"))
        desc, raw = _clean(it.findtext("description")), _clean(it.findtext("pubDate"))
        company, subject = title, ""
        if category == "announcement":
            m = re.search(r"\|SUBJECT:\s*(.+)$", desc)
            subject = _clean(m.group(1)) if m else desc
        elif category == "corporate_action":
            company, _, ex = title.partition(" - Ex-Date:")
            m = re.search(r"PURPOSE:([^|]+)", desc)
            subject = _clean(m.group(1)) if m else desc
            if ex:
                subject += " (ex-date %s)" % _clean(ex)
        elif category == "results":
            m = re.search(r"RELATING TO:([^|]+)", desc)
            p = re.search(r"PERIOD ENDED:\s*([^|]+)", desc)
            subject = "Financial results: %s%s" % (_clean(m.group(1)) if m else "", (", period ended " + _clean(p.group(1))) if p else "")
        elif category == "insider":
            subject = "Insider trading disclosure (SEBI PIT 7(2)): " + desc.replace("TYPE OF SECURITY :", "").strip()
        out.append({"uid": _uid(category, link, title, raw), "company": _clean(company), "subject": subject,
                    "details": desc, "link": link, "published_at": parse_nse_time(raw), "published_raw": raw,
                    "category": category})
    return out


def _xbrl_facts(xml_bytes: bytes) -> Dict[str, Dict[str, str]]:
    """{contextRef: {tag: text}} from an XBRL instance."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise ExchangeError(f"the filing is not valid XML: {e}")
    ctx: Dict[str, Dict[str, str]] = {}
    for el in root.iter():
        ref = el.get("contextRef")
        if ref and el.text is not None:
            ctx.setdefault(ref, {})[el.tag.split("}")[-1]] = el.text.strip()
    return ctx


def xbrl_symbol(xml_bytes: bytes) -> Tuple[Optional[str], Optional[str]]:
    """(NSE symbol, company name) from any NSE XBRL filing."""
    for f in _xbrl_facts(xml_bytes).values():
        sym = f.get("NSESymbol") or f.get("Symbol")
        if sym:
            return sym.strip().upper(), f.get("NameOfTheCompany")
    return None, None


def _num(x) -> Optional[float]:
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_insider_xbrl(xml_bytes: bytes, url: str = "") -> Tuple[Dict, List[Dict]]:
    """An insider-trading XBRL -> (company, [transaction rows]) with the field names of `insider_trade`."""
    ctx = _xbrl_facts(xml_bytes)
    company: Dict[str, str] = {}
    for f in ctx.values():
        if "NameOfTheCompany" in f or "NSESymbol" in f:
            company.update(f)
    sym = (company.get("NSESymbol") or "").upper()
    rows = []
    for ref in sorted(ctx):
        f = ctx[ref]
        if "NameOfThePerson" not in f:
            continue
        rows.append({
            "uid": _uid(url, ref), "symbol": sym, "company": company.get("NameOfTheCompany") or "",
            "person": f.get("NameOfThePerson") or "", "person_category": f.get("CategoryOfPerson") or "",
            "instrument": f.get("TypeOfInstrument") or "",
            "txn_type": f.get("SecuritiesAcquiredOrDisposedTransactionType") or "",
            "mode": f.get("ModeOfAcquisitionOrDisposal") or "",
            "qty": _num(f.get("SecuritiesAcquiredOrDisposedNumberOfSecurity")),
            "value_inr": _num(f.get("SecuritiesAcquiredOrDisposedValueOfSecurity")),
            "before_qty": _num(f.get("SecuritiesHeldPriorToAcquisitionOrDisposalNumberOfSecurity")),
            "before_pct": _num(f.get("SecuritiesHeldPriorToAcquisitionOrDisposalPercentageOfShareholding")),
            "after_qty": _num(f.get("SecuritiesHeldPostAcquistionOrDisposalNumberOfSecurity")),
            "after_pct": _num(f.get("SecuritiesHeldPostAcquistionOrDisposalPercentageOfShareholding")),
            "trade_from": f.get("DateOfAllotmentAdviceOrAcquisitionOfSharesOrSaleOfSharesSpecifyFromDate"),
            "trade_to": f.get("DateOfAllotmentAdviceOrAcquisitionOfSharesOrSaleOfSharesSpecifyToDate"),
            "intimated_on": f.get("DateOfIntimationToCompany"),
            "exchange": f.get("ExchangeOnWhichTheTradeWasExecuted") or "", "xbrl_url": url,
        })
    return {"symbol": sym, "name": company.get("NameOfTheCompany")}, rows


def parse_sec_list(text: str) -> Dict[str, Dict]:
    """sec_list.csv -> {SYMBOL: {series, band (float or None for 'No Band'), remark}} (EQ preferred)."""
    out: Dict[str, Dict] = {}
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        sym = (r.get("Symbol") or "").strip().upper()
        if not sym:
            continue
        band = (r.get("Band") or "").strip()
        rec = {"series": (r.get("Series") or "").strip(), "band": _num(band), "band_text": band,
               "remark": "" if _clean(r.get("Remarks")) in ("-", "") else _clean(r.get("Remarks"))}
        if sym not in out or rec["series"] == "EQ":
            out[sym] = rec
    return out


def parse_bhavcopy(text: str) -> Dict[str, Dict]:
    """sec_bhavdata_full -> {SYMBOL: {series, date, prev_close, open, high, low, close, ...}} (EQ preferred)."""
    out: Dict[str, Dict] = {}
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    head = [h.strip().upper() for h in next(reader, [])]
    for row in reader:
        rec = {h: (row[i].strip() if i < len(row) else "") for i, h in enumerate(head)}
        sym = rec.get("SYMBOL", "").upper()
        if not sym:
            continue
        item = {"series": rec.get("SERIES", ""), "date": rec.get("DATE1", ""),
                "prev_close": _num(rec.get("PREV_CLOSE")), "open": _num(rec.get("OPEN_PRICE")),
                "high": _num(rec.get("HIGH_PRICE")), "low": _num(rec.get("LOW_PRICE")),
                "close": _num(rec.get("CLOSE_PRICE")), "last": _num(rec.get("LAST_PRICE")),
                "volume": _num(rec.get("TTL_TRD_QNTY")), "delivery_pct": _num(rec.get("DELIV_PER"))}
        if sym not in out or item["series"] == "EQ":
            out[sym] = item
    return out


def tick_for_price(price: float) -> float:
    p = float(price)
    for edge, t, inclusive in TICK_BANDS:
        if p < edge or (inclusive and p == edge):
            return t
    return 5.00


def _round_to(x: float, step: float, down: bool) -> float:
    import math
    n = x / step
    n = math.floor(n + 1e-9) if down else math.ceil(n - 1e-9)
    return round(n * step, 2)


def circuit_limits(prev_close: float, band_pct: float, tick: float) -> Tuple[float, float]:
    """NSE's price band around the previous close, on the tick grid (upper rounded down, lower rounded up)."""
    upper = _round_to(prev_close * (1 + band_pct / 100.0), tick, down=True)
    lower = _round_to(prev_close * (1 - band_pct / 100.0), tick, down=False)
    return upper, lower


# ------------------------------------------------------------------ daily reference files (cached)

_daily_cache: Dict[str, Tuple[float, object]] = {}
_daily_lock = threading.Lock()


def _cached(key: str, ttl: float, loader):
    with _daily_lock:
        hit = _daily_cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    value = loader()
    with _daily_lock:
        _daily_cache[key] = (time.time(), value)
    return value


def sec_list() -> Dict[str, Dict]:
    return _cached("sec_list", 6 * 3600, lambda: parse_sec_list(http_get(SEC_LIST_URL).decode("utf-8", "replace")))


def bhavcopy(day: date) -> Optional[Dict[str, Dict]]:
    """The bhavcopy of one day, or None if NSE has none (a holiday, or not published yet)."""
    def load():
        try:
            return parse_bhavcopy(http_get(BHAV_URL % day.strftime("%d%m%Y")).decode("utf-8", "replace"))
        except ExchangeError:
            return None
    return _cached("bhav-" + day.isoformat(), 6 * 3600 if day >= date.today() - timedelta(days=1) else 7 * 86400, load)


def latest_bhavcopy(before: Optional[date] = None, back: int = 10) -> Tuple[Optional[date], Optional[Dict[str, Dict]]]:
    """The newest bhavcopy strictly before `before` (default: today, IST, inclusive of today after 18:30)."""
    now_ist = datetime.now(IST)
    d = before or (now_ist.date() + timedelta(days=1 if now_ist.hour >= 19 else 0))
    for k in range(1, back + 1):
        day = d - timedelta(days=k)
        if day.weekday() >= 5:
            continue
        data = bhavcopy(day)
        if data:
            return day, data
    return None, None


def tick_info(symbol: str, month: Optional[str] = None) -> Dict:
    """NSE's tick for `symbol` in `month` (YYYY-MM), from the official close on the last trading day before it."""
    sym = symbol.upper().replace(".NS", "")
    first = date.fromisoformat((month or datetime.now(IST).strftime("%Y-%m")) + "-01")
    day, data = latest_bhavcopy(before=first)
    if not data or sym not in data or not data[sym].get("close"):
        raise ExchangeError(f"no official close for {sym} before {first.isoformat()}")
    close = data[sym]["close"]
    return {"symbol": sym, "month": first.strftime("%Y-%m"), "tick": tick_for_price(close), "ref_close": close,
            "ref_date": day.isoformat(), "source": "NSE bhavcopy (official close), circular NSE/CMTR/67133"}


def band_info(symbol: str) -> Dict:
    """Today's price band and circuit limits for `symbol`, plus its surveillance remark (GSM stage)."""
    sym = symbol.upper().replace(".NS", "")
    sl = sec_list().get(sym)
    day, data = latest_bhavcopy()
    bar = (data or {}).get(sym)
    if sl is None and bar is None:
        raise ExchangeError(f"{sym} is not in NSE's security list")
    prev_close = bar.get("close") if bar else None
    out = {"symbol": sym, "series": (sl or {}).get("series"), "band_pct": (sl or {}).get("band"),
           "band_text": (sl or {}).get("band_text"), "surveillance": (sl or {}).get("remark") or None,
           "prev_close": prev_close, "prev_close_date": day.isoformat() if day else None,
           "upper": None, "lower": None, "tick": None,
           "source": "NSE sec_list.csv + bhavcopy (official close)"}
    try:
        out["tick"] = tick_info(sym)["tick"]
    except ExchangeError:
        out["tick"] = tick_for_price(prev_close) if prev_close else None
    if out["band_pct"] and prev_close and out["tick"]:
        out["upper"], out["lower"] = circuit_limits(prev_close, out["band_pct"], out["tick"])
    elif out["band_text"] == "No Band":
        out["note"] = ("No fixed band: an F&O stock. NSE applies a dynamic price band (10% at the start) and "
                       "widens it during the day after a cooling-off when it is hit.")
    return out


# ------------------------------------------------------------------ storage

def _name_key(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    s = re.sub(r"\b(limited|ltd|the|india|co|company|corporation|corp|inc)\b", " ", s)
    return re.sub(r"\s+", "", s)


_name_map: Dict[str, str] = {}


def symbol_for_company(name: str) -> Optional[str]:
    global _name_map
    if not _name_map:
        try:
            from market_data import market_data
            _name_map = {_name_key(c["name"]): c["symbol"] for c in market_data._nse_symbols_catalog if c.get("name")}
        except Exception as e:                        # pragma: no cover
            logger.warning("No company catalog for symbol matching: %s", e)
    return _name_map.get(_name_key(name))


def store_filings(items: List[Dict]) -> int:
    if not items:
        return 0
    new = 0
    with Session(engine) as s:
        seen = set(s.exec(select(ExchangeFiling.uid).where(ExchangeFiling.uid.in_([i["uid"] for i in items]))).all())
        for i in items:
            if i["uid"] in seen:
                continue
            s.add(ExchangeFiling(**{k: i.get(k) for k in ("uid", "symbol", "company", "category", "subject", "details",
                                                            "published_at", "published_raw", "link")},
                                 source=i.get("source") or "NSE RSS"))
            seen.add(i["uid"])
            new += 1
        s.commit()
    return new


def store_insider(rows: List[Dict], filed_at: Optional[datetime], source: str = "NSE XBRL") -> int:
    if not rows:
        return 0
    new = 0
    with Session(engine) as s:
        seen = set(s.exec(select(InsiderTrade.uid).where(InsiderTrade.uid.in_([r["uid"] for r in rows]))).all())
        for r in rows:
            if r["uid"] in seen or not r.get("symbol"):
                continue
            s.add(InsiderTrade(**r, filed_at=filed_at, source=source))
            seen.add(r["uid"])
            new += 1
        s.commit()
    return new


def store_quarters(symbol: str, quarterly: List[Dict], shares_outstanding: Optional[float] = None,
                   source: str = "Yahoo Finance") -> int:
    """Upsert every quarter Yahoo returned. EPS: reported when Yahoo has it; otherwise net profit / shares
    outstanding today, marked approx (a buyback, bonus or split since then makes it off)."""
    n = 0
    with Session(engine) as s:
        for q in quarterly or []:
            end = q.get("date")
            if not end:
                continue
            eps, basis = q.get("eps"), "reported" if q.get("eps") is not None else ""
            if eps is None and q.get("net_profit") is not None and shares_outstanding:
                eps, basis = round(q["net_profit"] * 1e7 / shares_outstanding, 2), "approx: net profit / shares outstanding now"
            row = s.exec(select(QuarterResult).where(QuarterResult.symbol == symbol,
                                                     QuarterResult.period_end == end)).first()
            if row is None:
                row = QuarterResult(symbol=symbol, period_end=end)
            elif row.source.startswith("import") and source == "Yahoo Finance":
                continue                                 # an imported filing number wins over Yahoo
            row.revenue_cr = q.get("revenue", row.revenue_cr)
            row.operating_profit_cr = q.get("operating_profit", row.operating_profit_cr)
            row.ebitda_cr = q.get("ebitda", row.ebitda_cr)
            row.net_profit_cr = q.get("net_profit", row.net_profit_cr)
            if eps is not None:
                row.eps, row.eps_basis = eps, basis
            row.source, row.updated_at = source, datetime.now(timezone.utc)
            s.add(row)
            n += 1
        s.commit()
    return n


def quarters(symbol: str, limit: int = 12) -> List[Dict]:
    with Session(engine) as s:
        rows = s.exec(select(QuarterResult).where(QuarterResult.symbol == symbol.upper())
                      .order_by(QuarterResult.period_end.desc()).limit(limit)).all()
    return [r.model_dump(exclude={"id"}) for r in reversed(rows)]


# ------------------------------------------------------------------ imports (files the user downloads from NSE)

def _header_map(headers: List[str], wanted: Dict[str, Tuple[str, ...]]) -> Dict[str, int]:
    norm = [re.sub(r"[^a-z0-9%]", "", h.lower()) for h in headers]
    out = {}
    for key, needles in wanted.items():
        for i, h in enumerate(norm):
            if all(n in h for n in needles[0].split("+")) and not any(x and x in h for x in needles[1:]):
                out[key] = i
                break
    return out


def _date_text(x: str) -> Optional[str]:
    x = (x or "").strip()
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y %H:%M", "%d-%b-%Y %H:%M:%S"):
        try:
            return datetime.strptime(x, fmt).date().isoformat()
        except ValueError:
            continue
    return x or None


def import_insider_csv(text: str) -> Dict:
    """The CSV NSE's website exports from Corporate filings > Insider trading (columns matched by name)."""
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    head = next(reader, [])
    m = _header_map(head, {
        "symbol": ("symbol",), "company": ("company",), "person": ("nameoftheacquirer",),
        "person_category": ("categoryofperson",), "instrument": ("typeofsecurity+acquired",),
        "before_qty": ("noofsecurity+prior",), "before_pct": ("shareholding+prior",),
        "qty": ("noofsecurities+acquired",), "value_inr": ("valueofsecurity+acquired",),
        "txn_type": ("transactiontype",), "after_qty": ("noofsecurity+post",), "after_pct": ("post",  "prior", "type", "no"),
        "trade_from": ("dateofallotment+from",), "trade_to": ("dateofallotment+to", "from"),
        "intimated_on": ("tocompany",), "mode": ("modeofacquisition",), "exchange": ("exchange",),
        "filed": ("broadcast",), "xbrl": ("xbrl",)})
    if "symbol" not in m or "person" not in m:
        raise ExchangeError("this does not look like NSE's insider-trading CSV (no SYMBOL / acquirer column)")
    rows, filed_by_uid = [], {}
    for raw in reader:
        g = lambda k: raw[m[k]].strip() if k in m and m[k] < len(raw) else ""
        if not g("symbol"):
            continue
        r = {"uid": _uid("csv", g("symbol"), g("person"), g("qty"), g("trade_from"), g("trade_to"), g("txn_type")),
             "symbol": g("symbol").upper(), "company": g("company"), "person": g("person"),
             "person_category": g("person_category"), "instrument": g("instrument"), "txn_type": g("txn_type"),
             "mode": g("mode"), "qty": _num(g("qty")), "value_inr": _num(g("value_inr")),
             "before_qty": _num(g("before_qty")), "before_pct": _num(g("before_pct")),
             "after_qty": _num(g("after_qty")), "after_pct": _num(g("after_pct")),
             "trade_from": _date_text(g("trade_from")), "trade_to": _date_text(g("trade_to")),
             "intimated_on": _date_text(g("intimated_on")), "exchange": g("exchange"), "xbrl_url": g("xbrl")}
        rows.append(r)
        filed_by_uid[r["uid"]] = parse_nse_time(g("filed"))
    new = 0
    for r in rows:
        new += store_insider([r], filed_by_uid.get(r["uid"]), source="import: NSE website CSV")
    return {"rows": len(rows), "new": new}


def import_announcements_csv(text: str) -> Dict:
    """The CSV NSE's website exports from Corporate filings > Announcements."""
    reader = csv.reader(io.StringIO(text.lstrip("﻿")))
    head = next(reader, [])
    m = _header_map(head, {"symbol": ("symbol",), "company": ("companyname",), "subject": ("subject",),
                           "details": ("details",), "time": ("broadcastdate",), "link": ("attachment",)})
    if "symbol" not in m or "subject" not in m:
        raise ExchangeError("this does not look like NSE's announcements CSV (no SYMBOL / SUBJECT column)")
    items = []
    for raw in reader:
        g = lambda k: raw[m[k]].strip() if k in m and m[k] < len(raw) else ""
        if not g("symbol"):
            continue
        items.append({"uid": _uid("csv-ann", g("symbol"), g("subject"), g("time"), g("link")),
                      "symbol": g("symbol").upper(), "company": g("company"), "category": "announcement",
                      "subject": g("subject"), "details": g("details")[:4000], "link": g("link"),
                      "published_at": parse_nse_time(g("time")), "published_raw": g("time"),
                      "source": "import: NSE website CSV"})
    return {"rows": len(items), "new": store_filings(items)}


def import_quarters_csv(text: str) -> Dict:
    """Quarterly results in StockGPT's template: symbol, period_end (YYYY-MM-DD), revenue_cr,
    operating_profit_cr, net_profit_cr, eps [, ebitda_cr, source]. Imported numbers win over Yahoo's."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    if not rows or "symbol" not in rows[0] or "period_end" not in rows[0]:
        raise ExchangeError("the quarters CSV needs columns symbol, period_end, revenue_cr, operating_profit_cr, "
                            "net_profit_cr, eps")
    by_sym: Dict[str, List[Dict]] = {}
    for r in rows:
        sym = (r.get("symbol") or "").strip().upper()
        end = _date_text(r.get("period_end") or "")
        if not sym or not end:
            continue
        by_sym.setdefault(sym, []).append({"date": end, "revenue": _num(r.get("revenue_cr")),
                                           "operating_profit": _num(r.get("operating_profit_cr")),
                                           "ebitda": _num(r.get("ebitda_cr")), "net_profit": _num(r.get("net_profit_cr")),
                                           "eps": _num(r.get("eps"))})
    n = 0
    for sym, qs in by_sym.items():
        src = "import: " + ((rows[0].get("source") or "results file").strip() or "results file")
        n += store_quarters(sym, qs, None, source=src)
    return {"rows": len(rows), "stored": n, "symbols": len(by_sym)}


# ------------------------------------------------------------------ the collector

class Collector:
    """Polls NSE's RSS feeds and stores every new item; parses insider XBRLs into rows."""

    def __init__(self):
        self.status: Dict[str, Dict] = {k: {"last_run": None, "last_error": None, "newest_item": None, "stored": 0}
                                        for k in FEEDS}
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def run_once(self) -> Dict[str, int]:
        added = {}
        for category, url in FEEDS.items():
            st = self.status[category]
            try:
                items = parse_feed(http_get(url), category)
                with Session(engine) as s:
                    known = set(s.exec(select(ExchangeFiling.uid).where(
                        ExchangeFiling.uid.in_([i["uid"] for i in items]))).all()) if items else set()
                fresh = [i for i in items if i["uid"] not in known]
                for i in fresh:
                    self._enrich(i)
                added[category] = store_filings(fresh)
                st["stored"] += added[category]
                newest = max((i["published_at"] for i in items if i["published_at"]), default=None)
                st["newest_item"] = newest.isoformat() if newest else st["newest_item"]
                st["last_error"] = None
            except Exception as e:
                st["last_error"] = str(e)[:300]
                logger.warning("NSE %s feed: %s", category, e)
            st["last_run"] = datetime.now(timezone.utc).isoformat()
        return added

    def _enrich(self, item: Dict) -> None:
        link = item.get("link") or ""
        is_xbrl = "/corporate/xbrl/" in link and link.lower().endswith(".xml")
        if item["category"] == "insider" and is_xbrl:
            try:
                company, rows = parse_insider_xbrl(http_get(link), link)
                item["symbol"] = company["symbol"] or None
                store_insider(rows, item["published_at"])
            except ExchangeError as e:
                logger.warning("insider XBRL %s: %s", link, e)
        elif is_xbrl:
            try:
                item["symbol"], _ = xbrl_symbol(http_get(link))
            except ExchangeError:
                pass
        if not item.get("symbol"):
            item["symbol"] = symbol_for_company(item.get("company") or "")

    def _interval(self) -> int:
        now = datetime.now(IST)
        busy = now.weekday() < 5 and 7 <= now.hour < 23
        return int(os.environ.get("EXCHANGE_POLL_SECONDS", "120")) if busy else 900

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception as e:                    # pragma: no cover - never let the thread die
                logger.error("exchange collector: %s", e)
            self._stop.wait(self._interval())

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="exchange-collector", daemon=True)
        self._thread.start()


collector = Collector()


def background_enabled() -> bool:
    return os.environ.get("DISABLE_EXCHANGE_FEED") != "1" and os.environ.get("DISABLE_NEWS_REFRESH") != "1"
