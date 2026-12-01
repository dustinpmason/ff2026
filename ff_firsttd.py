"""S26. First touchdown scorer, priced from the anytime-TD market.

WHY. Until now a First TD leg was priced by Shin-de-vigging ONE book's own
first-TD field (`ff_props.devig_field`). That field carries a 36% margin at
DraftKings (median, 71 games) and more at BetMGM, whose field is also short
(no D/ST, no "No Touchdown Scorer"), so its de-vig is refused. FanDuel and
Bet365 first-TD fields are not on PropLine at all. Pinnacle posts no first-TD
market, but it does post anytime TD two-sided at about a 5% hold, and that
price was measured fair (32.0% fair against 31.9% scored, 493 lines).

HOW. Each player's anytime chance p becomes a scoring rate
lambda = -ln(1 - p). Touchdowns arrive in the order of their rates, so

    P(player i scores the first TD) = lambda_i / Lambda * (1 - e^-Lambda)

where Lambda is the game's total rate: the listed players' rates plus the
share of first TDs that go to a defence or return team (DST_SHARE, from
2023-2026 play-by-play). 1 - e^-Lambda is the chance anyone scores at all.

Where Pinnacle has no line for a player, his anytime chance comes from the
soft books' YES prices, each mapped through a fit against Pinnacle on the
players both priced (SOFT_MAP), and the median taken.

MEASURED 2026-12-01 (`calib_firsttd.py`, data `firsttd_2026_wk08-12.csv.gz`,
71 games, Weeks 8-12, closing prices, players who played):
  * calibrated: 67.4 first TDs expected, 69 scored.
  * on the actual first scorer, the model's log loss beat DraftKings' own
    Shin-de-vigged field by 0.042 per game (se 0.022): at least as good, not
    proven better.
  * it agrees with DraftKings' de-vigged field in the range people bet
    (+300 to +2500): median ratio 1.04.
  * unboosted, first TD is a bad bet: mean EV -20% at DraftKings, -27% at
    BetMGM. The boost that breaks even is 28% (DraftKings, median) and 41%
    (BetMGM). Below that no first-TD leg is worth taking.
  * leaving players who did not play in the field cost 0.09 log loss per
    game, twice the gap to DraftKings. Inactive players MUST be excluded
    (`exclude=`): see `first_td_board`.

WHAT IT DOES NOT DO. It does not know who gets the ball first, which team
receives, or the script of the opening drive. An exponent above 1 on lambda
(favouring the busiest players) scored slightly better (gamma 1.2: 0.016 per
game, well inside the noise) and is left at 1, recorded as a watch item.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import ff_props as fp

# logit(fair) = a + b * logit(implied YES), per soft book, fitted on players
# who played and had a Pinnacle two-sided anytime line (520 player-games).
SOFT_MAP = {"draftkings": (-0.107, 1.015),
            "fanduel": (-0.100, 1.025),
            "betmgm": (-0.120, 1.038)}
DST_SHARE = 0.044      # first TDs scored by a defence / return, 995 games 2023-2026
GAMMA = 1.0
JUNK_BELOW = -1000     # a soft YES price shorter than this is a settled or broken row
CHECK_STATUS_AT = 0.20 # soft-only players at or above this anytime chance: 21% of
                       # those at 0.30+ did not play (Weeks 8-12), so say so

_NOT_PLAYERS = ("d/st", "dst", "defense", "no touchdown", "no td")


def _dec(a: float) -> float:
    a = float(a)
    return 1.0 + (a / 100.0 if a > 0 else 100.0 / -a)


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def _ilogit(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _is_player(name: str) -> bool:
    n = str(name).lower()
    return not any(t in n for t in _NOT_PLAYERS)


def fold_names(names) -> dict:
    """{norm_player key: canonical key} for one game's names, folding
    first-name variants of one player: "Cam Skattebo" and "Cameron
    Skattebo" (DraftKings and FanDuel, the same night) are one player, and
    counting him twice doubles his share of the first TD.

    Two keys fold when the surname matches and one first name begins the
    other (at least two letters). Brian and Bijan Robinson, Keon and Kevin
    Coleman, Travis and Trevor Etienne stay apart; a first-initial key would
    have merged all three, and the measurement script did exactly that
    before this existed.
    """
    keys = sorted({fp.norm_player(n) for n in names if str(n).strip()}, key=len, reverse=True)
    canon = {}
    for k in keys:
        first, _, last = k.partition(" ")
        hit = None
        for c in set(canon.values()):
            f2, _, l2 = c.partition(" ")
            if last and l2 == last and len(first) >= 2 and f2.startswith(first):
                hit = c
                break
        canon[k] = hit or k
    return canon


def first_td_fairs(anytime: dict, *, dst_share: float = DST_SHARE,
                   gamma: float = GAMMA) -> dict:
    """{name: P(first TD)} from {name: P(anytime TD)}, plus "_dst" (either
    defence or return team) and "_none" (no touchdown at all).

    `anytime` must hold only players who will play. The fairs of everyone
    shrink when a player who sits out is left in: it is the error this
    module measured as the largest.
    """
    if not anytime:
        raise ValueError("no anytime chances to work from")
    if not 0.0 <= dst_share < 1.0:
        raise ValueError(f"dst_share must be in [0, 1), got {dst_share!r}")
    lam = {}
    for k, p in anytime.items():
        p = float(p)
        if not 0.0 < p < 1.0:
            raise ValueError(f"{k}: anytime chance must be inside (0, 1), got {p!r}")
        lam[k] = -math.log(1.0 - min(p, 0.995))
    total = sum(lam.values()) / (1.0 - dst_share)
    anyone = 1.0 - math.exp(-total)
    w = {k: v ** gamma for k, v in lam.items()}
    ws = sum(w.values())
    out = {k: w[k] / ws * (1.0 - dst_share) * anyone for k in lam}
    out["_dst"] = dst_share * anyone
    out["_none"] = 1.0 - anyone
    return out


def anytime_fairs(odds_response, *, exclude=(), skip_books=()) -> dict:
    """{norm name: (display name, P(anytime), source)} for one game.

    Pinnacle's two-sided line, Shin-de-vigged, where it has one; otherwise
    the median of the soft books' YES prices mapped through SOFT_MAP.
    `exclude` drops players (any spelling `norm_player` folds together).
    `skip_books` leaves soft books out of the median: pass the book you are
    betting so a soft-only player's chance does not come from its own price.
    """
    from ff_news import read_saved
    game = read_saved(odds_response)
    skip = {str(b).lower() for b in skip_books}
    flat = [r for r in fp.flatten_odds(game, market="player_anytime_td")
            if r.get("player") and _is_player(r["player"])]
    fold = fold_names([r["player"] for r in flat] + list(exclude))
    drop = {fold[fp.norm_player(x)] for x in exclude if str(x).strip()}
    pin, soft, names = {}, {}, {}
    for r in flat:
        name = r["player"]
        k = fold[fp.norm_player(name)]
        if k in drop:
            continue
        if len(name) > len(names.get(k, "")):
            names[k] = name
        if r["book"] == "pinnacle":
            if r.get("over") is not None and r.get("under") is not None \
                    and r.get("line") in (None, 0.5):
                pin[k] = fp.devig(r["over"], r["under"], method="shin")[0]
        elif r["book"] in SOFT_MAP and r["book"] not in skip and r.get("over") is not None:
            if float(r["over"]) < JUNK_BELOW:
                continue
            a, b = SOFT_MAP[r["book"]]
            q = 1.0 / _dec(r["over"])
            soft.setdefault(k, []).append(_ilogit(a + b * _logit(q)))
    out = {}
    for k, name in names.items():
        if k in pin:
            out[k] = (name, float(pin[k]), "pinnacle")
        elif soft.get(k):
            v = sorted(soft[k])
            n = len(v)
            med = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
            out[k] = (name, float(med), f"soft median of {n}")
    return out


@dataclass
class FirstTDRow:
    player: str
    key: str
    fair: float                   # model P(first TD)
    anytime: float                # the anytime chance it rests on
    source: str                   # "pinnacle" or "soft median of N"
    prices: dict = field(default_factory=dict)       # book -> American, first TD
    field_fair: float | None = None                  # DraftKings' own Shin field
    flags: tuple = ()

    def ev(self, book: str, boost_pct: float = 0.0, odds: float | None = None) -> float:
        """EV per $1 at `book`'s price (or `odds`) under a profit boost."""
        price = odds if odds is not None else self.prices.get(book)
        if price is None:
            raise ValueError(f"{self.player}: no first-TD price at {book}; pass odds=")
        d = _dec(price)
        return self.fair * (d - 1.0) * (1.0 + boost_pct) - (1.0 - self.fair)

    def break_even_boost(self, book: str, odds: float | None = None) -> float:
        price = odds if odds is not None else self.prices.get(book)
        d = _dec(price)
        return (1.0 / self.fair - 1.0) / (d - 1.0) - 1.0


