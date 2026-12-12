"""Extra patches for port.py, kept apart so the inserted code lives in plain files (snippets/)."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))


def snippet(name):
    with open(os.path.join(HERE, "snippets", name), encoding="utf-8") as fh:
        return fh.read()


def insert_before(src, anchor, text, name, rep):
    i = src.find(anchor)
    if i < 0:
        rep.append("  - no match: " + name)
        return src
    return src[:i] + text + src[i:]


def replace_once(src, old, new, name, rep):
    if old not in src:
        rep.append("  - no match: " + name)
        return src
    return src.replace(old, new, 1)


def ensure_import(src, line):
    if ("\n" + line + "\n") not in src:
        src = src.replace("\nimport json\n", "\nimport json\n" + line + "\n", 1)
    return src


def p_scanner_extra(src, rep):
    a = src.find('"""Chart Scanner')
    c = src.find("Setups, from closes only:", a)
    if a < 0 or c < 0:
        rep.append("  - no match: scanner docstring")
    else:
        src = src[:a] + snippet("scan_doc.txt") + src[c:]
    src = src.replace("Floors: --min-price 5 (last close), --min-volume 0.",
                      "Floors: --min-price 50 (last close), --min-volume 0.")
    src = src.replace("universe wants a folder\nwith nasdaqlisted.txt and otherlisted.txt; daily",
                      "universe wants a folder\nwith EQUITY_L.csv; daily")
    src = src.replace('{"TSLA": <v8 json>, ...}', '{"RELIANCE": <v8 json>, ...}')
    src = ensure_import(src, "import csv")
    src = ensure_import(src, "import io")
    src = insert_before(src, "\n\ndef read_symbols(a, offline_syms=None):", snippet("index_src.py"), "index src", rep)
    src = replace_once(src, "def read_symbols(a, offline_syms=None):\n    if a.symbols:",
                       "def read_symbols(a, offline_syms=None):\n    if getattr(a, \"index\", None):\n"
                       "        syms = index_symbols(a.index)\n    elif a.symbols:", "index read", rep)
    src = replace_once(src, '        g.add_argument("--symbols", help="comma-separated tickers instead of the universe")\n',
                       '        g.add_argument("--symbols", help="comma-separated tickers instead of the universe")\n'
                       '        g.add_argument("--index", help="only an NSE index: nifty50, nifty100, nifty200, nifty500, '
                       'niftymidcap150, niftybank")\n', "index flag", rep)
    return src


EXTRA = {"scan.py": [p_scanner_extra]}


CIRCUIT_CHECK = '''            if sym and side == "buy":
                cb, cw, _ci = band_check(sym, datetime.date.fromisoformat(str(today)[:10]), ref, stop, target)
                later.extend(cb)
                warns.extend(cw)
'''


def p_risk_extra(src, rep):
    src = ensure_import(src, "import math")
    src = ensure_import(src, "import time")
    src = insert_before(src, "\n\ndef money(", snippet("nse_official.py"), "risk nse official", rep)
    anchor = '"Re-plan with india-exit" % (what, _p(px), tk, sym, tk_basis))\n'
    i = src.find(anchor)
    if i < 0:
        rep.append("  - no match: circuit anchor")
    else:
        i += len(anchor)
        src = src[:i] + CIRCUIT_CHECK + src[i:]
    return src


def p_exit_extra(src, rep):
    src = ensure_import(src, "import math")
    src = insert_before(src, "\n\ndef money(", snippet("nse_official.py"), "exit nse official", rep)
    return src


EXTRA["check.py"] = [p_risk_extra]
EXTRA["exit.py"] = [p_exit_extra]


