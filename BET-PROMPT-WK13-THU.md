# Thursday night — Chiefs @ Rams, whatever boosts Dustin holds

Two blocks, pasted into the SAME new project thread.

| When (ET) | Paste | Why then |
|---|---|---|
| **Thu 12/3, 2:15pm to 6:00pm** | MAIN, with the boost cards' screenshots attached | Inside six hours of the 8:15pm kickoff, so Pinnacle fairs can count as verified |
| **Thu 12/3, 6:50pm to 7:45pm** | RE-CHECK | Inactives post about 6:45pm |

This is the first prompt written after the 2026-12-01 build. The engine now
corrects player overs itself, prices game lines itself, and makes the call
Use or Skip. Nothing in this prompt shades a number by hand.

---

# MAIN — paste Thursday between 2:15pm and 6:00pm ET

Chiefs @ Rams, kickoff Thu 12/3 8:15pm ET, PropLine event 893830. Bottom
line first, then the reasoning. Soft anchors do not stop the run; they
decide the tier.

## The boosts

Dustin attaches a screenshot of each boost card. **Read every card and
print one table before anything else**, so he can correct a misread:

| # | Book | Item | Max stake | Minimum price (total; per leg) | Bet types allowed (straight? fewest legs?) | Expires |
|---|---|---|---|---|---|---|

Name each item by book and size (B70 for a Bet365 70%, F30 for a FanDuel
30%, M100 for a BetMGM 100% token, MR for a bet reset, and so on). If a card
does not say something, write "not shown" and do not guess. Then ask, in one
message, and keep working: has he received anything else, and has he placed
anything on this game already?

Which step each item goes to:

| The card says | Step |
|---|---|
| a profit or odds boost that takes a STRAIGHT bet | 3 (game lines) and 4 (player props); a parlay on it is Skip |
| a boost that takes only a same-game parlay or parlay | 5, at the FEWEST legs it allows |
| a bonus bet (profit only, stake not returned) | 6 |
| a stake-back / bet reset / safety net token | 6 |
| a first-TD token | 6 |
| a Bet365 Gravy Train boost | 3 and 4; it is placed today whatever the call, to keep the chain |

Bet365 is not on PropLine: for a Bet365 item the deliverable is the price
each bet needs, with DraftKings' price as the stand-in, and Dustin reads the
real price off the slip and sends it back. One boost per bet at each book.
**Dustin sets every stake himself:** show the EV at the maximum stake and
do not recommend a stake.

## What the engine does now (2026-12-01) — do not redo any of it by hand

- **Over correction (B275).** Every player OVER leg's fair is shaded at
  construction (2.5 points at an even price, 5 for carries, pass attempts,
  completions and passing TDs) and the UNDER credited the same. Measured on
  70 games: overs came in 47.0% against 49.5% priced. `leg.fair_prob` is the
  corrected number, `leg.fair_raw` the anchor's. Print `ff_calib.describe()`
  once at the top. Show win % as the corrected figure with the raw one in
  brackets (`leg.fair_text`). **No hand haircut.** To price the same leg at
  a second book, copy it with `dataclasses.replace(leg, book=..., odds=...)`;
  building a new leg from `leg.fair_prob` shades it twice.
- **Game lines (B276).** `ff_boost.game_lines` / `game_lines_report`.
- **The call (B277).** Use or Skip, from `ff_boost.slip_call`. There is no
  Marginal. A parlay carries the fewest legs its boost allows.
- **Bonus bets in the log (B278).** `log_bet(..., bonus_bet=True)`.

## Dustin's rule: no UNDER on any starter

Unchanged and settled. A player is a starter if ANY of these holds: a
quarterback with a posted line; QB1, RB1, TE1 or WR1 to WR3 on FantasyPros'
depth chart (codes KC and LAR); 50% or more of offensive snaps over his last
three games with a snap; 50% or more in his last game. Apply it to every pool
before anything is built, report how many legs it removed per book, and name
every under that reaches a slip with the reason it is allowed. It does not
remove the under on the GAME total; mark that row "game total, not a player".

**Nothing is a bet recommendation until Dustin says he placed it.** Do not
call `log_bet` unless he does. Log every bet you show with `log_slip_rec`.

## Step 0 — setup

