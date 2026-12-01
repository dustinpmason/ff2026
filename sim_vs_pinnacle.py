"""S3 on 70 games (2026-12-01): the simulator against PINNACLE's de-vigged closing price.

    python3 replay_closing.py <week> <odds folder> <out>   # each week, closing files per game
    python3 sim_grade.py <out>/shadow_2026_wk*.csv --out <out>/graded.csv
    python3 sim_vs_pinnacle.py <out>/graded.csv closing_2026_wk08-12.csv.gz

One line per player and stat (nearest even at Pinnacle). Prints Brier
scores, a blend, a logistic weight on the simulator's disagreement, and how
its side did where it disagrees by 5 points or more, by stat and by week.
Result on Weeks 8-12: it does not beat Pinnacle (SIM-BACKLOG, S3).
"""
import sys, warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from ff_props import norm_player
from calib_overs import lines
G = pd.read_csv(sys.argv[1]); G = G[G.result.isin(["over", "under"])].copy()
G["y"] = (G.result == "over").astype(float); G["nn"] = G.name.map(norm_player)
L = lines(pd.read_csv(sys.argv[2], dtype={"event_id": str}))
P = L[(L.book == "pinnacle") & (L.stat != "anytime_tds")][["week", "nn", "stat", "point", "p"]]
P = P.rename(columns={"point": "line", "p": "pin"}).drop_duplicates(["week", "nn", "stat", "line"])
J = G.merge(P, on=["week", "nn", "stat", "line"], how="inner")
J = J[J.over.between(0.001, 0.999)]
J["d"] = (J.pin - 0.5).abs(); J = J.sort_values("d").drop_duplicates(["week", "nn", "stat"])   # one line per player and stat, nearest even
print(f"lines matched to a Pinnacle two-sided close: {len(J):,} in {J.game_id.nunique()} games (one per player and stat)")
lg = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
def brier(p, y): return float(((p - y) ** 2).mean())
def cl_se(r, g):  # game-clustered standard error of a mean
    s = r.groupby(g).sum(); return float(np.sqrt((s ** 2).sum()) / len(r))
print(f"\nBRIER (lower is better):  Pinnacle {brier(J.pin, J.y):.4f}   simulator {brier(J.over, J.y):.4f}   "
      f"50/50 {brier(0.5 + 0 * J.y, J.y):.4f}")
dd = (J.over - J.y) ** 2 - (J.pin - J.y) ** 2
print(f"  simulator minus Pinnacle: {dd.mean():+.4f} (se {cl_se(dd, J.game_id):.4f})")
for w in (0.1, 0.2, 0.3):
    b = (1 - w) * J.pin + w * J.over; d2 = (b - J.y) ** 2 - (J.pin - J.y) ** 2
    print(f"  {int(w*100)}% simulator / {int(100-w*100)}% Pinnacle: {brier(b, J.y):.4f}  (vs Pinnacle {d2.mean():+.4f}, se {cl_se(d2, J.game_id):.4f})")
# logistic fit: does the simulator add anything once Pinnacle is known?
X = np.column_stack([np.ones(len(J)), lg(J.pin), lg(J.over) - lg(J.pin)]); y = J.y.values; b = np.zeros(3)
for _ in range(50):
    p = 1 / (1 + np.exp(-X @ b)); W = p * (1 - p); H = X.T @ (X * W[:, None]); b += np.linalg.solve(H, X.T @ (y - p))
se = np.sqrt(np.diag(np.linalg.inv(H)))
print(f"\nLOGISTIC FIT  y ~ logit(Pinnacle) + (logit(sim) - logit(Pinnacle)):  weight on the simulator's disagreement "
      f"{b[2]:+.3f} (se {se[2]:.3f}, naive; games not clustered)")
print("\nWHERE THEY DISAGREE (simulator minus Pinnacle on the OVER), all stats:")
J["gap"] = J.over - J.pin
for lo, hi, lab in ((-1, -0.10, "sim 10+ pts lower"), (-0.10, -0.05, "sim 5-10 lower"), (-0.05, 0.05, "within 5"),
                    (0.05, 0.10, "sim 5-10 higher"), (0.10, 1, "sim 10+ higher")):
    x = J[(J.gap >= lo) & (J.gap < hi)]
    if len(x) < 20: continue
    r = x.y - x.pin
    print(f"  {lab:18} n={len(x):5} games={x.game_id.nunique():2}  over hit {x.y.mean():.1%}  Pinnacle said {x.pin.mean():.1%}  "
          f"sim said {x.over.mean():.1%}  hit minus Pinnacle {r.mean():+.1%} (se {cl_se(r, x.game_id):.1%})")
print("\n...BY STAT, the simulator's side where it disagrees by 5+ points (bet its side at Pinnacle's fair):")
J["side_won"] = np.where(J.gap > 0, J.y, 1 - J.y); J["side_pin"] = np.where(J.gap > 0, J.pin, 1 - J.pin)
for s_, x in J[J.gap.abs() >= 0.05].groupby("stat"):
    if len(x) < 30: continue
    r = x.side_won - x.side_pin
    print(f"  {s_:16} n={len(x):4}  sim's side won {x.side_won.mean():.1%}  Pinnacle said {x.side_pin.mean():.1%}  "
          f"gap {r.mean():+.1%} (se {cl_se(r, x.game_id):.1%})")
x = J[J.gap.abs() >= 0.05]; r = x.side_won - x.side_pin
print(f"  {'ALL':16} n={len(x):4}  sim's side won {x.side_won.mean():.1%}  Pinnacle said {x.side_pin.mean():.1%}  "
      f"gap {r.mean():+.1%} (se {cl_se(r, x.game_id):.1%})")
for side, m in (("sim's side is the UNDER", x.gap < 0), ("sim's side is the OVER", x.gap > 0)):
    xx = x[m]; rr = xx.side_won - xx.side_pin
    print(f"  {side:24} n={len(xx):4}  won {xx.side_won.mean():.1%}  Pinnacle said {xx.side_pin.mean():.1%}  gap {rr.mean():+.1%} (se {cl_se(rr, xx.game_id):.1%})")
by_wk = x.assign(r=r).groupby("week").r.agg(["count", "mean"])
print("  by week:", {int(k): f"{v['mean']:+.1%} ({int(v['count'])})" for k, v in by_wk.iterrows()})
