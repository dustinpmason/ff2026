"""S26. The measurement behind ff_firsttd: re-run it from the saved closing
prices and say whether the constants still hold.

    python3 calib_firsttd.py                      # the committed sample
    python3 calib_firsttd.py more.csv.gz ...      # add weeks in the same format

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
  5. EV unboosted and the boost that breaks even, at DraftKings and BetMGM.
"""
from __future__ import annotations

import math
import sys

import numpy as np
import pandas as pd

import ff_firsttd as ft
import ff_props as fp

DATA = "firsttd_2026_wk08-12.csv.gz"
BOOKS = ("draftkings", "fanduel", "betmgm")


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
          f"(first TD: {dict(kinds.value_counts())})\n")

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


if __name__ == "__main__":
    main(sys.argv[1:] or [DATA])
