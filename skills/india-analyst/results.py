#!/usr/bin/env python3
"""Earnings Analyst for NSE stocks (india-analyst). Standard library only.

    py -3 results.py RELIANCE                       # last 8 quarters, what changed
    py -3 results.py TCS INFY --metrics trader-in/metrics.json
    py -3 results.py HDFCBANK --json

Reads the company's reported quarterly and annual numbers from StockGPT's
fundamentals API (the user's own platform; it takes them from Yahoo Finance,
which carries what companies filed with NSE and BSE), lines them up quarter by
quarter, and says plainly what changed: revenue, operating profit and its
margin (OPM), EBITDA, net profit and its margin, each against the same quarter
a year earlier, plus the trailing twelve months when four quarters in a row
are there. It also looks for the next results date in StockGPT's earnings
calendar and in NSE's announcements feed (a "board meeting" intimation).

Amounts are in Rs crore, as the API gives them. Indian companies report
quarters ending June (Q1 of the fiscal year that ends in March), September
(Q2), December (Q3) and March (Q4). A missing quarter is said, never filled in.

  STOCKGPT_API_URL   the API (default https://jns-qwerty567-stockgpt-api.hf.space)

Exit codes: 0 when every symbol had numbers, 1 otherwise.
"""

import argparse
import datetime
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

