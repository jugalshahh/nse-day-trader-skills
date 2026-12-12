#!/usr/bin/env python3
"""Insider Trades Tracker for NSE stocks (india-insider). Standard library only.

    py -3 insider.py new                          # filings not seen at the last check
    py -3 insider.py new --symbol HCLTECH --promoters
    py -3 insider.py list --all                   # everything in NSE's feed, seen or not
    py -3 insider.py read https://nsearchives.nseindia.com/corporate/xbrl/IT_..._WEB.xml
    py -3 insider.py read saved_filing.xml

Under SEBI's Prohibition of Insider Trading Regulations, 2015 (regulation 7(2)),
promoters, directors, key managerial people and other designated persons must
tell the company within 2 trading days of trading more than Rs 10 lakh in a
quarter, and the company tells the exchange within 2 more trading days. NSE
posts each disclosure as an XBRL file and lists the newest ones in an RSS feed:

  https://nsearchives.nseindia.com/content/RSS/Insider_Trading.xml

This tool reads that feed, opens each filing's XBRL and turns it into rows:
who (and their category: promoter, director, KMP...), buy or sell, shares,
the rupee value, the average price that works out to, the dates, the mode
(market, ESOP, off-market, pledge...), the holding before and after, and how
many days passed from the trade to the exchange filing. Each filing alerts
once (trader-in/state/insider.json). Your holdings in trader-in/portfolio.json
are flagged.

The feed only keeps the newest filings and NSE does not always refresh it.
When its newest item is more than 7 days old the tool says so: the full list
is on NSE's website (corporate filings > insider trading), which opens in a
browser and is not read by this tool.

These are public disclosures made after the trade. They say what an insider
did, not what anyone will do next, and nothing here is advice.
"""

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

try:  # print the rupee sign on a Windows console too
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

FEED = "https://nsearchives.nseindia.com/content/RSS/Insider_Trading.xml"
NSE_PAGE = "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading"
UA = "india-trader-skill/1.0 (personal research script; NSE data)"
PAUSE = 0.6
STALE_DAYS = 7
KEEP_DAYS = 120
STATE = os.path.join("trader-in", "state", "insider.json")
STOCKGPT_API = os.environ.get("STOCKGPT_API_URL", "https://jns-qwerty567-stockgpt-api.hf.space").rstrip("/")
PORTFOLIO = os.path.join("trader-in", "portfolio.json")
INSIDER_CATS = re.compile(r"promoter|director|key managerial|kmp|designated|immediate relative", re.I)


class InsiderError(Exception):
    pass


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise InsiderError("HTTP %d for %s" % (e.code, url))
    except (urllib.error.URLError, OSError) as e:
        raise InsiderError("could not reach %s: %s" % (url.split("/")[2], getattr(e, "reason", e)))


def ist_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=5, minutes=30)


def parse_feed_time(text):
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M"):
        try:
            return datetime.datetime.strptime((text or "").strip(), fmt)
        except ValueError:
            continue
    return None


