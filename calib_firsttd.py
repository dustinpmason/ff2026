"""S26. The measurement behind ff_firsttd: re-run it from the saved closing
prices and say whether the constants still hold.

    python3 calib_firsttd.py                      # the committed sample
    python3 calib_firsttd.py firsttd_2026_wk*.csv.gz   # every week on file

    # B282: turn a week of saved closing responses into a week table
    python3 calib_firsttd.py --build wk13 --save firsttd_2026_wk13.csv.gz

Data: `firsttd_2026_wk08-12.csv.gz`, 71 games of Weeks 8-12, 2026. One row
per closing price (Pinnacle anytime TD two-sided; DraftKings, FanDuel and
BetMGM anytime YES; DraftKings and BetMGM first TD), with whether the player
played, scored, and scored first (nflverse play-by-play and snap counts).

It prints:
  1. the soft-book map refitted (compare with ff_firsttd.SOFT_MAP);
  2. anytime calibration on players who played;
  3. first-TD calibration (expected vs scored) and log loss on the actual
     first scorer: this model against DraftKings' own Shin-de-vigged field;
  4. the exponent and D/ST share around the committed values, and the cost
     of leaving players who did not play in the field;
  5. EV unboosted and the boost that breaks even, at DraftKings and BetMGM;
  6. a VERDICT: KEEP, or WATCH naming what moved. It never edits a constant.

`--build FOLDER` (B282) reads every saved closing response in FOLDER (the
weekly re-measure's pull, which carries player_anytime_td and player_1st_td),
finds each game's result in nflverse play-by-play and snap counts, and with
`--save` writes one week table in the committed format. A game whose play-by-
play has no "END GAME" yet, or no snap counts, is left out and named.
"""
from __future__ import annotations

import math
import os
import sys
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import ff_firsttd as ft
import ff_props as fp

DATA = "firsttd_2026_wk08-12.csv.gz"
BOOKS = ("draftkings", "fanduel", "betmgm")
COLUMNS = ["game_id", "event", "home", "away", "kick", "book", "market", "player", "side",
           "price", "played", "scored", "first", "first_kind", "first_scorer"]
_PBP_COLS = ["game_id", "game_date", "week", "season_type", "home_team", "away_team",
             "posteam", "touchdown", "td_team", "td_player_id", "td_player_name",
             "return_touchdown", "game_seconds_remaining", "play_id", "desc"]


def _price_rows(game: dict) -> list:
    """The prices one saved response holds, as rows of the week table:
    Pinnacle anytime two-sided at 0.5, every other book's anytime and first
    TD as YES. A priceless outcome is skipped."""
    out = []
    for b in game.get("bookmakers", []):
        for m in b.get("markets", []):
            if m.get("key") not in ("player_1st_td", "player_anytime_td"):
                continue
            for o in m.get("outcomes", []):
                if o.get("price") is None:
                    continue
                if b["key"] == "pinnacle" and m["key"] == "player_anytime_td":
                    if o.get("point") not in (0.5, None):
                        continue
                    player, side = o.get("description"), str(o.get("name")).upper()
                else:
                    player, side = o.get("name"), "YES"
                out.append({"event": str(game.get("id")), "home": game.get("home_team"),
                            "away": game.get("away_team"), "kick": game.get("commence_time"),
                            "book": b["key"], "market": m["key"][7:], "player": player,
                            "side": side, "price": float(o["price"])})
    return out


def first_scorers(pbp: pd.DataFrame) -> dict:
    """{game_id: (kind, td_player_id, td_player_name)} for every finished
    game: kind "player", "dst" (a defence or return team) or "none". The
    first touchdown is the earliest by clock, then by play order."""
    out = {}
    for gid, g in pbp.groupby("game_id"):
        if not (g["desc"] == "END GAME").any():
            continue
        t = g[(g.touchdown == 1) & g.td_team.notna()].sort_values(
            ["game_seconds_remaining", "play_id"], ascending=[False, True])
        if t.empty:
            out[gid] = ("none", None, None)
            continue
        r = t.iloc[0]
        dst = r.return_touchdown == 1 or r.td_team != r.posteam
        out[gid] = ("dst" if dst else "player", r.td_player_id, r.td_player_name)
    return out


