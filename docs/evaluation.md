# Accuracy and robustness

Measured on 2 December 2026 (RTX 4070 Ti), unless a line says otherwise.

**Read this first.** No song here is fully unseen. Settings were tuned on the test songs, on part of GuitarSet, and on Ano Bando. Expect lower scores on new songs.

## 1. Computer-made test songs

`python -m tabscribe.devtools.golden` (Quality preset). Scores run from 0 to 1. A note counts if its pitch is exact and it starts within 50 ms.

| Song | Beats | Drums | Bass | Guitar |
|---|---|---|---|---|
| Rock, two guitars | 0.99 | 0.99 | 0.85 | 0.66 |
| Pop | 0.99 | 1.00 | 0.80 | 0.55 |
| Drop D metal | 0.99 | 0.99 | 0.70 | 0.55 |
| Blues shuffle | 0.99 | 0.96 | 0.55 | 0.42 |

The guitar column is for the gentler timing method (section 2), measured on saved audio from these songs. The other columns come from a full run just before that change. A full run with the new timing has not been done yet.

Tuning and the lead/rhythm split were correct on all four in that full run. On the rock song, 90% of the transcribed guitar notes landed on the right part.

Limits of these songs:
- The code and the songs were developed together.
- Hi-hat and ride are scored as one group.
- The pop song first had strings, which were misidentified. They were replaced by a sax, which is tagged "Harmonica" and counted as correct because both are wind instruments.
- The lead/rhythm split was tested on only one mixed-audio case (guitars panned left and right).
- `eval/baseline-quality.json` still holds scores from 1 December, 20:23. The check allows drops of up to 0.05.

Plan targets: bass 0.75 is met on 2 of 4 songs; guitar 0.60 on 1 of 4.

## 2. GuitarSet (real solo guitar)

`python -m tabscribe.devtools.guitarset`

| Check | Recordings used for tuning (120) | Other recordings (240) |
|---|---|---|
| Same string as the player | 74.1% | **71.3%** (target 75%) |
| Same string, solos only | 57.7% | 56.1% |
| Tuning correct (all are E standard) | 99.2% | 98.3% |

These checks use the true notes, so they do not include transcription mistakes.

### Note timing

The note finder reports distorted guitar notes late. `refine_onsets` corrects this. There is a trade-off between distorted and clean guitar:

| Method | Rock score | Drop D score | Clean notes off by more than 50 ms |
|---|---|---|---|
| No correction | 0.45 | 0.40 | 4.6% |
| Move each note to its nearest pick attack (old) | 0.74 | 0.58 | 16.5% |
| Move every note by the same amount (**in use**) | 0.66 | 0.55 | 7.1% |

The clean column uses 40 GuitarSet recordings. An earlier version of this report blamed the clean-guitar drop on labelling. A check of the old method against GuitarSet's metronome does not support that: it spread notes out more and landed no closer to the beat. Bass still uses the old method.

## 3. YourMT3+ trial

Average score over the four test songs. Not used in the app. "Current" here is the app before the timing change.

| | Guitar | Bass |
|---|---|---|
| Current model | 0.57 | 0.72 |
| YourMT3+ on separated stems | 0.54 | 0.40 |
| YourMT3+ on the full mix | 0.63 | 0.19 |

On the full mix it is better on pop (0.88 vs 0.55) and shuffle (0.64 vs 0.42), and worse on rock (0.68 vs 0.74) and Drop D (0.33 vs 0.58). GuitarSet cannot be used to compare it, because the model's code lists GuitarSet as a training dataset.

## 4. Ano Bando (before the timing change)

A rough guide only. Nobody has checked that the tab matches the video, settings were tuned on it, and the comparison picks the best-matching alignment. Guitar score 0.32 for both guitar tracks together, 0.41 for the lead track; same string and fret on 46% of matched notes.

## 5. Robustness

All 128 backend tests passed in a single run before the timing change. After it, 115 tests passed; the full-song, edge-case-audio and MuseScore/alphaTab tests have not been rerun. The tests cover silence, damaged files, very short clips, unusual formats, Japanese paths, tempo changes, cancelling, a crashing worker, invalid edits and random edits.

Edit times on a 5-minute, 7-track song: capo 0.45 s; transpose, tempo and nudge 1.1–1.2 s (target: under 1 s).

The desktop test (`npm run test:e2e`) runs off-screen and muted with its own profile, and stops if a window becomes visible. It passed on its one run in this mode. Before, it sometimes failed with a blank score. In the one failure where the window state was recorded, the window was hidden; alphaTab only draws what is visible. One earlier run that stopped after the undo step is still unexplained.

## 6. Not done

- Songsterr import.
- Songs that were never used for tuning.
- Lyric error rate on three songs; instrument naming on five renders; the other lead/rhythm variants.
- Setup on a clean PC; `setup.ps1 -Dev`.
- Saving a file by clicking through the export dialog (the conversions are tested by script).