def parse_feed(data):
    """[{company, link, security, filed (IST datetime)}], newest first, as NSE lists them."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise InsiderError("NSE's insider feed is not valid XML: %s" % e)
    out = []
    for it in root.iter("item"):
        link = (it.findtext("link") or "").strip()
        out.append({"company": (it.findtext("title") or "").strip(), "link": link,
                    "security": (it.findtext("description") or "").replace("TYPE OF SECURITY :", "").strip(),
                    "filed": parse_feed_time(it.findtext("pubDate")), "filed_text": (it.findtext("pubDate") or "").strip(),
                    "id": re.sub(r".*/", "", link)})
    return out


def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_xbrl(data):
    """One insider-trading XBRL -> (company dict, [transaction rows])."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise InsiderError("the filing is not valid XML: %s" % e)
    ctx = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        ref = el.get("contextRef")
        if not ref or el.text is None:
            continue
        ctx.setdefault(ref, {})[tag] = el.text.strip()
    company, rows = {}, []
    for ref, f in ctx.items():
        if "NameOfTheCompany" in f or "NSESymbol" in f:
            company.update(f)
    for ref in sorted(ctx):
        f = ctx[ref]
        if "NameOfThePerson" not in f:
            continue
        qty = _num(f.get("SecuritiesAcquiredOrDisposedNumberOfSecurity"))
        value = _num(f.get("SecuritiesAcquiredOrDisposedValueOfSecurity"))
        before = _num(f.get("SecuritiesHeldPriorToAcquisitionOrDisposalNumberOfSecurity"))
        after = _num(f.get("SecuritiesHeldPostAcquistionOrDisposalNumberOfSecurity"))
        ttype = (f.get("SecuritiesAcquiredOrDisposedTransactionType") or "").strip()
        mode = (f.get("ModeOfAcquisitionOrDisposal") or "").strip()
        flags = []
        if before is not None and after is not None and ttype:
            if ttype.lower().startswith("buy") and after < before:
                flags.append("the filing says Buy but the holding went down")
            if ttype.lower().startswith("sell") and after > before:
                flags.append("the filing says Sell but the holding went up")
        if mode and ttype and (("sale" in mode.lower() and ttype.lower().startswith("buy"))
                               or ("purchase" in mode.lower() and ttype.lower().startswith("sell"))):
            flags.append("the mode (%s) and the type (%s) disagree" % (mode, ttype))
        rows.append({
            "person": f.get("NameOfThePerson"), "category": f.get("CategoryOfPerson") or "",
            "instrument": f.get("TypeOfInstrument") or "", "type": ttype, "mode": mode,
            "qty": qty, "value": value, "avg_price": (value / qty) if value and qty else None,
            "before": before, "before_pct": _num(f.get("SecuritiesHeldPriorToAcquisitionOrDisposalPercentageOfShareholding")),
            "after": after, "after_pct": _num(f.get("SecuritiesHeldPostAcquistionOrDisposalPercentageOfShareholding")),
            "from": f.get("DateOfAllotmentAdviceOrAcquisitionOfSharesOrSaleOfSharesSpecifyFromDate"),
            "to": f.get("DateOfAllotmentAdviceOrAcquisitionOfSharesOrSaleOfSharesSpecifyToDate"),
            "told_company": f.get("DateOfIntimationToCompany"),
            "exchange": f.get("ExchangeOnWhichTheTradeWasExecuted") or "", "flags": flags,
        })
    return {"symbol": (company.get("NSESymbol") or "").upper(), "bse": company.get("BSEScripCode"),
            "name": company.get("NameOfTheCompany"), "isin": company.get("ISIN"),
            "regulation": company.get("RegulationOfInsiderTrading")}, rows


def rupees(x):
    """1,22,65,50,32 style is hard to read in a terminal: say crore or lakh."""
    if x is None:
        return "an undisclosed amount"
    if x >= 1e7:
        return "₹%.2f crore" % (x / 1e7)
    if x >= 1e5:
        return "₹%.2f lakh" % (x / 1e5)
    return "₹{:,.0f}".format(x)


def shares(x):
    return "{:,.0f}".format(x) if x is not None else "?"


def days_between(a, b):
    try:
        return (b - datetime.date.fromisoformat(a[:10])).days
    except (TypeError, ValueError):
        return None