1. Re-clone. Print the commit hash and `DATA AS OF`, passing the connector's
   `current_week`.
2. `python3 test_regression.py`, last three lines. Expected: `2015 checks
   run, 2015 passed, 0 failed`, `ALL PASS`. A lower count means a file is
   missing from the commit: say so and stop.
3. `python3 -c "import ff_calib; print(ff_calib.describe())"`. It must start
   `OVER CORRECTION ON`. If it does not, or `over_shade.json` is missing,
   say so and stop.
4. Pull the bet log with `bl.load_drive_search(...)`, print
   `bl.drive_pull_report(r)`, then `record_pull` and `status()`.
5. Do not patch anything; paste every traceback in full and move on. Build
   `aliases` and `meta` first. A pull has a 15-minute working life: re-pull
   before each step that builds verdicts or prices. Pass the SAME `quotes`
   list object to every call made from one pull.
6. **If you cannot run the engine at all, stop and tell Dustin why in your
   first reply, word for word, before doing anything by hand.**

## Step 1 — the clock, injuries, weather

```python
h = ff_boost.hours_to_kickoff(event["commence_time"])
print(round(h, 1), ff_boost.anchor_drift(h).describe())
```

Read that line out. `anchor_coverage`: if the EV feed anchors nothing on
Pinnacle while Pinnacle has two-sided lines, say so and de-vig Pinnacle's own
prices from the same pull (Shin). Start every `fair_source` with the anchor's
name.

Injuries from PropLine's feed AND the web, each with source and date:
Wednesday's and Thursday's practice reports and final designations for both
teams, both starting quarterbacks, and every player you shortlist. Inactives
are due about 6:45pm; say they are not out yet. SoFi Stadium has a roof: say
so and skip the weather. Each shortlisted player's CURRENT team.

## Step 1b — the news sweep for this game

1. ONE call, saved by the harness: `propline_get_injuries(sport_key="football_nfl")`.
2. ONE call, saved by the harness:
   `propline_get_event_movement(sport_key="americanfootball_nfl",
   event_id=893830, markets="player_pass_yds,player_pass_attempts,player_pass_completions,player_pass_tds,player_rush_yds,player_rush_attempts,player_reception_yds,player_receptions",
   bookmakers="draftkings,fanduel,betmgm")`. Do not pass "since".
3. Write `flags_tonight.json` starting from `{"flags": []}`. Add an entry for
   anything step 1 found that the injury report does not carry:
   `{"player", "team", "position", "kind", "source", "at"}`, kind one of OUT,
   DOUBTFUL, QUESTIONABLE, BACK, NEW_QB, NOTE, and "at" the time it was
   published WITH its zone (`2026-12-03 14:10-05:00`).
4. `python3 ff_news.py --week 13 --no-save --injuries <injuries file> --flags flags_tonight.json <movement file>`.
   If it prints STOPPED, fix the entry it names or delete it, and run again.
5. Paste section 0, every "! FLAGGED OUT, YET" line, section 1b and the
   player names in section 2, as printed.

NEWS (a player in section 0) is a lead, not a verdict. HOT (a line in
section 2) goes on that player's OVER rows; overs on such lines came in
43.6% against 50.8% priced (287 lines). **A HOT over does not go on a slip
when another leg within 2 points of win % is available.**

## Step 2 — the pools, the snap check, the leg tables

One pool per book that Dustin holds an item at (FanDuel, BetMGM, DraftKings;
DraftKings is also the stand-in for Bet365), each from its own prices: main
lines both sides, rungs (`ladder_margin` → `ladder_cross_check` →
`ladder_fair` → `rung_legs(..., market=..., meta=meta, aliases=ALIASES,
tiers=...)`, once per market, no `odds=`), and anytime-TD YES legs where an
anchor has a two-sided price (Pinnacle posts it as Over/Under 0.5; join on
the player). A TD leg inherits the player's veto. Mark every rung above 1.25
times the main line "LONG RUNG" and keep it off slips.

```python
st = ff_props.snap_trends(snaps, roster, wk, {x["player"] for x in quotes},
                          aliases=ALIASES)
print(ff_props.snap_summary(st))
```

Pass `snap=st.get(player)` into every `boost_verdict`.