@dataclass
class FirstTDBoard:
    event_id: str
    rows: list
    dst: float
    none: float
    total_rate: float
    excluded: tuple
    notes: list

    def get(self, player: str) -> FirstTDRow:
        k = fp.norm_player(player)
        for r in self.rows:
            if r.key == k:
                return r
        for r in self.rows:                       # "Cam Roe" finds "Cameron Roe"
            f = fold_names([k, r.key])
            if f[k] == f[r.key]:
                return r
        raise KeyError(f"{player!r} is not on this board (excluded, or no anytime price)")


def first_td_board(odds_response, *, exclude=(), skip_books=(),
                   dst_share: float = DST_SHARE, gamma: float = GAMMA) -> FirstTDBoard:
    """Every listed player's first-TD fair for one game, beside each book's
    first-TD price and DraftKings' own de-vigged field.

    Pull ONE response with both markets:
      propline_get_odds(..., markets="player_anytime_td,player_1st_td",
                        bookmakers="pinnacle,draftkings,fanduel,betmgm")

    `exclude`: every player ruled OUT or inactive. Not optional in spirit:
    one sitting player left in shrinks everyone else. Players with no
    Pinnacle line and a soft anytime chance of 20% or more are flagged
    CHECK STATUS, because a fifth of those did not play.
    """
    from ff_news import read_saved
    game = read_saved(odds_response)
    any_ = anytime_fairs(game, exclude=exclude, skip_books=skip_books)
    if not any_:
        raise ValueError("no anytime-TD prices in this response: pull "
                         "markets=\"player_anytime_td,player_1st_td\"")
    fair = first_td_fairs({k: v[1] for k, v in any_.items()},
                          dst_share=dst_share, gamma=gamma)
    prices = {}
    for bk in ("draftkings", "fanduel", "betmgm", "bovada"):
        try:
            prices[bk] = fp.field_from_odds(game, market="player_1st_td", book=bk)
        except Exception:
            continue
    fold = fold_names(list(any_) + [k for v in prices.values() for k in v])
    alias = {}
    for k in any_:
        alias[fold[k]] = k
    prices = {b: {alias.get(fold[k], k): p for k, p in v.items()} for b, v in prices.items()}
    field_fair, notes = {}, []
    if "draftkings" in prices:
        try:
            field_fair = fp.devig_field(prices["draftkings"], market="player_1st_td",
                                        method="shin")["fair"]
        except Exception as e:
            notes.append(f"DraftKings field not de-vigged: {str(e)[:120]}")
    rows = []
    for k, (name, p, src) in any_.items():
        flags = []
        if src != "pinnacle" and p >= CHECK_STATUS_AT:
            flags.append("CHECK STATUS: no Pinnacle line")
        f_dk = field_fair.get(k)
        if f_dk:
            ratio = fair[k] / f_dk
            if not 0.67 <= ratio <= 1.5:
                flags.append(f"DK field {f_dk:.1%}: off by x{ratio:.2f}")
        rows.append(FirstTDRow(player=name, key=k, fair=fair[k], anytime=p, source=src,
                               prices={b: v[k] for b, v in prices.items() if k in v},
                               field_fair=f_dk, flags=tuple(flags)))
    rows.sort(key=lambda r: -r.fair)
    lam = sum(-math.log(1.0 - min(v[1], 0.995)) for v in any_.values()) / (1.0 - dst_share)
    return FirstTDBoard(event_id=str(game.get("id", "")), rows=rows, dst=fair["_dst"],
                        none=fair["_none"], total_rate=lam,
                        excluded=tuple(exclude), notes=notes)


