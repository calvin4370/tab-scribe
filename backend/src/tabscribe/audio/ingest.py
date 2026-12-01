"""Get the source audio into the project: copy a local file or download from YouTube."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from tabscribe.config import ensure_ffmpeg_on_path, ffmpeg_exe

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".webm", ".mp4",
              ".mkv", ".wma", ".aiff", ".aif"}


@dataclass
class Ingested:
    path: Path
    title: str
    artist: str | None
    source_id: str  # sha256 of the file or "youtube:<id>"


def youtube_info(url: str) -> dict:
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)


def download_youtube(url: str, dst_dir: Path,
                     progress: Callable[[float, str], None] | None = None) -> Ingested:
    import yt_dlp

    ensure_ffmpeg_on_path()
    dst_dir.mkdir(parents=True, exist_ok=True)

    def hook(d):
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                progress(d.get("downloaded_bytes", 0) / total, "downloading audio")

    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(dst_dir / "original.%(ext)s"),
        "noplaylist": True,  # URLs copied from a mix/playlist still mean one video
        "quiet": True,
        "no_warnings": True,
        "progress_hooks": [hook],
        "ffmpeg_location": str(Path(ffmpeg_exe()).parent),
        "js_runtimes": {"node": {}},
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except TypeError:
        opts.pop("js_runtimes")
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    files = sorted(dst_dir.glob("original.*"))
    if not files:
        raise RuntimeError("YouTube download produced no audio file")
    title = info.get("track") or info.get("title") or "YouTube audio"
    artist = info.get("artist") or info.get("creator") or info.get("uploader")
    return Ingested(path=files[0], title=title, artist=artist,
                    source_id=f"youtube:{info.get('id')}")


def copy_file(src: Path, dst_dir: Path) -> Ingested:
    from tabscribe.audio.io import sha256_file

    from tabscribe.errors import UserFacingError

    if not src.exists():
        raise UserFacingError(f"The file {src} no longer exists.")
    if not _has_audio(src):
        raise UserFacingError(f"{src.name} does not contain audio that can be read.")
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / f"original{src.suffix.lower() or '.audio'}"
    shutil.copy2(src, dst)
    title, artist = _tags(dst) or (src.stem, None)
    return Ingested(path=dst, title=title, artist=artist, source_id=sha256_file(dst))


def _ffprobe() -> Path | None:
    probe = Path(ffmpeg_exe()).with_name(Path(ffmpeg_exe()).name.replace("ffmpeg", "ffprobe"))
    return probe if probe.exists() else None


def _has_audio(path: Path) -> bool:
    """Probe the file instead of trusting its extension."""
    import subprocess

    probe = _ffprobe()
    if probe is None:
        return path.suffix.lower() in AUDIO_EXTS
    r = subprocess.run([str(probe), "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=codec_type", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, timeout=60)
    return "audio" in r.stdout


def _tags(path: Path) -> tuple[str, str | None] | None:
    """Read title/artist tags with ffprobe (if present)."""
    import json
    import subprocess

    probe = Path(ffmpeg_exe()).with_name(Path(ffmpeg_exe()).name.replace("ffmpeg", "ffprobe"))
    if not probe.exists():
        return None
    try:
        out = subprocess.run([str(probe), "-v", "quiet", "-print_format", "json",
                              "-show_format", str(path)], capture_output=True, text=True,
                             timeout=30)
        tags = {k.lower(): v for k, v in json.loads(out.stdout)["format"].get("tags", {}).items()}
    except Exception:  # noqa: BLE001
        return None
    if "title" not in tags:
        return None
    return tags["title"], tags.get("artist")
