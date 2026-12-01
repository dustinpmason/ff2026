# Weekly re-measure of the over correction (B280)

Paste everything below the line into a NEW project thread **every Tuesday**,
after Monday night's game is final. Nothing to attach. It takes no decision
from Dustin unless the VERDICT says CHANGE.

To reuse it for a later week, edit the three lines under WEEK and nothing
else.

---

WEEKLY RE-MEASURE of the engine's over correction. This measures; it does
not bet, and it changes no file except by adding one week of closing lines.

WEEK
- NFL week: 13
- First kickoff: Thu 12/3 (UTC date 2026-12-04)
- Last kickoff: Mon 12/7 (UTC date 2026-12-08)

RULES
- Do not edit `over_shade.json` or any code. If the VERDICT says CHANGE,
  report it and stop; Dustin decides.
- Never retype a tool response. Work from the files the harness saved.
- Make PropLine calls one at a time and keep every saved path.

STEP 1. Set up
    git clone https://github.com/dustinpmason/ff2026.git && cd ff2026
    python3 refresh.py
    python3 test_regression.py | tail -3
  Expected: `2009 checks run, 2009 passed, 0 failed`, `ALL PASS`. A lower
  count means a file is missing from the commit: say so and stop.
  Also check the week is not already on file: `ls closing_2026_wk*.csv.gz`.
  If `closing_2026_wk<WEEK, two digits>.csv.gz` is there, say so and stop.

STEP 2. The week's finished games
  ONE call: `propline_get_scores(sport_key="americanfootball_nfl", days_from=8)`.
  Keep every game with status "final" whose commence_time (UTC) falls on or
  between the two UTC dates under WEEK. List them: id, away @ home, kickoff,
  final score. A regular week has 13 to 16. If a game in that window is not
  final, leave it out and say which.

STEP 3. Pull each game's closing lines, one call per game
  For each game id from Step 2:
    propline_get_odds_closing(
      sport_key="americanfootball_nfl", event_id=<id>,
      markets="player_pass_yds,player_pass_attempts,player_pass_completions,player_pass_tds,player_rush_yds,player_rush_attempts,player_reception_yds,player_receptions,player_anytime_td",
      bookmakers="pinnacle,draftkings,fanduel,betmgm")
  Each response is 1 to 2 MB and the harness saves it to a file. Copy every
  saved file into one folder, `wk<WEEK>/`, and nothing else into it. If a
  response comes back in the chat instead of as a file, leave that game out
  and say so. If a call fails, retry it once.

STEP 4. Measure
    python3 calib_overs.py closing_2026_wk*.csv.gz wk<WEEK> --save closing_2026_wk<WEEK, two digits>.csv.gz
  (Week 13: `python3 calib_overs.py closing_2026_wk*.csv.gz wk13 --save closing_2026_wk13.csv.gz`.)
  The first line printed says how many rows and games it saved; the games
  must match Step 2's list. If any file printed "skipped", say which and why.

STEP 5. The engine's own legs (optional, if the bet log loads)
  Pull the bet log as the betting prompts do (`bl.load_drive_search(...)`),
  then run Step 4's command again with `--log` added instead of `--save`
  (and without the `--save <file>` part). Paste the block it prints. Legs
  logged before 2026-12-01 carry no raw fair and are not read.

STEP 6. Report, in this order
  1. BOTTOM LINE, in three sentences at most: did this week's overs come in
     under their price again; what each VERDICT line says; what the unders
     tracker says.
  2. The PINNACLE BY WEEK block, as printed.
  3. The VERDICT block, as printed. For every line that says CHANGE: the
     committed number, the measured number, its se, and the line "Dustin
     decides; nothing was changed".
  4. The B279 unders line, as printed.
  5. Step 5's block, if run.
  6. The games used, and any left out with the reason.

STEP 7. Give Dustin `closing_2026_wk<WEEK, two digits>.csv.gz` as a file to
  download. He commits it; next Tuesday's run reads it.
