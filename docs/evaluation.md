# Accuracy and robustness

Measured on 2 December 2026 (RTX 4070 Ti), unless a line says otherwise.

**Read this first.** Section 000 is the latest check, on four unseen songs; section 00 is an earlier check on five others. The remaining sections use songs that settings were tuned on, or older versions of the app.

## 000. Four unseen songs (3 December 2026, commit `3025134`)

Same rules as section 00. No setting was changed after seeing these scores. A first run was thrown away unscored because a bug froze the helper models.

| Song | Guitar | Bass | Vocals | Keys |
|---|---|---|---|---|
| Imprisoned XII (Ave Mujica) | 0.40 | 0.48 | 0.29 | 0.42 |
| The Whole Blue World (Ave Mujica) | 0.73 | 0.97 | 0.39 | 0.30 |
| Distortion!! (Kessoku Band) | 0.62 | 0.92 | 0.74 | no tab |
| Never forget (Kessoku Band) | 0.71 | 0.95 | 0.74 | no tab |
| **Average** | **0.61** | **0.83** | **0.54** | **0.36** |

Luck gives about 0.11 for guitar and 0.02 for bass. Drums: kick 0.66–0.98, snare 0.55–0.96, cymbals 0.67–0.92, toms 0.55–0.71.

Imprisoned XII lines up poorly with its tab (local shifts up to 130 ms), so its scores are probably too low: guitar is 0.56 when 100 ms is allowed. The recording may also differ from the tab.

Strings and frets, counted only on notes whose pitch and time match. "Old" uses the same notes with the earlier tuning and bass fret rules:

| | Old | New |
|---|---|---|
| Guitar, same string and fret | 0.43 | 0.61 |
| Bass, same string and fret | 0.57 | 0.62 |

The whole guitar gain comes from The Whole Blue World (0.00 → 0.72, seven-string now detected); the other three did not change. Bass improved on all four. Place in the beat: guitar 0.78, bass 0.94.

**Fingering update after this check.** Guitar fingering now uses common hand shapes counted from 14 songs' tabs (`hand_shapes.json`), fewer open strings in chords and cheaper hand moves. All 14 songs were used to choose this, so there is no fair real-song score for the final settings yet.

| Same string as the tab or player | Before | After |
|---|---|---|
| 10 practice songs, app's own notes | 0.48 | 0.57 |
| 10 practice songs, string and fret | 0.44 | 0.52 |
| GuitarSet (360 recordings, not used to choose) | 0.72 | 0.75 |
| GuitarSet chords / solos | 0.78 / 0.57 | 0.81 / 0.56 |

Eight of the ten songs improved (three of them by 2 or 3 points); SALAD BOWL (0.62 to 0.59) and Ave Mujica (0.65 to 0.64) got slightly worse. Raven Sky improved on strings but not on frets (0.15 to 0.08); its tab is a custom score in E standard (see section 00), so it is no longer used. A nearby setting judged with each song left out (and also each band) gained 11 and 9 points on the tabs' own notes; the range of settings was narrowed after a first look at the same songs.

Problems seen:
- Two guitars: good on Distortion!! (97% and 90% on the right guitar) and Never forget (90% and 73%), but The Whole Blue World was not split. Imprisoned XII has too few rhythm-only notes to judge (24); half of its lead notes went to rhythm.
- The Whole Blue World: one of the two guitars is tuned to 7-string Drop A; the app uses 7-string B for both. Imprisoned XII: the bass has five strings; the app says four.

## 00. Five unseen songs, with and without MuScriptor

Scores run from 0 to 1. A note counts if its pitch is exact and it starts within 50 ms. Both columns use the same code (commit `3cc6688`); only MuScriptor is switched off or on. Vocals use YourMT3+ in both. No setting was changed after seeing these scores.

| Song | Guitar | Bass | Vocals | Keys |
|---|---|---|---|---|
| Raven Sky (Ado) | 0.32 → 0.53 | 0.60 → 0.87 | 0.66 | 0.56 |
| Crucifix X (Ave Mujica) | 0.25 → 0.67 | 0.35 → 0.73 | 0.61 | 0.53 |
| Symbol I △ (Ave Mujica) | 0.28 → 0.51 | 0.18 → 0.62 | 0.50 | 0.57 |
| Seishun Complex (Kessoku Band) | 0.50 → 0.75 | 0.70 → 0.90 | 0.59 | no tab |
| If I could be a constellation (Kessoku Band) | 0.54 → 0.68 | 0.63 → 0.89 | 0.67 | no tab |
| **Average** | **0.38 → 0.63** | **0.49 → 0.80** | **0.61** | **0.56** |

