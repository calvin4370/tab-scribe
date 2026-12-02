"""The light "arrange" stage: ScoreIR + Settings -> NotatedScore.

Runs on every edit, so it must stay fast (no models, CPU only).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from tabscribe.analysis.key import detect_key, key_signature
from tabscribe.arrange.drums_map import map_drums
from tabscribe.arrange.fretting import W_BASS, assign_frets
from tabscribe.arrange.guitar_roles import split_roles
from tabscribe.arrange.keys_strings import VIRTUAL_TUNING, assign_strings
from tabscribe.arrange.techniques import connect_notes, note_techniques
from tabscribe.arrange.tuning_detect import (
    BASS_TUNINGS,
    GUITAR_TUNINGS,
    TuningGuess,
    band_tuning,
    detect_tuning,
)
from tabscribe.notation.grid import Grid, build_grid, measure_headers
from tabscribe.notation.layout import LEvent, layout
from tabscribe.notation.note_edits import apply_edits
from tabscribe.notation.quantize import Quantized, quantize_cached
from tabscribe.project.ir import Detected, RawTrack, ScoreIR
from tabscribe.project.notated import TICKS_PER_QUARTER, NNote, NotatedScore, NTrack, NVoice
from tabscribe.project.settings import Settings, TrackSettings

ROLE_ORDER = ["vocals", "lead_guitar", "rhythm_guitar", "guitar", "keys", "other", "bass",
              "drums"]
DEFAULT_NAMES = {"vocals": "Vocals", "lead_guitar": "Lead Guitar",
                 "rhythm_guitar": "Rhythm Guitar", "guitar": "Guitar", "bass": "Bass",
                 "drums": "Drums", "keys": "Keys", "other": "Other"}
DEFAULT_PROGRAMS = {"vocals": 53, "lead_guitar": 29, "rhythm_guitar": 30, "guitar": 29,
                    "bass": 33, "drums": 0, "keys": 0, "other": 48}
FRETTED = {"guitar", "lead_guitar", "rhythm_guitar", "bass"}
PITCHED = {"vocals", "keys", "other"}
MONOPHONIC = {"bass", "vocals"}
FEET = {35, 36, 44}  # kick drums and pedal hi-hat
COPY_SUFFIX = "@guitar"  # id of a guitar copy: "<source track id>@guitar"
COPYABLE = {"vocals", "keys", "other", "bass"}
KEYS_SPLIT = 60  # middle C: right hand above, left hand below


@dataclass
class TrackInfo:
    id: str
    name: str
    role: str
    instrument: str
    confidence: float
    tuningName: str | None = None
    tuningConfidence: float | None = None
    capo: int = 0
    noteCount: int = 0
    warnings: list[str] = field(default_factory=list)
    stem: str = ""


@dataclass
class ArrangeResult:
    score: NotatedScore
    detected: Detected
    tracks: list[TrackInfo]
    grid: Grid | None = None


def expand_tracks(ir: ScoreIR, settings: Settings, grid: Grid) -> tuple[list[RawTrack], dict]:
    """Apply deletes, role splits, role overrides and merges. Returns derived tracks."""
    split_info: dict = {}
    out: list[RawTrack] = []
    bounds = [(float(grid.beat_times[m.first_beat]),
               float(grid.beat_times[min(m.first_beat + m.n_beats, len(grid.beat_times) - 1)]),
               m.n_beats) for m in grid.measures]
    for t in ir.tracks:
        ts = settings.track(t.id)
        role = ts.role or t.role
        if role == "guitar" and ts.role is None:
            rs = split_roles(t.notes, bounds)
            split_info[t.id] = {"labels": rs.measure_labels, "single": rs.single_track}
            if not rs.single_track:
                out.append(t.model_copy(update={"id": f"{t.id}:rhythm", "role": "rhythm_guitar",
                                                "notes": rs.rhythm}))
                out.append(t.model_copy(update={"id": f"{t.id}:lead", "role": "lead_guitar",
                                                "notes": rs.lead}))
                continue
        out.append(t.model_copy(update={"role": role}))

    for t in list(out):  # extra guitar tabs of other parts (e.g. the vocal melody)
        if t.role in COPYABLE and settings.track(t.id).guitarCopy:
            out.append(_guitar_copy(t, settings.track(t.id + COPY_SUFFIX).octave))

    # measure-range role overrides move notes between the split guitar tracks
    by_id = {t.id: t for t in out}
    for t in list(out):
        ts = settings.track(t.id)
        for ov in ts.roleOverrides:
            target = next((x for x in out if x.role == ov.role and x.stem == t.stem
                           and x.id != t.id), None)
            if target is None:
                continue
            lo = bounds[max(0, ov.fromMeasure - 1)][0]
            hi = bounds[min(len(bounds), ov.toMeasure) - 1][1]
            moving = [n for n in t.notes if lo <= n.onset < hi]
            if moving:
                keep = [n for n in t.notes if not (lo <= n.onset < hi)]
                by_id[t.id] = t = t.model_copy(update={"notes": keep})
                by_id[target.id] = target.model_copy(
                    update={"notes": sorted(target.notes + moving, key=lambda n: n.onset)})
    out = [by_id[t.id] for t in out]

    # merges and deletes
    final: dict[str, RawTrack] = {t.id: t for t in out}
    for t in out:
        ts = settings.track(t.id)
        if ts.mergedInto and ts.mergedInto in final and ts.mergedInto != t.id:
            tgt = final[ts.mergedInto]
            final[tgt.id] = tgt.model_copy(update={"notes": sorted(tgt.notes + t.notes,
                                                                   key=lambda n: n.onset)})
            final.pop(t.id, None)
    result = [t for t in final.values() if not settings.track(t.id).deleted
              and not settings.track(t.id.split(":")[0]).deleted]
    result.sort(key=lambda t: (ROLE_ORDER.index(t.role) if t.role in ROLE_ORDER else 99, t.id))
    return result, split_info


def _guitar_copy(t: RawTrack, octave: int | None) -> RawTrack:
    """The same notes as a guitar part. The octave is the one that fits the fretboard best,
    the written one if several fit equally well."""
    low, high = GUITAR_TUNINGS["E Standard"][0][0], GUITAR_TUNINGS["E Standard"][0][-1] + 19
    if octave is None:
        octave = min((0, 1, -1, 2, -2, 3, -3), key=lambda o: sum(
            not low <= n.pitch + 12 * o <= high for n in t.notes))
    return t.model_copy(update={
        "id": t.id + COPY_SUFFIX, "role": "lead_guitar", "lyrics": [],
        "instrument": t.instrument.model_copy(update={
            "label": "Electric Guitar", "gmProgram": 27, "confidence": 1.0}),
        "notes": [n.model_copy(update={"pitch": n.pitch + 12 * octave}) for n in t.notes]})


def _ts(settings: Settings, track_id: str) -> TrackSettings:
    if track_id in settings.tracks:
        return settings.tracks[track_id]
    return settings.track(track_id.split(":")[0])


def _seven_string_tuning(tracks: list[RawTrack], settings: Settings, grid: Grid, prior,
                          swing: bool) -> TuningGuess | None:
    """Seven-string tuning for the guitar parts whose tuning the user did not set, if needed."""
    guesses, pitches, bass = [], [], []
    for t in tracks:
        if t.role not in FRETTED or t.id.endswith(COPY_SUFFIX):
            continue
        low = [n.pitch + settings.transpose for n in t.notes]
        if t.role == "bass":
            bass += low
            continue
        ts = _ts(settings, t.id)
        if ts.tuning:
            continue
        q = quantize_cached(grid, _transposed(t.notes, settings.transpose), polyphonic=True,
                            max_subdivision=settings.maxSubdivision, prior=prior, swing=swing)
        guesses.append(detect_tuning([(float(grid.time_at(e.tick)), e.pitches)
                                      for e in q.events], prefs=ts.fret))
        pitches.append(low)
    return band_tuning(guesses, pitches, bass)


def _transposed(notes, semitones: int):
    if not semitones:
        return notes
    return [n.model_copy(update={"pitch": n.pitch + semitones}) for n in notes]


def arrange(ir: ScoreIR, settings: Settings) -> ArrangeResult:
    grid = build_grid(ir.grid, max(ir.source.durationSec, 1.0), settings.gridOps)
    headers = measure_headers(grid, settings.tempoMode)
    tracks, split_info = expand_tracks(ir, settings, grid)
    detected = Detected(roleSplit=split_info)
    beat_period = float(np.median(np.diff(grid.beat_times)))

    # drums first: their subdivisions are a prior for everyone else
    drum_q: Quantized | None = None
    for t in tracks:
        if t.role == "drums" and t.notes:
            drum_q = quantize_cached(grid, t.notes, polyphonic=True,
                              max_subdivision=settings.maxSubdivision,
                              max_len_ticks=TICKS_PER_QUARTER)
    prior = drum_q.beat_subdiv if drum_q else None
    swing = bool(prior) and np.mean([s in (3, 6) for s in prior.values()]) > 0.6

    pitched_notes = [n for t in tracks if t.role != "drums"
                     and not t.id.endswith(COPY_SUFFIX) for n in t.notes]
    tonic, mode, kconf = detect_key(pitched_notes)
    tonic = (tonic + settings.transpose) % 12
    detected.key = (tonic, mode)  # type: ignore[assignment]
    detected.keyConfidence = kconf
    detected.timeSig = headers[0].timeSig if headers else (4, 4)

    shared = _seven_string_tuning(tracks, settings, grid, prior, swing)

    n_tracks: list[NTrack] = []
    infos: list[TrackInfo] = []
    lyrics_track_id = None
    for t in tracks:
        ts = settings.track(t.id) if t.id.endswith(COPY_SUFFIX) else _ts(settings, t.id)
        role = t.role
        is_copy = t.id.endswith(COPY_SUFFIX)
        default_name = DEFAULT_NAMES.get(role, role.title())
        if is_copy:
            source = next((x for x in tracks if x.id == t.id.removesuffix(COPY_SUFFIX)), None)
            default_name = DEFAULT_NAMES.get(source.role if source else t.stem, "Part")
            default_name += " (guitar tab)"
        mono = role in MONOPHONIC or (is_copy and t.stem in MONOPHONIC)
        info = TrackInfo(id=t.id, name=ts.name or default_name,
                         role=role, instrument=t.instrument.label,
                         confidence=t.instrument.confidence, stem=t.stem)
        notes = t.notes
        if role != "drums":
            notes = _transposed(notes, settings.transpose)

        events2: list[LEvent] | None = None  # second voice (drum kick / keys left hand)
        if role == "drums":
            mapped = map_drums(notes, beat_period)
            q = quantize_cached(grid, mapped, polyphonic=True, max_subdivision=settings.maxSubdivision,
                         max_len_ticks=TICKS_PER_QUARTER)
            # standard drum notation: hands (cymbals, snare, toms) up, feet (kick) down
            hands = [LEvent(e.tick, e.end_tick, _drum_notes([p for p in e.pitches
                                                             if p not in FEET]),
                            extra={"no_tie": True}) for e in q.events]
            feet = [LEvent(e.tick, e.end_tick, _drum_notes([p for p in e.pitches if p in FEET]),
                           extra={"no_tie": True}) for e in q.events]
            events = _extend_to_next([e for e in hands if e.notes], TICKS_PER_QUARTER)
            events2 = _extend_to_next([e for e in feet if e.notes], TICKS_PER_QUARTER)
            nt = NTrack(id=t.id, name=info.name, kind="percussion", gmProgram=0,
                        tuning=[0] * 6, showTab=False, showStd=True)
        elif role in FRETTED:
            q = quantize_cached(grid, notes, polyphonic=not mono,
                         max_subdivision=settings.maxSubdivision, prior=prior, swing=swing)
            ev_in = [(float(grid.time_at(e.tick)), e.pitches) for e in q.events]
            is_bass = role == "bass"
            if ts.tuning:
                tuning = ts.tuning
                table = BASS_TUNINGS if is_bass else GUITAR_TUNINGS
                info.tuningName = next((k for k, v in table.items() if v[0] == tuning), "Custom")
                info.tuningConfidence = 1.0
                capo_guess = 0
            elif is_copy:  # not a real guitar part: standard tuning is the sensible default
                info.tuningName, info.tuningConfidence = "E Standard", 1.0
                tuning, capo_guess = GUITAR_TUNINGS["E Standard"][0], 0
            else:
                # Capo is never guessed: band music (rock, metal, J-rock) almost never uses
                # one and a wrong guess makes the tab unreadable. Users set it manually.
                guess = shared if shared and not is_bass else detect_tuning(
                    ev_in, bass=is_bass, try_capo=False, prefs=ts.fret,
                    polyphonic=not is_bass)
                tuning, capo_guess = guess.tuning, guess.capo
                info.tuningName, info.tuningConfidence = guess.name, guess.confidence
            capo = ts.capo if ts.capo is not None else capo_guess
            fr = assign_frets(ev_in, tuning, capo, ts.fret, polyphonic=not is_bass,
                              weights=W_BASS if is_bass else None)
            info.warnings.extend(fr.warnings)
            events = []
            for e, fing in zip(q.events, fr.fingerings, strict=True):
                by_pitch = {p: (s, f) for s, f, p in fing.notes}
                nn = []
                for qn in e.notes:
                    p = qn.note.pitch
                    # pitches may have been moved by an octave to fit; match by pitch class
                    hit = by_pitch.get(p) or next(
                        ((s, f) for pp, (s, f) in by_pitch.items() if (pp - p) % 12 == 0), None)
                    if hit is None:
                        continue
                    s, f = hit
                    if any(x.string == s for x in nn):
                        continue
                    nn.append(NNote(string=s, fret=f, pitch=tuning[len(tuning) - s] + capo + f,
                                    velocity=qn.note.velocity,
                                    techniques=note_techniques(qn.note, role, e, grid)))
                if nn:
                    events.append(LEvent(e.tick, e.end_tick, nn,
                                         extra={"raw": [qn.note for qn in e.notes]}))
            if edits := settings.noteEdits.get(t.id):
                events, failed = apply_edits(events, edits, grid, tuning, capo,
                                             settings.transpose)
                if failed:
                    info.warnings.append(f"{failed} of your note edits no longer fit this tab")
            if role in ("guitar", "lead_guitar", "bass"):
                connect_notes(events)
            detected.tuning[t.id] = tuning
            detected.capo[t.id] = capo
            detected.tuningConfidence[t.id] = info.tuningConfidence or 0.0
            info.capo = capo
            nt = NTrack(id=t.id, name=info.name, kind="fretted",
                        gmProgram=DEFAULT_PROGRAMS.get(role, 29), tuning=tuning, capo=capo)
        else:  # vocals / keys / other
            q = quantize_cached(grid, notes, polyphonic=role not in MONOPHONIC,
                         max_subdivision=settings.maxSubdivision, prior=prior, swing=swing)
            events = []
            dropped = 0
            split = role == "keys"  # piano: right hand (voice 1) / left hand (voice 2)
            lower: list[LEvent] = []
            for e in q.events:
                groups = [[p for p in e.pitches if p >= KEYS_SPLIT],
                          [p for p in e.pitches if p < KEYS_SPLIT]] if split else [e.pitches]
                for gi, pitches in enumerate(groups):
                    if not pitches:
                        continue
                    placed, drop = assign_strings(pitches)
                    dropped += len(drop)
                    nn = [NNote(string=s, fret=f, pitch=p) for s, f, p in placed]
                    if not nn:
                        continue
                    end = e.end_tick
                    if split:  # let each hand sustain until its own next note
                        raw_off = max(qn.note.offset for qn in e.notes if qn.note.pitch in pitches)
                        end = max(end, _round_up(int(grid.tick_at(raw_off)), 240))
                    (events if gi == 0 else lower).append(LEvent(e.tick, end, nn))
            if split:
                events = _clip_to_next(events)
                events2 = _clip_to_next(lower) if lower else None
            if dropped:
                info.warnings.append(f"{dropped} notes outside the notation range were dropped")
            if role == "vocals" and t.lyrics:
                _attach_lyrics(t, q, events)
                lyrics_track_id = t.id
            nt = NTrack(id=t.id, name=info.name, kind="pitched",
                        gmProgram=DEFAULT_PROGRAMS.get(role, 0), tuning=VIRTUAL_TUNING,
                        showTab=False, showStd=True)

        if role in PITCHED or role in FRETTED:
            prog = t.instrument.gmProgram if t.instrument.label not in ("", "unknown") else None
            nt.gmProgram = ts.gmProgram if ts.gmProgram is not None else (prog or nt.gmProgram)
        nt.showTab = nt.showTab and ts.showTab
        nt.showStd = ts.showStd
        tuplets = {b for b, s in q.beat_subdiv.items() if s in (3, 6)}
        nt.measures = layout(grid, headers, events, tuplets)
        if events2:
            second = layout(grid, headers, events2, tuplets)
            for m, m2 in zip(nt.measures, second, strict=True):
                v2 = m2.voices[0]
                # a voice-2 bar of pure rests adds clutter: leave it empty
                m.voices = [m.voices[0], v2 if any(not b.isRest for b in v2.beats) else NVoice()]
        nt.warnings = info.warnings
        info.noteCount = sum(len(e.notes) for e in events) + sum(
            len(e.notes) for e in (events2 or []))
        n_tracks.append(nt)
        infos.append(info)

    score = NotatedScore(
        title=ir.source.title,
        artist=ir.source.artist,
        keySignature=key_signature(tonic, mode),
        minor=mode == "minor",
        measures=headers,
        tracks=n_tracks,
        lyricsTrackId=lyrics_track_id,
    )
    return ArrangeResult(score=score, detected=detected, tracks=infos, grid=grid)


def _extend_to_next(events: list[LEvent], cap: int) -> list[LEvent]:
    """Each event lasts until the next event of the same voice (capped)."""
    for a, b in zip(events, events[1:], strict=False):
        a.end_tick = max(a.tick + 1, min(b.tick, a.tick + cap))
    if events:
        events[-1].end_tick = events[-1].tick + min(cap, max(1, events[-1].end_tick -
                                                             events[-1].tick))
    return events


def _clip_to_next(events: list[LEvent]) -> list[LEvent]:
    for a, b in zip(events, events[1:], strict=False):
        a.end_tick = max(a.tick + 1, min(a.end_tick, b.tick))
    return events


def _round_up(tick: int, unit: int) -> int:
    return -(-tick // unit) * unit


def _drum_notes(pitches: list[int]) -> list[NNote]:
    return [NNote(string=i + 1, fret=p, pitch=p) for i, p in enumerate(sorted(set(pitches))[:6])]


def _attach_lyrics(track: RawTrack, q: Quantized, events: list[LEvent]) -> None:
    """Put each syllable on the event containing its note (or the nearest onset)."""
    note_to_tick = {qn.note.id: e.tick for e in q.events for qn in e.notes}
    ev_by_tick = {e.tick: e for e in events}
    for syl in track.lyrics:
        tick = note_to_tick.get(syl.noteId or "")
        if tick is None or tick not in ev_by_tick:
            continue
        ev = ev_by_tick[tick]
        ev.lyric = syl.text if ev.lyric is None else ev.lyric.rstrip("-") + syl.text


__all__ = ["ArrangeResult", "TrackInfo", "arrange"]
