# Fable prompt review (lane parallel3, branch fable/prompts)

Status: skeleton. Sections fill in as each prompt group is reviewed.

## What this lane does

Every instruction the pipeline sends to a model is listed, read against stored replies, and rewritten where
the wording causes a fault. Nothing changes by default: each rewritten prompt sits beside the original and is
chosen by one setting.

## The switch

- Setting: `prompt_set` in `config/vidbush.yaml`, or env `VIDBUSH_PROMPT_SET`. Empty (default) sends the
  original prompts. `fable1` sends the rewritten set.
- Code: `vidbush/prompt_set.py`. Builders call `prompt_set.choose(OLD, fable1=NEW)` when they build the text.
- The reply cache key holds the prompt text, so the two sets never share stored replies. A first run with
  `fable1` pays for every call whose prompt changed.

## The standard: Adam's rulings

- A. No narration typed over footage. On-screen text is only a number with its unit, a name on a picture that
  really shows it, a date, a short label, or a marked passage in a document.
- B. Fill order when the ideal picture is missing: a fitting real picture, a complete layout, a hold of up to
  7 seconds, an AI still, a loose real picture, a setting fill. AI stills never show a named real person or a
  generated document, none in the first 15 seconds, at most two in a row, at most 4 seconds each.
- C. A picture fits by situation (period, season, setting), not by a shared noun.
- D. Panels over picture are the default way to show a map, chart, table or document. Full screen is the
  exception.
- E. A graphic is shown whole for at least 3 seconds or not at all.
- F. No face cut by a crop.
- G. No asset in more than two consecutive shots or again within 60 seconds.
- H. The first 60 seconds are the strongest stretch.

## Groups

| Group | Files | State |
|---|---|---|
| 1 picker | `vidbush/judge/pick_prompts.py`, `pick_replay.py`, `ladder.py` | pending |
| 2 describer and small vision | `vidbush/judge/describe.py`, `prefilter.py`, `learn/style_learner.py`, `render/thumbnails.py`, `render/package.py` | pending |
| 3 director and planner | `vidbush/plan/*.py`, `vidbush/shots/seat.py` | pending |
| 4 classic judge, QA, auditor, writer, editor | `vidbush/judge/judge.py`, `qa.py`, `ai_checks.py`, `audit/auditor.py`, `script/prompts.py`, `editor/*.py`, `providers/llm*.py`, `research/*.py` | pending |
| 5 AI still and art prompt builders | `vidbush/visuals/ai_images.py`, `shots/assembler.py`, `art/*.py`, `providers/image.py`, `audio/library.py` | pending |
| 6 search query builders | `vidbush/source/*.py`, `shots/ideas.py`, `plan/emit.py`, `judge/director_loop.py`, `review/fixes.py` | pending |

## 1. Inventory

Pending.

## 2. Faults, with the stored reply that shows each

Pending.

## 3. Old and new prompts side by side

Pending.

## 4. Offline checks

Pending.

## 5. A/B checks for the other lanes

Pending.

## 6. Left alone, and why

Pending.
