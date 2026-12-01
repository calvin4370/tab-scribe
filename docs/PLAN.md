# tab-scribe — Implementation Plan

## Context
`tab-scribe` is a greenfield repo with only a README and one commit on `main`. The goal is a desktop app for personal use. It takes a **YouTube URL or an audio file** and:
- splits the song into instruments: vocals, lead guitar, rhythm guitar, bass, drums, keys, and an automatically identified "other";
- transcribes each instrument;
- writes a multi-track **Guitar Pro file** that opens in Songsterr and MuseScore, with guitar and bass shown as **tab plus standard notation**.

Decisions agreed with the user:

| Area | Decision |
|---|---|
| App | **Electron** desktop app (React + TypeScript) with a **Python FastAPI backend** spawned as a child process. Runs from the repo, set up by one script; installer is a later phase. |
| Output | **.gp5 first** (PyGuitarPro). Modern **.gp** later via alphaTab's `Gp7Exporter`. |
| Lead/rhythm | **Heuristic split** of one separated guitar stem, using note patterns plus stereo pan. No open-source local lead/rhythm separation model exists. |
| Editing | **Basic editing:** tempo/grid, time signature, tuning/capo, transpose, re-fret preferences, track rename/delete/merge/role, export selection. |
| Instruments | Core stems, plus audio tagging of the "other" stem, which is transcribed as one extra track when it's significant. |
| Vocals | **Melody staff plus lyrics** (Whisper). |
| Defaults | **Quality** preset (with a Fast option). Tuned for **rock/metal and pop**: drop tunings, palm mute, distorted guitars. |

Hardware: Windows 11, RTX 4070 Ti (12 GB), 31 GB RAM, Python 3.11.9, Node 25. ffmpeg is not installed yet; the setup script fetches a local copy.

## Repo layout
```
tab-scribe/
  scripts/  setup.ps1, dev.ps1, gen-types.ps1, doctor.ps1
  .tools/   (gitignored) ffmpeg, fluidsynth, soundfonts
  models/   (gitignored) model weights
  backend/  pyproject.toml, requirements.lock
    src/tabscribe/
      config.py doctor.py models_dl.py
      server/        app.py routes_projects.py routes_jobs.py ws.py auth.py lifecycle.py
      jobs/          runner.py worker.py events.py cache.py stages.py
      project/       store.py ir.py settings.py notated.py
      audio/         io.py ingest.py tuning_offset.py stereo.py
      separation/    base.py audio_sep.py presets.py
      analysis/      beats.py key.py tagging.py
      transcription/ base.py basic_pitch_t.py piano_t.py drums_adtof.py vocal_pitch.py vocal_notes.py lyrics.py postprocess.py
      arrange/       guitar_roles.py tuning_detect.py fretting.py chord_shapes.py drums_map.py instruments.py keys_strings.py techniques.py
      notation/      grid.py quantize.py durations.py voices.py build.py
      export/        gp5.py midi.py stems.py
    tests/ unit/ golden/ api/
    eval/  render.py run_eval.py guitarset.py baseline.json
  app/      electron-vite (React 18 + TS, Zustand, TanStack Query, Tailwind + Radix, @coderline/alphatab)
    src/main/     index.ts backend.ts protocol.ts ipc.ts gp7.ts(P4)
    src/preload/  index.ts
    src/shared/   ir.gen.ts (generated from pydantic) api-types.ts
    src/renderer/ routes/{Home,Processing,Project}.tsx, components/{TrackList,StemMixer,ScoreView,EditPanel,ExportDialog,ProgressList}.tsx, lib/{api,ws,audioEngine,timeMap,store,undo}.ts
```

## Architecture
- **Electron main** (`backend.ts`)
  - Spawns `backend/.venv/Scripts/python.exe -m tabscribe.server --port 0 --parent-pid <pid> --token <rand>` and waits for the JSON line `{"event":"ready","port":N}`. Timeout is 120 s, with a "warming up CUDA" splash.
  - On quit: `POST /shutdown`, then a tree-kill. Single-instance lock.
  - `media://` protocol serves stem FLACs (with Range support) from the projects root only.
