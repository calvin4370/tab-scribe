"""User edit layer. Small, versioned, replaced wholesale on PATCH (client keeps undo stack)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from tabscribe.project.ir import Role

GridOpKind = Literal["shift_downbeat", "double", "halve", "set_timesig", "constant_tempo", "nudge"]


class GridOp(BaseModel):
    op: GridOpKind
    fromMeasure: int | None = None
    toMeasure: int | None = None
    value: Any = None


class FretPrefs(BaseModel):
    maxFret: int = 22
    position: int | None = None
    maxSpan: int = 4
    preferOpen: bool = True


class RoleOverride(BaseModel):
    fromMeasure: int
    toMeasure: int
    role: Role


class TrackSettings(BaseModel):
    name: str | None = None
    role: Role | None = None
    tuning: list[int] | None = None  # low..high MIDI; None = use detected
    capo: int | None = None
    fret: FretPrefs = Field(default_factory=FretPrefs)
    visible: bool = True
    export: bool = True
    deleted: bool = False
    mergedInto: str | None = None
    showTab: bool = True
    showStd: bool = True
    gmProgram: int | None = None
    roleOverrides: list[RoleOverride] = Field(default_factory=list)


class Settings(BaseModel):
    revision: int = 0
    gridOps: list[GridOp] = Field(default_factory=list)
    transpose: int = 0
    tempoMode: Literal["auto", "constant", "follow"] = "auto"
    maxSubdivision: Literal[4, 8] = 4
    tracks: dict[str, TrackSettings] = Field(default_factory=dict)

    def track(self, track_id: str) -> TrackSettings:
        return self.tracks.get(track_id) or TrackSettings()
