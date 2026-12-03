# Fable eyes: where do the bad pictures come from

Lane parallel2, branch `fable/eyes`, started 2026-12-03. No paid calls. Every verdict below was made by
looking at the rendered frame and the stored candidate pictures.

Status: IN PROGRESS. Interim numbers below; final tables replace them.

## Interim result (two rendered V2 films fully judged, 75 shots each, about 290 s each)

| film | fine | planning | sourcing | picking | later stage |
|---|---|---|---|---|---|
| alaska_v2b | 31% | 9% | 11% | 40% | 10% |
| dunkirk_v2 | 23% | 1% | 19% | 54% | 4% |

Picking is the largest loss in both. Inside picking the largest part is "never offered": the fitting asset
was found by sourcing and cut by the 40 asset cap (`MAX_ASSETS` in `vidbush/plan/edit.py`) before any model
looked at it. Measured: alaska_v2b found 1055 assets and offered the picker 333; dunkirk_v2 found 716 and
offered 161. The second part is "refused by code": the picker chose the fitting asset and the identity check
removed it. Evidence, scripts and every verdict: `E:\coding projects\Vidbushable_review\eyes\`.

## The question

When a picture that does not fit its words reached the screen, which of these failed?

- sourcing gap: no fitting picture was ever found
- picking fault: a fitting picture was in the pool but was not chosen
- later-stage fault: the fitting picture was chosen, then replaced, cropped or overlaid badly
- planning fault: the plan asked for the wrong thing
- fine: the picture fits

## 1. Evidence collected

(pending)

## 2. Judging standard and sample

(pending)

## 3. Counts: share of screen time by class

(pending)

## 4. Causes of the two largest classes

(pending)

## 5. The descriptions the picker reads

(pending)

## 6. What could not be checked

(pending)
