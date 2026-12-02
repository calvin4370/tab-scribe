"""Project folders: one per song, holding source audio, stems, analysis, IR and exports.

    <projects>/<slug>-<id8>/
      project.json      meta, settings, stage cache manifest
      source/           original.<ext>, mix.flac (44.1 kHz stereo), mix_tuned.flac
      stems/<sepId>/    vocals|drums|bass|guitar|piano|other .flac
      analysis/ raw/    stage outputs (json)
      ir.json           ScoreIR
      derived/          notated.json, preview.gp5, tracks.json
      exports/
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from tabscribe.audio.io import read_json, write_json
from tabscribe.config import PROJECTS_DIR
from tabscribe.project.ir import ScoreIR
from tabscribe.project.settings import Settings

Preset = Literal["quality", "fast"]


Mode = Literal["tabs", "stems"]  # stems: only separate the instruments


class SourceSpec(BaseModel):
    kind: Literal["file", "youtube"]
    path: str | None = None
    url: str | None = None


class StageRecord(BaseModel):
    key: str
    outputs: dict[str, Any] = Field(default_factory=dict)
    finishedAt: float = 0.0
    seconds: float = 0.0


class ProjectMeta(BaseModel):
    id: str
    title: str
    artist: str | None = None
    source: SourceSpec
    preset: Preset = "quality"
    mode: Mode = "tabs"
    createdAt: float = Field(default_factory=time.time)
    updatedAt: float = Field(default_factory=time.time)
    status: Literal["new", "running", "ready", "failed"] = "new"
    error: str | None = None
    durationSec: float = 0.0
    settings: Settings = Field(default_factory=Settings)
    cache: dict[str, StageRecord] = Field(default_factory=dict)


_locks: dict[str, threading.Lock] = {}


def _slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    s = re.sub(r"[\s_-]+", "-", s)
    return s[:40] or "song"


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.meta = ProjectMeta.model_validate(read_json(root / "project.json"))

    # ---- paths ------------------------------------------------------------------
    @property
    def id(self) -> str:
        return self.meta.id

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    @property
    def mix(self) -> Path:
        return self.path("source", "mix.flac")

    def stems_dir(self, sep_id: str) -> Path:
        return self.path("stems", sep_id)

    # ---- persistence ------------------------------------------------------------
    def lock(self) -> threading.Lock:
        return _locks.setdefault(self.id, threading.Lock())

    def save(self) -> None:
        self.meta.updatedAt = time.time()
        write_json(self.root / "project.json", self.meta.model_dump(mode="json"))

    def reload(self) -> Project:
        self.meta = ProjectMeta.model_validate(read_json(self.root / "project.json"))
        return self

    def load_ir(self) -> ScoreIR | None:
        p = self.path("ir.json")
        return ScoreIR.model_validate_json(p.read_text(encoding="utf-8")) if p.exists() else None

    def save_ir(self, ir: ScoreIR) -> None:
        p = self.path("ir.json")
        tmp = p.with_suffix(".tmp")
        tmp.write_text(ir.model_dump_json(), encoding="utf-8")
        tmp.replace(p)


class ProjectStore:
    def __init__(self, root: Path = PROJECTS_DIR):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, source: SourceSpec, title: str, preset: Preset = "quality",
               mode: Mode = "tabs") -> Project:
        pid = f"{_slug(title)}-{uuid.uuid4().hex[:8]}"
        root = self.root / pid
        root.mkdir(parents=True)
        meta = ProjectMeta(id=pid, title=title, source=source, preset=preset, mode=mode)
        write_json(root / "project.json", meta.model_dump(mode="json"))
        return Project(root)

    def get(self, pid: str) -> Project:
        if not re.fullmatch(r"[\w-]+", pid):
            raise KeyError(pid)
        root = self.root / pid
        if not (root / "project.json").exists():
            raise KeyError(pid)
        return Project(root)

    def list(self) -> list[ProjectMeta]:
        out = []
        for d in self.root.iterdir():
            f = d / "project.json"
            if f.exists():
                try:
                    out.append(ProjectMeta.model_validate(read_json(f)))
                except Exception:  # noqa: BLE001 - skip corrupt projects in listings
                    continue
        return sorted(out, key=lambda m: -m.updatedAt)

    def delete(self, pid: str) -> None:
        import shutil

        p = self.get(pid)
        shutil.rmtree(p.root)
