#!/usr/bin/env python3
"""StockGPT paper broker as an MCP server (stdio, standard library only).

StockGPT (https://stock-gpt-six.vercel.app) is a paper-trading platform for
NSE stocks with a Zerodha-style engine: market / limit / SL / SL-M orders,
brackets (a BUY with trigger_price + target_price gets an SL-M stop leg and a
limit target leg, one cancels the other), MIS intraday with the 15:20 IST
square-off, and Indian charges. No real money moves.

Tools
  stockgpt_market_status   read only: is NSE open (IST)
  stockgpt_quote           read only: last price, previous close, day range
  stockgpt_account         read only: cash, positions, P&L
  stockgpt_orders          read only: orders, newest first (filter by status / symbol)
  stockgpt_place_order     PLACES A PAPER ORDER. Set it to "Needs approval".
  stockgpt_cancel_order    cancels a pending order (a bracket leg too). Needs approval.

stockgpt_place_order refuses unless india-broker recorded the user's explicit
yes today for an order whose arguments are exactly these
(ticket.py approve writes "tool_input" into trader-in/state/broker.json), and
that yes was not used yet. So an order needs: india-risk PASS -> the user's
typed yes -> Claude's Allow once card -> this check.

Environment (set in the MCP config, never in the chat):
  STOCKGPT_URL         API base, default https://jns-qwerty567-stockgpt-api.hf.space
                       (the backend behind stock-gpt-six.vercel.app; http://127.0.0.1:8000 locally)
  STOCKGPT_TOKEN       a StockGPT session token, or
  STOCKGPT_USERNAME + STOCKGPT_PASSWORD   the server logs in itself (token kept in memory only)
  STOCKGPT_TRADER_DIR  the trader-in/ folder (default: ./trader-in)
"""

import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ticket  # noqa: E402  (same folder: fingerprint, broker state, IST day)

VERSION = "1.0.0"
DEFAULT_URL = "https://jns-qwerty567-stockgpt-api.hf.space"
TIMEOUT = 90          # the hosted backend can take ~a minute to wake from sleep

_token = None


class ApiError(Exception):
    pass


# ---------------------------------------------------------------- HTTP

def base_url():
    return (os.environ.get("STOCKGPT_URL") or DEFAULT_URL).rstrip("/")


def _request(method, path, body=None, auth=True, retry_login=True):
    global _token
    url = base_url() + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json", "User-Agent": "india-broker-stockgpt/" + VERSION}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if auth:
        headers["Authorization"] = "Bearer " + _get_token()
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read().decode("utf-8")).get("detail")
        except Exception:
            detail = None
        if e.code == 401 and auth and retry_login and not os.environ.get("STOCKGPT_TOKEN"):
            _token = None                       # expired: log in again once
            return _request(method, path, body, auth, retry_login=False)
        if e.code == 401:
            raise ApiError("StockGPT says the login is not valid (401). Check STOCKGPT_TOKEN, or "
                           "STOCKGPT_USERNAME / STOCKGPT_PASSWORD, in the MCP server config.")
        raise ApiError("StockGPT %s %s -> HTTP %d: %s" % (method, path, e.code, detail or e.reason))
    except urllib.error.URLError as e:
        raise ApiError("cannot reach StockGPT at %s: %s" % (base_url(), e.reason))
    except TimeoutError:
        raise ApiError("StockGPT at %s did not answer in %ds (the server may be waking up; try again)"
                       % (base_url(), TIMEOUT))


def _get_token():
    global _token
    if os.environ.get("STOCKGPT_TOKEN"):
        return os.environ["STOCKGPT_TOKEN"].strip()
    if _token:
        return _token
    user, pw = os.environ.get("STOCKGPT_USERNAME"), os.environ.get("STOCKGPT_PASSWORD")
    if not user or not pw:
        raise ApiError("no StockGPT login: set STOCKGPT_TOKEN, or STOCKGPT_USERNAME and STOCKGPT_PASSWORD, "
                       "in the MCP server config (never in the chat)")
    out = _request("POST", "/api/auth/login", {"username": user, "password": pw}, auth=False)
    tok = out.get("token") or (out.get("user") or {}).get("token")
    if not tok:
        raise ApiError("StockGPT login answered without a token")
    _token = tok
    return _token


