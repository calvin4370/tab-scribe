"""Source separation via python-audio-separator.

Presets:
  quality: BS-Roformer-SW (6 stems: vocals, drums, bass, guitar, piano, other)
  fast:    htdemucs_6s (same 6 stems, faster, more bleed)
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

from tabscribe.config import MODELS_DIR, ensure_ffmpeg_on_path, free_gpu

STEMS = ["vocals", "drums", "bass", "guitar", "piano", "other"]

PRESETS: dict[str, dict] = {
    "quality": {"model": "BS-Roformer-SW.ckpt", "id": "bsrofo_sw"},
    "fast": {"model": "htdemucs_6s.yaml", "id": "htdemucs_6s"},
}


def separator_id(preset: str) -> str:
    return PRESETS[preset]["id"]


def _match_stem(filename: str) -> str | None:
    low = filename.lower()
    for s in STEMS:
        if f"({s})" in low or f"_{s}." in low or f"_{s}_" in low:
            return s
    return None


def separate(mix: Path, out_dir: Path, preset: str = "quality",
             progress: Callable[[float, str], None] | None = None) -> dict[str, Path]:
    """Separate `mix` into stems written as FLAC in out_dir. Returns stem -> path."""
    ensure_ffmpeg_on_path()
    from audio_separator.separator import Separator

    cfg = PRESETS[preset]
    out_dir.mkdir(parents=True, exist_ok=True)
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    if progress:
        progress(0.05, f"loading {cfg['model']}")
    sep = Separator(
        output_dir=str(work),
        output_format="FLAC",
        model_file_dir=str(MODELS_DIR / "separation"),
        log_level=30,
    )
    sep.load_model(model_filename=cfg["model"])
    if progress:
        progress(0.15, "separating")
    files = sep.separate(str(mix))
    result: dict[str, Path] = {}
    for f in files:
        fp = Path(f)
        if not fp.is_absolute():
            fp = work / fp
        stem = _match_stem(fp.name)
        if stem is None:
            continue
        dst = out_dir / f"{stem}.flac"
        shutil.move(str(fp), dst)
        result[stem] = dst
    shutil.rmtree(work, ignore_errors=True)
    del sep
    free_gpu()
    missing = [s for s in STEMS if s not in result]
    if missing:
        raise RuntimeError(f"separator produced no {missing} stems (got {sorted(result)})")
    if progress:
        progress(1.0, "done")
    return result
