# Production runbook: turning scripts into finished videos

This page is for running Vidbush day to day. You do not need to know any code. You copy and paste the
commands exactly as they are written here.

## What it does

You put finished scripts (text files) in one folder. One command renders them one after another. Each
finished video is checked automatically. Videos that pass go to one place, videos that need a look from
you are marked clearly. A report lists every video with its numbers.

## Time and cost per video

Measured on the night of 24 December 2026 on the laptop, everything on C:, classic planner.

| Stage | Alaska (alaska_prod4, 11.5 minutes, 136 shots) | Dunkirk (dunkirk_prod2, 7.6 minutes, 94 shots) |
|---|---|---|
| Narration | 30 min (Elevate timed out after 7 minutes, Algrow spoke it) | 23 min (the same) |
| Shot plan | 8 min, 0.77 USD | 5 min, 0.47 USD |
| Finding and downloading pictures | 74 min, 6.4 GB, 633 candidates, 1.29 USD | 30 min, 1.4 GB, 172 candidates, 0.60 USD |
| Judging pictures | 33 min first pass, 67 min second search and stills, 1.77 USD | 28 min, 0.80 USD |
| Render (motion, sound mix, assembly) | 16 min the first time, 5 to 7 min when little changed | 6 min |
| Final checks (packaging) | stopped at the cost cap, 0.20 USD spent | 16 min, 0.55 USD |
| Tile audit (inside packaging) | not run | 1.27 USD, not counted by the cost cap |
| Total | about 3 h 50 min of work, 4.01 USD | 1 h 47 min, 3.68 USD |

- A film made again (alaska_prod5, 25 December, same script and voice, pictures of alaska_prod4 first): plan 15 s, search
  10 min, judging 48 min, graphics 2.5 min, sound 1 min, assembly 7 min. The judging is the long part: AI stills are made
  and looked at one by one.
- **The cost cap includes the tile audit** (since 25 December; the two films above ran before that). Allow about
  1.30 USD for it in the cap of a 7.5 minute film. When the cap is reached during the audit the film is still finished;
  `python -m vidbush audit <id>` completes the numbers later.
- Dunkirk was made with `max_candidates: 2` (the default is 8) and no paid web image search. That is why it was fast
  and small, and very likely why 47 percent of it is AI pictures. Use the default for a film you want to publish.
- The film itself needs about 11 GB while it is made: 6.4 GB downloaded, the rest pictures, clips and the video.
- Cost is almost all vision calls. With CloseRouter empty the picture judge ran on Wellflow, which cost about three
  times as much per call; a film then reaches the 4 USD cap before its thumbnails, titles and description are made.
- If a place name is spelled for the voice, write both forms in the script: `{Leel|Lille}`. The voice reads the first,
  the captions show the second.
- To change settings for one film only, put them in a file and start the film with `run ... --settings FILE` (or
  `remake ... --settings FILE`). It is laid out as `config/vidbush.yaml`, sections `sources`, `judge`, `render` and
  `cost` only, for example `sources: {max_candidates: 4}`. The film keeps them for every resume, and no other film sees
  them. Leave `config/vidbush.yaml` alone.
- Each video is stopped once it has spent its cost cap (4 USD), so no single video can run away with your credit.
- An earlier film (Dunkirk, 7.5 minutes, 2026-12-04) took about 10 hours with two other videos beside it, 2.90 USD.
- Plan on one or two videos per night. The batch keeps Windows from going to sleep, but a closed lid or an empty
  battery still stops it.

## Making a film again with the newer planner

    python -m vidbush remake alaska_prod4 alaska_prod5 --refuse <url> <url>
    python -m vidbush resume alaska_prod5 --cost-cap 4

The new film keeps the script, the voice and the director's stored ideas, so nothing is spoken again. It gets a new shot
plan and takes the earlier film's pictures first; only shots without a fitting picture are searched and judged.
`--refuse` lists web addresses of pictures you do not want to see again. The earlier film is only read. Keep its folder:
the new film uses its picture files where they are.

## The next film: one command and the settings

    python -m vidbush run <script file> --id <name> --cost-cap 5 --settings film.yaml

