

# ---------------------------------------------------------------- calibration: do the odds come true?

def calibrate_symbol(text, sym, now_utc, until="15:10", target_r=2.0, or_minutes=15, replays=2000, seed=19,
                     window=2, min_pool=20):
    """Walk forward through the chart's full sessions. On each session where the opening-range breakout fired
    (entry = first close above the range, stop = range midpoint, target = target_r x risk), run the simulation
    from ONLY the sessions before it, then compare its odds with what that session really did."""
    result = chart_result(text, sym)
    _meta, bars, _dropped = parse_bars(result, now_utc)
    days = split_sessions(bars)
    sessions, _short = full_sessions(days, "9999-12-31")
    until_min = parse_clock(until, "--until")
    last = (until_min - OPEN_MIN) // 5 - 1
    n = or_minutes // 5
    rule = {"setup": "orb", "or_minutes": or_minutes, "stop_rule": "or_mid", "target_r": target_r}
    rows = []
    for j in range(min_pool, len(sessions)):
        d, D = sessions[j]
        trade = history_replay([(d, D)], rule, last)["trades"]
        if not trade:
            continue
        t = trade[0]
        k = next(i for i in range(n, last + 1) if D[i]["c"] > opening_range(D, n)[0])
        if k >= last:
            continue
        pool = build_pool(sessions[:j])
        mc = simulate(pool, t["entry"], t["stop"], t["target"], k, last, replays, seed, window)
        past = history_replay(sessions[:j], rule, last)
        hit = past["target"] + past["stop"]
        rows.append({"symbol": sym, "date": d, "entry_time": t["time"], "p_target": mc["p_target"],
                     "p_stop": mc["p_stop"], "p_neither": mc["p_neither"],
                     "base_target": (past["target"] / past["triggered"]) if past["triggered"] else None,
                     "base_share": (past["target"] / hit) if hit else None,
                     "lean": lean(dict(mc, r_at_target=target_r)), "outcome": t["outcome"], "R": t["R"]})
    return rows