Paste three leg tables **in the reply**, straight after the bottom line,
sorted by win % (the CORRECTED fair, raw in brackets): player overs (up to
25), player unders under Dustin's rule, anytime TD scorers. Columns: player
and team; the leg; main line or rung; price at each book; **win % (raw)**
with "1 in N"; what the fair rests on; VERIFIED; verdict; snap flag; NEWS
and HOT; "X of N games" this season with his last four results (a fact from
the game log, not a lean). If Dustin holds a first-TD item, add a fourth,
first TD scorer, from the anytime market (S26; PROJECT-INSTRUCTIONS "First TD
scorer"). ONE call, saved by the harness:
`propline_get_odds(sport_key="americanfootball_nfl", event_id=893830,
markets="player_anytime_td,player_1st_td", bookmakers="pinnacle,draftkings,fanduel,betmgm")`.
Then `board = ff_firsttd.first_td_board("<saved file>", exclude=[<every OUT or
DOUBTFUL player from step 1b>])` and paste `ff_firsttd.first_td_report(board)`
as printed: every player at 3% or better, DraftKings' own field beside each,
none VERIFIED. Name any CHECK STATUS or "DK field" row and what you found.

## Step 3 — straight-bet boosts: the game's own lines

ONE call, saved by the harness:
`propline_get_odds(sport_key="americanfootball_nfl", event_id=893830,
markets="h2h,spreads,totals", bookmakers="pinnacle,draftkings,fanduel,betmgm")`.
Then, for each straight-bet item:

```python
rows = ff_boost.game_lines("<saved file>", book="<the item's book, or draftkings for Bet365>",
                           boost_pct=<boost>, stake=<max stake>, minimum=<the boost's minimum>)
print(ff_boost.game_lines_report(rows, top=12, stand_in=<True for Bet365>))
```

Paste each report. Name the **most likely** row and the **best value** row
(the report gives both), each with win %, price, EV at the maximum stake and,
for Bet365, the price it needs. A boosted game line is positive at nearly any
price, so the choice is how often it should win; leave it to Dustin.

## Step 4 — straight-bet boosts: player props

```python
rows = ff_boost.usable_legs(pool, boost_pct=<boost>, hours=h, floor=<minimum>,
                            stake=<max stake>, snaps=st)
print(ff_boost.usable_report(rows, top=8, boost_label="<item>"))
```

After Dustin's rule, non-VETO, nobody questionable or doubtful (a player
prop is voided if he does not play, and a void loses the boost). Then one
table per item, the best of steps 3 and 4 together: the bet, win % (raw),
VERIFIED or "game line", NEWS/HOT, price, needed price for Bet365, EV at
the maximum stake, what would void it. Most likely first, best value beside
it. Where a prop and a game line are within $0.50, take the game line. Put
two straight-bet items on different markets so one result does not decide
both, and say what the same-market pairing would have added.

## Step 5 — parlay-only boosts, at the fewest legs allowed

For each: `legs_per_slip` = the FEWEST legs the card allows.

```python
c = ff_boost.enumerate_candidates(<pool>, meta, boost_pct=<boost>,
        mode="single-game", event_id=ev, floor=<minimum>, ceiling=<about 500 above it: +600 for +100, +900 for +400>,
        legs_per_slip=<fewest>, limit=12, stake=<max stake>, aliases=ALIASES, quotes=q)
```

Build it a second time from the VERIFIED legs if that pool has legs on
enough players. Report `build_notes`, `immature_slips`, `too_good_slips`,
the build time. Price the shortlist at the book (`propline_price_sgp`; for
Bet365 `needed_odds_detail(p, boost, 0.0, minimum=...)` on each kept slip's
`p_cash_for_pricing`, and DraftKings' quote as a guide). FanDuel's real
slip has run 5 to 7% under PropLine's quote: give the EV at the quote and at
6% under it. Then:

```python
for cand in <the slips kept from c.candidates>:
    call, why = ff_boost.slip_call(<EV at the real price>, n_legs=len(cand.legs),
                                   fewest_legs=<fewest>, priced=<real price in hand>,
                                   too_good=cand.too_good, straight_allowed=False)
```

Quote `call` and `why` for every slip shown. For each item give the most
likely slip and the best-value slip, each leg with its win % (raw) beside
it, and the slip's chance to cash (say whether it is a floor or an
estimate). Skip is a complete answer for any parlay item. No player on more
than one slip across all items (assign by EV, best first; say what that
cost).