The planner of 25 December is on by default; no switch is needed. It costs about 0.10 USD more per film and draws the
graphics in about two and a half minutes. `film.yaml` is optional; leave it out for the defaults. Use a cap of 5 USD for a
film of eleven minutes, so that the final checks and the tile audit are not cut off.

What to expect of the graphics: a script rich in figures, places and comparisons gets something designed for 25 to 30
percent of its time, a human story far less. When a stretch stays empty although the narration states a figure, the plan
was refused by a check or found no free place: search the log for `planned graphic not shown`.

To change a picture or a graphic by hand before the final render:

1. Start the film with the variable `VIDBUSH_FAIL_AT=mix`. It stops after the graphics are drawn.
2. Change `work\visuals.shotlist.json` (keep a copy). `selected` names the picture of a shot, `layout` its graphic.
3. `python -m vidbush resume <name> --cost-cap 5 --force motion` draws again what changed and finishes the film.

Changes in `work\shotlist.json` are lost: every stage reads the record of the stage before it.

## Running a film entirely on C:

Set these in `.env.local` of the checkout that runs the film, and `data_folder` in its `config/vidbush.yaml`:

| Setting | Folder used on 24 December |
|---|---|
| `OUTPUT_FOLDER` | `C:\projects\vidbush_film\output` (one folder per film) |
| `data_folder` | `C:\projects\vidbush_film\data` |
| `SOURCE_CACHE_FOLDER` | `C:\projects\vidbush_film\source_cache` (originals; safe to empty between films) |
| `VIDBUSH_REPLY_CACHE_FOLDER` | `C:\projects\vidbush_film\reply_cache` (paid replies: keep it, a rerun then costs nothing) |
| `DESCRIBE_CACHE_FOLDER` | `C:\projects\vidbush_film\describe_cache` |
| `SOUND_LIBRARY` | `C:\projects\vidbush_film\sound_library` (221 MB copy) |

Beside them: `inputs` (scripts), `logs`, `sheets` (contact sheets), `WATCH` (finished films) and `tmp` (scratch).

- Have 30 GB free before you start. Under 15 GB, stop before the picture search. Watch Windows' page file: with many
  programs open it grew to about 90 GB that night and took the space the film needed.
- To stop before a stage, set `VIDBUSH_FAIL_AT=<stage>` (for example `packaging`); to go on, run
  `python -m vidbush resume <video name> --cost-cap <USD>` from the same checkout. The cap counts everything the film
  has spent so far, not only the new run.

## Before a batch: check what is left on each provider

1. Open PowerShell: press the Windows key, type `PowerShell`, press Enter.
2. Go to the Vidbush folder. Paste this line and press Enter:

   ```
   cd C:\projects\vidbush_tmp
   ```

3. Paste this line and press Enter:

   ```
   .venv\Scripts\python.exe -m vidbush balances
   ```

   It prints one block per provider. Your keys are never shown.

   - `wellflow`: the money left, in USD.
   - `closerouter`: "has credit", or a line starting with `EMPTY` when it needs topping up. (This check
     sends one tiny request that costs a tiny fraction of a cent.)
   - `elevate`: the usage of your Elevate plan this period.
   - `algrow`: the credits left.
   - `"ok": null` means that key is not set in `.env.local`; `"ok": false` means the check failed (the text
     says why).

   Top up any provider that is empty or low before you start.

## Optional: your channel and its voice

If you want the videos made for a particular channel with a particular voice, create the text file
`E:\coding projects\Vidbush\inputs\channel.txt` with these two lines:

```
channel: Cold War Files
voice: JBFqnCBsd6RMkjVDRZzb
```

- `channel:` is the channel name, any words you like.
- `voice:` is the ElevenLabs voice ID (20 letters and digits). In ElevenLabs open Voices, click the voice,
  then "Copy voice ID". A voice name such as "George" is not accepted; it must be the ID.

The first time, Vidbush creates the channel settings file `config\brands\cold_war_files.yaml` (the name
follows your channel name). Open it in Notepad and replace the line `niche_notes: TODO ...` with one or two
sentences on who watches the channel and how the narration should sound. After that the file is yours:
Vidbush only ever changes its voice line, from `channel.txt`.

Without `channel.txt` the default settings and voice are used.

## Running a batch

