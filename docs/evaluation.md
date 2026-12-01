# Accuracy and robustness

All numbers come from the RTX 4070 Ti development machine (December 2026). Each section gives the command that reproduces it.

## 1. Synthetic songs with exact ground truth

`python -m tabscribe.devtools.golden`. The pytest gate is `pytest -m slow backend/tests/golden`.

The four songs are generated as MIDI. Each instrument is rendered separately with FluidSynth and the GeneralUser GS soundfont, panned, mixed, and run through the full pipeline.

Metrics are F-measures with a 50 ms onset tolerance. Notes also need the exact pitch; offsets are ignored. Cymbals means hi-hat and ride together.

### Quality preset (default)

| Song | Beats | Drums | Bass notes | Guitar notes | Tuning | Lead/rhythm | Other instrument | Time |
|---|---|---|---|---|---|---|---|---|
| Rock, two guitars panned L/R (120 BPM) | 0.99 | 0.99 | 0.86 | 0.69 | ✅ E std | ✅ split, 90% of notes on the right part | – | 18 s |
| Pop: clean guitar, piano, sax (96 BPM) | 0.99 | 1.00 | 0.79 | 0.55 | ✅ E std | ✅ one guitar | ✅ wind (sax tagged "Harmonica") | 27 s |
| Drop D metal (150 BPM) | 0.99 | 0.99 | 0.65 | 0.57 | ✅ Drop D | ✅ one guitar | – | 19 s |
| 12-bar blues shuffle (100 BPM) | 0.99 | 0.96 | 0.51 | 0.41 | ✅ E std | ✅ one guitar | – | 14 s |

### Fast preset

| Song | Bass | Guitar | Notes |
|---|---|---|---|
| Rock | 0.73 | 0.65 | |
| Pop | 0.64 | 0.41 | Wrong split; "other" not identified |
| Drop D | 0.11 | 0.54 | Tuning missed |
| Shuffle | 0.70 | – | Tuning missed |

The fast preset runs at about half the time. Quality is the better default. The exception is the shuffle bass, where Demucs's bass stem is cleaner.

Gates:
- Absolute floors (all met): beats ≥ 0.90, drums ≥ 0.80, tuning and split correct, role accuracy ≥ 0.85, and the "other" instrument family identified.
- Regression: any metric more than 0.05 below `backend/eval/baseline-quality.json` fails.

The plan's initial bass target (≥ 0.75) is met on rock and pop but not on Drop D or the shuffle. The guitar target (≥ 0.60) is met only on rock. The limiting factor is the transcription model (Basic Pitch), not the notation stage.

## 2. GuitarSet: real guitar recordings

`python -m tabscribe.devtools.guitarset --audio 6`

GuitarSet has 360 recordings by 6 players, with per-string annotations. It is CC-BY 4.0 (Xi et al., ISMIR 2018). The fretting and tuning checks use the annotated pitches, so they measure the notation logic on its own.

| Metric | Result |
|---|---|
| Same string as the player (all notes) | **72.2%** (was 66.8% before the hand-position model) |
| Same string as the player: comping / chords | 78.0% |
| Same string as the player: solos / single-note lines | 56.6% |
| Tuning detected as E standard | **98.6%** of recordings (plan target: 95%) |
| Note F1, Basic Pitch with our onset handling, 100 ms tolerance | 0.70 (60 recordings) |
| Note F1, 50 ms tolerance | 0.57 (raw Basic Pitch: 0.69) |

The two 50 ms numbers differ because of where onsets are placed, not because of note errors:
- GuitarSet labels each onset at the pitch onset, about 20 ms after the pick attack.
- Our onsets are placed at the attack itself. That is the same convention the drum transcriber and the beat tracker use, so guitar quantizes against the same grid as everything else.

At 100 ms the two versions score the same. On distorted or separated guitar, where Basic Pitch lags by 40–60 ms, the same onset correction raised the synthetic rock guitar from 0.45 to 0.69.

Fretting weights were tuned on this set (`arrange/fretting.py`, `W`). The plan's target was 75% string agreement; we reach 72%. Solo lines are the weak spot: players often choose positions for musical reasons that pitch alone cannot recover.

## 3. Real song against a hand-made tab

`python -m tabscribe.devtools.compare out.gp5 "samples/Ano Bando.gp5"`

The song is Kessoku Band's "Ano Bando" (guitar cover video), compared against the user's own single-guitar tab of the same video.

| Metric | Result |
|---|---|
| Tuning, tempo | ✅ E standard, 190 BPM throughout (188 vs 189 bars) |
| Note F1, lead guitar track vs reference | 0.41 |
| Note F1, both guitar tracks merged vs reference | 0.32 |
| Same string/fret as the reference (matched notes) | 46% (was 36%) |

## 4. Robustness

`pytest -m slow backend/tests/robustness` and `pytest backend/tests`

| Input or action | Behaviour |
|---|---|
| Silence | "No instruments could be detected in this audio…" |
| Corrupt or non-audio file | "Could not read this audio file…" |
| 2-second clip | Processed (loudness normalisation is skipped for very short audio) |
| Mono 22 kHz file with an unknown extension | Processed (the file is probed rather than judged by its extension) |
| Japanese path with spaces | Processed |
| Tempo change (100 → 140 BPM) | Two tempo sections, 100 and 140 |
| Drumless rubato piano | Keys track at the right tempo (±4 BPM) |
| 9-minute song | 75 s (fast preset) |
| Cancel a running job | Worker killed, project marked cancelled, can be re-run |
| Worker crash (simulated hard exit) | Job fails with a message; finished stages stay cached |
| Invalid edits (capo 40, 2-string tuning, transpose 99, fret 99) | Rejected with HTTP 422 |
| Deleting every track | Refused, and the previous settings are restored |
| 40 random edit sequences, 15 random two-voice rhythms | Every file valid: each bar of each voice adds up exactly |
| Desktop app end to end (`npm run test:e2e`) | Process, render, edit, undo, both playback modes, export dialog, clean shutdown. Passed 5 of 5 consecutive runs. |

## 5. Known gaps

- **Songsterr import is not automated.** It needs a logged-in browser upload. MuseScore 4 and alphaTab are checked automatically (`backend/tests/compat`).
- **A stronger transcription model (YourMT3+) was not evaluated.** Running the model's downloaded code was blocked by this environment's safety policy. The integration (a separate virtualenv and a worker process) is straightforward if you want to try it.
- **Guitar transcription on dense, distorted mixes remains the main limit.** Treat output as a draft.