# ---------------------------------------------------------------- the gate

def trader_dir():
    return os.environ.get("STOCKGPT_TRADER_DIR") or os.path.join(os.getcwd(), "trader-in")


def _canon(args):
    """The order arguments in one comparable form."""
    out = {}
    for k in ("symbol", "order_type", "quantity", "product_type", "category", "price", "trigger_price",
              "target_price"):
        v = args.get(k)
        if v is None:
            continue
        if k in ("price", "trigger_price", "target_price"):
            v = round(float(v), 2)
        elif k == "quantity":
            v = int(v)
        else:
            v = str(v).upper()
        out[k] = v
    return out


def approval_for(args):
    """The approved, unused broker.json record whose tool_input is exactly these args, today."""
    state_path = os.path.join(trader_dir(), "state", "broker.json")
    state = ticket.load_state(state_path)
    now = ticket.parse_now(None)
    today = ticket.to_eastern(now).date().isoformat()        # india-broker's day (same as ticket.py)
    want = _canon(args)
    recs = state.get("orders", [])
    for i, rec in enumerate(recs):
        if rec.get("status") != "approved" or ticket.rec_day(rec) != today:
            continue
        if rec.get("tool") != "stockgpt_place_order" or _canon(rec.get("tool_input") or {}) != want:
            continue
        later = [r for r in recs[i + 1:] if r.get("fingerprint") == rec.get("fingerprint")
                 and ticket.rec_day(r) == today]
        if later:            # placed, denied or failed since: the yes is used up
            continue
        if _key(rec) in _sent():
            continue         # this server already sent an order on this yes
        return rec, state_path
    return None, state_path


def _sent_path():
    return os.path.join(trader_dir(), "state", "stockgpt_sent.json")


def _key(rec):
    return "%s|%s" % (rec.get("fingerprint"), rec.get("at"))


def _sent():
    doc = ticket.read_json(_sent_path(), "sent log", required=False) or {}
    return {r.get("key") for r in doc.get("sent", [])}


