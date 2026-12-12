

# ---------------------------------------------------------------- NSE indices

INDEX_FILES = {"nifty50": "ind_nifty50list.csv", "nifty100": "ind_nifty100list.csv",
               "nifty200": "ind_nifty200list.csv", "nifty500": "ind_nifty500list.csv",
               "niftymidcap150": "ind_niftymidcap150list.csv", "niftybank": "ind_niftybanklist.csv"}
INDEX_URL = "https://nsearchives.nseindia.com/content/indices/"


def index_symbols(name):
    """The index's current constituents from NSE's own file, cached for the day."""
    name = name.lower().replace(" ", "").replace("-", "").replace("_", "")
    if name not in INDEX_FILES:
        raise ScanError("unknown index %r: one of %s" % (name, ", ".join(sorted(INDEX_FILES))))
    path = os.path.join("trader-in", "index_%s.txt" % name)
    today = datetime.date.today().isoformat()
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if lines and lines[0] == "# " + today:
            return [l.split("|")[0] for l in lines[1:] if l.strip()]
    except OSError:
        pass
    try:
        text = http_get(INDEX_URL + INDEX_FILES[name], timeout=30)
    except Exception as e:
        raise ScanError("could not download NSE's %s list: %s" % (name, e))
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    pairs = [((r.get("Symbol") or "").strip().upper(), (r.get("Company Name") or "").strip()) for r in rows]
    pairs = [(s, n) for s, n in pairs if s]
    if not pairs:
        raise ScanError("NSE's %s file had no symbols" % name)
    os.makedirs("trader-in", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# " + today + "\n" + "\n".join("%s|%s" % p for p in pairs) + "\n")
    return [s for s, _ in pairs]
