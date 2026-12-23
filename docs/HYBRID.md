# Hybrid planner: the clause plan with the classic judge

Setting: style profile `planner: clause_classic` (per project: `work/profile_override.json`). Default off.
Code: `vidbush/judge/clause_classic.py`, plus hooks in the shot list, sourcing, judge and art stages.

**Shot list.** The clause planner already writes the ShotList the classic judge reads, one shot per clause (or per
clause and its holds), so there is no conversion. A clause under 2.5 s joins its neighbour when both are plain
pictures of one scene, share the place and period, and their briefs share half their words (a quarter when both
name the same real thing). The joined shot is at most 7 s.

**What a clause passes on.**

| From the plan | Reaches the judge as |
|---|---|
| words | the narration spoken over the shot, by time, as today |
| wanted picture | intent |
| place, period, season | added to the intent in brackets |
| period | the classic list of modern things to avoid, when it is before 1990 |
| named thing | must_show, and the first key of the shortlist |

**Pools.** Sourcing fills one pool per scene. Each clause is offered six candidates from its whole scene, ranked by
the wanted words they share: a name in the title counts most, then other title words, then the query. A word most
titles hold counts little. Local rejects take no place. An asset offered to three clauses goes behind the rest,
because it can be shown only once a minute.

**Judge.** `judge_and_select` runs unchanged: score, one new search, borrow from the beat, AI still, least bad. So
every clause ends with a picture (a borrowed picture is judged again on its new clause), and `classic_rulings.enforce_rulings` applies Adam's rulings.

**Layouts and panels.** Those drawn by code (maps, charts, timelines, equals cards, numbers, dates) keep the start
and end the plan gave them. A number or date is drawn over the judge's real pick. A full-frame layout also gets
three judged pictures, shown only if it cannot be drawn. Layouts that need chosen pictures (portrait card, split,
list, document) become a plain picture shot: the classic judge picks one picture per shot.

## Result, 23 December 2026: not the default

Two 90 second passages per film, 57 rows per film matched by word, marked blind against the V2 film and the classic
film. The judge's second search was off. Seconds of screen time, round 2 (after the one fix), another judge than
round 1:

| film | version | fits | loose | wrong | fits in round 1 |
|---|---|---|---|---|---|
| Alaska | hybrid | 83 | 89 | 12 | 80 |
| Alaska | V2 | 63 | 65 | 56 | 61 |
| Alaska | classic | 59 | 76 | 49 | 49 |
| Dunkirk | hybrid | 75 | 71 | 39 | 79 |
| Dunkirk | V2 | 80 | 61 | 44 | 81 |
| Dunkirk | classic | 87 | 75 | 24 | 100 |

The rule was a clear lead over classic on both films, so the hybrid does not win. Where the time comes from:

- Fitting time from real pictures: hybrid 34 against classic 18 seconds on Alaska, 45 against 22 on Dunkirk.
- Classic's Dunkirk lead is AI stills: 90 of 185 seconds, 65 of them fitting (hybrid: 35 and 30).
- The judge's pass mark does not mean a fit: of the hybrid's real pictures scored 70 or more, 30 percent of the
  time (Alaska) and 33 percent (Dunkirk) was marked fits. Better cuts cannot repair that; a stricter judge could.
