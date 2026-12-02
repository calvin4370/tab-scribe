# Accuracy and robustness

Measured on 2 December 2026 (RTX 4070 Ti), unless a line says otherwise.

**Read this first.** Section 0 is the best guide to new songs: four real songs that were not used to choose any setting in this round of changes. Sections 1 to 3 use songs the settings were tuned on, so they look better than real use.

## 0. Real songs, scored against full-band tabs

Scores run from 0 to 1. A note counts if its pitch is exact and it starts within 50 ms. "Old" is commit `16df187`, "new" is `0650ca0`.

**Final check** (four songs held back; no setting was changed after seeing these scores):

| Song | Vocals | Guitar | Bass | Keys |
|---|---|---|---|---|
| Alter Ego (Ave Mujica) | 0.21 → 0.51 | 0.19 → 0.24 | 0.10 → 0.21 | 0.35 → 0.42 |
| KiLLKiSS (Ave Mujica) | no tab | 0.26 → 0.26 | 0.06 → 0.22 | 0.37 → 0.37 |
| Guitar, Loneliness and Blue Planet (Kessoku Band) | 0.26 → 0.60 | 0.33 → 0.44 | 0.69 → 0.78 | no tab |
| Yankeee (Aooo) | no tab | 0.16 → 0.30 | 0.46 → 0.51 | no tab |
| **Average** | **0.24 → 0.55** | **0.24 → 0.31** | **0.33 → 0.43** | **0.36 → 0.39** |

Drums barely changed. New scores: kick 0.83–0.99, snare 0.65–0.91, cymbals 0.64–0.90, toms 0.18–0.90.

**Practice songs** (used to choose settings): vocals 0.32 → 0.66 (4 songs), guitar 0.33 → 0.39, bass 0.43 → 0.54 (5 songs).

**Brave Shine** (Aimer, compared bar by bar with a PDF score, starting point chosen to fit best): guitars 0.50 → 0.59, bass 0.11 → 0.38, tempo 86 → 171 (correct: about 170). The scores were measured before the tempo and two-guitar changes. The drum PDF has not been scored.

What changed:
- The tuning check shifted in-tune songs by 20 to 36 cents. It now tries several shifts and only acts on a clear result.
- Bass notes an octave too high are found from their overtones.
- Half-speed and flipping tempos are corrected.
- Vocals use YourMT3+ when it is installed.
- Two guitars are split by pitch and stereo position. On the final-check songs, the app wrote two guitars on three of four. Share of matched notes on the right guitar: Alter Ego 94% and 100%, Blue Planet 95% and 89%, Yankeee 100% and 44%. KiLLKiSS stayed as one guitar, although its tab has two.

Known problems:
- Low 7-string guitar notes are mostly missed, so these songs still get E Standard (the tabs use B Standard or Drop A).
- KiLLKiSS slow sections are written at full speed. Yankeee has eight bars at 143 instead of 137 (the old app was steady), and its bass tuning is wrong.
- The limits used by the new checks were chosen on only five or six songs. There is no real one-guitar stereo recording in the tests, so such a song could be split by mistake.

How it is scored: tabs are lined up with the audio without using the app's notes, then moved 32 ms earlier. That shift is the scoring tool's own delay, measured on computer-made songs. Earlier numbers without it were too low, mostly for bass. The line-up is good to about 15 ms, except for part of Blue Planet, where the search hit its 150 ms limit. Tabs are fan-made and can contain mistakes.

## 1. Computer-made test songs

`python -m tabscribe.devtools.golden` (Quality preset). Scores run from 0 to 1. A note counts if its pitch is exact and it starts within 50 ms.

| Song | Beats | Drums | Bass | Guitar |
|---|---|---|---|---|
| Rock, two guitars | 0.99 | 0.99 | 0.94 | 0.66 |
| Pop | 0.99 | 1.00 | 0.90 | 0.55 |
| Drop D metal | 0.99 | 0.99 | 0.91 | 0.55 |
| Blues shuffle | 0.98 | 0.92 | 0.55 | 0.54 |

Tuning and the lead/rhythm split were correct on all four. On the rock song, 91% of the transcribed guitar notes landed on the right part.

Limits of these songs:
- The code and the songs were developed together.
- Hi-hat and ride are scored as one group.
- The pop song first had strings, which were misidentified. They were replaced by a sax, which is tagged "Harmonica" and counted as correct because both are wind instruments.
- The lead/rhythm split was tested on only one mixed-audio case (guitars panned left and right).
- `eval/baseline-quality.json` still holds scores from 1 December, 20:23. The check allows drops of up to 0.05.

Plan targets: bass 0.75 is met on 3 of 4 songs; guitar 0.60 on 1 of 4.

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

Average score over the four computer-made songs. The app uses it for vocals only (section 0). "Current" here is the app before the timing change.

| | Guitar | Bass |
|---|---|---|
| Current model | 0.57 | 0.72 |
| YourMT3+ on separated stems | 0.54 | 0.40 |
| YourMT3+ on the full mix | 0.63 | 0.19 |

On the full mix it is better on pop (0.88 vs 0.55) and shuffle (0.64 vs 0.42), and worse on rock (0.68 vs 0.74) and Drop D (0.33 vs 0.58). GuitarSet cannot be used to compare it, because the model's code lists GuitarSet as a training dataset.

## 4. Ano Bando (before the timing change)

A rough guide only. Nobody has checked that the tab matches the video, settings were tuned on it, and the comparison picks the best-matching alignment. Guitar score 0.32 for both guitar tracks together, 0.41 for the lead track; same string and fret on 46% of matched notes.

## 5. Robustness

After the changes in section 0, all 136 unit and API tests and the four computer-made songs passed. The slow edge-case-audio, MuseScore/alphaTab and desktop tests were not rerun. The tests cover silence, damaged files, very short clips, unusual formats, Japanese paths, tempo changes, cancelling, a crashing worker, invalid edits and random edits.

Edit times on a 5-minute, 7-track song: capo 0.45 s; transpose, tempo and nudge 1.1–1.2 s (target: under 1 s).

The desktop test (`npm run test:e2e`) runs off-screen and muted with its own profile, and stops if a window becomes visible. It passed on its one run in this mode. Before, it sometimes failed with a blank score. In the one failure where the window state was recorded, the window was hidden; alphaTab only draws what is visible. One earlier run that stopped after the undo step is still unexplained.

## 6. Not done

- Songsterr import.
- `setup-yourmt3.ps1` on a clean PC.
- Lyric error rate on three songs; instrument naming on five renders; the other lead/rhythm variants.
- Setup on a clean PC; `setup.ps1 -Dev`.
- Saving a file by clicking through the export dialog (the conversions are tested by script).