1. Put your scripts in this folder, one script per file, saved as `.txt` or `.md`:

   ```
   E:\coding projects\Vidbush\inputs\queue
   ```

   The file name becomes the video's name (`hoover dam.txt` becomes `hoover_dam`). If a video of that name
   already exists, the new one gets `_2`, `_3` and so on, so nothing earlier is ever overwritten.

2. In PowerShell (still in `C:\projects\vidbush_tmp`), paste this line and press Enter:

   ```
   .venv\Scripts\python.exe -m vidbush produce
   ```

3. Leave the window open. It prints progress, and one line per video as each one finishes. Closing the
   window stops the batch (see "If the window was closed" below).

## Where things land

- Each finished video: `E:\coding projects\Vidbush\output\<video name>\final.mp4`, with its thumbnails in
  the `thumbnails` folder next to it, the YouTube description in `description.md` and every footage and image credit in `sources.md`.
- Each script is moved out of the queue when its video ends:
  - `queue\done`: the video passed every check.
  - `queue\needs_review`: the video needs you (see below).
  - A script still in `queue` itself has not been rendered yet.
- The report: `E:\coding projects\Vidbush\inputs\queue\reports\produce_<date>_<time>.md`. Open it in
  Notepad, VS Code or any Markdown viewer.

## The report

One line per video, with these columns:

| column | meaning |
|---|---|
| video | the video name (its folder under `output`) |
| verdict | `passed` or `needs_review` |
| why | why it needs review (empty when passed) |
| real %, AI %, designed % | share of frames that are real footage, AI images, designed graphics |
| on words % | share of frames that show what the narration is saying |
| noticeable % | share of frames with a fault a viewer would notice (must be 30 or less) |
| overlay noticeable % | the same, for on-screen text |
| cuts/min | picture changes per minute |
| cost | what this video cost |
| wall clock | how long it took to make |
| length | length of the video |
| final.mp4, thumbnails, description | where the files are |

Example:

```
| hoover_dam | passed | - | 55 | 2 | 43 | 70 | 12.5 | 8 | 15 | $3.10 | 2h41m | 11:24 | E:\coding projects\Vidbush\output\hoover_dam\final.mp4 | E:\coding projects\Vidbush\output\hoover_dam\thumbnails\thumb_1.jpg | E:\coding projects\Vidbush\output\hoover_dam\description.md |
```

## What needs_review means and what to do

A video is never marked passed unless it was checked. It goes to `needs_review` when any of these is true:

- More than 30 percent of its frames have a noticeable fault.
- The sound check failed: the narration could not be heard in the final video.
- The automatic frame check (the audit) did not run, so nobody checked it.
- The video stopped at the 4 USD cost cap (`capped`).
- The video failed with an error (`failed`); the `why` column gives the error.
- The check judged under 90 percent of the frames it looked at (`tile audit judged only N of M frames`).

What to do:

1. Watch the video if there is one (`final.mp4` path in the report). If it looks and sounds fine to you,
   it is fine to use.
2. If it stopped part way (capped or failed), continue that one video where it stopped. Use the video name
   from the report:

   ```
   .venv\Scripts\python.exe -m vidbush resume hoover_dam
   ```

   Add `--cost-cap 6` at the end to allow it 6 USD this time instead of no limit.
   To retry every failed or capped video of a batch and still get the final check, use the batch name (see
   below) and a higher cap, because the money already spent counts:

   ```
   .venv\Scripts\python.exe -m vidbush batch-resume produce_20261203_210000 --retry-failed --cost-cap 6
   ```

3. Or render it again from the start: move its script from `queue\needs_review` back into `queue` and run
   the produce command again. The new video gets a new name (`hoover_dam_2`); the old one stays.

## If the window was closed or the computer restarted

The script being rendered at that moment stays in `queue`. The first line the batch printed says
`batch produce_<date>_<time>: N scripts queued`. Continue that batch with its name:

```
.venv\Scripts\python.exe -m vidbush produce --resume produce_20261203_210000
```

If you do not have the name, look in `C:\projects\vidbush_tmp\data\batches`: the newest folder starting
with `produce_` is it. Or simply run the produce command again: every script still in `queue` is rendered
from the start.

## Changing the defaults

- Another folder of scripts: add `--queue "D:\my scripts"` to the produce command.
- Another cost cap per video: add `--cost-cap 6` (6 USD). `--cost-cap 0` means no cap.