def calibration_report(rows, target_r=2.0):
    """Plain lines: Brier scores against the simple base rate, a reliability table, and the verdicts' hit rate."""
    L = []
    if not rows:
        return ["No opening-range breakouts to test: the rule never fired after the first 20 sessions."]
    y = [1.0 if r["outcome"] == "target" else 0.0 for r in rows]
    p = [r["p_target"] for r in rows]
    base = [r["base_target"] if r["base_target"] is not None else sum(y) / len(y) for r in rows]
    brier = sum((a - b) ** 2 for a, b in zip(p, y)) / len(rows)
    brier0 = sum((a - b) ** 2 for a, b in zip(base, y)) / len(rows)
    ys = [1.0 if r["outcome"] == "stop" else 0.0 for r in rows]
    ps = [r["p_stop"] for r in rows]
    brier_s = sum((a - b) ** 2 for a, b in zip(ps, ys)) / len(rows)
    L.append("Tested %d breakouts on %d symbol(s), each forecast from earlier sessions only (walk-forward)."
             % (len(rows), len(set(r["symbol"] for r in rows))))
    L.append("What happened: target first %d, stop first %d, neither by the flat-by time %d."
             % (sum(y), sum(ys), len(rows) - sum(y) - sum(ys)))
    L.append("Average forecast: target first %.1f %%, stop first %.1f %%. Actual: %.1f %% and %.1f %%."
             % (100 * sum(p) / len(p), 100 * sum(ps) / len(ps), 100 * sum(y) / len(y), 100 * sum(ys) / len(ys)))
    skill = (1 - brier / brier0) * 100 if brier0 > 0 else 0.0
    L.append("Brier score, target first: %.3f for the time machine vs %.3f for the plain past hit rate "
             "(lower is better; skill %+.0f %%). Stop first: %.3f." % (brier, brier0, skill, brier_s))
    L.append("Reliability (forecast target-first odds vs how often it happened):")
    for lo, hi in ((0, .1), (.1, .2), (.2, .3), (.3, .45), (.45, 1.01)):
        sel = [(a, b) for a, b in zip(p, y) if lo <= a < hi]
        if sel:
            L.append("  forecast %2.0f-%2.0f %%: %3d trades, average forecast %4.1f %%, happened %4.1f %%"
                     % (100 * lo, min(100, 100 * hi), len(sel), 100 * sum(a for a, _ in sel) / len(sel),
                        100 * sum(b for _, b in sel) / len(sel)))
    stop_calls = [r for r in rows if r["lean"] and r["lean"][0] <= -COIN_FLIP]
    tgt_calls = [r for r in rows if r["lean"] and r["lean"][0] >= COIN_FLIP]
    flips = [r for r in rows if r["lean"] and abs(r["lean"][0]) < COIN_FLIP]
    for name, sel, good in (("toward the stop", stop_calls, "stop"), ("toward the target", tgt_calls, "target")):
        decided = [r for r in sel if r["outcome"] in ("target", "stop")]
        if decided:
            L.append("Verdicts %s: %d, of which %d hit a side; that side was right %d times (%.0f %%)."
                     % (name, len(sel), len(decided), sum(1 for r in decided if r["outcome"] == good),
                        100.0 * sum(1 for r in decided if r["outcome"] == good) / len(decided)))
        elif sel:
            L.append("Verdicts %s: %d, none hit a side by the flat-by time." % (name, len(sel)))
    if flips:
        L.append("Coin-flip verdicts: %d." % len(flips))
    avg_R = sum(r["R"] for r in rows) / len(rows)
    L.append("The rule itself on these days: average %+.2f R a trade (before charges)." % avg_R)
    if len(rows) < 100:
        L.append("Small sample (%d): with fewer than about 100 trades these numbers move a lot from one week to "
                 "the next. Test more symbols (--symbols) before trusting a skill score." % len(rows))
    L.append("Yahoo keeps 60 days of 5-minute bars, so this tests about the last 40 sessions per symbol. It "
             "measures this rule (opening-range breakout, midpoint stop, %gR target), not every plan." % target_r)
    return L


def cmd_calibrate(a):
    now = parse_now(a.now)
    syms = [s for s in re.split(r"[,\s]+", (a.symbols or "").upper()) if s]
    if a.index:
        path = os.path.join("trader-in", "index_%s.txt" % a.index.lower())
        try:
            with open(path, encoding="utf-8") as fh:
                syms += [l.split("|")[0] for l in fh.read().splitlines()[1:] if l.strip()]
        except OSError:
            raise TMError("no %s: run `scan.py daily --index %s` once first" % (path, a.index))
    if not syms:
        raise TMError("give --symbols RELIANCE,TCS,... or --index nifty50")
    rows, failed = [], []
    for i, sym in enumerate(syms):
        try:
            text = read_offline(a.offline, sym) if a.offline else fetch_chart(sym)
            got = calibrate_symbol(text, sym, now, a.until, a.target_r, a.or_minutes, a.replays, a.seed, a.window)
            rows += got
            print("  %-12s %2d breakouts tested" % (sym, len(got)), file=sys.stderr)
        except Exception as e:
            failed.append("%s (%s)" % (sym, e))
        if i + 1 < len(syms):
            _sleep(0.4)
    lines = calibration_report(rows, a.target_r)
    if failed:
        lines.append("Could not test: " + "; ".join(failed[:10]) + (" ..." if len(failed) > 10 else ""))
    if a.json:
        print(json.dumps({"rows": rows, "report": lines, "failed": failed}, indent=2, default=str))
    else:
        print("\n".join(lines))
    if a.write:
        _write(a.write, {"created_by": "india-timemachine calibrate", "rows": rows, "report": lines})
        print("Wrote %s." % a.write)
    return 0 if rows else 1
