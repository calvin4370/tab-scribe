"""Paths, tools and device configuration (overridable with TABSCRIBE_* env vars)."""

from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _env_path(name: str, default: Path) -> Path:
    v = os.environ.get(name)
    return Path(v) if v else default


MODELS_DIR = _env_path("TABSCRIBE_MODELS", REPO_ROOT / "models")
TOOLS_DIR = REPO_ROOT / ".tools"
PROJECTS_DIR = _env_path("TABSCRIBE_PROJECTS",
                         Path.home() / "Documents" / "TabScribe" / "projects")


@lru_cache
def ffmpeg_exe() -> str:
    env = os.environ.get("TABSCRIBE_FFMPEG")
    if env:
        return env
    local = TOOLS_DIR / "ffmpeg" / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if local.exists():
        return str(local)
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("ffmpeg not found: run scripts/setup.ps1 or set TABSCRIBE_FFMPEG")
    return found


def ensure_ffmpeg_on_path() -> None:
    """Some libraries (audio-separator, yt-dlp, pydub) look ffmpeg up on PATH."""
    d = str(Path(ffmpeg_exe()).parent)
    if d not in os.environ.get("PATH", ""):
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


@lru_cache
def device() -> str:
    if os.environ.get("TABSCRIBE_DEVICE"):
        return os.environ["TABSCRIBE_DEVICE"]
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"


def free_gpu() -> None:
    import gc

    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass
