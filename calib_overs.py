"""B275 / B280. Do player overs hit as often as the de-vigged closing price says?

    python3 calib_overs.py closing_2026_wk*.csv.gz                  # measure every week on file
    python3 calib_overs.py <folder> --save closing_2026_wk13.csv.gz # flatten a new week, then measure
    python3 calib_overs.py closing_2026_wk*.csv.gz --log            # also grade the engine's own legs

THE WEEKLY RE-MEASURE (B280). Each Tuesday, pull the closing lines for the
week's finished games into a folder (REMEASURE-PROMPT.md), run the second
line above, commit the saved week file, and read the VERDICT block. Any
number of tables and folders can be given at once; rows that appear twice
(the same game, book, market, player, side and point) are kept once.
`--save` writes only the rows that came from FOLDERS, so the week file
holds that week and nothing already on file.

THE INPUT. `propline_get_odds_closing(sport_key="americanfootball_nfl",
event_id=<id>, markets="player_pass_yds,player_pass_attempts,
player_pass_completions,player_pass_tds,player_rush_yds,player_rush_attempts,
player_reception_yds,player_receptions,player_anytime_td",
bookmakers="pinnacle,draftkings,fanduel,betmgm")`, one call a finished game,
each saved to a file by the harness. Given a folder, they are flattened into
one table (`--save` keeps it, about 1.3 MB gzipped for 70 games).

WHAT IT PRINTS. Per book, one main line per player and stat (the one priced
nearest even): how often the OVER happened against what the Shin de-vigged
closing price said, by stat and by price band, with a game-clustered
standard error. Then soft-book prices set against Pinnacle's fair at the
same point, and the points per market that `over_shade.json` would hold.

It changes nothing. The VERDICT says KEEP unless the committed amount lies
more than two standard errors from what is now measured; only then does it
say CHANGE, with the number. A change is made by hand in `over_shade.json`,
with a BACKLOG line saying what moved and why, and both suites run.
Measured 2026-11-30 on 70 games: overs 47.0% against 49.5% fair.
"""
from __future__ import annotations

import glob, json, os, re, sys, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
import ff_sim_live as fl, ff_props
from ff_props import norm_player
from ff_data import load_weekly

_RUNG = re.compile(r"\s*(\d+(?:\.\d+)?)\+")
COLS = "event_id commence home away book market line_type player side point price closing_at".split()


def flatten(folder: str) -> pd.DataFrame:
    rows = []
    for f in sorted(glob.glob(os.path.join(folder, "*"))):
        try:
            e = fl.read_odds(f)
        except Exception as ex:                    # noqa: BLE001
            print(f"  skipped {os.path.basename(f)}: {ex}"); continue
        for b in e.get("bookmakers", ()):
            for m in b.get("markets", ()):
                if m.get("period"):
                    continue
                for o in m.get("outcomes", ()):
                    if o.get("price") is None:
                        continue
                    side = o["name"] if o["name"] in ("Over", "Under") else "Yes"
                    point = o.get("point")
                    if point is None and side == "Yes":
                        # A milestone ("2+ Passing Touchdowns") carries its
                        # threshold in the name, not in `point`. Kept as
                        # N - 0.5 so two rungs stay two rows (the 11/30
                        # table lost it: its milestone rows have no point).
                        mt = _RUNG.match(str(o["name"]))
                        if mt:
                            point = float(mt.group(1)) - 0.5
                    rows.append((str(e["id"]), e["commence_time"], e["home_team"], e["away_team"],
                                 b["key"], m["key"], m.get("line_type"),
                                 o.get("description") or o["name"], side, point,
                                 o["price"], o.get("closing_at")))
    return pd.DataFrame(rows, columns=COLS)