def describe(f, co, r, held):
    verb = {"buy": "bought", "sell": "sold", "pledge": "pledged", "revoke": "revoked a pledge on",
            "invoke": "had a pledge invoked on"}.get(r["type"].lower().split()[0] if r["type"] else "", r["type"].lower() or "traded")
    when = r["from"] if r["from"] == r["to"] or not r["to"] else "%s to %s" % (r["from"], r["to"])
    lag = days_between(r["to"] or r["from"], f["filed"].date()) if f.get("filed") else None
    L = ["  - %s%s (%s) %s %s %s worth %s%s, via %s, traded %s%s." % (
        "YOU HOLD THIS. " if held else "", r["person"], r["category"] or "category not given", verb,
        shares(r["qty"]), (r["instrument"] or "shares").lower(), rupees(r["value"]),
        (" (about ₹{:,.2f} a share)".format(r["avg_price"])) if r["avg_price"] else "", r["mode"] or "a mode not given",
        when or "on a date not given", (" on %s" % r["exchange"]) if r["exchange"] not in ("", "NA") else "")]
    hold = []
    if r["before"] is not None and r["after"] is not None:
        hold.append("holding %s -> %s shares" % (shares(r["before"]), shares(r["after"])))
    if r["before_pct"] is not None and r["after_pct"] is not None:
        hold.append("%.2f%% -> %.2f%% of the company" % (r["before_pct"], r["after_pct"]))
    if lag is not None:
        hold.append("filed with NSE %d day%s after the trade%s" % (lag, "" if lag == 1 else "s",
                                                                   " (told the company %s)" % r["told_company"] if r["told_company"] else ""))
    if hold:
        L.append("    " + "; ".join(hold) + ".")
    for fl in r["flags"]:
        L.append("    Check the filing: %s." % fl)
    return L


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def held_symbols():
    pf = load_json(PORTFOLIO, {}) or {}
    return {str(p.get("symbol") or p.get("ticker") or "").upper().replace(".NS", "")
            for p in pf.get("positions", []) if p.get("symbol") or p.get("ticker")}


def _date_text(x):
    x = (x or "").strip()
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(x, fmt).date().isoformat()
        except ValueError:
            continue
    return x or None


def rows_from_api(t):
    """A StockGPT /api/insider/latest row -> this tool's row shape."""
    return {"person": t.get("person"), "category": t.get("person_category") or "", "instrument": t.get("instrument") or "",
            "type": t.get("txn_type") or "", "mode": t.get("mode") or "", "qty": t.get("qty"), "value": t.get("value_inr"),
            "avg_price": (t["value_inr"] / t["qty"]) if t.get("value_inr") and t.get("qty") else None,
            "before": t.get("before_qty"), "before_pct": t.get("before_pct"), "after": t.get("after_qty"),
            "after_pct": t.get("after_pct"), "from": t.get("trade_from"), "to": t.get("trade_to"),
            "told_company": t.get("intimated_on"), "exchange": t.get("exchange") or "", "flags": flags_for(t)}


def flags_for(t):
    flags = []
    ttype, mode = (t.get("txn_type") or "").lower(), (t.get("mode") or "").lower()
    b, af = t.get("before_qty"), t.get("after_qty")
    if b is not None and af is not None and ttype:
        if ttype.startswith("buy") and af < b:
            flags.append("the filing says Buy but the holding went down")
        if ttype.startswith("sell") and af > b:
            flags.append("the filing says Sell but the holding went up")
    if ("sale" in mode and ttype.startswith("buy")) or ("purchase" in mode and ttype.startswith("sell")):
        flags.append("the mode (%s) and the type (%s) disagree" % (t.get("mode"), t.get("txn_type")))
    return flags


def stored_filings(days):
    """StockGPT's stored insider trades grouped into filings, or None when this StockGPT server has none."""
    url = "%s/api/insider/latest?days=%d&limit=2000" % (STOCKGPT_API, days)
    try:
        doc = json.loads(get(url, timeout=60))
    except (InsiderError, ValueError):
        return None
    groups = {}
    for t in doc.get("trades") or []:
        key = t.get("xbrl_url") or "import:%s:%s" % (t.get("symbol"), t.get("filed_at") or t.get("trade_to"))
        g = groups.setdefault(key, {"id": re.sub(r".*/", "", key), "link": t.get("xbrl_url") or "", "rows": [],
                                    "co": {"symbol": (t.get("symbol") or "").upper(), "name": t.get("company"),
                                           "regulation": "7(2)"},
                                    "filed": None, "filed_text": "", "source": t.get("source") or "StockGPT"})
        if t.get("filed_at") and not g["filed"]:
            fa = datetime.datetime.fromisoformat(t["filed_at"].replace("Z", "+00:00"))
            g["filed"] = (fa.astimezone(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=5, minutes=30))
            g["filed_text"] = g["filed"].strftime("%d-%b-%Y %H:%M")
        g["rows"].append(rows_from_api(t))
    out = sorted(groups.values(), key=lambda g: g["filed"] or datetime.datetime.min, reverse=True)
    return out, doc.get("feed_newest_item")


