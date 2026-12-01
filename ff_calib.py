"""B275. The over correction: a player OVER has come in less often than the
anchor's de-vigged price says, so its fair is shaded down and the matching
UNDER's is credited by the same amount.

The amounts live in `over_shade.json` (one number of points per market, plus
a default), so a weekly re-measure (`calib_overs.py`) changes data, not code.
Measured 2026-11-30 on 70 games: overs 47.0% against 49.5% fair. See that
file for the sample and the result.

HOW A SHADE IS APPLIED. `points` is the shift AT AN EVEN PRICE. It is scaled
by 4p(1-p), so a 50% leg moves the full amount, a 70% leg 84% of it and a 90%
leg 36% of it. The measured gap was concentrated near even (fair 47%-53%:
-3.4 points; outside 40%-60% it was within a point of zero), and a flat shift
would push a 95% rung to 92.5%, which nothing measured. The result is kept
inside (0.005, 0.995).

WHAT IS NOT SHADED. A touchdown YES leg (anytime TD measured fair: 32.0%
against 31.9% on 493 lines), first/last TD, any side other than OVER or UNDER,
and the game's own lines (moneyline, spread, total), which are not player
props. A market not named in the file takes `default_points`: the pooled
measurement, applied to stats it was not measured on individually.

`ff_boost.BoostLeg` applies it at construction and keeps the unshaded number
as `fair_raw`, so every chance to cash, EV and verdict downstream reads the
corrected figure and the raw one is still there to print beside it.
"""
from __future__ import annotations

import json
from pathlib import Path

SHADE_FILE = Path(__file__).with_name("over_shade.json")

# A switch for code that must see the anchor's number exactly as priced (the
# regression suite's older sections, which pin EVs computed before B275).
# Live use leaves it on. Turning it off is global; `describe()` then says
# OFF, and no leg carries a "raw" figure, so a run that did it does not read
# as corrected.
ENABLED = True

_cache: dict | None = None


def table() -> dict:
    """The shade table, read once from `over_shade.json`.

    A missing or unreadable file is an error, not a silent zero: a run that
    quietly lost its correction would read every over as it did before
    B275, which is the failure this exists to fix.
    """
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(SHADE_FILE.read_text())
        except FileNotFoundError:
            raise FileNotFoundError(
                f"{SHADE_FILE.name} is missing. It holds the over correction "
                f"(B275); commit it beside ff_calib.py.") from None
        if "default_points" not in _cache or "points" not in _cache:
            raise ValueError(f"{SHADE_FILE.name} needs 'default_points' and 'points'")
    return _cache


def reload() -> dict:
    """Read the file again (after a re-measure rewrote it)."""
    global _cache
    _cache = None
    return table()


def points_for(market: str) -> float:
    """The shade AT AN EVEN PRICE, in points, for a player market's OVER.

    0 for touchdown markets and the game's own lines.
    """
    t = table()
    m = str(market or "").strip().lower()
    if m in t.get("not_player_markets", ()):
        return 0.0
    if not m.startswith("player_"):
        return 0.0
    return float(t["points"].get(m, t["default_points"]))


def shade(market: str, side: str, p: float) -> float:
    """The signed shift to ADD to a leg's raw fair `p` (the fair of its own
    side). Negative for an OVER, positive for an UNDER, 0 otherwise or when
    the correction is switched off."""
    if not ENABLED:
        return 0.0
    s = str(side or "").strip().upper()
    if s not in ("OVER", "UNDER"):
        return 0.0
    pts = points_for(market)
    if pts == 0.0:
        return 0.0
    p = float(p)
    amt = pts / 100.0 * 4.0 * p * (1.0 - p)
    return -amt if s == "OVER" else amt


def corrected(market: str, side: str, p: float) -> float:
    """`p` plus its shade, kept inside (0.005, 0.995)."""
    q = float(p) + shade(market, side, p)
    return min(max(q, 0.005), 0.995)


def describe() -> str:
    """One line for a report: is the correction on, and from what."""
    if not ENABLED:
        return ("OVER CORRECTION OFF: fairs are the anchor's as priced. Live "
                "runs should have it on (ff_calib.ENABLED).")
    t = table()
    special = ", ".join(f"{k.replace('player_', '')} {v:g}"
                        for k, v in sorted(t["points"].items()) if v)
    return (f"OVER CORRECTION ON (measured {t.get('measured', '?')}): player "
            f"overs shaded {t['default_points']:g} points at an even price "
            f"({special}), unders credited the same, touchdown YES legs and "
            f"game lines untouched; scaled by 4p(1-p). Raw fair kept beside "
            f"each leg.")
