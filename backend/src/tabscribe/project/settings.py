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


class NoteEdit(BaseModel):
    """One hand-made change to a guitar or bass tab. See notation/note_edits.py."""

    op: Literal["remove", "put"]
    time: float = Field(ge=0, le=36000, allow_inf_nan=False)  # seconds in the song
    pitch: int = Field(ge=0, le=127)  # MIDI, before transposing
    string: int | None = Field(None, ge=1, le=7)  # 1 = highest; None = choose
    length: float = Field(0.5, ge=0.0625, le=16)  # quarter notes, for a put that starts a beat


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
    noteEdits: dict[str, list[NoteEdit]] = Field(default_factory=dict)  # by arranged track id

    def track(self, track_id: str) -> TrackSettings:
        return self.tracks.get(track_id) or TrackSettings()
