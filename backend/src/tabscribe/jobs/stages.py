"""The processing pipeline: heavy cached stages, then the light arrange stage.

Each stage has a cache key derived from its own version + params + the keys of the stages
it depends on (so changing an upstream stage invalidates everything downstream). Stage
outputs live in the project folder; the manifest in project.json records keys/outputs.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from tabscribe.audio.io import duration_sec, read_audio, read_json, rms_db, to_flac, write_json
from tabscribe.project.ir import (
    Detected,
    InstrumentGuess,
    RawGrid,
    RawNote,
    RawTrack,
    ScoreIR,
    Source,
    Syllable,
)
from tabscribe.project.store import Project, StageRecord

log = logging.getLogger(__name__)

Emit = Callable[[dict], None]


class Cancelled(Exception):
    pass


@dataclass
class Ctx:
    project: Project
    emit: Emit
    fell_back: set[str] = field(default_factory=set)  # stages that used the basic method

    def progress(self, stage: str, p: float, msg: str = "") -> None:
        self.emit({"type": "progress", "stage": stage, "status": "running",
                   "progress": float(min(max(p, 0.0), 1.0)), "message": msg})


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class Stage:
    name: str
    label: str
    version: int
    deps: list[str]
    run: Callable[[Ctx, dict], dict]  # (ctx, dep_outputs) -> outputs (json-able)
    params: Callable[[Project], dict] = lambda p: {}


# ---------------------------------------------------------------------------------------
# stage implementations
# ---------------------------------------------------------------------------------------

def st_ingest(ctx: Ctx, _deps: dict) -> dict:
    from tabscribe.audio.ingest import copy_file, download_youtube

    p = ctx.project
    src = p.meta.source
    srcdir = p.path("source")
    if src.kind == "youtube":
        ing = download_youtube(src.url or "", srcdir,
                               lambda f, m: ctx.progress("ingest", 0.8 * f, m))
    else:
        ing = copy_file(Path(src.path or ""), srcdir)
    ctx.progress("ingest", 0.85, "converting to FLAC")
    to_flac(ing.path, p.mix)
    dur = duration_sec(p.mix)
    with p.lock():
        p.reload()
        if p.meta.title in ("", "Untitled", "YouTube audio") or p.meta.title.startswith("http"):
            p.meta.title = ing.title
        p.meta.artist = p.meta.artist or ing.artist
        p.meta.durationSec = dur
        p.save()
    return {"mix": "source/mix.flac", "title": ing.title, "artist": ing.artist,
            "sourceId": ing.source_id, "duration": dur}


def st_tuning(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.audio.tuning_offset import THRESHOLD_CENTS, estimate_cents, rate_for, retune

    p = ctx.project
    cents = estimate_cents(p.mix)
    rate = 1.0
    work = "source/mix.flac"
    if abs(cents) > THRESHOLD_CENTS:
        rate = rate_for(cents)
        ctx.progress("tuning", 0.5, f"retuning {cents:+.0f} cents")
        retune(p.mix, p.path("source", "mix_tuned.flac"), rate)
        work = "source/mix_tuned.flac"
    return {"cents": cents, "rate": rate, "work": work}


def st_separate(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.audio.tuning_offset import unretune
    from tabscribe.separation.audio_sep import separate, separator_id

    p = ctx.project
    preset = p.meta.preset
    sid = separator_id(preset)
    out = p.stems_dir(sid)
    work = p.path(deps["tuning"]["work"])
    stems = separate(work, out, preset, lambda f, m: ctx.progress("separate", 0.9 * f, m))
    rate = deps["tuning"]["rate"]
    play: dict[str, str] = {}
    for name, path in stems.items():
        if rate != 1.0:  # stems for playback go back onto the original timeline
            dst = out / "play" / f"{name}.flac"
            unretune(path, dst, rate)
            play[name] = str(dst.relative_to(p.root)).replace("\\", "/")
        else:
            play[name] = str(path.relative_to(p.root)).replace("\\", "/")
    mix_db = rms_db(read_audio(p.mix, mono=True)[0])
    energy = {n: rms_db(read_audio(path, mono=True)[0]) for n, path in stems.items()}
    return {"sepId": sid,
            "stems": {n: str(path.relative_to(p.root)).replace("\\", "/")
                      for n, path in stems.items()},
            "play": play, "energyDb": energy, "mixDb": mix_db}


def st_beats(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.analysis.beats import track_beats

    p = ctx.project
    grid = track_beats(p.path(deps["tuning"]["work"]))
    grid = _retime_grid(grid, deps["tuning"]["rate"])
    write_json(p.path("analysis", "beats.json"), grid.model_dump(mode="json"))
    return {"file": "analysis/beats.json", "bpm": grid.bpmEstimate}


def _activity(ctx: Ctx, deps: dict, stem: str):
    from tabscribe.analysis.tagging import stem_activity

    sep = deps["separate"]
    return stem_activity(ctx.project.path(sep["stems"][stem]), sep["mixDb"])


def _muscriptor(ctx: Ctx, stem: Path, part: str, prefix: str) -> list[RawNote]:
    """Notes from the optional MuScriptor program; empty when missing or failing."""
    from tabscribe.config import free_gpu
    from tabscribe.transcription import muscriptor_t as mus

    if not mus.available():
        return []
    free_gpu()
    try:
        vote = _votes(ctx.project, part)
        if vote:
            ctx.progress(part, 0.1, "finding notes (4 listens)")
        notes = mus.transcribe(stem, mus.GUITAR if part == "guitar" else mus.BASS, prefix, vote=vote)
        return notes if part == "guitar" or mus.is_bass_line(notes) else []
    except Exception as e:  # optional tool: fall back to Basic Pitch
        log.warning("%s", e)
        ctx.fell_back.add(part)
        ctx.progress(part, 0.5, "MuScriptor failed, using the basic method")
        return []


def _votes(p: Project, part: str) -> bool:
    """Guitar on the Quality preset: several altered copies of the stem vote on each note."""
    return part == "guitar" and p.meta.preset != "fast"


def _muscriptor_params(_p: Project) -> dict:
    from tabscribe.transcription import muscriptor_t

    return {"muscriptor": muscriptor_t.available()}


def _guitar_params(p: Project) -> dict:
    return {**_muscriptor_params(p), "vote": _votes(p, "guitar")}


def st_guitar(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.audio.stereo import annotate_pan
    from tabscribe.transcription.basic_pitch_t import GUITAR, transcribe

    p = ctx.project
    stem = p.path(deps["separate"]["stems"]["guitar"])
    act = _activity(ctx, deps, "guitar")
    notes: list[RawNote] = []
    width, how = 0.0, "basic-pitch"
    if act.significant:
        from tabscribe.transcription.postprocess import refine_onsets

        notes = _muscriptor(ctx, stem, "guitar", "g")
        how = "muscriptor" if notes else "basic-pitch"
        if not notes:
            notes = refine_onsets(transcribe(stem, GUITAR, "g"), stem)
        ctx.progress("guitar", 0.7, "measuring stereo position")
        width = annotate_pan(stem, notes)
    notes = _retime(notes, deps["tuning"]["rate"])
    return _save_notes(p, "guitar", notes, extra={"width": width, "method": how,
                                                  "significant": act.significant})


def st_bass(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.transcription.basic_pitch_t import BASS, transcribe
    from tabscribe.transcription.postprocess import clean_bass, fix_bass_octaves, refine_onsets

    p = ctx.project
    act = _activity(ctx, deps, "bass")
    stem = p.path(deps["separate"]["stems"]["bass"])
    notes: list[RawNote] = []
    how = "basic-pitch"
    if act.significant:
        notes = refine_onsets(_muscriptor(ctx, stem, "bass", "b"), stem)
        how = "muscriptor" if notes else "basic-pitch"
        if not notes:
            notes = clean_bass(refine_onsets(transcribe(stem, BASS, "b"), stem, assume_lag=0.03))
            notes = fix_bass_octaves(notes, stem)
    return _save_notes(p, "bass", _retime(notes, deps["tuning"]["rate"]),
                       extra={"significant": act.significant, "method": how})


def st_drums(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.transcription.drums_adtof import transcribe_drums

    p = ctx.project
    act = _activity(ctx, deps, "drums")
    notes = transcribe_drums(p.path(deps["separate"]["stems"]["drums"])) \
        if act.significant else []
    return _save_notes(p, "drums", _retime(notes, deps["tuning"]["rate"]),
                       extra={"significant": act.significant})


def st_keys(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.analysis.tagging import tag_stem
    from tabscribe.transcription.piano_t import transcribe_keys

    p = ctx.project
    act = _activity(ctx, deps, "piano")
    if not act.significant:
        return _save_notes(p, "keys", [], extra={"significant": False})
    from tabscribe.analysis.tagging import family_of
    from tabscribe.transcription.basic_pitch_t import GUITAR, transcribe

    stem = p.path(deps["separate"]["stems"]["piano"])
    guess = tag_stem(stem)
    ctx.progress("keys", 0.3, f"identified {guess.label}")
    if family_of(guess.label) == "guitar":  # the separator put a guitar part in "piano"
        from tabscribe.transcription.postprocess import refine_onsets

        notes = refine_onsets(transcribe(stem, GUITAR, "k"), stem)
    else:
        if family_of(guess.label) not in ("keys", "synth", "mallets"):
            guess = tag_stem(stem, families={"keys", "synth", "mallets"})
        notes = transcribe_keys(stem)
    return _save_notes(p, "keys", _retime(notes, deps["tuning"]["rate"]),
                       extra={"significant": True, "instrument": guess.model_dump()})


def st_other(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.analysis.tagging import family_of, tag_stem
    from tabscribe.transcription.basic_pitch_t import GUITAR, MELODIC, transcribe

    p = ctx.project
    act = _activity(ctx, deps, "other")
    if not act.significant:
        return _save_notes(p, "other", [], extra={"significant": False})
    stem = p.path(deps["separate"]["stems"]["other"])
    guess = tag_stem(stem)
    ctx.progress("other", 0.4, f"identified {guess.label}")
    from tabscribe.transcription.postprocess import refine_onsets

    notes = refine_onsets(
        transcribe(stem, GUITAR if family_of(guess.label) == "guitar" else MELODIC, "o"), stem)
    return _save_notes(p, "other", _retime(notes, deps["tuning"]["rate"]),
                       extra={"significant": True, "instrument": guess.model_dump()})


def st_vocals(ctx: Ctx, deps: dict) -> dict:
    from tabscribe.transcription import ymt3
    from tabscribe.transcription.lyrics import align, transcribe_words
    from tabscribe.transcription.vocal_pitch import segment_notes, track_f0

    p = ctx.project
    act = _activity(ctx, deps, "vocals")
    if not act.significant:
        return _save_notes(p, "vocals", [], extra={"significant": False})
    stem = p.path(deps["separate"]["stems"]["vocals"])
    ctx.progress("vocals", 0.1, "transcribing lyrics")
    words, lang = transcribe_words(stem)
    ctx.progress("vocals", 0.6, "tracking melody")
    notes, how = None, "torchcrepe"
    if ymt3.available():
        try:
            notes, how = ymt3.transcribe_vocals(stem), "yourmt3"
        except Exception as e:  # optional tool: fall back to pitch tracking
            log.warning("%s", e)
            ctx.fell_back.add("vocals")
            ctx.progress("vocals", 0.7, "YourMT3+ failed, using the basic method")
    if not notes:
        how = "torchcrepe"
        notes = segment_notes(track_f0(stem), boundaries=[w.start for w in words])
    syllables = align(words, notes, lang)
    rate = deps["tuning"]["rate"]
    notes = _retime(notes, rate)
    syllables = [s.model_copy(update={"start": s.start * rate, "end": s.end * rate})
                 for s in syllables]
    write_json(p.path("raw", "lyrics.json"),
               {"language": lang, "words": [w.__dict__ for w in words],
                "syllables": [s.model_dump() for s in syllables]})
    return _save_notes(p, "vocals", notes, extra={"significant": True, "language": lang,
                                                  "method": how,
                                                  "lyrics": "raw/lyrics.json"})


def _vocals_params(_p: Project) -> dict:
    from tabscribe.transcription import ymt3

    return {"ymt3": ymt3.available()}


def st_ir(ctx: Ctx, deps: dict) -> dict:
    p = ctx.project
    ing = deps["ingest"]
    grid = RawGrid.model_validate(read_json(p.path(deps["beats"]["file"])))
    tracks: list[RawTrack] = []
    sep = deps["separate"]

    def add(role, stem, name, label, prog, transcriber, conf=1.0, alts=None, lyrics=None):
        d = deps[name]
        if not d.get("significant") or not d.get("count"):
            return
        notes = [RawNote.model_validate(n) for n in read_json(p.path(d["file"]))]
        inst = InstrumentGuess(label=label, gmProgram=prog, confidence=conf,
                               alternatives=alts or [])
        tracks.append(RawTrack(id=name, role=role, stem=stem, transcriber=transcriber,
                               instrument=inst, notes=notes, lyrics=lyrics or [],
                               stemEnergyDb=sep["energyDb"].get(stem, 0.0)))

    add("vocals", "vocals", "vocals", "Voice", 53,
        f"{deps['vocals'].get('method', 'torchcrepe')}+whisper",
        lyrics=[Syllable.model_validate(s) for s in
                read_json(p.path("raw", "lyrics.json"))["syllables"]]
        if deps["vocals"].get("lyrics") else None)
    add("guitar", "guitar", "guitar", "Electric Guitar", 29,
        deps["guitar"].get("method", "basic-pitch"))
    for name, role in (("keys", "keys"), ("other", "other")):
        inst = deps[name].get("instrument") or {}
        label = inst.get("label", name.title())
        stem = "piano" if name == "keys" else "other"
        if label in ("Guitar", "Electric Guitar", "Acoustic Guitar", "Steel Guitar"):
            role = "guitar"  # a guitar part the separator put into "other"/"piano"
        add(role, stem, name, label, inst.get("gmProgram", 0),
            "piano-transcription" if name == "keys" else "basic-pitch",
            inst.get("confidence", 0.5), inst.get("alternatives"))
    add("bass", "bass", "bass", "Bass", 33, deps["bass"].get("method", "basic-pitch"))
    add("drums", "drums", "drums", "Drums", 0, "adtof")

    from tabscribe.analysis.beats import fix_half_speed

    hits = [n.onset for t in tracks for n in t.notes
            if t.role == "bass" or (t.role == "drums" and n.drumClass in
                                    ("kick", "snare", "hihat"))]
    grid = fix_half_speed(grid, np.array(hits))

    if not tracks:
        from tabscribe.errors import UserFacingError

        raise UserFacingError("No instruments could be detected in this audio. Is it silent, "
                              "very quiet or only noise?")
    ir = ScoreIR(
        source=Source(kind=p.meta.source.kind, uri=p.meta.source.url or p.meta.source.path or "",
                      title=p.meta.title, artist=p.meta.artist, durationSec=ing["duration"],
                      sha256=str(ing["sourceId"]),
                      tuningOffsetCents=deps["tuning"]["cents"]),
        grid=grid, tracks=tracks, detected=Detected())
    p.save_ir(ir)
    return {"file": "ir.json", "tracks": [t.id for t in tracks]}


# ---------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------

def _retime(notes: list[RawNote], rate: float) -> list[RawNote]:
    if rate == 1.0:
        return notes
    out = []
    for n in notes:
        out.append(n.model_copy(update={
            "onset": n.onset * rate, "offset": n.offset * rate,
            "bends": [b.model_copy(update={"t": b.t * rate}) for b in n.bends]}))
    return out


def _retime_grid(grid: RawGrid, rate: float) -> RawGrid:
    if rate == 1.0:
        return grid
    return grid.model_copy(update={
        "beats": [b.model_copy(update={"t": b.t * rate}) for b in grid.beats],
        "bpmEstimate": grid.bpmEstimate / rate})


def _save_notes(p: Project, name: str, notes: list[RawNote], extra: dict | None = None) -> dict:
    f = p.path("raw", f"{name}.json")
    write_json(f, [n.model_dump(mode="json") for n in notes])
    return {"file": f"raw/{name}.json", "count": len(notes), **(extra or {})}


# ---------------------------------------------------------------------------------------
# registry and runner
# ---------------------------------------------------------------------------------------

STAGES: list[Stage] = [
    Stage("ingest", "Get audio", 1, [], st_ingest,
          lambda p: {"src": p.meta.source.model_dump()}),
    Stage("tuning", "Check tuning", 2, ["ingest"], st_tuning),
    Stage("separate", "Separate instruments", 1, ["tuning"], st_separate,
          lambda p: {"preset": p.meta.preset}),
    Stage("beats", "Find beats", 6, ["tuning"], st_beats),
    Stage("drums", "Transcribe drums", 1, ["separate"], st_drums),
    Stage("bass", "Transcribe bass", 8, ["separate"], st_bass, params=_muscriptor_params),
    Stage("guitar", "Transcribe guitar", 7, ["separate"], st_guitar,
          params=_guitar_params),
    Stage("keys", "Transcribe keys", 4, ["separate"], st_keys),
    Stage("other", "Identify other instruments", 4, ["separate"], st_other),
    Stage("vocals", "Transcribe vocals & lyrics", 2, ["separate"], st_vocals,
          params=_vocals_params),
    Stage("ir", "Assemble score", 6,
          ["ingest", "tuning", "separate", "beats", "drums", "bass", "guitar", "keys",
           "other", "vocals"], st_ir),
]
STAGE_BY_NAME = {s.name: s for s in STAGES}


STEMS_ONLY = ("ingest", "tuning", "separate")


def stage_plan(mode: str = "tabs") -> list[dict]:
    if mode == "stems":
        return [{"stage": s.name, "label": s.label} for s in STAGES if s.name in STEMS_ONLY]
    return [{"stage": s.name, "label": s.label} for s in STAGES] + [
        {"stage": "arrange", "label": "Write tabs"}]


FALLBACK = "-fallback"


def run_pipeline(project: Project, emit: Emit, from_stage: str | None = None,
                 should_cancel: Callable[[], bool] = lambda: False) -> None:
    ctx = Ctx(project, emit)
    keys: dict[str, str] = {}
    outputs: dict[str, dict] = {}
    force = False
    stems_only = project.meta.mode == "stems"
    for st in STAGES:
        if stems_only and st.name not in STEMS_ONLY:
            continue
        if st.name == from_stage:
            force = True
        if should_cancel():
            raise Cancelled()
        key = _key(st.name, st.version, st.params(project), [keys[d] for d in st.deps])
        keys[st.name] = key
        rec = project.meta.cache.get(st.name)
        if not force and rec and rec.key == key and _outputs_exist(project, rec.outputs):
            outputs[st.name] = rec.outputs
            emit({"type": "progress", "stage": st.name, "status": "cached", "progress": 1.0,
                  "message": ""})
            continue
        emit({"type": "progress", "stage": st.name, "status": "running", "progress": 0.0,
              "message": ""})
        t0 = time.time()
        try:
            out = st.run(ctx, {d: outputs[d] for d in _all_deps(st)})
        except Cancelled:
            raise
        except Exception as e:
            from tabscribe.errors import UserFacingError

            msg = str(e) if isinstance(e, UserFacingError) else f"{type(e).__name__}: {e}"
            emit({"type": "progress", "stage": st.name, "status": "failed", "progress": 0.0,
                  "message": msg, "trace": traceback.format_exc()})
            raise
        outputs[st.name] = out
        if st.name in ctx.fell_back:  # a changed key: the next run tries the better method again
            keys[st.name] = key = key + FALLBACK
        with project.lock():
            project.reload()
            project.meta.cache[st.name] = StageRecord(key=key, outputs=out,
                                                      finishedAt=time.time(),
                                                      seconds=time.time() - t0)
            project.save()
        emit({"type": "progress", "stage": st.name, "status": "done", "progress": 1.0,
              "message": f"{time.time() - t0:.1f}s"})

    if stems_only:
        return
    emit({"type": "progress", "stage": "arrange", "status": "running", "progress": 0.0,
          "message": ""})
    from tabscribe.jobs.arrange_io import rebuild

    rebuild(project)
    emit({"type": "progress", "stage": "arrange", "status": "done", "progress": 1.0,
          "message": ""})


def _all_deps(st: Stage) -> set[str]:
    out: set[str] = set()
    todo = list(st.deps)
    while todo:
        d = todo.pop()
        if d not in out:
            out.add(d)
            todo.extend(STAGE_BY_NAME[d].deps)
    return out


_FILE_EXTS = (".json", ".flac", ".wav", ".gp5", ".mid")


def _outputs_exist(project: Project, outputs: dict) -> bool:
    """Every file an output record points to must still exist."""
    def files(v):
        if isinstance(v, str) and v.endswith(_FILE_EXTS) and not v.startswith("http"):
            yield v
        elif isinstance(v, dict):
            for x in v.values():
                yield from files(x)

    return all(project.path(f).exists() for f in files(outputs))


__all__ = ["STAGES", "Cancelled", "run_pipeline", "stage_plan"]
