"""Derived, notation-ready score (ticks/strings/frets). Read by exporters and the preview.

Never edited directly: rebuilt from ScoreIR + Settings by the arrange stage.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

TICKS_PER_QUARTER = 960

# Notated duration values: 1 = whole, 2 = half, 4 = quarter, ... 64 = sixty-fourth
DurationValue = Literal[1, 2, 4, 8, 16, 32, 64]
TrackKind = Literal["fretted", "percussion", "pitched"]  # pitched = keys/vocals/other


class Duration(BaseModel):
    value: DurationValue = 4
    dotted: bool = False
    tuplet: tuple[int, int] | None = None  # (enters, times), e.g. (3, 2) triplet

    def ticks(self) -> int:
        t = TICKS_PER_QUARTER * 4 // self.value
        if self.dotted:
            t = t * 3 // 2
        if self.tuplet:
            enters, times = self.tuplet
            t = t * times // enters
        return t


class Bend(BaseModel):
    """Simplified bend: bend up to `semitones`, optionally releasing back to the note."""

    semitones: float  # peak bend amount
    release: bool = False


SlideKind = Literal["shift", "legato", "outDown", "outUp", "inBelow", "inAbove"]


class Techniques(BaseModel):
    palmMute: bool = False
    letRing: bool = False
    hammerOrPull: bool = False
    slides: list[SlideKind] = Field(default_factory=list)
    bend: Bend | None = None
    vibrato: bool = False
    ghost: bool = False
    accent: bool = False
    staccato: bool = False


class NNote(BaseModel):
    string: int  # 1 = highest-pitched string (GP convention)
    fret: int  # relative to capo; for percussion the GM drum note
    pitch: int  # sounding MIDI pitch
    velocity: int = 96
    tieIn: bool = False  # continues (tied from) the previous beat's note
    dead: bool = False  # muted "x" note (fret is still recorded)
    techniques: Techniques = Field(default_factory=Techniques)


class NBeat(BaseModel):
    startTick: int  # absolute
    duration: Duration
    isRest: bool = False
    notes: list[NNote] = Field(default_factory=list)
    lyric: str | None = None


class NVoice(BaseModel):
    beats: list[NBeat] = Field(default_factory=list)


class NMeasure(BaseModel):
    number: int  # 1-based
    startTick: int
    timeSig: tuple[int, int] = (4, 4)
    tempoBpm: int = 120
    startSec: float = 0.0
    voices: list[NVoice] = Field(default_factory=lambda: [NVoice()])


class NTrack(BaseModel):
    id: str
    name: str
    kind: TrackKind
    gmProgram: int = 25
    tuning: list[int] = Field(default_factory=lambda: [40, 45, 50, 55, 59, 64])  # low..high
    capo: int = 0
    showTab: bool = True
    showStd: bool = True
    measures: list[NMeasure] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class MeasureHeader(BaseModel):
    number: int
    startTick: int
    startSec: float
    timeSig: tuple[int, int]
    tempoBpm: int
    marker: str | None = None  # section name, e.g. "Chorus 1"


class NotatedScore(BaseModel):
    title: str
    artist: str | None = None
    keySignature: int = 0  # -7..7 (number of sharps; negative = flats)
    minor: bool = False
    measures: list[MeasureHeader] = Field(default_factory=list)
    tracks: list[NTrack] = Field(default_factory=list)
    lyricsTrackId: str | None = None
