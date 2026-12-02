"""User edit layer. Small, versioned, replaced wholesale on PATCH (client keeps undo stack)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from tabscribe.project.ir import Role

GridOpKind = Literal["shift_downbeat", "double", "halve", "set_timesig", "constant_tempo", "nudge"]


class GridOp(BaseModel):
    op: GridOpKind
    fromMeasure: int | None = None
    toMeasure: int | None = None
    value: Any = None


class FretPrefs(BaseModel):
    maxFret: int = Field(22, ge=5, le=24)
    position: int | None = Field(None, ge=0, le=24)
    maxSpan: int = Field(4, ge=2, le=8)
    preferOpen: bool = True


class RoleOverride(BaseModel):
    fromMeasure: int = Field(ge=1)
    toMeasure: int = Field(ge=1)
    role: Role


class TrackSettings(BaseModel):
    name: str | None = None
    role: Role | None = None
    tuning: list[int] | None = None  # low..high MIDI; None = use detected
    capo: int | None = Field(None, ge=0, le=12)
    fret: FretPrefs = Field(default_factory=FretPrefs)
    visible: bool = True
    export: bool = True
    deleted: bool = False
    mergedInto: str | None = None
    showTab: bool = True
    showStd: bool = True
    gmProgram: int | None = Field(None, ge=0, le=127)
    roleOverrides: list[RoleOverride] = Field(default_factory=list)
    guitarCopy: bool = False  # also write this part as an extra guitar tab
    octave: int | None = Field(None, ge=-3, le=3)  # guitar copies only; None = choose

    @field_validator("tuning")
    @classmethod
    def _tuning(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if not 4 <= len(v) <= 7 or any(not 16 <= p <= 80 for p in v):
            raise ValueError("tuning needs 4-7 strings with MIDI pitches between 16 and 80")
        return sorted(v)


class Settings(BaseModel):
    revision: int = 0
    gridOps: list[GridOp] = Field(default_factory=list)
    transpose: int = Field(0, ge=-24, le=24)
    tempoMode: Literal["auto", "constant", "follow"] = "auto"
    maxSubdivision: Literal[4, 8] = 4
    tracks: dict[str, TrackSettings] = Field(default_factory=dict)

    def track(self, track_id: str) -> TrackSettings:
        return self.tracks.get(track_id) or TrackSettings()