Matching notes by luck gives about 0.08 for guitar and 0.07 for bass. Low 7-string notes: 0.02 → 0.69 (Crucifix X) and 0.00 → 0.71 (Symbol I). Drums: kick 0.83–1.00, snare 0.86–0.96, cymbals 0.60–0.90, toms 0.34–0.81.

Note added 3 December 2026: the Raven Sky tab is a custom band score with both guitars in E standard, not a copy of the recording. The app wrote 126 guitar notes below E2; the tab has 109 of them one octave higher, so they are probably right. Counting them as right would lift Raven Sky guitar from 0.53 to 0.59. Its guitar tuning (app: Drop C#) should not be counted as wrong. The numbers in this file are unchanged.

**Musica and Raven Sky are custom scores, so neither is used any more** (no scoring, no learning; hand shapes were rebuilt without them). Without Raven Sky, the averages in this section become guitar 0.39 to 0.65 and bass 0.47 to 0.79. The fingering check, repeated on the other 12 songs with the final settings and each song's shapes learned from other songs: 0.57 to 0.69 same string as the tab, better on 11 songs and worse on none (0.69 also with the whole band left out). The settings were chosen using these songs.

App's own notes on the 8 remaining practice songs, before the tuning and fret changes against now: guitar string and fret 0.44 to 0.59, bass 0.50 to 0.59.

Problems seen:
- Tempo is doubled on Crucifix X (207 instead of 103) and Symbol I (235 instead of 118). The tempo fixes added in section 0 caused both: the half-speed rule on Crucifix X, the flipping-speed rule on Symbol I. The notes are still right, but the bars are half as long as in the tabs. Fixed since, in `f234031`.
- Guitar tuning is wrong on three of five songs: Crucifix X and one part each of Symbol I and Raven Sky. Bass tuning is wrong on Raven Sky and "constellation".
- On Crucifix X about 80% of notes land on the other guitar than in the tab. The tab does not label lead and rhythm, so the two may simply be swapped.
- The scores count notes only. They do not check strings, frets, rhythm notation or which guitar a note is on.

MuScriptor details:
- It is used for guitar and bass only. On the practice songs it was worse for vocals (0.57 against 0.66) and keys (0.04 against 0.63), and mixed for drums.
- It adds about 1 to 1.5 minutes per song. It crashed once without a message in about 17 songs; the app now tries twice and then uses Basic Pitch, with a message.
- When many bass notes start together, the bass stem probably holds another instrument, so the app uses Basic Pitch.
- Model terms: CC BY-NC 4.0 plus extra conditions, which each user accepts on Hugging Face. `setup-muscriptor.ps1` has not been tried on a clean PC.

## 0. Earlier round, before MuScriptor (commit `0650ca0`)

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
| Rock, two guitars | 0.99 | 0.99 | 0.97 | 0.85 |
| Pop | 0.99 | 1.00 | 0.93 | 0.97 |
| Drop D metal | 0.99 | 0.99 | 0.97 | 0.55 |
| Blues shuffle | 0.98 | 0.92 | 0.55 | 0.71 |

These are with MuScriptor. It found nothing in the separated Drop D guitar, and the shuffle bass stem held guitar, so those two parts use Basic Pitch.

Tuning and the lead/rhythm split were correct on all four. On the rock song, 92% of the transcribed guitar notes landed on the right part.

Limits of these songs:
- The code and the songs were developed together.
- Hi-hat and ride are scored as one group.
- The pop song first had strings, which were misidentified. They were replaced by a sax, which is tagged "Harmonica" and counted as correct because both are wind instruments.
- The lead/rhythm split was tested on only one mixed-audio case (guitars panned left and right).
- `eval/baseline-quality.json` still holds scores from 1 December, 20:23. The check allows drops of up to 0.05.

Plan targets: bass 0.75 is met on 3 of 4 songs; guitar 0.60 on 3 of 4.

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

### Repeated bars (tried 6 December 2026, not used)

Idea: a riff played several times should have the same notes each time, so the repeats could correct each other. Tested on the 12 practice songs, processor only.

- Finding repeats from the guitar sound matched only 6% of bars; finding them from the app's notes matched 70%.
- Wrong notes get less support from their repeats than right notes (47% vs 77%), but not enough to use. Removing poorly supported notes removed about two right notes for each wrong one (score -0.02 to -0.03). Adding notes most repeats have added about one wrong note for each right one (score -0.00 to -0.01).
- Reasons: real repeats differ (fills, variations), and the app tends to make the same mistake in every repeat.

### Voting between altered copies (6 December 2026, **in use** on the Quality preset)

The guitar stem is transcribed four times: as it is, left channel only, right channel only, and a semitone lower (the notes moved back up). A note is kept when at least two runs have it (same pitch, start within 50 ms). Each copy makes different mistakes, so voting removes some wrong notes and recovers missed ones.

| 12 practice songs, guitar | Right | Found | Score |
|---|---|---|---|
| One run (before) | 0.62 | 0.64 | 0.62 |
| Voting | 0.64 | 0.69 | 0.66 |

With each song left out to choose the combination: +0.029, better on 11, worse on none (worst +0.003). With each band left out: +0.031, same counts. Largest gains: POLARIS +0.08, Distortion!! +0.05. The guitar step takes about four times as long (POLARIS: about 5 minutes). The app's code gives the same notes as the experiment on POLARIS.

**Fresh check on four songs not used to choose it** (Alter Ego, KiLLKiSS, Yankeee, Guitar, Loneliness and Blue Planet): guitar 0.61 with one run, 0.64 with voting; all four better (+0.06, +0.01, +0.02, +0.03).

Rechecked on all 16 songs: +0.033, better on 16 of 16 (each band left out: +0.031, worst +0.008). Adding the GAPS guitar model (MIT, already on disk) as a fifth voter did not help (best +0.027).

With the current app on all 16 usable practice songs: guitar 0.65, bass 0.81 average. Lowest: Imprisoned XII (guitar 0.43, bass 0.48; it lines up poorly with its tab) and KiLLKiSS bass 0.49 (five-string bass).

### Tuning on 16 songs (6 December 2026)

Two guitar parts got Eb Standard with no note below E2 (POLARIS rhythm, The Whole Blue World), and a five-string bass then made it 7-string B. The penalty for tuning a guitar down without low notes is now 3.0 instead of 1.5. POLARIS: E Standard, string and fret 0.47 to 0.53. The Whole Blue World: E Standard (its 7-string tab never goes below E), 0.77 to 0.72. Average unchanged (0.589); tuning right on 14 of 16 instead of 13. Still wrong: KiLLKiSS and The Whole Blue World use 7-string Drop A, which their notes cannot show because neither plays below B.

### Cleaner guitar track (checked 6 December 2026)

The app's separator, BS-Roformer SW, has the best guitar score found (SDR 9.05 on MVSEP's guitar test, next best 7.51). The only dedicated guitar model found (becruily Mel-Band Roformer, 45 MB) has no published score or license. Nothing was downloaded.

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

After the changes in section 00, all 142 unit and API tests and the four computer-made songs passed. The slow edge-case-audio, MuseScore/alphaTab and desktop tests were not rerun. The tests cover silence, damaged files, very short clips, unusual formats, Japanese paths, tempo changes, cancelling, a crashing worker, invalid edits and random edits.

Edit times on a 5-minute, 7-track song: capo 0.45 s; transpose, tempo and nudge 1.1–1.2 s (target: under 1 s).

The desktop test (`npm run test:e2e`) runs off-screen and muted with its own profile, and stops if a window becomes visible. It passed on its one run in this mode. Before, it sometimes failed with a blank score. In the one failure where the window state was recorded, the window was hidden; alphaTab only draws what is visible. One earlier run that stopped after the undo step is still unexplained.

## 6. Not done

- Songsterr import.
- `setup-yourmt3.ps1` on a clean PC.
- Lyric error rate on three songs; instrument naming on five renders; the other lead/rhythm variants.
- Setup on a clean PC; `setup.ps1 -Dev`.
- Saving a file by clicking through the export dialog (the conversions are tested by script).
