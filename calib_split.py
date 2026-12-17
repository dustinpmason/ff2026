"""Calibration split on the bet log's RECOMMENDED slips and legs.

Test fixed before the numbers were looked at (2026-12-15 thread, restated here):
  * a group is FLAGGED only if its gap (actual minus predicted) is more than
    2 standard errors from zero, with standard errors clustered by game;
  * a group with fewer than 10 distinct games (clusters) is TOO FEW GAMES,
    whatever its gap;
  * "before" = logged before 2026-12-01 00:00 UTC, "after" = on or after
    (the over correction went into the engine on 12/1).
Nothing here changes a file.
"""
import warnings, sys, os, math, collections; warnings.filterwarnings("ignore")
sys.path.insert(0, os.getcwd())   # run from the repo folder, after the bet log is loaded
import ff_betlog as bl, ff_calib
CUT = "2026-12-01T00:00"
MIN_CL = 10
def cl_stats(rows):
    """rows: (cluster, actual, predicted). gap = mean(actual - predicted); cluster-robust se."""
    n = len(rows)
    if not n: return None
    tot = collections.defaultdict(lambda: [0.0, 0])
    for c, y, p in rows:
        tot[c][0] += y - p; tot[c][1] += 1
    gap = sum(v[0] for v in tot.values()) / n
    C = len(tot)
    if C > 1:
        ss = sum((v[0] - v[1] * gap) ** 2 for v in tot.values())
        se = math.sqrt(C / (C - 1) * ss) / n
    else: se = float("nan")
    return dict(n=n, C=C, act=sum(y for _, y, _ in rows), pred=sum(p for _, _, p in rows), gap=gap, se=se)
def read(s):
    if s is None: return "none"
    if s["C"] < MIN_CL: return "TOO FEW GAMES"
    z = s["gap"] / s["se"] if s["se"] else 0.0
    return f"FLAG ({z:+.1f} se)" if abs(z) > 2 else f"inside 2 se ({z:+.1f})"
def line(label, s, unit="slips"):
    if s is None: print(f"  {label:34s} none"); return
    print(f"  {label:34s} n={s['n']:4.0f} games={s['C']:3d}  actual {s['act']:6.1f}  predicted {s['pred']:6.1f}  "
          f"gap {100*s['gap']:+5.1f} pts (se {100*s['se']:.1f})  -> {read(s)}")
# ---------------------------------------------------------------- slips
recs = bl.slip_recs()
uf = {}
def find(a):
    while uf.setdefault(a, a) != a:
        uf[a] = uf[uf[a]]; a = uf[a]
    return a
def union(a, b): uf[find(a)] = find(b)
S = []; skipped = collections.Counter()
for r in recs:
    legs = r["legs"]
    if not legs: skipped["no legs"] += 1; continue
    res = [l.get("result") for l in legs]
    if any(x is None for x in res): skipped["not fully graded"] += 1; continue
    if any(x not in ("WIN", "LOSS") for x in res): skipped["void or push leg"] += 1; continue
    if r.get("p_cash") is None: skipped["no chance to cash recorded"] += 1; continue
    evs = sorted({bl._leg_event(r, l) for l in legs})
    for e in evs[1:]: union(evs[0], e)
    find(evs[0])
    ident = (bl.norm_book(r.get("book")), frozenset(bl._leg_identity(bl._leg_event(r, l), r.get("book"), l) for l in legs))
    S.append(dict(id=r["id"], when=r["logged_at"], after=r["logged_at"] >= CUT, n=len(legs), ev0=evs[0], evs=evs,
                  y=float(all(x == "WIN" for x in res)), p=float(r["p_cash"]), call=(r.get("call") or "none").split()[0],
                  ident=ident, placed=bool(r.get("placed")), raw=any(l.get("fair_raw") is not None for l in legs),
                  sides=collections.Counter(bl._side_key(l.get("side")) for l in legs)))