def _mark_sent(rec, args, order):
    doc = ticket.read_json(_sent_path(), "sent log", required=False) or {"sent": []}
    doc.setdefault("sent", []).append({
        "key": _key(rec), "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "args": args, "order_id": order.get("id"), "order_status": order.get("status")})
    ticket.write_json(_sent_path(), doc)


# ---------------------------------------------------------------- tools

def t_market_status(_):
    return _request("GET", "/api/market/status", auth=False)


def t_quote(a):
    sym = ticket.stockgpt_symbol(a.get("symbol"))
    q = _request("GET", "/api/market/quote/" + urllib.parse.quote(sym), auth=False)
    keep = ("symbol", "ltp", "prev_close", "open", "high", "low", "change", "change_percent", "volume",
            "timestamp", "is_simulated", "price_unavailable", "stale", "tradable", "is_index")
    out = {k: q[k] for k in keep if k in q}
    if out.get("timestamp"):
        out["as_of_ist"] = datetime.datetime.fromtimestamp(int(out["timestamp"]), datetime.timezone(
            datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M IST")
    out["note"] = "Free Yahoo-based quote via StockGPT; it can lag. The paper engine fills at StockGPT's live price."
    return out


def t_account(_):
    p = _request("GET", "/api/portfolio")
    return p


def t_orders(a):
    limit = int(a.get("limit") or 50)
    rows = _request("GET", "/api/orders?limit=%d" % max(1, min(limit, 500)))
    st = (a.get("status") or "").upper()
    sym = ticket.stockgpt_symbol(a["symbol"]) if a.get("symbol") else None
    keep = ("id", "symbol", "order_type", "quantity", "executed_quantity", "price", "executed_price",
            "trigger_price", "target_price", "parent_order_id", "product_type", "category", "status",
            "variety", "sl_market", "tag", "rejection_reason", "charges", "timestamp", "updated_at")
    out = []
    for r in rows if isinstance(rows, list) else []:
        if st and str(r.get("status", "")).upper() != st:
            continue
        if sym and str(r.get("symbol", "")).upper() != sym:
            continue
        out.append({k: r.get(k) for k in keep if k in r})
    return {"orders": out, "count": len(out)}


def t_place(a):
    args = {k: a.get(k) for k in ("symbol", "order_type", "quantity", "product_type", "category", "price",
                                   "trigger_price", "target_price") if a.get(k) is not None}
    args["symbol"] = ticket.stockgpt_symbol(args.get("symbol"))
    mkt = _request("GET", "/api/market/status", auth=False)
    if not mkt.get("is_open"):
        # StockGPT would quietly turn this into an After-Market Order that fills at the next open:
        # a different trade from the one the user said yes to.
        raise ApiError("REFUSED, nothing sent: NSE is closed (%s, StockGPT says %s). StockGPT would turn this into "
                       "an after-market order that fills at the next open, which is not the trade you approved. "
                       "Place it during the session (09:15-15:30 IST) after a fresh risk check and yes."
                       % (mkt.get("ist_time"), mkt.get("status")))
    rec, state_path = approval_for(args)
    if rec is None:
        raise ApiError("REFUSED, nothing sent: there is no yes recorded today for exactly this order. "
                       "Run /india-risk, show the ticket (ticket.py show), get the user's typed yes and record it "
                       "(ticket.py approve --index N --reply \"...\"), then call this tool with exactly the "
                       "arguments ticket.py printed.")
    body = dict(args)
    body.setdefault("variety", "REGULAR")
    # Use up the yes BEFORE sending: if the call fails or times out, a retry needs a new check and a new yes.
    _mark_sent(rec, args, {})
    out = _request("POST", "/api/orders", body)
    order = out.get("order") or {}
    _mark_sent(rec, args, order)
    return {"status": out.get("status"), "message": out.get("message"), "order_id": order.get("id"),
            "order_status": order.get("status"), "variety": order.get("variety"),
            "executed_price": order.get("executed_price"), "executed_quantity": order.get("executed_quantity"),
            "charges": order.get("charges"), "approved_reply": rec.get("reply"),
            "next": "Record it: ticket.py result --index %s --status placed --broker-id %s%s"
                    % (rec.get("index"), order.get("id"),
                       (" --filled-qty %s --filled-price %s" % (order.get("executed_quantity"),
                                                                 order.get("executed_price")))
                       if order.get("status") == "COMPLETED" else "")}


def t_cancel(a):
    oid = int(a["order_id"])
    out = _request("POST", "/api/orders/%d/cancel" % oid, {})
    o = out.get("order") or {}
    return {"status": out.get("status"), "message": out.get("message"), "order_id": o.get("id"),
            "order_status": o.get("status"), "symbol": o.get("symbol"), "tag": o.get("tag")}


SYMBOL = {"type": "string", "description": "NSE symbol, e.g. RELIANCE (RELIANCE.NS also works)"}

TOOLS = [
    {"name": "stockgpt_market_status", "fn": t_market_status, "readOnly": True,
     "description": "Is NSE open right now? StockGPT's IST clock (09:15-15:30, Mon-Fri, NSE holidays). Read only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "stockgpt_quote", "fn": t_quote, "readOnly": True,
     "description": "Last price, previous close and day range for one NSE stock, from StockGPT. Read only.",
     "inputSchema": {"type": "object", "properties": {"symbol": SYMBOL}, "required": ["symbol"]}},
    {"name": "stockgpt_account", "fn": t_account, "readOnly": True,
     "description": "The StockGPT paper account: cash, open positions (MIS and CNC) and P&L. Read only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "stockgpt_orders", "fn": t_orders, "readOnly": True,
     "description": "StockGPT orders, newest first, incl. bracket legs (tag bracket-sl / bracket-target, "
                    "parent_order_id). Filter by status (PENDING, COMPLETED, CANCELLED, REJECTED) and symbol. Read only.",
     "inputSchema": {"type": "object", "properties": {
         "status": {"type": "string", "enum": ["PENDING", "COMPLETED", "CANCELLED", "REJECTED"]},
         "symbol": SYMBOL, "limit": {"type": "integer", "minimum": 1, "maximum": 500}}}},
    {"name": "stockgpt_place_order", "fn": t_place, "readOnly": False, "destructive": True,
     "description": "Places ONE paper order on StockGPT. Call it only with exactly the arguments ticket.py printed "
                    "after the user's typed yes was recorded; anything else is refused and nothing is sent. "
                    "A BUY with trigger_price (stop) and target_price is a bracket: StockGPT adds an SL-M stop leg "
                    "and a limit target leg after the entry fills (OCO). Paper money only.",
     "inputSchema": {"type": "object", "properties": {
         "symbol": SYMBOL,
         "order_type": {"type": "string", "enum": ["BUY", "SELL"]},
         "quantity": {"type": "integer", "minimum": 1},
         "product_type": {"type": "string", "enum": ["MIS", "CNC"]},
         "category": {"type": "string", "enum": ["MARKET", "LIMIT"]},
         "price": {"type": "number", "description": "limit price (LIMIT only)"},
         "trigger_price": {"type": "number", "description": "bracket stop-loss (BUY only)"},
         "target_price": {"type": "number", "description": "bracket take-profit (BUY only)"}},
         "required": ["symbol", "order_type", "quantity", "product_type", "category"]}},
    {"name": "stockgpt_cancel_order", "fn": t_cancel, "readOnly": False, "destructive": True,
     "description": "Cancels one PENDING StockGPT order by id (for example a bracket's stop-loss or take-profit "
                    "leg before flattening). Cancelling a stop removes your protection: only when the user asked.",
     "inputSchema": {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]}},
]
BY_NAME = {t["name"]: t for t in TOOLS}


# ---------------------------------------------------------------- MCP over stdio (JSON-RPC 2.0, one message a line)

def _send(msg):
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _tool_list():
    out = []
    for t in TOOLS:
        out.append({"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"],
                    "annotations": {"readOnlyHint": t["readOnly"], "destructiveHint": bool(t.get("destructive")),
                                    "openWorldHint": True}})
    return out


def handle(msg):
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "stockgpt", "version": VERSION},
                "instructions": "StockGPT paper broker (NSE). Orders only after india-risk PASS and the user's "
                                "recorded yes (india-broker ticket.py). Paper money only."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": _tool_list()}
    if method == "tools/call":
        t = BY_NAME.get(params.get("name"))
        if not t:
            raise KeyError("unknown tool %r" % params.get("name"))
        try:
            result = t["fn"](params.get("arguments") or {})
            return {"content": [{"type": "text", "text": json.dumps(result, indent=2, ensure_ascii=False)}],
                    "isError": False}
        except (ApiError, ticket.TicketError, ValueError, KeyError, TypeError) as e:
            return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    if mid is None:
        return None          # a notification (notifications/initialized, cancelled ...): no answer
    raise LookupError(method)


def main():
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            _send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        mid = msg.get("id")
        try:
            res = handle(msg)
            if mid is not None:
                _send({"jsonrpc": "2.0", "id": mid, "result": res})
        except LookupError as e:
            if mid is not None:
                _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: %s" % e}})
        except Exception as e:  # never let one bad call kill the server
            if mid is not None:
                _send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}})


if __name__ == "__main__":
    main()