def lines(d: pd.DataFrame) -> pd.DataFrame:
    """One row per book, player, stat and point with a two-sided price, graded."""
    wk = load_weekly(sorted({pd.Timestamp(c).year for c in d.commence} | {2026}))
    wk = wk[wk.season == wk.season.max()].copy()
    wk["anytime_tds"] = wk[["rushing_tds", "receiving_tds"]].fillna(0).sum(axis=1)
    wk["nn"] = wk.player_display_name.map(norm_player)
    d = d.copy()
    d["stat"] = d.market.map(lambda m: fl.MARKETS.get(m, (None,))[0]); d = d[d.stat.notna()]
    td = d.market == "player_anytime_td"; d.loc[td, "point"] = d.loc[td, "point"].fillna(0.5)
    d["nn"] = d.player.map(norm_player)
    d["home_c"] = d.home.map(fl.TEAM_CODE); d["away_c"] = d.away.map(fl.TEAM_CODE)
    sched = wk.groupby(["week", "team", "opponent_team"]).size().reset_index()
    evw = {}
    for (eid, h, a, c), _ in d.groupby(["event_id", "home_c", "away_c", "commence"]):
        s = sched[(sched.team == h) & (sched.opponent_team == a)]
        if len(s):
            guess = (pd.Timestamp(c) - pd.Timestamp("2026-09-08T10:00Z")).days // 7 + 1
            evw[eid] = int(s.week.iloc[(s.week - guess).abs().argmin()])
    d["week"] = d.event_id.map(evw)
    key = {(r.week, r.team, r.nn): r for r in wk.itertuples()}
    two = d[d.side.isin(["Over", "Under"])].pivot_table(
        index=["event_id", "week", "home_c", "away_c", "book", "stat", "nn", "point"],
        columns="side", values="price", aggfunc="first").dropna().reset_index()
    out = []
    for r in two.itertuples():
        m = key.get((r.week, r.home_c, r.nn)) or key.get((r.week, r.away_c, r.nn))
        if m is None:
            continue
        v = getattr(m, r.stat); v = 0.0 if pd.isna(v) else float(v)
        if v == r.point:
            continue                                        # a push
        p, _, hold = ff_props.devig(r.Over, r.Under)
        out.append((r.event_id, r.week, r.book, r.stat, r.nn, r.point, p, hold, float(v > r.point), r.Over, r.Under))
    return pd.DataFrame(out, columns="event week book stat nn point p hold y over under".split())


def _gap(x):
    """(gap, game-clustered se, n) of over-hit minus fair; None under 20 lines."""
    if len(x) < 20:
        return None
    r = x.y - x.p
    g = r.groupby(x.event).sum()
    return float(r.mean()), float(np.sqrt((g ** 2).sum()) / len(x)), int(len(x))


def _rep(label, x):
    m = _gap(x)
    if m is None:
        return None
    print(f"  {label:34} n={m[2]:5} games={x.event.nunique():2}  over hit {x.y.mean():.1%}  "
          f"fair said {x.p.mean():.1%}  gap {m[0]:+.1%} (se {m[1]:.1%})")
    return m


VOLUME = ("carries", "attempts", "completions", "passing_tds")


def one_per_player(L: pd.DataFrame, book: str = "pinnacle") -> pd.DataFrame:
    """One main line per game, player and stat at `book`: the one nearest even."""
    B = L[(L.book == book) & (L.stat != "anytime_tds")]
    return (B.assign(dd=(B.p - 0.5).abs()).sort_values(["dd", "point"])
            .groupby(["event", "nn", "stat"]).head(1))


def verdict(current_pts: float, measured, *, k: float = 2.0) -> tuple[str, str]:
    """("KEEP" | "CHANGE" | "TOO FEW", why) for one committed amount.

    `measured` is `_gap`'s (gap, se, n). CHANGE only when the committed
    amount is more than `k` standard errors from what is measured: a week
    of noise must not move a number that 70 games set.
    """
    if measured is None:
        return "TOO FEW", "under 20 lines"
    gap, se, n = measured
    pts = -gap * 100.0
    if abs(pts - current_pts) > k * se * 100.0:
        return "CHANGE", (f"committed {current_pts:g}, measured {pts:.1f} "
                          f"(se {se * 100:.1f}, {n:,} lines): move it to {pts:.1f}")
    return "KEEP", (f"committed {current_pts:g}, measured {pts:.1f} "
                    f"(se {se * 100:.1f}, {n:,} lines): inside {k:g} se")


def under_edge(L: pd.DataFrame) -> dict | None:
    """B279. Soft-book UNDERS priced at or above Pinnacle's fair at the same
    point: how they did, flat, with a game-clustered se. One per player and
    stat (the best-priced book), so a line posted at three books counts once.
    """
    P = L[L.book == "pinnacle"].set_index(["event", "nn", "stat", "point"])[["p"]]
    S = L[(L.book != "pinnacle") & (L.stat != "anytime_tds")].join(
        P.rename(columns={"p": "p_pin"}), on=["event", "nn", "stat", "point"], how="inner")
    if S.empty:
        return None
    dec = lambda a: np.where(a > 0, 1 + a / 100.0, 1 + 100.0 / np.abs(a))
    S = S.assign(ev=(1 - S.p_pin) * dec(S.under) - 1)
    x = S[S.ev >= 0].sort_values("ev", ascending=False).drop_duplicates(["event", "nn", "stat"])
    if len(x) < 20:
        return None
    roi = (1 - x.y) * dec(x.under) - 1
    g = roi.groupby(x.event).sum()
    se = float(np.sqrt((g ** 2).sum()) / len(x))
    return {"n": int(len(x)), "games": int(x.event.nunique()), "won": float((1 - x.y).mean()),
            "fair": float((1 - x.p_pin).mean()), "roi": float(roi.mean()), "se": se}


