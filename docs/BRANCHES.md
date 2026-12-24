# Branches

State on 2026-12-24 05:30 (active lanes keep moving), measured against the tag `trunk-2` (2c3f69e, the same commit as `origin/prod/main` and
`origin/review/opus56`). Nothing was deleted. "Merged" means every commit of the branch is in the trunk
(`git rev-list --count trunk-2..<branch>` is 0). Check again before deleting:

    git fetch origin
    git rev-list --count origin/prod/main..<branch>     # 0: safe to delete

## Still holding work that is not in the trunk: keep

| Branch | Commits | What it holds |
|---|---|---|
| `origin/classic/planner` | 11 | Shot plan of the classic planner: cuts on clauses, words' own numbers and lists as panels. Active lane, worktree in use, two uncommitted files. |
| `origin/graphics/quality` | 12 | Graphics lane: maps, charts, documents, text sizes, a graphics reel. Active lane. |
| `origin/judge/fit` | 4 | Fit judge and fill order for weak pictures (parallel1). Merged into `night24/main`, not into the trunk. |
| `night24/main` (this laptop only) | 9 | The night film of 24 December: `judge/fit` plus its log. Never pushed, one uncommitted file. |
| `speed/sound` | this lane | Faster schedule, picture sounds, clean-up command (parallel4). |
| `origin/render/fix-text` | 1 | c01b390, a text box and its text enter and leave together. The trunk cures the same fault in another way (`_layer` in vidbush/render/mg_python.py), so this looks replaced; compare once before deleting. |
| `origin/fable/eyes` | 3 | One report file on where bad pictures come from. No code. |

`speed/fx` and `speed/house` (this laptop only) are fully inside `speed/sound`; they can go once that is merged.

## Fully merged: safe to delete

On origin:

- `claude/footage-quality-youtube-3eojov`, `claude/sweet-archimedes-jnbiyn`, `claude/trusting-fermat-e5p104`
- `fable-review` (the local branch has one more commit, d3f3343, which the trunk holds as 18772d1; it is checked out in
  the main folder `C:/projects/vidbush_tmp`)
- `fable/code`, `fable/prompts`, `footage-quality`, `hybrid/planner`, `import`, `mix-director-batch`, `night/main`
- `live-run-1`, `live-run-2`, `live-run-3`, `render/fix`, `render/fix-panels`, `review-page`, `review/opus56`
- `rulings/zero`, `run3/art`, `run3/stills`, `run3/timing`, `source/fix`, `tts-seats`
- `v2/audit`, `v2/base`, `v2/fix`, `v2/layouts`, `v2/picker`, `v2/planner`, `v2/sound`, `v2/sources`

Only on this laptop:

- `prod/batch`, `prod/graphics`, `prod/labels`, `prod/rulings`, `prod/speed`, `source/merge`
- `run3/sel`, `run3/src`, `run3/src2`, `v2/audit-cmd`, `v2/audit-fixes`, `v2/base-next`

Merged, but keep: `prod/main` is the trunk, and `main` is still the default branch on GitHub, far behind the trunk.

A branch that is checked out in a worktree cannot be deleted before `git worktree remove <folder>`. Look into the
folder first: `prod`, `prod-speed`, `source` and others hold logs and films that git does not know about.
