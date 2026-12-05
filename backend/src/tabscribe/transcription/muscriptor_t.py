"""Optional MuScriptor note transcription for guitar and bass, run as a separate program.

MuScriptor (Kyutai, Mirelo, IRCAM; code MIT, model CC BY-NC 4.0 with extra terms) lives in
.tools/muscriptor with its own environment, and its model in models/muscriptor. Each user
must accept the model's terms themselves: scripts/setup-muscriptor.ps1. On five real songs it
scored 0.63 against 0.39 (guitar) and 0.78 against 0.54 (bass) for Basic Pitch.
"""

from __future__ import annotations

import bisect
import json
import os
import tempfile
from pathlib import Path

from tabscribe.config import MODELS_DIR, TOOLS_DIR
from tabscribe.project.ir import RawNote
from tabscribe.transcription.helper_process import run_helper

PYTHON = TOOLS_DIR / "muscriptor" / ".venv" / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python")
WORKER = Path(__file__).with_name("muscriptor_worker.py")
WEIGHTS = MODELS_DIR / "muscriptor" / "model.safetensors"
GUITAR = "clean_electric_guitar,distorted_electric_guitar"
BASS = "electric_bass"


def available() -> bool:
    return PYTHON.exists() and WEIGHTS.exists()


# Copies of a guitar stem that vote with it: (name, semitones the audio is moved). On 12 practice
# songs, keeping the notes found in at least 2 of the 4 runs lifted the guitar score from 0.62 to
# 0.66, better on 11 songs and worse on none, judged with each song (and each band) left out.
COPIES = (("left", 0), ("right", 0), ("down", -1))
VOTES_NEEDED = 2


def transcribe(stem: Path, instruments: str, id_prefix: str,
               timeout: float = 1800.0, vote: bool = False) -> list[RawNote]:
    """Notes of one separated stem. Raises if the program is missing or fails.
    With vote, the stem and its COPIES are transcribed and only notes most of them agree on stay."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    env.pop("PYTHONPATH", None)
    with tempfile.TemporaryDirectory() as d:
        runs = [(stem.resolve(), 0)] + (_copies(stem, Path(d)) if vote else [])
        outs = [Path(d) / f"notes{i}.json" for i in range(len(runs))]
        cmd = [str(PYTHON), str(WORKER), str(WEIGHTS), instruments]
        for (audio, _), out in zip(runs, outs):
            cmd += [str(audio), str(out)]
        for attempt in (1, 2):  # it has crashed once without a message; a second try worked
            code, err = run_helper(cmd, env, timeout * len(runs))
            if code == 0 and all(o.exists() for o in outs):
                break
            if attempt == 2:
                raise RuntimeError(f"MuScriptor failed (exit code {code}): " + err[-500:])
        lists = [[{**n, "pitch": n["pitch"] - shift} for n in json.loads(o.read_text(encoding="utf-8"))]
                 for (_, shift), o in zip(runs, outs)]
    raw = lists[0] if len(lists) == 1 else vote_notes(lists, VOTES_NEEDED)
    return to_notes(raw, id_prefix)


def _copies(stem: Path, folder: Path) -> list[tuple[Path, int]]:
    """Left only, right only and a semitone lower. None for a mono stem."""
    import librosa
    import numpy as np
    import soundfile as sf

    y, sr = sf.read(str(stem), dtype="float32", always_2d=True)
    if y.shape[1] != 2:
        return []
    out = []
    for name, shift in COPIES:
        if shift:
            z = np.stack([librosa.effects.pitch_shift(y[:, c], sr=sr, n_steps=shift)
                          for c in range(2)], 1)
        else:
            z = np.repeat(y[:, :1] if name == "left" else y[:, 1:], 2, 1)
        f = folder / f"{name}.flac"
        sf.write(str(f), z, sr)
        out.append((f, shift))
    return out


def vote_notes(lists: list[list[dict]], need: int, window: float = 0.05) -> list[dict]:
    """Notes found (same pitch, start within window) in at least `need` of the lists, each kept once.
    Earlier lists win, so the original run gives the timing where it has the note."""
    starts = []
    for notes in lists:
        by: dict[int, list[float]] = {}
        for n in notes:
            by.setdefault(n["pitch"], []).append(n["onset"])
        starts.append({p: sorted(t) for p, t in by.items()})

    def has(st: dict[int, list[float]], t: float, p: int) -> bool:
        a = st.get(p)
        if not a:
            return False
        i = bisect.bisect_left(a, t)
        return (i < len(a) and a[i] - t < window) or (i > 0 and t - a[i - 1] < window)

    kept: list[dict] = []
    taken: dict[int, list[float]] = {}
    for notes in lists:
        for n in notes:
            if any(abs(n["onset"] - t) < window for t in taken.get(n["pitch"], ())):
                continue
            if sum(has(st, n["onset"], n["pitch"]) for st in starts) >= need:
                kept.append(n)
                taken.setdefault(n["pitch"], []).append(n["onset"])
    return kept


def to_notes(raw: list[dict], id_prefix: str) -> list[RawNote]:
    raw = sorted(raw, key=lambda n: (n["onset"], n["pitch"]))
    return [RawNote(id=f"{id_prefix}{i}", onset=max(0.0, n["onset"]),
                    offset=max(n["offset"], n["onset"] + 0.05), pitch=n["pitch"], velocity=90,
                    confidence=0.8) for i, n in enumerate(raw)]


def is_bass_line(notes: list[RawNote], window: float = 0.04, max_share: float = 0.25) -> bool:
    """False when many notes start together: the bass stem then holds another instrument.
    Real songs stay under 3%; a test song with guitar leaking into the bass reached 92%."""
    on = sorted(n.onset for n in notes)
    if len(on) < 2:
        return True
    together = [i for i in range(len(on))
                if (i and on[i] - on[i - 1] < window)
                or (i + 1 < len(on) and on[i + 1] - on[i] < window)]
    return len(together) <= max_share * len(on)