- **Backend**
  - FastAPI bound to 127.0.0.1, with an `X-Token` header and a parent-PID watchdog.
  - Each job runs in its own spawned process, so crashes and OOMs are isolated and cancel is a kill. Only one GPU job runs at a time.
  - Progress events go over WebSocket and are also written to a log file.
  - Models load one at a time and unload after each stage, so everything fits in 12 GB.
  - `Separator`, `Transcriber`, `BeatTracker` and `Tagger` are pluggable interfaces, so models can be swapped and benchmarked.
- **API**
  - `POST /projects`, `GET /projects[/{id}]`, `POST /projects/{id}/run {fromStage?}`, `WS /ws/jobs/{id}` (progress and cancel)
  - `GET /projects/{id}/ir`, `PATCH /projects/{id}/settings` (returns a revision), `GET /projects/{id}/preview.gp5?rev=N`
  - `POST /projects/{id}/export`, `POST /shutdown`
- **Project folder**: `Documents\TabScribe\projects\<slug>-<hash8>\` holds:
  - `project.json` (meta, settings, cache manifest)
  - `source/` (original plus `mix.flac`), `stems/<separatorId>/*.flac`, `analysis/*.json`, `raw/*.json`
  - `ir.json`, `derived/{notated.json, preview.gp5}`, `exports/`
- **Caching**: each heavy stage's key is `sha256(input hashes, model_id, params, STAGE_VERSION)`. Re-runs and edits never repeat separation or transcription.

## Pipeline
**Heavy stages** (GPU, cached, run in the worker):
1. **ingest:** yt-dlp `bestaudio` (with Node as its JS runtime) or a local file, then ffmpeg to 44.1 kHz stereo FLAC with loudness normalization.
2. **tuning_offset:** `librosa.estimate_tuning`. If the recording is more than 15 cents off, resample it to concert pitch and rescale the times back.
3. **separate** with `audio-separator[gpu]`:
   - **Quality** (default): Mel-Band RoFormer for vocals/instrumental, then BS-RoFormer 6-stem on the instrumental, giving guitar, bass, drums, piano and other.
   - **Fast:** htdemucs_6s.
4. **beats:** Beat This! (`final0`, no DBN) for beats and downbeats.
5. **Per-stem transcription:**
   - guitar: Basic Pitch (with pitch bends) plus per-note stereo pan;
   - bass: Basic Pitch, made monophonic and octave-error-folded;
   - drums: ADTOF-pytorch (kick, snare, hi-hat, tom, cymbal);
   - piano: `piano_transcription_inference`;
   - other: PANNs Cnn14 tagging with an energy gate, then Basic Pitch;
   - vocals: RMVPE f0 to note segmentation, plus faster-whisper large-v3 word timestamps, `pyphen` syllables and DP alignment.
6. **key:** Krumhansl–Schmuckler on the transcribed notes.

**Light "arrange" stage** (CPU, under 1 s, reruns on every edit):
- IR + Settings → lead/rhythm split → tuning/capo detection → grid ops → quantize → fretting → durations/ties/tuplets → `NotatedScore` → `preview.gp5`

## Data model (`project/ir.py`, pydantic → TS via json-schema-to-typescript)
There are three layers:
1. **Raw IR** (seconds, never changed after a heavy stage):
   - `Source`; `RawGrid{beats[t,isDownbeat], bpm}`
   - `RawTrack{role, stem, transcriber, instrument guess (label, GM program, confidence), notes[onset, offset, pitch, velocity, confidence, bends, pan, drumClass], lyrics[Syllable]}`
   - `Detected{tuning, capo, key, timeSig, roleSplit}`
2. **Settings** (user edits, versioned, the undo stack): `gridOps[]`, `transpose`, `tempoMode`, and per track: name, role, tuning, capo, `FretPrefs`, visible/export/deleted/merged, showTab/showStd, GM program, role overrides by measure range.
3. **NotatedScore** (derived, 960 ticks per quarter):
   - measures carry time signature, integer BPM and startSec;
   - beats carry duration and tuplet, notes carry string, fret, tie and techniques, plus lyrics.

Both exporters and the preview read only `NotatedScore`.

## Key algorithms
- **Grid** (`notation/grid.py`)
  - Piecewise-linear time→tick mapping between beats. The renderer's `timeMap.ts` uses the same mapping for the playback cursor.
  - Edit ops: shift downbeat, ×2/÷2, time signature per measure range, constant tempo, nudge.
  - Time signature is the windowed mode of beats per downbeat.
  - Pickups are padded into a full measure.
  - GP5 tempo is integer only: one constant tempo if the beat spacing varies less than 3%, otherwise per-measure tempo with error diffusion so the score doesn't drift from the audio.
- **Quantize**
  - Picks a subdivision per beat (1/2/4/3/6, optionally 8) by minimizing squared timing error + a complexity penalty + a collision penalty.
  - Drum track and song-wide swing priors.
  - Snap to ticks; simultaneous notes merge into chords on polyphonic tracks, while monophonic tracks keep the strongest note.
  - Split at barlines and beats into notated values with ties and dotted values; triplets for s = 3 or 6.
- **Fretting** (Viterbi, `arrange/fretting.py`)
  - Candidates come from backtracking over strings with a span limit (top 24 kept).
  - Local cost: span, fret height, position preference, open strings and a bonus for matching a chord shape (open/CAGED, barre, power chord).
  - Transition cost: hand movement, weighted down across rests.
  - Unplayable notes are moved an octave, with a warning.
  - Bass uses the same algorithm.
- **Tuning/capo**
  - Each candidate tuning is scored by its fretting cost, penalties for notes below the lowest open string, a bonus when the lowest note equals the lowest open string, and a prior favouring common tunings.
  - Guitar candidates: E std, E♭ std, D std, Drop D, Drop C♯, Drop C, DADGAD, Open G/D, 7-string B. Bass candidates: E, E♭, D, Drop D, 5-string B.
  - Capo 1–7 is tried only for chord-heavy tracks.
  - The UI shows the detected tuning with its confidence and an override.
- **Lead/rhythm** (`arrange/guitar_roles.py`)
  1. Per-measure features: chord fraction, polyphony, median pitch, density, bends, rhythmic regularity, repetition.
  2. Weighted scores label each measure rhythm, lead, both or none, smoothed with a 4-state HMM.
  3. In "both" measures, a skyline rule sends monophonic notes above the chord cluster to lead and chords to rhythm.
  4. Per-note stereo pan breaks ties when it's informative. It is ignored for double-tracked rhythm.
  5. If lead is under 10% of notes, output a single "Guitar" track.
- **Vocals and lyrics**
  - f0 is segmented at unvoiced gaps, pitch jumps, onsets and word starts.
  - Each note's pitch is the median of its frames.
  - Syllables are aligned to notes per word by DP; extra notes are melisma.
  - GP5 lyrics go in one `LyricLine`. Melisma handling is settled in the Phase 2 compatibility check. GP7 per-beat lyrics fix it fully.
- **Other-stem tagging**
  - The stem is significant if more than 20% of 1 s frames are above −45 dBFS and the stem is no more than 18 dB below the mix.
  - PANNs labels are mapped through a whitelist to GM programs (strings, brass, sax, organ, synth lead/pad, …).
  - The same tagger picks the keys program (piano, e-piano, organ, synth).
  - A "guitar" tag on the other stem becomes an extra guitar track.
- **Non-fretted tracks in GP5**
  - Keys, vocals and other use a hidden 7-string "virtual tuning" `[37,44,51,58,65,72,79]`, so they display as standard notation only.
  - Drums are a percussion track on channel 9. Mapping: kick 36, snare 38, hi-hat 42, crash 49, ride 51 (steady cymbal hits); toms are clustered to 50/47/43.
- **Rock/metal priorities**
  - Drop-tuning candidates get a lower prior penalty when low notes go below E2.
  - The palm-mute heuristic (short decay plus low spectral centroid on chugs) moves up to Phase 2.
  - Golden fixtures include distorted power-chord riffs.

## UI (Electron renderer)
- **Home:** drop a file or paste a URL, choose the Quality/Fast preset, and see recent projects.
- **Processing:** stage list with status (queued, running, cached, done, failed), progress, elapsed time and cancel.
- **Project**
  - Track list: detected instrument, confidence, role, visibility and export toggles.
  - Stem mixer: WebAudio with solo/mute per stem, synced to the alphaTab cursor via `timeMap`, and a "stems vs MIDI synth" toggle.
  - alphaTab score view: tab plus standard notation, each toggleable per track.
  - Edit panel (Phase 3).
- **Export dialog:** .gp5, MIDI, and stems; .gp comes in Phase 4.

## Phased roadmap
**Phase 0: scaffolding and de-risking**
- **Build**
  - `setup.ps1`, which is idempotent:
    - checks Python 3.11, git, Node and nvidia-smi;
    - downloads ffmpeg, FluidSynth and the GeneralUser GS soundfont into `.tools`;
    - creates a venv and installs CUDA PyTorch (cu126), the locked requirements, models, `npm ci` and the doctor smoke test.
  - FastAPI with health check, ready line, token and watchdog.
  - Electron spawning and killing the backend.
  - IR/Settings models with TS type generation.
  - A `gp5.py` writer that takes a hand-built `NotatedScore`.
  - An alphaTab `ScoreView`.
- **Dependency check:** install all heavy dependencies into one venv and smoke-test every model on a 30 s clip: audio-separator, basic-pitch (ONNX), beat_this, ADTOF, piano transcription, faster-whisper (cuDNN DLLs), PANNs and RMVPE. Last resort for a conflict: a second venv run as a subprocess.
- **Verify**
  - `pytest` passes, including a gp5 round-trip parsed back with `guitarpro.parse`.
  - Doctor is all green.
  - Closing the app leaves no `python.exe` running.
  - The hand-built gp5 (capo, keys virtual tuning, tempo change, drums, lyrics) opens correctly in MuseScore 4, alphaTab and Songsterr, recorded in `docs/compat.md`.

**Phase 1: end-to-end MVP (one guitar track, bass and drums to gp5)**
- **Build**
  - Ingest (file and YouTube), tuning offset and the Quality/Fast separation presets.
  - Beat This!, Basic Pitch on guitar and bass, ADTOF, postprocessing.
  - Grid, quantize, durations, fretting with tuning detection.
  - gp5 and MIDI export.
  - Job runner, caching, WebSocket progress.
  - Home, Processing and Project screens, plus the export dialog.
- **Verify**
  - Unit tests: grid, quantize (jittered onsets recover the exact ticks; triplets detected), durations, fretting (known riffs, open chords, Drop D / E♭ fixtures), tuning detection.
  - Golden tests: 4 hand-authored MIDI songs (distorted power-chord riff, clean pop arpeggio and chords, bass line, drums), rendered with FluidSynth and scored with mir_eval.
    - Starting thresholds: beat F ≥ 0.90, drums F1 ≥ 0.80, bass F1 ≥ 0.75, guitar F1 ≥ 0.60.
    - Scores are stored in `eval/baseline.json`; a later drop of more than 5 points fails.
  - Re-running a project marks every stage cached and takes under 5 s.
  - Manual check on 3 real songs (1 from YouTube) against Songsterr: the file opens in MuseScore 4 and imports into Songsterr.

**Phase 2: full instrument set**
- **Build**
  - Vocals: RMVPE notes plus Whisper lyrics.
  - Keys transcription with program tagging.
  - Other-stem tagging and transcription.
  - Lead/rhythm split with stereo pan.
  - Capo and key detection, bends.
  - Palm-mute heuristic.
  - Optional YourMT3+ `Transcriber`, kept only if it beats the eval.
- **Verify**
  - Lead/rhythm on synthetic variants (panned L/R, both centered, alternating sections): ≥ 85% of notes on the correct role, with the right track count.
  - Tagging gets the top-1 instrument family right in 4 of 5 renders.
  - Vocal segmentation tests on synthetic f0 (vibrato, portamento, gaps).
  - Whisper word error rate ≤ 25% and ≥ 80% of syllables attached to a note on 3 real songs.
  - GuitarSet: guitar transcription F1, string-assignment accuracy, and E standard detected in at least 95% of cases.
  - Quality vs Fast A/B comparison.
  - Compatibility re-check in MuseScore, alphaTab and Songsterr.

**Phase 3: basic editing**
- **Build**
  - Settings PATCH reruns arrange and returns a new revision; the preview reloads and stays on the same measure.
  - Edit panel, global: BPM ×2/÷2, "measure 1 starts here", nudge, constant tempo, time signature per measure range, transpose, tempo mode.
  - Edit panel, per track: tuning (presets or custom), capo, max fret, preferred position, open-string preference, rename, role and GM program, tab/std toggles, visible/export, delete, merge, "measures X–Y → Lead/Rhythm".
  - Undo/redo (Ctrl+Z / Ctrl+Y); settings persist in `project.json`.
- **Verify**
  - Unit test for each edit op; ×2 then ÷2 and transpose ±12 return the original.
  - API test: PATCH, then GET the gp5, then parse it (e.g. capo 3 shifts every fret by −3).
  - Arrange takes under 1 s for a 5-minute, 7-track song.
  - Playwright `_electron` end-to-end: change capo, the score reloads, export, parse.

**Phase 4: .gp export, polish, packaging**
- **Build**
  - `.gp` export via alphaTab in Node (`gp7.ts`): load the gp5, patch in per-beat lyrics and names, write with `Gp7Exporter`.
  - Two drum voices; voice 2 for keys.
  - Slide and legato heuristics.
  - Stem export.
  - Optional installer: electron-builder with embedded Python and a first-run model download. Swap out non-commercial model weights if the app is ever distributed.
- **Verify**
  - The `.gp` opens in MuseScore 4 and Songsterr with lyrics on the right notes.
  - An alphaTab round-trip gives the same note count.
  - Full golden suite and GuitarSet eval show no regression.

## Top risks and mitigations
1. **Guitar transcription quality on distorted or dense mixes.** This decides how good the output is.
   - Mitigations: pluggable transcribers plus an eval harness from Phase 1, RoFormer separation, a YourMT3+ trial, confidence filtering.
   - Output is presented as a **draft** tab to refine.
2. **Windows dependency conflicts.** Mitigations: the Phase 0 dependency check, audio-separator instead of demucs, a locked requirements file, vendored small model code, `os.add_dll_directory` for cuDNN.
3. **GP5 limitations** (integer tempo, sequential lyrics, 7 strings, 2 voices). Mitigations: an early compatibility file test, tempo error diffusion, the virtual tuning, GP7 for exact lyrics.
4. **Beat tracking errors** (half/double tempo). Mitigations: the grid is decoupled from the notes, and grid edits rerun cheaply.
5. **Lead/rhythm misclassification.** Mitigations: HMM smoothing, single-track fallback, measure-range overrides, merge.
6. **VRAM/OOM.** Mitigations: one model at a time, chunked separation, isolated worker process, resume from the failed stage.
7. **YouTube extraction breaking.** Mitigations: one-click yt-dlp update, a clear error message, falling back to file upload.
8. **Orphaned Python processes.** Mitigations: parent-PID watchdog plus tree-kill on quit.
9. **Licences.** BS-RoFormer weights are non-commercial, which is fine for personal use. A model registry records each licence so models can be swapped before any distribution.

## Critical files
- `backend/src/tabscribe/project/ir.py`: IR, Settings and `NotatedScore`; the TS types are generated from it.
- `backend/src/tabscribe/notation/{grid,quantize,durations}.py`: the timing-to-notation core.
- `backend/src/tabscribe/arrange/{fretting,tuning_detect,guitar_roles}.py`: tab quality.
- `backend/src/tabscribe/export/gp5.py`: the PyGuitarPro writer.
- `app/src/main/backend.ts`, `app/src/renderer/components/ScoreView.tsx`, `app/src/renderer/lib/audioEngine.ts`: backend lifecycle, rendering, synced playback.