def build(folder, *, season: int = 2026, pbp=None, snaps=None, roster=None):
    """(week table, notes) from a folder of saved closing responses.

    `pbp`, `snaps`, `roster` default to nflverse via ff_data; the test suite
    hands in its own. Only regular-season games that are finished and have
    snap counts are kept; every game left out is named in `notes`.
    """
    from ff_news import read_saved
    from ff_sim_live import label_code
    if pbp is None or snaps is None or roster is None:
        import ff_data
        pbp = ff_data.load_pbp([season], columns=_PBP_COLS) if pbp is None else pbp
        snaps = ff_data.load_snaps([season]) if snaps is None else snaps
        roster = ff_data.load_roster(season) if roster is None else roster
    if "season_type" in pbp:
        pbp = pbp[pbp.season_type == "REG"]
    sched = pbp.drop_duplicates("game_id")[["game_id", "game_date", "home_team", "away_team"]]
    firsts = first_scorers(pbp)
    names = dict(zip(roster.gsis_id, roster.full_name))
    sn = snaps[(snaps.offense_snaps.fillna(0) + snaps.st_snaps.fillna(0)) > 0]
    td = pbp[(pbp.touchdown == 1) & pbp.td_player_id.notna()]
    rows, notes = [], []
    for f in sorted(os.listdir(folder)):
        path = os.path.join(folder, f)
        try:
            game = read_saved(path)
        except Exception as e:
            notes.append(f"skipped {f}: not a saved response ({str(e)[:60]})")
            continue
        pr = _price_rows(game)
        label = f"{game.get('away_team')} @ {game.get('home_team')}"
        if not pr:
            notes.append(f"skipped {label}: no anytime or first-TD prices in {f}")
            continue
        h, a = label_code(str(game.get("home_team"))), label_code(str(game.get("away_team")))
        kick = datetime.fromisoformat(str(game["commence_time"]).replace("Z", "+00:00")).date()
        c = sched[(sched.home_team == h) & (sched.away_team == a)]
        c = c[[abs(datetime.fromisoformat(str(d)[:10]).date() - kick) <= timedelta(days=1)
               for d in c.game_date]]
        if len(c) != 1:
            notes.append(f"skipped {label}: not in this season's play-by-play yet")
            continue
        gid = c.game_id.iloc[0]
        if gid not in firsts:
            notes.append(f"skipped {label}: play-by-play not final (no END GAME) yet")
            continue
        gs = sn[sn.game_id == gid]
        if len(gs) < 20:
            notes.append(f"skipped {label}: no snap counts for {gid} yet")
            continue
        kind, fid, fname = firsts[gid]
        tg = td[td.game_id == gid]
        scorer_names = [names.get(i, n) for i, n in zip(tg.td_player_id, tg.td_player_name)]
        first_name = names.get(fid, fname) if kind == "player" else None
        fold = ft.fold_names([r["player"] for r in pr] + gs.player.tolist() + scorer_names
                             + ([first_name] if first_name else []))
        K = lambda n: fold[fp.norm_player(n)]
        played = {K(n) for n in gs.player}
        scored = {K(n) for n in scorer_names}
        first = {K(first_name)} if first_name else set()
        for r in pr:
            k = K(r["player"])
            rows.append({**r, "game_id": gid, "played": k in played, "scored": k in scored,
                         "first": k in first, "first_kind": kind,
                         "first_scorer": first_name if kind == "player" else
                         ("D/ST" if kind == "dst" else "none")})
    out = pd.DataFrame(rows, columns=COLUMNS)
    return out, notes


def _dec(a):
    return 1.0 + (a / 100.0 if a > 0 else 100.0 / -a)


def load(paths):
    o = pd.concat([pd.read_csv(p) for p in paths], ignore_index=True)
    o = o.drop_duplicates(["game_id", "book", "market", "player", "side"])
    o = o[~((o.book != "pinnacle") & (o.price < ft.JUNK_BELOW))].copy()
    # one key per player per game, first-name variants folded the way the
    # engine folds them (ff_firsttd.fold_names)
    o["k"] = ""
    for gid, g in o.groupby("game_id"):
        fold = ft.fold_names(g.player)
        o.loc[g.index, "k"] = [fold[fp.norm_player(n)] for n in g.player]
    o["q"] = 1.0 / o.price.map(_dec)
    return o


def players(o, soft_map):
    """One row per (game, player): anytime fair, source, outcome flags."""
    pin = (o[o.book == "pinnacle"]
           .pivot_table(index=["game_id", "k"], columns="side", values="price", aggfunc="first")
           .dropna())
    pin["p_pin"] = [fp.devig(a, b, method="shin")[0] for a, b in zip(pin.OVER, pin.UNDER)]
    s = o[(o.market == "anytime_td") & o.book.isin(BOOKS)].copy()
    s["f"] = [ft._ilogit(soft_map[b][0] + soft_map[b][1] * ft._logit(q))
              for b, q in zip(s.book, s.q)]
    soft = s.groupby(["game_id", "k"]).f.median().rename("p_soft")
    qs = s.pivot_table(index=["game_id", "k"], columns="book", values="q", aggfunc="first").add_prefix("q_")
    fl = o.groupby(["game_id", "k"])[["played", "scored", "first"]].max()
    P = pd.concat([pin.p_pin, soft, qs], axis=1).join(fl).reset_index()
    P = P[P.k.map(ft._is_player)]
    P["p"] = P.p_pin.fillna(P.p_soft)
    P["src"] = np.where(P.p_pin.notna(), "pin", "soft")
    return P[P.p.notna()]