def p_entry_extra(src, rep):
    src = ensure_import(src, "import urllib.parse")
    src = insert_before(src, "\n\ndef cmd_check(a):", snippet("entry_cross.py"), "entry cross src", rep)
    old = '''    res = evaluate(chart, now, **opts)
    if a.write:
        write_json(a.write, entry_doc(res, now))
    if a.json:
        print(json.dumps(public(res), indent=2))
    else:
        for line in describe(res):
            print(line)
'''
    new = '''    res = evaluate(chart, now, **opts)
    cross_lines, cross = ([], {}) if getattr(a, "no_cross_check", False) else cross_check(
        res, now, live=not a.now and not a.offline)
    res["cross_check"] = cross
    if a.write:
        doc = entry_doc(res, now)
        doc["cross_check"] = cross
        write_json(a.write, doc)
    if a.json:
        print(json.dumps(public(res), indent=2))
    else:
        for line in describe(res):
            print(line)
        for line in cross_lines:
            print(line)
'''
    src = replace_once(src, old, new, "entry cross call", rep)
    src = replace_once(src, '''    p.add_argument("--json", action="store_true")
    p = sub.add_parser("watch", help="poll bar by bar until it triggers or expires")''',
                       '''    p.add_argument("--json", action="store_true")
    p.add_argument("--no-cross-check", action="store_true", help="skip the StockGPT and NSE price checks")
    p = sub.add_parser("watch", help="poll bar by bar until it triggers or expires")''', "cross flag", rep)
    return src


EXTRA["entry.py"] = [p_entry_extra]


CAL_PARSER = '''    p = sub.add_parser("calibrate", help="test whether the odds come true: walk-forward on past breakouts")
    p.add_argument("--symbols", help="comma-separated NSE symbols")
    p.add_argument("--index", help="every symbol of an index list india-scanner saved (nifty50, nifty200, ...)")
    p.add_argument("--until", default="15:10", help="the flat-by time (15:10)")
    p.add_argument("--target-r", type=float, default=2.0)
    p.add_argument("--or-minutes", type=int, default=15)
    p.add_argument("--replays", type=int, default=2000, help="replays per forecast (2,000)")
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--window", type=int, default=2)
    p.add_argument("--offline", metavar="FILE")
    p.add_argument("--now", help="pretend it is this time (IST)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--write", nargs="?", const="trader-in/calibration.json", metavar="PATH")
    a = ap.parse_args(argv)'''


def p_tm_extra(src, rep):
    src = insert_before(src, "\n\ndef main(argv=None):", snippet("calibrate_src.py"), "calibrate src", rep)
    src = replace_once(src, "    a = ap.parse_args(argv)", CAL_PARSER, "calibrate parser", rep)
    src = replace_once(src, '{"run": cmd_run, "chart": cmd_chart}[a.cmd](a)',
                       '{"run": cmd_run, "chart": cmd_chart, "calibrate": cmd_calibrate}[a.cmd](a)', "calibrate cmd", rep)
    return src


EXTRA["timemachine.py"] = [p_tm_extra]


STORED_CALL = '''    except NewsError as exc:
        errors.append("NSE announcements feed: %s" % exc)
    for t in sorted(watch):
        try:
            url = "%s/api/filings/%s?days=60" % (STOCKGPT_API, urllib.parse.quote(t, safe=""))
            items += parse_stored_filings(fetcher.get(url, "stockgpt-filings-%s.json" % t), t)
        except NewsError as exc:
            if "404" not in str(exc):    # 404: this StockGPT server does not store filings yet
                errors.append("StockGPT stored filings for %s: %s" % (t, exc))
    return items
'''


def p_news_extra(src, rep):
    src = insert_before(src, "\n\ndef collect(fetcher,", snippet("news_stored.py"), "news stored src", rep)
    src = replace_once(src, '''    except NewsError as exc:
        errors.append("NSE announcements feed: %s" % exc)
    return items
''', STORED_CALL, "news stored call", rep)
    src = src.replace("  - NSE's corporate announcements feed, matched by company name:",
                      "  - StockGPT's stored NSE filings (announcements, corporate actions, results\n"
                      "    notices, insider trades) for 60 days: STOCKGPT_API_URL/api/filings/RELIANCE\n"
                      "  - NSE's corporate announcements feed, matched by company name:")
    return src


def p_news_timeout(src, rep):
    return replace_once(src, '''        except urllib.error.URLError as exc:
            raise NewsError("could not reach %s: %s" % (url, exc.reason))
''', '''        except urllib.error.URLError as exc:
            raise NewsError("could not reach %s: %s" % (url, exc.reason))
        except (TimeoutError, OSError) as exc:      # a slow server (StockGPT waking up) is a failed source
            raise NewsError("no answer from %s: %s" % (url.split("/")[2], exc))
''', "news timeout", rep)


EXTRA["news.py"] = [p_news_extra, p_news_timeout]
