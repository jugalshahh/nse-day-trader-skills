"""NSE exchange data: stored filings, insider trades, quarterly results, price bands, ticks."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from sqlmodel import Session, select

import exchange_feed as xf
from models import ExchangeFiling, InsiderTrade, engine

router = APIRouter()


def _filing(f: ExchangeFiling) -> dict:
    d = f.model_dump(exclude={"id", "uid"})
    for k in ("published_at", "fetched_at"):
        if d.get(k):
            d[k] = d[k].replace(tzinfo=d[k].tzinfo or timezone.utc).isoformat()
    return d


def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


@router.get("/api/filings/latest")
def latest_filings(limit: int = Query(50, ge=1, le=500), category: Optional[str] = None):
    with Session(engine) as s:
        q = select(ExchangeFiling)
        if category:
            q = q.where(ExchangeFiling.category == category)
        rows = s.exec(q.order_by(ExchangeFiling.published_at.desc()).limit(limit)).all()
    return {"filings": [_filing(r) for r in rows], "source": "NSE RSS feeds, stored by StockGPT"}


@router.get("/api/filings/{symbol}")
def company_filings(symbol: str, days: int = Query(365, ge=1, le=3650), category: Optional[str] = None,
                    limit: int = Query(200, ge=1, le=1000)):
    sym = symbol.upper().replace(".NS", "")
    with Session(engine) as s:
        q = select(ExchangeFiling).where(ExchangeFiling.symbol == sym, ExchangeFiling.published_at >= _since(days))
        if category:
            q = q.where(ExchangeFiling.category == category)
        rows = s.exec(q.order_by(ExchangeFiling.published_at.desc()).limit(limit)).all()
        first = s.exec(select(ExchangeFiling.fetched_at).order_by(ExchangeFiling.fetched_at).limit(1)).first()
    return {"symbol": sym, "filings": [_filing(r) for r in rows],
            "collecting_since": first.isoformat() if first else None,
            "note": "Filings stored since the collector started, plus any imported from NSE's website."}


@router.get("/api/insider/latest")
def insider_latest(days: int = Query(30, ge=1, le=3650), symbol: Optional[str] = None, promoters: bool = False,
                   limit: int = Query(200, ge=1, le=2000)):
    with Session(engine) as s:
        q = select(InsiderTrade).where((InsiderTrade.filed_at >= _since(days)) | (InsiderTrade.filed_at.is_(None)))
        if symbol:
            q = q.where(InsiderTrade.symbol == symbol.upper().replace(".NS", ""))
        rows = s.exec(q.order_by(InsiderTrade.filed_at.desc()).limit(limit)).all()
    out = []
    for r in rows:
        if promoters and not xf.PROMOTER_RE.search(r.person_category or ""):
            continue
        d = r.model_dump(exclude={"id", "uid"})
        for k in ("filed_at", "fetched_at"):
            if d.get(k):
                d[k] = d[k].replace(tzinfo=d[k].tzinfo or timezone.utc).isoformat()
        out.append(d)
    newest = xf.collector.status["insider"].get("newest_item")
    return {"trades": out, "feed_newest_item": newest,
            "source": "NSE insider-trading XBRL filings (SEBI PIT reg. 7(2)), stored by StockGPT"}


@router.get("/api/market/band/{symbol}")
def price_band(symbol: str):
    try:
        return xf.band_info(symbol)
    except xf.ExchangeError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/market/tick/{symbol}")
def tick_size(symbol: str, month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$")):
    try:
        return xf.tick_info(symbol, month)
    except xf.ExchangeError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/market/bhavcopy/{symbol}")
def official_daily(symbol: str, date: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")):
    from datetime import date as _date
    sym = symbol.upper().replace(".NS", "")
    if date:
        data, day = xf.bhavcopy(_date.fromisoformat(date)), _date.fromisoformat(date)
    else:
        day, data = xf.latest_bhavcopy()
    if not data or sym not in data:
        raise HTTPException(status_code=404, detail=f"no official bhavcopy row for {sym}")
    return {"symbol": sym, "date": day.isoformat(), **data[sym], "source": "NSE bhavcopy (sec_bhavdata_full)"}


@router.get("/api/fundamentals/{symbol}/quarters")
def stored_quarters(symbol: str, limit: int = Query(12, ge=1, le=60)):
    sym = symbol.upper().replace(".NS", "")
    rows = xf.quarters(sym, limit)
    if len(rows) < 8:
        try:                                   # a fresh look at Yahoo stores whatever quarters it has now
            import fundamentals as fd
            fd.get_company(sym, with_detail=True)
            rows = xf.quarters(sym, limit)
        except Exception:
            pass
    return {"symbol": sym, "quarters": rows,
            "note": "Every quarter seen is kept; imported results-file numbers win over Yahoo's. EPS marked "
                    "approx is net profit / today's shares outstanding."}


@router.get("/api/exchange/status")
def collector_status():
    with Session(engine) as s:
        n_f = len(s.exec(select(ExchangeFiling.id)).all())
        n_i = len(s.exec(select(InsiderTrade.id)).all())
    return {"feeds": xf.collector.status, "stored_filings": n_f, "stored_insider_trades": n_i,
            "poll_seconds": xf.collector._interval()}
