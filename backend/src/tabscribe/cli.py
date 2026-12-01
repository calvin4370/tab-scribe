"""Command line: run the pipeline without the desktop app.

    python -m tabscribe.cli run <audio file | youtube url> [--fast] [--out file.gp5]
    python -m tabscribe.cli rearrange <project id> [--out file.gp5]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from tabscribe.jobs.stages import run_pipeline
from tabscribe.project.store import ProjectStore, SourceSpec


def _print(ev: dict) -> None:
    if ev.get("type") != "progress":
        return
    status = ev["status"]
    if status == "running" and ev.get("progress", 0) not in (0.0,):
        print(f"  {ev['stage']:<10} {ev['progress']:5.0%} {ev.get('message', '')}", end="\r")
        return
    print(f"  {ev['stage']:<10} {status:<8} {ev.get('message', '')}".ljust(70))
    if status == "failed" and ev.get("trace"):
        print(ev["trace"])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="tabscribe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("source")
    r.add_argument("--fast", action="store_true")
    r.add_argument("--out")
    r.add_argument("--title")
    ra = sub.add_parser("rearrange")
    ra.add_argument("project")
    ra.add_argument("--out")
    args = ap.parse_args(argv)
    store = ProjectStore()

    if args.cmd == "run":
        src = args.source
        if src.startswith(("http://", "https://")):
            from tabscribe.audio.ingest import youtube_info

            spec = SourceSpec(kind="youtube", url=src)
            title = args.title or youtube_info(src).get("title") or "YouTube audio"
        else:
            spec = SourceSpec(kind="file", path=str(Path(src).resolve()))
            title = args.title or Path(src).stem
        project = store.create(spec, title, "fast" if args.fast else "quality")
        print(f"project {project.id} in {project.root}")
        t0 = time.time()
        run_pipeline(project, _print)
        print(f"done in {time.time() - t0:.0f}s")
    else:
        from tabscribe.jobs.arrange_io import rebuild

        project = store.get(args.project)
        rebuild(project)
    out = project.path("derived", "preview.gp5")
    if args.out:
        shutil.copy2(out, args.out)
        out = Path(args.out)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
