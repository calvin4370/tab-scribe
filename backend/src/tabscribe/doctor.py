"""Environment check. `python -m tabscribe.doctor [--smoke]`

Without --smoke: verifies Python, GPU, ffmpeg, yt-dlp, Node and that every model package
imports and its weights are present. With --smoke: also runs the whole pipeline (fast preset)
on a generated 12 s clip, which downloads any remaining model weights.
"""

from __future__ import annotations

import importlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OK, WARN, FAIL = "ok", "warn", "FAIL"
rows: list[tuple[str, str, str]] = []


def check(name: str, fn) -> None:
    try:
        status, detail = fn()
    except Exception as e:  # noqa: BLE001
        status, detail = FAIL, f"{type(e).__name__}: {e}"
    rows.append((name, status, detail))


def _python():
    v = sys.version_info
    return (OK if (v.major, v.minor) == (3, 11) else WARN), sys.version.split()[0]


def _torch():
    import torch

    if torch.cuda.is_available():
        return OK, f"{torch.__version__}, {torch.cuda.get_device_name(0)}"
    return WARN, f"{torch.__version__}, no CUDA GPU: processing will be slow"


def _ffmpeg():
    from tabscribe.config import ffmpeg_exe

    out = subprocess.run([ffmpeg_exe(), "-version"], capture_output=True, text=True, timeout=20)
    return OK, out.stdout.splitlines()[0][:60]


def _ytdlp():
    import yt_dlp

    return OK, yt_dlp.version.__version__


def _node():
    node = shutil.which("node")
    if not node:
        return WARN, "Node.js not found (needed by yt-dlp for some YouTube videos)"
    return OK, subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()


def _imports():
    mods = ["audio_separator.separator", "basic_pitch.inference", "beat_this.inference",
            "adtof_pytorch", "piano_transcription_inference", "panns_inference",
            "faster_whisper", "torchcrepe", "librosa", "guitarpro", "mido", "pyphen"]
    bad = []
    for m in mods:
        try:
            if m == "panns_inference":
                from tabscribe.models_dl import ensure

                ensure("panns_labels")  # imported module reads this file
            importlib.import_module(m)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{m} ({type(e).__name__})")
    return (FAIL, "missing: " + ", ".join(bad)) if bad else (OK, f"{len(mods)} packages")


def _weights():
    from tabscribe.models_dl import FILES

    missing = [k for k, (p, _, size) in FILES.items() if not p.exists() or p.stat().st_size < size]
    return (WARN, "run: python -m tabscribe.models_dl --all (missing " + ", ".join(missing) + ")") \
        if missing else (OK, "piano, PANNs")


def make_smoke_wav(path: Path, seconds: int = 12) -> Path:
    """A short riff over a click track: enough for every pipeline stage to do real work."""
    import numpy as np
    import soundfile as sf

    sr = 44100
    t = np.arange(seconds * sr) / sr
    beat = 0.5
    y = np.zeros_like(t)
    for i, midi in enumerate([40, 43, 45, 47] * (seconds // 2)):
        s = int(i * beat * sr)
        e = min(len(y), s + int(0.45 * sr))
        if s >= len(y):
            break
        f = 440 * 2 ** ((midi - 69) / 12)
        seg = t[: e - s]
        y[s:e] += 0.3 * np.sign(np.sin(2 * np.pi * f * seg)) * np.exp(-seg * 3)
        y[s:s + 800] += 0.5 * np.random.default_rng(i).standard_normal(800) * np.exp(
            -np.arange(800) / 150)
    sf.write(str(path), np.stack([y, y], axis=1).astype(np.float32), sr)
    return path


def _smoke():
    from tabscribe.jobs.stages import run_pipeline
    from tabscribe.project.store import ProjectStore, SourceSpec

    with tempfile.TemporaryDirectory() as d:
        wav = make_smoke_wav(Path(d) / "smoke.wav")
        store = ProjectStore(Path(d) / "projects")
        p = store.create(SourceSpec(kind="file", path=str(wav)), "smoke", "fast")
        t0 = time.time()
        failed: list[str] = []
        run_pipeline(p, lambda ev: failed.append(ev["stage"]) if ev.get("status") == "failed"
                     else None)
        if failed:
            return FAIL, "failed stages: " + ", ".join(failed)
        ok = p.path("derived", "preview.gp5").exists()
        return (OK if ok else FAIL), f"pipeline ran in {time.time() - t0:.0f}s"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    check("python", _python)
    check("torch / GPU", _torch)
    check("ffmpeg", _ffmpeg)
    check("yt-dlp", _ytdlp)
    check("node", _node)
    check("model packages", _imports)
    check("model weights", _weights)
    if "--smoke" in sys.argv:
        check("pipeline smoke test", _smoke)
    width = max(len(n) for n, _, _ in rows)
    for name, status, detail in rows:
        print(f"  {name:<{width}}  [{status:^4}]  {detail}")
    return 1 if any(s == FAIL for _, s, _ in rows) else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--make-wav":
        print(make_smoke_wav(Path(sys.argv[2])))
        sys.exit(0)
    sys.exit(main())
