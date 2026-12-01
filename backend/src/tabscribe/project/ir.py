"""Raw intermediate representation (IR).

Times are in seconds. Everything here is produced by the heavy (cached) pipeline stages
and is never mutated by user edits; edits live in `settings.py` and are applied by the
light "arrange" stage, which produces a `NotatedScore` (`notated.py`).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SCHEMA_VERSION = 1

Role = Literal[
    "vocals", "guitar", "lead_guitar", "rhythm_guitar", "bass", "drums", "keys", "other"
]
DrumClass = Literal["kick", "snare", "hihat", "tom", "cymbal"]
KeyMode = Literal["major", "minor"]


class Source(BaseModel):
    kind: Literal["file", "youtube"]
    uri: str
    title: str
    artist: str | None = None
    durationSec: float = 0.0
    sha256: str = ""
    tuningOffsetCents: float = 0.0


class Beat(BaseModel):
    t: float
    isDownbeat: bool = False


class RawGrid(BaseModel):
    beats: list[Beat] = Field(default_factory=list)
    bpmEstimate: float = 120.0
    confidence: float = 0.0


class PitchBend(BaseModel):
    t: float
    semitones: float  # relative to the note's pitch


class RawNote(BaseModel):
    id: str
    onset: float
    offset: float
    pitch: int  # MIDI; for drums the GM drum note
    velocity: int = 96
    confidence: float = 1.0
    bends: list[PitchBend] = Field(default_factory=list)
    pan: float | None = None  # -1 (left) .. 1 (right)
    drumClass: DrumClass | None = None


class Syllable(BaseModel):
    text: str
    start: float
    end: float
    wordStart: bool = True
    wordEnd: bool = True
    noteId: str | None = None


class InstrumentGuess(BaseModel):
    label: str
    gmProgram: int = 0
    confidence: float = 1.0
    alternatives: list[tuple[str, float]] = Field(default_factory=list)


class RawTrack(BaseModel):
    id: str
    role: Role
    stem: str
    transcriber: str
    instrument: InstrumentGuess
    notes: list[RawNote] = Field(default_factory=list)
    lyrics: list[Syllable] = Field(default_factory=list)
    stemEnergyDb: float = 0.0


class Detected(BaseModel):
    """Arrange-stage detections, shown as defaults in the UI and overridable in Settings."""

    tuning: dict[str, list[int]] = Field(default_factory=dict)  # track id -> low..high MIDI
    capo: dict[str, int] = Field(default_factory=dict)
    tuningConfidence: dict[str, float] = Field(default_factory=dict)
    key: tuple[int, KeyMode] = (0, "major")  # tonic pitch class, mode
    keyConfidence: float = 0.0
    timeSig: tuple[int, int] = (4, 4)
    roleSplit: dict[str, Any] = Field(default_factory=dict)


class ScoreIR(BaseModel):
    schemaVersion: int = SCHEMA_VERSION
    source: Source
    grid: RawGrid = Field(default_factory=RawGrid)
    tracks: list[RawTrack] = Field(default_factory=list)
    detected: Detected = Field(default_factory=Detected)