## Step 6 — tokens

- **Bonus bet:** `ff_boost.bonus_bet_ev(leg.fair_prob, odds, stake=face)`
  (a game line's `row.fair`) on VERIFIED legs and game lines; show conversion and chance to cash
  together; give the highest conversion and the highest at a 35% or better
  chance. When placed, it is logged with `bonus_bet=True`.
- **Stake-back / bet reset:** `ff_boost.stake_back_ev(odds, stake=...,
  fair_prob=leg.fair_prob, bonus_value=c)` at c of 0.55 / 0.65 / 0.75; a longer price on a small
  margin is worth more. Give the most likely and the best value.
- **First-TD token:** `ff_firsttd.first_td_report(board, book=<the token's
  book>, boost_pct=<boost>, odds={<player>: <price>})` — `odds` only for a
  book PropLine does not carry (Bet365, FanDuel), read off the app; for
  DraftKings or BetMGM rebuild the board with `skip_books=[<that book>]`
  first. Paste it. Unboosted, first TD loses 20-27% (measured, 71 games);
  the "b/e boost" column is the boost each row needs to break even (median
  28% at DraftKings, 41% at BetMGM). Give the most likely row with EV at
  the max stake and the best-EV row at 5% or better; if the token's boost is
  below every row's b/e, say plainly that no first-TD bet is positive. A
  bet goes through `ff_firsttd.first_td_leg(board, player, book=..., odds=...)`
  and `log_slip_rec`.

## Step 7 — check, log, close

`score_slip(...)` on each parlay called Use; read the first line out. A game
line does not go through `score_slip`. Log every bet shown with
`log_slip_rec`, legs from `leg.log_leg()` (it keeps the raw fair beside
the corrected one) or a game line's `row.log_leg()` (Bet365 items under
`"bet365"`, the DraftKings stand-in as `odds`, a note saying so). Upload. Print
`recommended_summary()`.

End with **Top bet per item**: the bet, each leg's win % (raw) in brackets,
the chance to cash, the EV at the maximum stake, the price needed (Bet365),
and Use or Skip with its reason. Most likely first. Under it, the chance
that at least one Use bet cashes, and how you worked it out; what Dustin
must confirm on each slip; what sinks each bet; what to re-check after
inactives.

## Send back

The boost table you read; the leg tables; step 1's drift line and injury
state; step 1b's sections; every game-lines report and usable report; the
parlay pricing tables with build times and every `slip_call` line; the
token tables; each `score_slip` first line; the closing table; every
traceback; anything that looked plausible but was wrong.

---

# RE-CHECK — paste Thursday between 6:50pm and 7:45pm ET

Kickoff is 8:15pm ET. Re-clone. Do not rebuild pools.

1. Official inactives for both teams, with the time checked. Every player
   on a bet from MAIN by name.
2. `propline_get_lineups(sport_key="football_nfl", event_id=893830)`. Paste
   the first three player entries word for word. Add each INACTIVE
   quarterback, back, receiver and tight end to `flags_tonight.json` as kind
   OUT, source "PropLine lineups", "at" = his "since".
3. Pull the movement response again and rerun the step 1b command. Paste
   section 0 and any "! FLAGGED OUT, YET" line, and say whether any bet from
   MAIN is on the other side of a section 0 line.
4. Re-pull prices; `h` and the drift line. For every leg on a bet called
   Use: its price now, its corrected fair now from the SAME pull, and
   `leg_verified`.
5. If a first-TD bet is on the list: rebuild the board from a fresh pull
   with `exclude=` now including every inactive from item 1, and give that
   player's fair and EV again.
6. Rerun step 3's `game_lines` for each straight-bet item. Re-price each
   parlay called Use and rerun `slip_call`. Where Dustin has sent a real
   Bet365 or BetMGM price, give the EV at it.
7. Say which bets fell out and why, and whether any call changed.
8. Log anything new with `log_slip_rec`. If Dustin placed something,
   `log_bet` it (`bonus_bet=True` for a bonus bet) and mark its slip record
   `placed=True`. Upload.
9. End with the Top bet per item table.