def first_td_report(board: FirstTDBoard, *, book: str | None = None,
                    boost_pct: float = 0.0, odds: dict | None = None,
                    top: int = 20, min_fair: float = 0.03) -> str:
    """The board as text: fair, 1 in N, what it rests on, DraftKings' field,
    each book's price and, with `book`, EV per $1 at the boost and the boost
    that breaks even. `odds` = {player: American} for a book PropLine does
    not carry (Bet365, FanDuel): read off the app.
    """
    odds = {fp.norm_player(k): v for k, v in (odds or {}).items()}
    head = [f"FIRST TD SCORER — from the anytime market (S26). Total TD rate "
            f"{board.total_rate:.2f}; D/ST or return first {board.dst:.1%}; "
            f"no TD {board.none:.1%}."]
    if board.excluded:
        head.append("Excluded as not playing: " + ", ".join(board.excluded))
    else:
        head.append("Excluded as not playing: NONE GIVEN — check the inactives; "
                    "a sitting player left in shrinks every number below.")
    if book:
        head.append(f"EV per $1 at {book} with a {boost_pct:.0%} profit boost. "
                    f"Unboosted, first TD loses about 20-27% (measured).")
    head += board.notes
    lines = ["  player                     fair   1 in N  rests on            DK field  "
             "DK     MGM    " + ("  EV    b/e boost" if book else "") + "  flags"]
    for r in board.rows:
        if r.fair < min_fair or len(lines) > top:
            continue
        dk = r.prices.get("draftkings"); mg = r.prices.get("betmgm")
        s = (f"  {r.player[:26]:26s} {r.fair:5.1%}  {1 / r.fair:6.1f}  "
             f"{r.source + ' ' + format(r.anytime, '.0%'):18s}  "
             f"{(format(r.field_fair, '.1%') if r.field_fair else '-'):>7s}  "
             f"{(format(dk, '+.0f') if dk else '-'):>5s}  {(format(mg, '+.0f') if mg else '-'):>5s}")
        if book:
            price = odds.get(r.key, r.prices.get(book))
            if price is None:
                s += "      -        -"
            else:
                s += f"  {r.ev(book, boost_pct, price):+5.0%}  {r.break_even_boost(book, price):7.0%}"
        if r.flags:
            s += "  " + "; ".join(r.flags)
        lines.append(s)
    return "\n".join(head + lines)


def first_td_leg(board: FirstTDBoard, player: str, *, book: str,
                 odds: float | None = None, event_id: str | None = None):
    """A `ff_boost.BoostLeg` for one first-TD bet, its fair from this model.

    The fair is NOT the book's own field, so the leg is not circular, and it
    is marked "firsttd-model" so the log can tell these legs apart.
    """
    import ff_boost
    r = board.get(player)
    price = odds if odds is not None else r.prices.get(book)
    if price is None:
        raise ValueError(f"{r.player}: no first-TD price at {book} on PropLine; "
                         f"read it off the app and pass odds=")
    src = "pinnacle anytime" if r.source == "pinnacle" else "soft anytime"
    return ff_boost.BoostLeg(event_id=str(event_id or board.event_id), book=book,
                             market="player_1st_td", player=r.player, side="YES",
                             odds=float(price), fair_prob=float(r.fair),
                             fair_source=f"firsttd-model ({src})",
                             devig_method="shin")
