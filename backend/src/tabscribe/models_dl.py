"""Download model weights that their packages would otherwise fetch with `wget` (absent on
Windows). Run: python -m tabscribe.models_dl [--all]

Models fetched lazily by their own packages (audio-separator, Beat This!, faster-whisper,
ADTOF, torchcrepe, Basic Pitch) are warmed up by `tabscribe.doctor --smoke` instead.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

from tabscribe.config import MODELS_DIR

PANNS_DATA = Path.home() / "panns_data"  # panns_inference reads its labels from here

FILES = {
    "panns_cnn14": (
        MODELS_DIR / "panns" / "Cnn14_mAP=0.431.pth",
        "https://zenodo.org/record/3987831/files/Cnn14_mAP%3D0.431.pth?download=1",
        3e8,
    ),
    "panns_labels": (
        PANNS_DATA / "class_labels_indices.csv",
        "http://storage.googleapis.com/us_audioset/youtube_corpus/v1/csv/class_labels_indices.csv",
        1e4,
    ),
    "piano": (
        MODELS_DIR / "piano" / "note_F1=0.9677_pedal_F1=0.9186.pth",
        "https://zenodo.org/record/4034264/files/CRNN_note_F1%3D0.9677_pedal_F1%3D0.9186.pth?download=1",
        1.6e8,
    ),
}


def path(name: str) -> Path:
    return FILES[name][0]


def ensure(name: str, progress=None) -> Path:
    dst, url, min_size = FILES[name]
    if dst.exists() and dst.stat().st_size >= min_size:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "tab-scribe-model-downloader"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(done / total, f"downloading {dst.name}")
    if tmp.stat().st_size < min_size:
        tmp.unlink()
        raise RuntimeError(f"download of {name} looks truncated")
    tmp.replace(dst)
    return dst


def main(argv: list[str]) -> None:
    names = list(FILES) if (not argv or "--all" in argv) else argv
    def show(p: float, msg: str) -> None:
        print(f"  {msg} {p:5.0%}", end="\r", flush=True)

    for n in names:
        print(f"{n}: {ensure(n, show)}")


if __name__ == "__main__":
    main(sys.argv[1:])
