"""Optional MuScriptor note transcription for guitar and bass, run as a separate program.

MuScriptor (Kyutai, Mirelo, IRCAM; code MIT, model CC BY-NC 4.0 with extra terms) lives in
.tools/muscriptor with its own environment, and its model in models/muscriptor. Each user
must accept the model's terms themselves: scripts/setup-muscriptor.ps1. On five real songs it
scored 0.63 against 0.39 (guitar) and 0.78 against 0.54 (bass) for Basic Pitch.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from tabscribe.config import MODELS_DIR, TOOLS_DIR
from tabscribe.project.ir import RawNote

PYTHON = TOOLS_DIR / "muscriptor" / ".venv" / (
    "Scripts/python.exe" if os.name == "nt" else "bin/python")
WORKER = Path(__file__).with_name("muscriptor_worker.py")
WEIGHTS = MODELS_DIR / "muscriptor" / "model.safetensors"
GUITAR = "clean_electric_guitar,distorted_electric_guitar"
BASS = "electric_bass"


def available() -> bool:
    return PYTHON.exists() and WEIGHTS.exists()


def transcribe(stem: Path, instruments: str, id_prefix: str,
               timeout: float = 1800.0) -> list[RawNote]:
    """Notes of one separated stem. Raises if the program is missing or fails."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    env.pop("PYTHONPATH", None)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "notes.json"
        for attempt in (1, 2):  # it has crashed once without a message; a second try worked
            proc = subprocess.run(
                [str(PYTHON), str(WORKER), str(WEIGHTS), str(stem.resolve()), str(out),
                 instruments],
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if proc.returncode == 0 and out.exists():
                break
            if attempt == 2:
                raise RuntimeError(f"MuScriptor failed (exit code {proc.returncode}): "
                                   + proc.stderr.strip()[-500:])
        raw = json.loads(out.read_text(encoding="utf-8"))
    return to_notes(raw, id_prefix)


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