def fit_soft(P):
    out = {}
    x0 = P[P.played & P.p_pin.notna()]
    for b in BOOKS:
        x = x0[x0["q_" + b].notna()]
        A = np.vstack([np.ones(len(x)), np.log(x["q_" + b] / (1 - x["q_" + b]))]).T
        out[b] = tuple(np.linalg.lstsq(A, np.log(x.p_pin / (1 - x.p_pin)), rcond=None)[0])
    return out, len(x0)


def model(P, *, gamma=ft.GAMMA, dst=ft.DST_SHARE, played_only=True):
    rows = []
    for gid, g in P.groupby("game_id"):
        g = g[g.played] if played_only else g
        f = ft.first_td_fairs(dict(zip(g.k, g.p)), dst_share=dst, gamma=gamma)
        rows.append(g.assign(m=g.k.map(f), dst=f["_dst"]))
    return pd.concat(rows)


def dk_field(o):
    out = []
    for gid, g in o[(o.book == "draftkings") & (o.market == "1st_td")].groupby("game_id"):
        try:
            r = fp.devig_field(dict(zip(g.player, g.price)), market="player_1st_td", method="shin")
        except Exception:
            continue
        key = dict(zip(g.player.map(fp.norm_player), g.k))
        for name, p in r["fair"].items():
            out.append((gid, key.get(fp.norm_player(name), fp.norm_player(name)), p))
    return pd.DataFrame(out, columns=["game_id", "k", "dk_shin"]).drop_duplicates(["game_id", "k"])


def winner_loss(M, kinds, col="m"):
    """-log P(actual first scorer) per game; D/ST firsts score the D/ST share."""
    w = M[M["first"]].set_index("game_id")[col]
    out = []
    for gid, kind in kinds.items():
        if kind == "player" and gid in w.index:
            out.append(-math.log(w[gid]))
        elif kind == "dst" and col == "m":
            out.append(-math.log(M[M.game_id == gid].dst.iloc[0] / 2))
    return np.array(out)


def main(paths):
    o = load(paths)
    kinds = o.groupby("game_id").first_kind.first()
    print(f"{o.game_id.nunique()} games, {len(o)} prices "
          f"(first TD: { {k: int(v) for k, v in kinds.value_counts().items()} })\n")

    P = players(o, ft.SOFT_MAP)
    fit, n = fit_soft(P)
    print(f"1. SOFT MAP refitted on {n} Pinnacle-priced players who played")
    for b in BOOKS:
        print(f"   {b:10s} a={fit[b][0]:+.3f} b={fit[b][1]:.3f}   committed "
              f"a={ft.SOFT_MAP[b][0]:+.3f} b={ft.SOFT_MAP[b][1]:.3f}")

    pl = P[P.played]
    print("\n2. ANYTIME, players who played: fair vs scored")
    for s, x in pl.groupby("src"):
        print(f"   {s:5s} n={len(x):5d}  fair {x.p.mean():.3f}  scored {x.scored.mean():.3f}")

    M = model(P)
    dk = dk_field(o)
    M = M.merge(dk, on=["game_id", "k"], how="left")
    print("\n3. FIRST TD")
    print(f"   expected first TDs by listed players {M.m.sum():.1f}, scored {int(M['first'].sum())}")
    both = M[M["first"] & M.dk_shin.notna()]
    d = -np.log(both.m) + np.log(both.dk_shin)
    print(f"   log loss on the first scorer, model minus DraftKings field: "
          f"{d.mean():+.4f} per game (se {d.std() / math.sqrt(len(d)):.4f}, n {len(d)}); "
          f"negative = model better")
    X = M[M.dk_shin.notna()].merge(
        o[(o.book == "draftkings") & (o.market == "1st_td")][["game_id", "k", "price"]]
        .drop_duplicates(["game_id", "k"]), on=["game_id", "k"])
    X = X[X.price.between(300, 2500)]
    print(f"   +300 to +2500 at DraftKings: model / DK field median {(X.m / X.dk_shin).median():.3f} (n {len(X)})")

    print("\n4. SENSITIVITY (mean log loss on the first scorer; lower is better)")
    for gm in (0.9, 1.0, 1.1, 1.2, 1.3):
        print(f"   gamma {gm:.1f}: {winner_loss(model(P, gamma=gm), kinds).mean():.4f}"
              + ("   <- committed" if gm == ft.GAMMA else ""))
    for ds in (0.02, ft.DST_SHARE, 0.07):
        print(f"   D/ST share {ds:.3f}: {winner_loss(model(P, dst=ds), kinds).mean():.4f}")
    print(f"   players who did not play LEFT IN: "
          f"{winner_loss(model(P, played_only=False), kinds).mean():.4f}")

    print("\n5. EV at the closing price, +300 to +2500 (players who played)")
    for b in ("draftkings", "betmgm"):
        pr = (o[(o.book == b) & (o.market == "1st_td")][["game_id", "k", "price"]]
              .drop_duplicates(["game_id", "k"]))
        Y = M.merge(pr, on=["game_id", "k"])
        Y = Y[Y.price.between(300, 2500)]
        dd = Y.price.map(_dec)
        ev = Y.m * dd - 1
        be = (1 / Y.m - 1) / (dd - 1) - 1
        ret = np.where(Y["first"], dd - 1, -1)
        print(f"   {b:10s} n {len(Y)}: model EV {ev.mean():+.1%}, actual {ret.mean():+.1%}; "
              f"boost to break even median {be.median():.0%} (IQR {be.quantile(.25):.0%}-{be.quantile(.75):.0%})")

    print("\n   BY WEEK: games, first TDs expected / scored, log loss vs DraftKings field")
    M["wk"] = M.game_id.str[5:7]
    for wk, x in M.groupby("wk"):
        bx = x[x["first"] & x.dk_shin.notna()]
        dx = (-np.log(bx.m) + np.log(bx.dk_shin)).mean() if len(bx) else float("nan")
        print(f"   week {wk}: {x.game_id.nunique():2d} games, {x.m.sum():5.1f} / {int(x['first'].sum()):2d}, {dx:+.3f}")

    print("\n6. VERDICT (nothing is changed here; Dustin decides)")
    for line in verdict(M, d, fit, kinds, P):
        print("   " + line)


