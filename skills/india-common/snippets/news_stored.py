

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