def check(a, only_new):
    stored = None if getattr(a, "feed_only", False) else stored_filings(getattr(a, "days", 90))
    if stored is not None and stored[0]:
        return check_stored(a, only_new, stored[0])
    feed = parse_feed(get(FEED))
    if not feed:
        print("NSE's insider feed has no items right now.")
        return 1
    now = ist_now()
    newest = max((f["filed"] for f in feed if f["filed"]), default=None)
    state = load_json(STATE, {"seen": {}})
    seen = state.setdefault("seen", {})
    want = {s.strip().upper().replace(".NS", "") for s in (a.symbol or []) if s.strip()}
    held = held_symbols()
    shown = 0
    done = set()
    for k, f in enumerate(feed):
        if f["id"] in done:  # NSE lists one filing once per person in it
            continue
        done.add(f["id"])
        if only_new and f["id"] in seen:
            continue
        if k and PAUSE:
            time.sleep(PAUSE)
        try:
            co, rows = parse_xbrl(get(f["link"]))
        except InsiderError as e:
            print("Could not read %s (%s): %s" % (f["company"], f["link"], e))
            continue
        if want and co["symbol"] not in want:
            seen[f["id"]] = now.isoformat()
            continue
        if a.promoters:
            rows = [r for r in rows if INSIDER_CATS.search(r["category"])]
        seen[f["id"]] = now.isoformat()
        if not rows:
            continue
        shown += 1
        print("%s disclosure: %s (%s), filed with NSE %s IST, reg. %s" % (
            "NEW insider" if only_new else "Insider", co["name"] or f["company"], co["symbol"] or "no NSE symbol",
            f["filed_text"], co["regulation"] or "?"))
        for r in rows:
            for line in describe(f, co, r, co["symbol"] in held):
                print(line)
        print("    " + f["link"])
    if not a.dry_run:
        cutoff = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat()
        state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
    if not shown:
        print("Nothing %sin NSE's insider feed%s." % ("new " if only_new else "",
                                                      " for " + ", ".join(sorted(want)) if want else ""))
    if newest and (now - newest).days > STALE_DAYS:
        print("Note: the newest item in NSE's insider feed is from %s, %d days ago: the feed looks stale, "
              "so recent filings may be missing. The full list is at %s (open it in your browser)."
              % (newest.strftime("%d %b %Y"), (now - newest).days, NSE_PAGE))
    print("Public disclosures made after the trade (SEBI PIT regulation 7(2)). They say what an insider did, "
          "not what anyone will do next. Not financial advice.")
    return 0 if shown else 1


def check_stored(a, only_new, filings):
    """The same report from StockGPT's stored filings (collected from NSE's feed, plus any CSV imports)."""
    now = ist_now()
    state = load_json(STATE, {"seen": {}})
    seen = state.setdefault("seen", {})
    want = {s.strip().upper().replace(".NS", "") for s in (a.symbol or []) if s.strip()}
    held = held_symbols()
    shown = 0
    for f in filings:
        co = f["co"]
        if only_new and f["id"] in seen:
            continue
        if want and co["symbol"] not in want:
            continue
        rows = [r for r in f["rows"] if INSIDER_CATS.search(r["category"])] if a.promoters else f["rows"]
        seen[f["id"]] = now.isoformat()
        if not rows:
            continue
        shown += 1
        print("%s disclosure: %s (%s)%s" % ("NEW insider" if only_new else "Insider", co["name"] or co["symbol"],
                                           co["symbol"], (", filed with NSE %s IST" % f["filed_text"]) if f["filed_text"] else
                                           " (imported from NSE's website)"))
        for r in rows:
            for line in describe(f, co, r, co["symbol"] in held):
                print(line)
        if f["link"]:
            print("    " + f["link"])
    if not a.dry_run:
        cutoff = (now - datetime.timedelta(days=KEEP_DAYS)).isoformat()
        state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
    if not shown:
        print("Nothing %sin StockGPT's stored insider filings%s." % ("new " if only_new else "",
                                                                    " for " + ", ".join(sorted(want)) if want else ""))
    newest = max((f["filed"] for f in filings if f["filed"]), default=None)
    print("Source: StockGPT's store of NSE insider filings (collected from NSE's feed%s)." % (
        ", newest %s" % newest.strftime("%d %b %Y") if newest else ""))
    if newest and (now - newest).days > STALE_DAYS:
        print("Note: the newest stored filing is %d days old. NSE's own feed has not been updated since then; the full "
              "list is at %s: download its CSV and import it (insider.py import FILE --upload)." % ((now - newest).days, NSE_PAGE))
    print("Public disclosures made after the trade (SEBI PIT regulation 7(2)). They say what an insider did, "
          "not what anyone will do next. Not financial advice.")
    return 0 if shown else 1