for s in S: s["cl"] = find(s["ev0"])
print(f"RECOMMENDED SLIPS: {len(recs)} logged; {len(S)} fully graded with a chance to cash; left out: {dict(skipped)}")
print(f"  distinct games touched: {len({e for s in S for e in s['evs']})}; clusters after joining cross-game slips: {len({s['cl'] for s in S})}")
print(f"  after 12/1: {sum(s['after'] for s in S)} slips, {sum(s['after'] and s['raw'] for s in S)} of them carry a raw fair (the correction was applied)")
def rows(sel): return [(s["cl"], s["y"], s["p"]) for s in sel]
last = {}
for s in sorted(S, key=lambda s: s["when"]): last[s["ident"]] = s
D = list(last.values())
for name, pool in (("EVERY LOGGED SLIP RECORD", S), ("ONE PER DISTINCT SLIP (same book and legs counted once, latest record)", D)):
    print(f"\n{name}")
    line("all", cl_stats(rows(pool)))
    for lab, f in (("before 12/1", lambda s: not s["after"]), ("after 12/1", lambda s: s["after"])):
        sub = [s for s in pool if f(s)]
        line(lab, cl_stats(rows(sub)))
        for k, g in (("1 leg", lambda s: s["n"] == 1), ("2 legs", lambda s: s["n"] == 2), ("3+ legs", lambda s: s["n"] >= 3)):
            line(f"   {lab}, {k}", cl_stats(rows([s for s in sub if g(s)])))
    print("  by leg count, both periods:")
    for k, g in (("1 leg", lambda s: s["n"] == 1), ("2 legs", lambda s: s["n"] == 2), ("3+ legs", lambda s: s["n"] >= 3)):
        line(f"   {k}", cl_stats(rows([s for s in pool if g(s)])))
    print("  by call:")
    for c in ("Use", "Marginal", "Skip", "none"):
        for lab, f in (("before", lambda s: not s["after"]), ("after", lambda s: s["after"])):
            sub = [s for s in pool if s["call"] == c and f(s)]
            if sub: line(f"   {c}, {lab}", cl_stats(rows(sub)))
    print("  by whether the slip holds an over:")
    for lab, f in (("before", lambda s: not s["after"]), ("after", lambda s: s["after"])):
        line(f"   has a player over, {lab}", cl_stats(rows([s for s in pool if s["sides"].get("OVER") and f(s)])))
        line(f"   no player over, {lab}", cl_stats(rows([s for s in pool if not s["sides"].get("OVER") and f(s)])))
# ---------------------------------------------------------------- legs
first = {}
for r in sorted(recs, key=lambda r: r["logged_at"]):
    for l in r["legs"]:
        ev = bl._leg_event(r, l); k = bl._leg_identity(ev, r.get("book"), l)
        cur = first.get(k)
        if cur is None:
            cur = first[k] = dict(ev=ev, when=r["logged_at"], side=bl._side_key(l.get("side")), market=str(l.get("market")),
                                  player=k[2], src=bl._source_key(l.get("fair_source")), fair=None, raw=None, res=None)
        if cur["fair"] is None and bl._num(l.get("fair_p")) is not None:
            cur["fair"] = bl._num(l.get("fair_p")); cur["raw"] = bl._num(l.get("fair_raw"))
        if cur["res"] is None and l.get("result") in ("WIN", "LOSS"): cur["res"] = l["result"]
L = [v for v in first.values() if v["res"] and v["fair"] is not None]
print(f"\nRECOMMENDED LEGS: {len(first)} distinct; {len(L)} graded with a fair")
def shade(v):  # what the committed correction would make of a fair logged before it existed
    try: return ff_calib.corrected(v["market"], v["side"], v["fair"])
    except Exception: return v["fair"]
def groups(sel, which):
    g = collections.defaultdict(list)
    for v in sel:
        pr = v["fair"] if which == "logged" else (v["raw"] if which == "raw" and v["raw"] is not None else shade(v) if which == "shaded" else v["fair"])
        g[(v["ev"], v["player"], v["market"], v["side"])].append((1.0 if v["res"] == "WIN" else 0.0, pr))
    return [(k[0], sum(a for a, _ in o) / len(o), sum(p for _, p in o) / len(o)) for k, o in g.items()]
GAME = {"h2h", "spreads", "totals", "alternate_spreads", "alternate_totals", "team_totals"}
for srcname, srcf in (("ALL FAIR SOURCES", lambda v: True), ("PINNACLE-ANCHORED ONLY", lambda v: v["src"] == "pinnacle")):
    print(f"\n{srcname}: one per game / player / market / side (rungs and books of one bet averaged)")
    for side in ("OVER", "UNDER", "YES"):
        for mk, mf in (("player props", lambda v: v["market"] not in GAME), ("game lines", lambda v: v["market"] in GAME)):
            b = [v for v in L if srcf(v) and mf(v) and v["side"] == side and v["when"] < CUT]
            a = [v for v in L if srcf(v) and mf(v) and v["side"] == side and v["when"] >= CUT]
            if not b and not a: continue
            print(f"  {side} {mk}")
            if b:
                line("   before 12/1, fair as logged", cl_stats(groups(b, "logged")), "groups")
                line("   before, committed shade applied", cl_stats(groups(b, "shaded")), "groups")
            if a:
                line("   after 12/1, corrected fair", cl_stats(groups(a, "logged")), "groups")
                line("   after 12/1, raw fair", cl_stats(groups(a, "raw")), "groups")
