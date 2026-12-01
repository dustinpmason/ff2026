"""B275. Do player overs hit as often as the de-vigged closing price says?

    python3 calib_overs.py closing_2026_wk08-12.csv.gz        # the committed table
    python3 calib_overs.py <folder of saved get_odds_closing responses> --save closing.csv.gz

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

It changes nothing. To change the correction, edit `over_shade.json` by hand
from this printout, say what moved and why in BACKLOG, and run the suites.
Measured 2026-11-30 on 70 games: overs 47.0% against 49.5% fair.
"""
from __future__ import annotations

import glob, json, os, sys, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
import ff_sim_live as fl, ff_props
from ff_props import norm_player
from ff_data import load_weekly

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
                    rows.append((str(e["id"]), e["commence_time"], e["home_team"], e["away_team"],
                                 b["key"], m["key"], m.get("line_type"),
                                 o.get("description") or o["name"], side, o.get("point"),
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


def _rep(label, x):
    if len(x) < 20:
        return None
    r = x.y - x.p; g = r.groupby(x.event).sum(); se = np.sqrt((g ** 2).sum()) / len(x)
    print(f"  {label:34} n={len(x):5} games={x.event.nunique():2}  over hit {x.y.mean():.1%}  "
          f"fair said {x.p.mean():.1%}  gap {r.mean():+.1%} (se {se:.1%})")
    return r.mean(), se


def main(argv):
    src = argv[1]
    d = flatten(src) if os.path.isdir(src) else pd.read_csv(src, dtype={"event_id": str})
    if "--save" in argv:
        d.to_csv(argv[argv.index("--save") + 1], index=False)
    L = lines(d)
    print(f"{L.event.nunique()} games, {len(L):,} graded two-sided lines")
    one = {}
    for book in ("pinnacle", "draftkings", "fanduel", "betmgm"):
        B = L[(L.book == book) & (L.stat != "anytime_tds")]
        if B.empty:
            continue
        M = B.assign(dd=(B.p - 0.5).abs()).sort_values("dd").groupby(["event", "nn", "stat"]).head(1)
        one[book] = M
        print(f"\n{book.upper()}: one main line per player and stat, Shin de-vig at the close")
        _rep("all", M)
        for s in sorted(M.stat.unique()):
            _rep("  " + s, M[M.stat == s])
        for lo, hi in ((0, .4), (.4, .47), (.47, .53), (.53, .6), (.6, 1.01)):
            _rep(f"  fair {lo:.2f}-{hi:.2f}", M[(M.p >= lo) & (M.p < hi)])
        _rep("anytime TD yes", L[(L.book == book) & (L.stat == "anytime_tds")])
    if "pinnacle" in one:
        M = one["pinnacle"]
        allg = _rep("\nPINNACLE, all stats (the default)", M)
        vol = M[M.stat.isin(["carries", "attempts", "completions", "passing_tds"])]
        volg = _rep("PINNACLE, carries/attempts/completions/pass TDs", vol)
        print("\nWHAT over_shade.json WOULD HOLD (points at an even price; the committed "
              "file is the decision, this is the evidence):")
        if allg:
            print(f"  default_points {-allg[0] * 100:.1f}   (measured gap {allg[0]:+.1%}, se {allg[1]:.1%})")
        if volg:
            print(f"  carries/attempts/completions/pass TDs {-volg[0] * 100:.1f}   (gap {volg[0]:+.1%}, se {volg[1]:.1%})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
