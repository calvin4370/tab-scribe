# tab-scribe

A desktop app that turns a song, from a YouTube link or an audio file, into a multi-track Guitar Pro file.

1. **Separates** the song into vocals, guitar, bass, drums, keys and "other", using RoFormer or Demucs models.
2. **Identifies** what is in the keys and "other" stems (for example piano, organ, synth, strings or sax) with an audio-tagging model.
3. **Splits** guitar into lead and rhythm tracks when two parts really play at the same time.
4. **Transcribes** every part:
   - guitar and bass: Basic Pitch
   - drums: ADTOF
   - keys: a high-resolution piano model
   - guitar and bass: MuScriptor if installed (`scripts\setup-muscriptor.ps1`), otherwise Basic Pitch
   - vocal melody: YourMT3+ if installed (`scripts\setup-yourmt3.ps1`), otherwise CREPE
   - lyrics: Whisper
   - beats and downbeats: Beat This!
5. **Writes the tabs**:
   - quantizes notes to the beat grid, including triplets and ties;
   - detects tuning (E standard, drop tunings, Eb, 7-string and others);
   - places notes on strings and frets, with bends, palm mutes and let-ring.
6. **Exports** `.gp`, `.gp5` and MIDI files, plus the audio stems. They open in Songsterr, MuseScore, Guitar Pro and TuxGuitar.

In the app you can play along with the separated recording, solo or mute instruments, and do basic editing, all with undo and redo:
- song-wide: tempo ×2 / ÷2, bar-line shift, time signature, transpose;
- per track: tuning, capo, fret position, lead/rhythm reassignment, rename, merge, delete.

> Automatic transcription produces a **draft**. Expect to fix things, especially fast or distorted guitar parts.

## Requirements

- Windows 10/11
- Python 3.11, Node.js 20+, Git
- An NVIDIA GPU with 8 GB or more is strongly recommended. Tab Scribe runs on the CPU too, but slowly.
- About 10 GB of disk space for the Python packages and models

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The script installs:
- ffmpeg, into `.tools\`
- a Python environment with CUDA PyTorch and the ML stack, into `backend\.venv`, from `backend\requirements.lock`
- the model weights, into `models\` (more download on first use)
- the desktop app

It finishes with a self-check. Re-running it is safe.

## Run

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1            # add -Shortcut for a desktop icon
```

Projects are stored in `Documents\TabScribe\projects`. You can change this with `TABSCRIBE_PROJECTS`.

There is also a command line:

```powershell
backend\.venv\Scripts\python.exe -m tabscribe.cli run "https://www.youtube.com/watch?v=..." --out song.gp5
backend\.venv\Scripts\python.exe -m tabscribe.doctor --smoke     # environment check
```

## Layout

```
app/       Electron + React UI (alphaTab renders and plays the tabs)
backend/   Python package `tabscribe`: FastAPI server, pipeline, models, notation, GP writer
docs/      PLAN.md (design), compat.md (Songsterr/MuseScore/alphaTab compatibility)
scripts/   setup.ps1, setup-yourmt3.ps1 and setup-muscriptor.ps1 (optional), start.ps1
```

### Pipeline

```
ingest → tuning check → separate → beats ┐
                                         ├─ drums / bass / guitar / keys / other / vocals+lyrics → IR
                                         └─ arrange (fast, re-runs on every edit): roles → tuning → grid → quantize → frets → .gp5
```

- **Heavy stages** run in an isolated worker process. Each is cached by a hash of its inputs, model and settings, so edits and re-runs only redo what changed.
- **The arrange stage** is pure CPU and takes about a second, so edits apply almost instantly.

## Development

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Dev   # adds FluidSynth + soundfont for accuracy tests
cd backend
.venv\Scripts\python.exe -m pytest                     # unit, API, fuzz and reader-compatibility tests (~15 s)
.venv\Scripts\python.exe -m pytest -m slow             # synthetic-song accuracy gates + robustness (~3 min, GPU)
.venv\Scripts\python.exe -m tabscribe.devtools.golden  # accuracy report on synthetic songs
.venv\Scripts\python.exe -m tabscribe.devtools.compare out.gp5 reference.gp5   # score against a reference tab
cd ..\app
npm run dev                                             # hot-reloading app
npm run build; npm run test:e2e                         # drives the real desktop app end to end
```

Accuracy and robustness results are in [docs/evaluation.md](docs/evaluation.md), and reader compatibility in [docs/compat.md](docs/compat.md).

## Notes

- Some separation weights are licensed for non-commercial use only, which is fine for personal use.
- Only transcribe music you have the right to use.