def log_check() -> str:
    """The engine's own recommended legs (Dustin's log): did the CORRECTED
    fair come true? Only legs logged with `fair_raw` (from 2026-12-01) are
    read, so the corrected and raw numbers are both on record."""
    import ff_betlog as bl
    legs = [l for l in bl.recommended_legs() if l.get("result") in ("WIN", "LOSS")
            and l.get("fair_p") is not None and l.get("fair_raw") is not None]
    if not legs:
        return "  no graded recommended leg carries fair_raw yet (logged from 2026-12-01 on)"
    out = []
    for side in ("OVER", "UNDER", "YES"):
        x = [l for l in legs if l.get("side") == side]
        if not x:
            continue
        won = sum(l["result"] == "WIN" for l in x)
        out.append(f"  {side:5} n={len(x):3}  won {won / len(x):.1%}  corrected fair "
                   f"{sum(l['fair_p'] for l in x) / len(x):.1%}  raw "
                   f"{sum(l['fair_raw'] for l in x) / len(x):.1%}")
    return "\n".join(out) + ("\n  (a few dozen legs a week: read it as a running check, "
                             "not a measurement)")


def load(paths) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(every row, the rows that came from folders), duplicates kept once."""
    tables, fresh = [], []
    for src in paths:
        if os.path.isdir(src):
            t = flatten(src)
            fresh.append(t)
        else:
            t = pd.read_csv(src, dtype={"event_id": str})
        tables.append(t)
    if not tables:
        raise SystemExit("give at least one table or folder")
    key = ["event_id", "book", "market", "player", "side", "point"]
    d = pd.concat(tables, ignore_index=True).drop_duplicates(key)
    new = (pd.concat(fresh, ignore_index=True).drop_duplicates(key)
           if fresh else pd.DataFrame(columns=COLS))
    return d, new


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    save = None
    if "--save" in argv:
        save = argv[argv.index("--save") + 1]
        args = [a for a in args if a != save]
    d, new = load(args)
    if save:
        if new.empty:
            raise SystemExit("--save writes the rows from FOLDERS, and no folder was given")
        new.to_csv(save, index=False)
        print(f"saved {len(new):,} rows from {new.event_id.nunique()} games to {save}")
    L = lines(d)
    print(f"{L.event.nunique()} games, weeks {int(L.week.min())}-{int(L.week.max())}, "
          f"{len(L):,} graded two-sided lines")
    for book in ("pinnacle", "draftkings", "fanduel", "betmgm"):
        M = one_per_player(L, book)
        if M.empty:
            continue
        print(f"\n{book.upper()}: one main line per player and stat, Shin de-vig at the close")
        _rep("all", M)
        for s in sorted(M.stat.unique()):
            _rep("  " + s, M[M.stat == s])
        for lo, hi in ((0, .4), (.4, .47), (.47, .53), (.53, .6), (.6, 1.01)):
            _rep(f"  fair {lo:.2f}-{hi:.2f}", M[(M.p >= lo) & (M.p < hi)])
        _rep("anytime TD yes", L[(L.book == book) & (L.stat == "anytime_tds")])
    M = one_per_player(L)
    if M.empty:
        print("\nno Pinnacle lines: no verdict")
        return 0
    print("\nPINNACLE BY WEEK (is it holding, or was it one stretch?):")
    for w in sorted(M.week.dropna().unique()):
        _rep(f"  week {int(w)}", M[M.week == w])
    import ff_calib
    t = ff_calib.reload()
    vol_pts = {t["points"].get("player_" + k, t["default_points"]) for k in
               ("rush_attempts", "pass_attempts", "pass_completions", "pass_tds")}
    print("\nVERDICT on over_shade.json (KEEP unless the committed amount is more "
          "than 2 se from the measurement):")
    rows = [("default (every other player stat)", t["default_points"],
             _gap(M[~M.stat.isin(VOLUME)])),
            ("carries / attempts / completions / pass TDs",
             vol_pts.pop() if len(vol_pts) == 1 else float("nan"),
             _gap(M[M.stat.isin(VOLUME)])),
            ("anytime TD (committed 0)", 0.0,
             _gap(L[(L.book == "pinnacle") & (L.stat == "anytime_tds")]))]
    for label, cur, m in rows:
        call, why = verdict(cur, m)
        print(f"  {call:7} {label}: {why}")
    u = under_edge(L)
    print("\nB279, UNDERS PRICED AT OR ABOVE PINNACLE'S FAIR (unboosted, flat, one per player):")
    if u is None:
        print("  too few lines")
    else:
        z = u["roi"] / u["se"] if u["se"] else 0.0
        read = ("looks real: over 2 se" if z > 2 else "gone: at or below zero" if u["roi"] <= 0
                else "not proven: under 2 se")
        print(f"  n={u['n']} games={u['games']}  won {u['won']:.1%} against {u['fair']:.1%} fair  "
              f"flat return {u['roi']:+.1%} (se {u['se']:.1%}, {z:.1f} se)  -> {read}")
    if "--log" in argv:
        print("\nTHE ENGINE'S OWN RECOMMENDED LEGS (the bet log):")
        print(log_check())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