API = (os.environ.get("STOCKGPT_API_URL") or "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
NSE_ANN = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
UA = "india-trader-skill/1.0 (personal research script; NSE data)"
PAUSE = 0.5


class AnalystError(Exception):
    pass


def get(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = json.loads(e.read()).get("detail", "")
        except Exception:
            pass
        raise AnalystError("HTTP %d%s" % (e.code, (": " + str(body)) if body else ""))
    except (urllib.error.URLError, OSError) as e:
        raise AnalystError("could not reach %s: %s" % (url.split("/api/")[0], getattr(e, "reason", e)))


def nse_symbol(s):
    s = str(s or "").strip().upper()
    return s[:-3] if s.endswith(".NS") else s


def fiscal_label(date_text):
    """'2026-09-30' -> 'Q2 FY27' (India's fiscal year ends in March)."""
    d = datetime.date.fromisoformat(date_text[:10])
    q = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
    fy = d.year + 1 if d.month >= 4 else d.year
    return ("Q%d FY%02d" % (q, fy % 100)) if q else d.isoformat()


def months_between(a, b):
    da, db = datetime.date.fromisoformat(a[:10]), datetime.date.fromisoformat(b[:10])
    return (db.year - da.year) * 12 + db.month - da.month


def pct(new, old):
    if new is None or old in (None, 0):
        return None
    return (new - old) / abs(old) * 100.0


def margin(part, whole):
    if part is None or not whole:
        return None
    return part / whole * 100.0


def stored_quarters(sym):
    """StockGPT's kept quarters (/api/fundamentals/SYMBOL/quarters): every quarter it has seen plus imported
    results-file numbers. [] when this StockGPT server does not keep them yet."""
    try:
        doc = json.loads(get(API + "/api/fundamentals/%s/quarters?limit=16" % urllib.parse.quote(sym, safe=""), timeout=60))
    except (AnalystError, ValueError):
        return []
    return doc.get("quarters") or []


def merge_stored(doc, stored):
    """Union by quarter end: stored quarters fill the past; an imported (filed) number wins over Yahoo's."""
    fin = doc.setdefault("financials", {})
    by = {q["date"][:10]: dict(q) for q in fin.get("quarterly") or [] if q.get("date")}
    for s in stored:
        d = (s.get("period_end") or "")[:10]
        if not d:
            continue
        q = by.get(d, {"date": d})
        imported = str(s.get("source") or "").startswith("import")
        for k_db, k in (("revenue_cr", "revenue"), ("operating_profit_cr", "operating_profit"),
                        ("ebitda_cr", "ebitda"), ("net_profit_cr", "net_profit"), ("eps", "eps")):
            v = s.get(k_db)
            if v is not None and (imported or q.get(k) is None):
                q[k] = v
        if s.get("eps") is not None and (imported or not q.get("eps_basis")):
            q["eps_basis"] = s.get("eps_basis") or ""
        if imported:
            q["source"] = s.get("source")
        by[d] = q
    fin["quarterly"] = sorted(by.values(), key=lambda q: q["date"])
    if stored:
        doc["stored_quarters"] = len(stored)


def analyse(sym, doc, n=8):
    fin = doc.get("financials") or {}
    qs = sorted([q for q in fin.get("quarterly") or [] if q.get("date")], key=lambda q: q["date"])
    if not qs:
        raise AnalystError("no quarterly numbers for %s in StockGPT's fundamentals" % sym)
    by_date = {q["date"][:7]: q for q in qs}
    rows = []
    for q in qs:
        d = datetime.date.fromisoformat(q["date"][:10])
        ya = by_date.get("%04d-%02d" % (d.year - 1, d.month))
        rev, op, ni = q.get("revenue"), q.get("operating_profit"), q.get("net_profit")
        rows.append({
            "period": q.get("period"), "date": q["date"][:10], "fiscal": fiscal_label(q["date"]),
            "revenue": rev, "operating_profit": op, "ebitda": q.get("ebitda"), "net_profit": ni, "eps": q.get("eps"),
            "eps_approx": str(q.get("eps_basis") or "").startswith("approx"),
            "opm": q.get("opm") if q.get("opm") is not None else margin(op, rev), "npm": margin(ni, rev),
            "rev_yoy": pct(rev, (ya or {}).get("revenue")), "np_yoy": pct(ni, (ya or {}).get("net_profit")),
            "year_ago": bool(ya),
        })
    gaps = []
    for a, b in zip(qs, qs[1:]):
        m = months_between(a["date"], b["date"])
        if m > 3:
            gaps.append("%s to %s (%d quarter%s missing)" % (fiscal_label(a["date"]), fiscal_label(b["date"]),
                                                          m // 3 - 1, "" if m // 3 - 1 == 1 else "s"))
    ttm = None
    last4 = qs[-4:]
    if len(last4) == 4 and months_between(last4[0]["date"], last4[-1]["date"]) == 9:
        def s(k):
            vals = [q.get(k) for q in last4]
            return None if any(v is None for v in vals) else sum(vals)
        ttm = {"revenue": s("revenue"), "operating_profit": s("operating_profit"), "net_profit": s("net_profit"),
               "eps": s("eps"), "from": fiscal_label(last4[0]["date"]), "to": fiscal_label(last4[-1]["date"])}
    latest, prev = rows[-1], (rows[-2] if len(rows) > 1 else None)
    notes = []
    if latest["operating_profit"] is not None and latest["net_profit"] is not None \
            and latest["net_profit"] > latest["operating_profit"]:
        notes.append("net profit is above operating profit: other income or a one-off gain is inside it")
    if gaps:
        notes.append("missing in the data: " + "; ".join(gaps) + " (not filled in; growth is only against a real year-ago quarter)")
    if not latest["year_ago"]:
        notes.append("the same quarter a year earlier is not in the data, so there is no year-on-year growth for the latest quarter")
    if all(r.get("eps") is None for r in rows):
        notes.append("EPS is not in this data source")
    elif any(r.get("eps_approx") for r in rows[-n:]):
        notes.append("EPS marked ~ is approximate: net profit / today's shares outstanding (a buyback, bonus or "
                     "split since then makes it off); the company's results filing has the reported EPS")
    newest = datetime.date.fromisoformat(latest["date"])
    if (datetime.date.today() - newest).days > 140:
        notes.append("the newest quarter (%s) is over 4 months old: a newer result may be filed but not in the data yet"
                     % latest["fiscal"])
    return {"symbol": sym, "name": doc.get("name"), "sector": doc.get("sector"), "source": doc.get("source"),
            "updated_at": doc.get("detail_updated_at") or doc.get("updated_at"), "rows": rows[-n:],
            "stored_quarters": doc.get("stored_quarters", 0), "latest": latest,
            "prev": prev, "ttm": ttm, "notes": notes,
            "ratios": {k: doc.get(k) for k in ("price", "pe", "pb", "roe", "roce", "debt_to_equity", "market_cap_cr",
                                                "promoter_pct", "dividend_yield")},
            "shareholding": doc.get("shareholding")}


def next_results(sym, name, calendar, ann_xml):
    """What is known of the next results date, and where it came from."""
    out = []
    for e in calendar or []:
        if nse_symbol(e.get("symbol")) == sym:
            out.append("StockGPT earnings calendar (%s): %s, %s. %s" % (
                e.get("source_name") or "NSE", e.get("tentative_date"), e.get("timing"), e.get("agenda_details") or ""))
    if ann_xml and name:
        try:
            root = ET.fromstring(ann_xml)
            key = re.sub(r"\b(limited|ltd)\b", "", name.lower()).strip(" .")
            for it in root.iter("item"):
                title = (it.findtext("title") or "").lower()
                desc = it.findtext("description") or ""
                if key and key in title and re.search(r"board meeting|financial results", desc, re.I):
                    out.append("NSE announcement %s: %s %s" % (it.findtext("pubDate"), desc.split("|SUBJECT:")[-1].strip(),
                                                               it.findtext("link") or ""))
        except ET.ParseError:
            pass
    return out


def cr(x):
    if x is None:
        return "n/a"
    return "{:,.0f}".format(x)


def p1(x, sign=True):
    if x is None:
        return "n/a"
    return ("%+.1f%%" if sign else "%.1f%%") % x


def render(r, upcoming):
    L = []
    L.append("%s (%s)%s. Rs crore except EPS. Source: %s via StockGPT, updated %s." % (
        r["name"] or r["symbol"], r["symbol"], (", " + r["sector"]) if r["sector"] else "",
        r["source"] or "StockGPT fundamentals", (r["updated_at"] or "")[:10]))
    L.append("")
    L.append("%-10s %-8s %10s %8s %9s %6s %9s %6s %8s %8s" % ("quarter", "fiscal", "revenue", "rev yoy", "op profit",
                                                            "OPM", "net prof", "NPM", "NP yoy", "EPS"))
    for x in reversed(r["rows"]):
        eps = "n/a" if x.get("eps") is None else ("%s%.2f" % ("~" if x.get("eps_approx") else "", x["eps"]))
        L.append("%-10s %-8s %10s %8s %9s %6s %9s %6s %8s %8s" % (
            x["date"], x["fiscal"], cr(x["revenue"]), p1(x["rev_yoy"]), cr(x["operating_profit"]),
            p1(x["opm"], False), cr(x["net_profit"]), p1(x["npm"], False), p1(x["np_yoy"]), eps))
    L.append("")
    if r["ttm"]:
        t = r["ttm"]
        L.append("Last 4 quarters (%s to %s): revenue Rs %s cr, operating profit Rs %s cr, net profit Rs %s cr."
                 % (t["from"], t["to"], cr(t["revenue"]), cr(t["operating_profit"]), cr(t["net_profit"])))
    else:
        L.append("No trailing twelve months: the last four quarters are not four in a row in the data.")
    x, p = r["latest"], r["prev"]
    L.append("")
    L.append("What changed:")
    L.append("  - %s (%s): revenue Rs %s cr (%s vs a year earlier), net profit Rs %s cr (%s)."
             % (x["fiscal"], x["date"], cr(x["revenue"]), p1(x["rev_yoy"]), cr(x["net_profit"]), p1(x["np_yoy"])))
    if p and x["opm"] is not None and p["opm"] is not None:
        L.append("  - Operating margin %s (%+.1f points vs the quarter before)." % (p1(x["opm"], False), x["opm"] - p["opm"]))
    if p and x["npm"] is not None and p["npm"] is not None:
        L.append("  - Net margin %s (%+.1f points vs the quarter before)." % (p1(x["npm"], False), x["npm"] - p["npm"]))
    if p and x["revenue"] and p["revenue"]:
        L.append("  - Revenue %s vs the quarter before (seasonal businesses: compare with a year earlier first)."
                 % p1(pct(x["revenue"], p["revenue"])))
    for n in r["notes"]:
        L.append("  - Note: " + n + ".")
    rt = r["ratios"]
    bits = []
    for k, label, fmt in (("pe", "P/E", "%.1f"), ("pb", "P/B", "%.2f"), ("roe", "ROE", "%.1f%%"),
                          ("roce", "ROCE", "%.1f%%"), ("debt_to_equity", "debt/equity", "%.2f"),
                          ("promoter_pct", "promoters hold", "%.2f%%")):
        if rt.get(k) is not None:
            bits.append("%s %s" % (label, fmt % rt[k]))
    if bits:
        L.append("Ratios (StockGPT, for context, not a verdict): " + ", ".join(bits) + ".")
    L.append("")
    if upcoming:
        L.append("Next results:")
        for u in upcoming:
            L.append("  - " + u)
    else:
        L.append("Next results: no date found in StockGPT's earnings calendar or NSE's latest announcements. "
                 "Look for a \"board meeting\" intimation on the company's NSE page: "
                 "https://www.nseindia.com/get-quotes/equity?symbol=%s" % urllib.parse.quote(r["symbol"]))
    L.append("Filed numbers, not advice: nothing here says a stock is cheap, expensive, a buy or a sell.")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Quarterly results for NSE stocks (india-analyst).")
    ap.add_argument("symbols", nargs="+", help="NSE symbols: RELIANCE TCS M&M")
    ap.add_argument("--quarters", type=int, default=8)
    ap.add_argument("--metrics", metavar="FILE", help="also write one row per company (e.g. trader-in/metrics.json)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        calendar = json.loads(get(API + "/api/earnings/upcoming"))
    except (AnalystError, ValueError):
        calendar = []
    try:
        ann = get(NSE_ANN, timeout=30)
    except AnalystError:
        ann = None
    results, failed = [], 0
    for i, raw in enumerate(a.symbols):
        sym = nse_symbol(raw)
        if i:
            time.sleep(PAUSE)
        try:
            doc = json.loads(get(API + "/api/fundamentals/" + urllib.parse.quote(sym, safe="")))
            merge_stored(doc, stored_quarters(sym))
            r = analyse(sym, doc, a.quarters)
        except (AnalystError, ValueError) as e:
            failed += 1
            print("%s: %s" % (sym, e), file=sys.stderr)
            continue
        r["next_results"] = next_results(sym, r["name"], calendar, ann)
        results.append(r)
        if not a.json:
            print(render(r, r["next_results"]))
            print("")
    if a.json:
        print(json.dumps(results, indent=2, default=str))
    if a.metrics and results:
        rows = []
        for r in results:
            x, t = r["latest"], r["ttm"] or {}
            rows.append({"symbol": r["symbol"], "name": r["name"], "quarter": x["fiscal"], "quarter_end": x["date"],
                         "revenue_cr": x["revenue"], "net_profit_cr": x["net_profit"], "opm_pct": x["opm"],
                         "npm_pct": x["npm"], "revenue_yoy_pct": x["rev_yoy"], "net_profit_yoy_pct": x["np_yoy"],
                         "ttm_revenue_cr": t.get("revenue"), "ttm_net_profit_cr": t.get("net_profit"),
                         "source": r["source"], "updated_at": r["updated_at"]})
        d = os.path.dirname(a.metrics)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(a.metrics, "w", encoding="utf-8") as fh:
            json.dump({"as_of": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "companies": rows}, fh, indent=2)
        if not a.json:
            print("wrote %s (%d companies)" % (a.metrics, len(rows)))
    return 0 if results and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