def parse_nse_csv(text):
    """The CSV NSE's website downloads from Corporate filings > Insider trading -> filings for describe()."""
    import csv as _csv
    import io as _io
    rows = list(_csv.reader(_io.StringIO(text.lstrip("\ufeff"))))
    if not rows:
        raise InsiderError("the file is empty")
    head = [re.sub(r"[^a-z0-9%]", "", h.lower()) for h in rows[0]]

    def col(*needles, exclude=()):
        for i, h in enumerate(head):
            if all(n in h for n in needles) and not any(x in h for x in exclude):
                return i
        return None
    c = {"symbol": col("symbol"), "company": col("company"), "person": col("nameoftheacquirer"),
         "category": col("categoryofperson"), "instrument": col("typeofsecurity", "acquired"),
         "before": col("noofsecurity", "prior"), "before_pct": col("shareholding", "prior"),
         "qty": col("noofsecurities", "acquired"), "value": col("valueofsecurity", "acquired"),
         "type": col("transactiontype"), "after": col("noofsecurity", "post"), "after_pct": col("post", exclude=("prior", "type", "no")),
         "from": col("dateofallotment", "from"), "to": col("dateofallotment", "to", exclude=("from",)),
         "told": col("tocompany"), "mode": col("modeofacquisition"), "exchange": col("exchange"),
         "filed": col("broadcast"), "xbrl": col("xbrl")}
    if c["symbol"] is None or c["person"] is None:
        raise InsiderError("this does not look like NSE's insider-trading CSV (no SYMBOL / acquirer column)")
    groups = {}
    for raw in rows[1:]:
        g = lambda k: raw[c[k]].strip() if c[k] is not None and c[k] < len(raw) else ""
        if not g("symbol"):
            continue
        t = {"txn_type": g("type"), "mode": g("mode"), "before_qty": _num(g("before")), "after_qty": _num(g("after"))}
        r = {"person": g("person"), "category": g("category"), "instrument": g("instrument"), "type": g("type"),
             "mode": g("mode"), "qty": _num(g("qty")), "value": _num(g("value")),
             "before": _num(g("before")), "before_pct": _num(g("before_pct")), "after": _num(g("after")),
             "after_pct": _num(g("after_pct")), "from": _date_text(g("from")), "to": _date_text(g("to")),
             "told_company": _date_text(g("told")), "exchange": g("exchange"), "flags": flags_for(t)}
        r["avg_price"] = (r["value"] / r["qty"]) if r["value"] and r["qty"] else None
        key = g("xbrl") if g("xbrl") not in ("", "-") else "%s|%s" % (g("symbol"), g("filed"))
        filed = parse_feed_time(g("filed"))
        f = groups.setdefault(key, {"id": re.sub(r".*/", "", key), "link": g("xbrl") if g("xbrl") not in ("", "-") else "",
                                    "co": {"symbol": g("symbol").upper(), "name": g("company"), "regulation": "7(2)"},
                                    "filed": filed, "filed_text": g("filed"), "rows": []})
        f["rows"].append(r)
    return sorted(groups.values(), key=lambda f: f["filed"] or datetime.datetime.min, reverse=True)


