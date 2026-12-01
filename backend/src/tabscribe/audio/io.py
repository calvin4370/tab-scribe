"""Audio file helpers built on ffmpeg + soundfile."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

from tabscribe.config import ffmpeg_exe

SR = 44100


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def to_flac(src: str | Path, dst: str | Path, *, normalize: bool = True,
            sr: int = SR, start: float | None = None, duration: float | None = None) -> Path:
    """Decode anything ffmpeg understands to 44.1 kHz stereo FLAC (optionally loudness
    normalised with EBU R128 to -16 LUFS so models see consistent levels)."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(src)]
    if duration is not None:
        cmd += ["-t", str(duration)]
    cmd += ["-vn", "-ac", "2"]
    # loudnorm works at 192 kHz internally: resample back inside the filter chain
    cmd += ["-af", f"loudnorm=I=-16:TP=-1.5:LRA=11,aresample={sr}" if normalize
            else f"aresample={sr}"]
    cmd += ["-ar", str(sr), "-sample_fmt", "s16", "-c:a", "flac", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    ok = r.returncode == 0 and dst.exists() and dst.stat().st_size >= 100
    if not ok and normalize:
        # loudnorm needs a few seconds of audio: very short clips go through un-normalised
        return to_flac(src, dst, normalize=False, sr=sr, start=start, duration=duration)
    if not ok:
        from tabscribe.errors import UserFacingError

        detail = (r.stderr or "").strip().splitlines()
        raise UserFacingError("Could not read this audio file. It may be damaged or not an "
                              f"audio file. ({detail[-1][:160] if detail else 'ffmpeg failed'})")
    return dst


def read_audio(path: str | Path, mono: bool = False, sr: int | None = None) -> tuple[np.ndarray, int]:
    """Return (audio, sr). Audio is float32, shape (n,) if mono else (n, channels)."""
    y, file_sr = sf.read(str(path), dtype="float32", always_2d=True)
    if mono:
        y = y.mean(axis=1)
    if sr and sr != file_sr:
        import librosa

        if mono:
            y = librosa.resample(y, orig_sr=file_sr, target_sr=sr)
        else:
            y = librosa.resample(y.T, orig_sr=file_sr, target_sr=sr).T
        file_sr = sr
    return y, file_sr


def write_audio(path: str | Path, y: np.ndarray, sr: int) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), y, sr)
    return path


def duration_sec(path: str | Path) -> float:
    info = sf.info(str(path))
    return info.frames / info.samplerate


def rms_db(y: np.ndarray) -> float:
    v = float(np.sqrt(np.mean(np.square(y)))) if y.size else 0.0
    return 20 * np.log10(max(v, 1e-9))


def write_json(path: str | Path, data) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)
    return path


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
