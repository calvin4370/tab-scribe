"""Optional YourMT3+ note transcription, run as a separate program.

It needs other package versions than the app, so it lives in .tools/yourmt3 with its own
environment (scripts/setup-yourmt3.ps1). Used for vocals only: on four real songs it scored
0.66 against 0.33 for pitch tracking, but it was worse than Basic Pitch on guitar and bass.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from tabscribe.config import TOOLS_DIR
from tabscribe.project.ir import RawNote

ROOT = TOOLS_DIR / "yourmt3"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
WORKER = Path(__file__).with_name("ymt3_worker.py")
CHECKPOINT = (ROOT / "amt" / "logs" / "2024"
              / "mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops"
              / "checkpoints" / "last.ckpt")


def available() -> bool:
    return PYTHON.exists() and CHECKPOINT.exists()


def monophonic(notes: list[RawNote], min_len: float = 0.03) -> list[RawNote]:
    """One note at a time: among notes starting together keep the longest, then cut each
    note where the next one starts."""
    out: list[RawNote] = []
    for n in sorted(notes, key=lambda x: (x.onset, -(x.offset - x.onset))):
        if out and n.onset - out[-1].onset < min_len:
            continue
        if out and out[-1].offset > n.onset:
            out[-1] = out[-1].model_copy(update={"offset": n.onset})
        out.append(n)
    return out


def transcribe_vocals(stem: Path, timeout: float = 900.0) -> list[RawNote]:
    """Vocal melody notes. Raises if the program is missing or fails."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "WANDB_MODE": "disabled"}
    env.pop("PYTHONPATH", None)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "notes.json"
        proc = subprocess.run(
            [str(PYTHON), str(WORKER), str(ROOT), str(stem.resolve()), str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0 or not out.exists():
            raise RuntimeError("YourMT3+ failed: " + proc.stderr.strip()[-500:])
        raw = json.loads(out.read_text(encoding="utf-8"))
    notes = [RawNote(id="", onset=n["onset"], offset=max(n["offset"], n["onset"] + 0.05),
                     pitch=n["pitch"], velocity=90, confidence=0.8)
             for n in raw if not n["is_drum"]]
    notes = monophonic(notes)
    return [n.model_copy(update={"id": f"v{i}"}) for i, n in enumerate(notes)]