def cmd_import(a):
    with open(a.file, encoding="utf-8-sig", errors="replace") as fh:
        text = fh.read()
    filings = parse_nse_csv(text)
    if a.upload:
        token = os.environ.get("STOCKGPT_ADMIN_TOKEN")
        if not token:
            print("insider.py: --upload needs STOCKGPT_ADMIN_TOKEN set in your own terminal (never paste it in chat).",
                  file=sys.stderr)
            return 1
        req = urllib.request.Request(STOCKGPT_API + "/api/admin/import/insider", data=text.encode("utf-8"), method="POST",
                                     headers={"User-Agent": UA, "Content-Type": "text/csv", "X-Admin-Token": token})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                print("Uploaded to StockGPT: %s" % r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            print("StockGPT refused the upload: HTTP %d %s" % (e.code, e.read()[:200].decode("utf-8", "replace")))
            return 1
    want = {s.strip().upper() for s in (a.symbol or []) if s.strip()}
    held = held_symbols()
    shown = 0
    for f in filings:
        if want and f["co"]["symbol"] not in want:
            continue
        rows = [r for r in f["rows"] if INSIDER_CATS.search(r["category"])] if a.promoters else f["rows"]
        if not rows:
            continue
        shown += 1
        print("Insider disclosure: %s (%s), filed with NSE %s IST" % (f["co"]["name"], f["co"]["symbol"], f["filed_text"]))
        for r in rows:
            for line in describe(f, f["co"], r, f["co"]["symbol"] in held):
                print(line)
        if f["link"]:
            print("    " + f["link"])
    print("%d filing(s) in %s%s." % (len(filings), a.file, ", %d shown" % shown if (want or a.promoters) else ""))
    print("Public disclosures made after the trade (SEBI PIT regulation 7(2)). Not financial advice.")
    return 0 if shown else 1


def cmd_read(a):
    src = a.source
    data = get(src) if re.match(r"^https?://", src) else open(src, "rb").read()
    co, rows = parse_xbrl(data)
    if a.json:
        print(json.dumps({"company": co, "rows": rows}, indent=2))
        return 0 if rows else 1
    print("%s (%s), ISIN %s, reg. %s: %d transaction(s)." % (co["name"], co["symbol"], co["isin"], co["regulation"], len(rows)))
    fake = {"filed": None}
    for r in rows:
        for line in describe(fake, co, r, co["symbol"] in held_symbols()):
            print(line)
    print("Public disclosure made after the trade. Not financial advice.")
    return 0 if rows else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="NSE insider-trading disclosures (india-insider).")
    sub = ap.add_subparsers(dest="cmd")
    for name, hlp in (("new", "filings not seen at the last check"), ("list", "every filing in the feed")):
        p = sub.add_parser(name, help=hlp)
        p.add_argument("--symbol", nargs="*", help="only these NSE symbols")
        p.add_argument("--promoters", action="store_true",
                       help="only promoters, directors, KMP, designated persons and their relatives")
        p.add_argument("--all", action="store_true", help="(list) include filings already seen")
        p.add_argument("--dry-run", action="store_true", help="do not update the state file")
        p.add_argument("--days", type=int, default=90, help="how far back StockGPT's store is read (90)")
        p.add_argument("--feed-only", action="store_true", help="skip StockGPT's store, read NSE's RSS feed only")
    p = sub.add_parser("import", help="read the CSV NSE's website downloads (Corporate filings > Insider trading)")
    p.add_argument("file")
    p.add_argument("--symbol", nargs="*")
    p.add_argument("--promoters", action="store_true")
    p.add_argument("--upload", action="store_true", help="also store it in StockGPT (needs STOCKGPT_ADMIN_TOKEN)")
    p = sub.add_parser("read", help="read one filing: an XBRL link or a saved file")
    p.add_argument("source")
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "new":
            return check(a, only_new=True)
        if a.cmd == "list":
            return check(a, only_new=not a.all)
        if a.cmd == "read":
            return cmd_read(a)
        if a.cmd == "import":
            return cmd_import(a)
    except InsiderError as e:
        print("insider.py: %s" % e, file=sys.stderr)
        return 1
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