def verdict(M, d, fit, kinds, P, *, k=2.0, gamma_grid=True):
    """KEEP, or WATCH with what moved. Thresholds: k standard errors, or a
    point of fair at an anytime price of +233 for the soft map."""
    out = []
    E, S = M.m.sum(), int(M["first"].sum())
    z = (S - E) / math.sqrt(E) if E > 0 else 0.0
    out.append(("KEEP" if abs(z) <= k else "WATCH")
               + f"  calibration: {E:.1f} expected, {S} scored ({z:+.1f} se)"
               + ("" if abs(z) <= k else
                  " — the model's first-TD chances run " + ("high" if S < E else "low")))
    se = d.std() / math.sqrt(len(d)) if len(d) > 1 else float("inf")
    worse = d.mean() > k * se
    out.append(("WATCH" if worse else "KEEP")
               + f"  against DraftKings' field: {d.mean():+.4f} per game (se {se:.4f})"
               + (" — the book's own field is predicting better" if worse else ""))
    q = 0.30
    for b in BOOKS:
        old = ft._ilogit(ft.SOFT_MAP[b][0] + ft.SOFT_MAP[b][1] * ft._logit(q))
        new = ft._ilogit(fit[b][0] + fit[b][1] * ft._logit(q))
        moved = abs(new - old) > 0.01
        out.append(("WATCH" if moved else "KEEP")
                   + f"  soft map {b}: a +233 YES reads {new:.1%} refitted, {old:.1%} committed"
                   + (" — refit SOFT_MAP" if moved else ""))
    if not gamma_grid:
        return out
    g = {gm: winner_loss(model(P, gamma=gm), kinds).mean() for gm in (1.0, 1.1, 1.2, 1.3)}
    best = min(g, key=g.get)
    out.append(f"NOTE  exponent: best on the grid {best:.1f} "
               f"(by {g[ft.GAMMA] - g[best]:.3f} per game over the committed {ft.GAMMA:.1f}); "
               f"a watch item, not a verdict, until the sample is several times larger")
    return out


def build_main(argv):
    folder = argv[argv.index("--build") + 1]
    save = argv[argv.index("--save") + 1] if "--save" in argv else None
    t, notes = build(folder)
    for n in notes:
        print(n)
    games = t.drop_duplicates("game_id")
    print(f"{len(t)} prices from {len(games)} games: " + " ".join(sorted(games.game_id)))
    kinds = {k: int(v) for k, v in games.first_kind.value_counts().items()}
    print(f"first TD: {kinds} | first scorer matched to a priced player in "
          f"{int(t[t['first']].game_id.nunique())} of {kinds.get('player', 0)}")
    if save:
        if t.empty:
            print(f"NOT SAVED: no game was ready")
            return
        t.to_csv(save, index=False, compression="gzip")
        print(f"saved {save}")


if __name__ == "__main__":
    if "--build" in sys.argv:
        build_main(sys.argv[1:])
    else:
        main([a for a in sys.argv[1:]] or [DATA])
