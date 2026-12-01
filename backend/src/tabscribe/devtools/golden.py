"""Golden end-to-end evaluation on synthetic songs with known ground truth.

Songs are generated as MIDI, each instrument rendered separately with FluidSynth (so we can
pan them), mixed, and run through the real pipeline. We then score:

  beats (F-measure), drums (onset F1 per class), bass / guitar notes (onset+pitch F1 on the
  raw transcription), lead/rhythm assignment accuracy, tuning detection, instrument tagging.

    python -m tabscribe.devtools.golden [--preset quality|fast] [--only NAME] [--update-baseline]

Results go to backend/eval/results/<timestamp>.json; the run fails if a metric drops more than
0.05 below backend/eval/baseline.json.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import mido
import numpy as np

from tabscribe.config import REPO_ROOT

EVAL_DIR = REPO_ROOT / "backend" / "eval"
FLUIDSYNTH = REPO_ROOT / ".tools" / "fluidsynth" / "bin" / "fluidsynth.exe"
SOUNDFONT = REPO_ROOT / ".tools" / "soundfonts" / "GeneralUser-GS.sf2"
SR = 44100
TPQ = 480

KICK, SNARE, HAT, OPEN_HAT, CRASH, RIDE, TOM_H, TOM_L = 36, 38, 42, 46, 49, 51, 50, 43
DRUM_CLASS = {KICK: "kick", SNARE: "snare", HAT: "hihat", OPEN_HAT: "hihat", CRASH: "cymbal",
              RIDE: "cymbal", TOM_H: "tom", TOM_L: "tom"}


@dataclass
class Part:
    name: str
    program: int
    notes: list[tuple[float, float, int, int]] = field(default_factory=list)  # beat, dur, pitch, vel
    pan: float = 0.0  # -1 left .. 1 right
    drums: bool = False
    role: str = ""  # lead / rhythm / bass / drums / keys / other
    gain: float = 1.0


@dataclass
class Song:
    name: str
    bpm: float
    bars: int
    parts: list[Part]
    tuning: list[int]
    beats_per_bar: int = 4
    expect_other: str | None = None  # family expected from the "other" tagger
    expect_split: bool = False  # two simultaneous guitar parts present?

    @property
    def spb(self) -> float:
        return 60.0 / self.bpm


# ---------------------------------------------------------------------------------------
# songs
# ---------------------------------------------------------------------------------------

def _drums_rock(bars: int, start_bar: int = 0, double_kick: bool = False) -> list:
    out = []
    for b in range(start_bar, bars):
        base = b * 4
        if b % 4 == 0:
            out.append((base, 0.5, CRASH, 110))
        for e in range(8):
            t = base + e * 0.5
            if not (b % 4 == 0 and e == 0):
                out.append((t, 0.25, HAT, 80))
            if double_kick:
                out.append((t, 0.25, KICK, 105))
            elif e in (0, 4, 5):
                out.append((t, 0.25, KICK, 110))
            if e in (2, 6):
                out.append((t, 0.25, SNARE, 115))
    return out


def song_rock() -> Song:
    bars, chords = 16, [40, 43, 45, 48]  # E5 G5 A5 C5
    rhythm, bass, lead = [], [], []
    for b in range(bars):
        root = chords[(b // 2) % 4]
        for e in range(8):
            t = b * 4 + e * 0.5
            for p in (root, root + 7, root + 12):
                rhythm.append((t, 0.45, p, 100))
            bass.append((t, 0.45, root - 12, 100))
    scale = [64, 67, 69, 71, 74, 76, 79]
    rng = np.random.default_rng(7)
    for b in range(8, bars):  # lead joins in the second half, on top of the rhythm part
        t = b * 4.0
        while t < (b + 1) * 4:
            d = float(rng.choice([0.5, 0.5, 1.0, 0.25]))
            lead.append((t, d * 0.95, int(rng.choice(scale)), 105))
            t += d
    return Song("rock_two_guitars", 120, bars, [
        Part("Rhythm", 30, rhythm, pan=-0.7, role="rhythm"),
        Part("Lead", 29, lead, pan=0.7, role="lead", gain=1.2),
        Part("Bass", 33, bass, role="bass"),
        Part("Drums", 0, _drums_rock(bars), drums=True, role="drums"),
    ], tuning=[40, 45, 50, 55, 59, 64], expect_split=True)


def song_pop() -> Song:
    bars = 16
    shapes = {  # open-position chords (C, G, Am, F)
        "C": [48, 52, 55, 60, 64], "G": [43, 47, 50, 55, 59, 67],
        "Am": [45, 52, 57, 60, 64], "F": [41, 48, 53, 57, 60, 65]}
    order = ["C", "G", "Am", "F"]
    gtr, piano, bass, strings = [], [], [], []
    for b in range(bars):
        ch = shapes[order[b % 4]]
        for e in range(8):  # arpeggio
            gtr.append((b * 4 + e * 0.5, 0.48, ch[[0, 2, 3, 4, 3, 2, 1, 2][e] % len(ch)], 90))
        for p in ch[1:4]:
            piano.append((b * 4, 3.9, p + 12, 70))
        for q in range(4):
            bass.append((b * 4 + q, 0.9, ch[0] - 12, 95))
        for k, step in enumerate((0, 2, 4, 2)):  # sax melody: two notes per half bar
            strings.append((b * 4 + k, 0.9, ch[step % len(ch)] + 24, 100))
    return Song("pop_clean", 96, bars, [
        Part("Guitar", 25, gtr, pan=-0.2, role="rhythm"),
        Part("Piano", 0, piano, pan=0.2, role="keys", gain=0.9),
        Part("Sax", 65, strings, role="other", pan=0.3, gain=1.2),
        Part("Bass", 33, bass, role="bass"),
        Part("Drums", 0, _drums_rock(bars), drums=True, role="drums", gain=0.8),
    ], tuning=[40, 45, 50, 55, 59, 64], expect_other="wind")


def song_dropd() -> Song:
    bars = 16
    riff = [(0, 38), (0.5, 38), (1, 38), (1.5, 41), (2, 38), (2.5, 38), (3, 43), (3.5, 40)]
    gtr, bass = [], []
    for b in range(bars):
        for t, root in riff:
            beat = b * 4 + t
            chord = (root, root + 7, root + 12) if root != 38 or t in (0, 2) else (root,)
            for p in chord:
                gtr.append((beat, 0.3 if len(chord) == 1 else 0.45, p, 105))
            bass.append((beat, 0.4, root - 12, 105))
    return Song("dropd_metal", 150, bars, [
        Part("Guitar", 30, gtr, role="rhythm"),
        Part("Bass", 33, bass, role="bass"),
        Part("Drums", 0, _drums_rock(bars, double_kick=False), drums=True, role="drums"),
    ], tuning=[38, 45, 50, 55, 59, 64])


def song_shuffle() -> Song:
    bars = 12
    gtr, bass, drums = [], [], []
    roots = [40, 40, 45, 40, 47, 45, 40, 47, 40, 40, 45, 40]  # 12-bar blues in E
    for b in range(bars):
        root = roots[b]
        for q in range(4):
            for k, frac in enumerate((0.0, 2 / 3)):  # long-short shuffle
                t = b * 4 + q + frac
                top = root + (7 if q % 2 == 0 else 9)
                for p in (root, top):
                    gtr.append((t, 0.6 if k == 0 else 0.3, p, 95))
                bass.append((t, 0.6 if k == 0 else 0.3, root - 12, 95))
                drums.append((t, 0.2, RIDE if k == 0 else HAT, 85))
            drums.append((b * 4 + q, 0.2, KICK if q % 2 == 0 else SNARE, 110))
    return Song("blues_shuffle", 100, bars, [
        Part("Guitar", 26, gtr, role="rhythm"),
        Part("Bass", 32, bass, role="bass"),
        Part("Drums", 0, drums, drums=True, role="drums"),
    ], tuning=[40, 45, 50, 55, 59, 64])


SONGS = {s.__name__.replace("song_", ""): s for s in (song_rock, song_pop, song_dropd,
                                                       song_shuffle)}


# ---------------------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------------------

def _part_midi(song: Song, part: Part, path: Path) -> None:
    mid = mido.MidiFile(type=0, ticks_per_beat=TPQ)
    tr = mido.MidiTrack()
    mid.tracks.append(tr)
    ch = 9 if part.drums else 0
    tr.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(song.bpm), time=0))
    if not part.drums:
        tr.append(mido.Message("program_change", program=part.program, channel=ch, time=0))
    evs = []
    for beat, dur, pitch, vel in part.notes:
        evs.append((int(beat * TPQ), 1, mido.Message("note_on", note=pitch, velocity=vel,
                                                     channel=ch)))
        evs.append((int((beat + dur) * TPQ), 0, mido.Message("note_off", note=pitch, velocity=0,
                                                             channel=ch)))
    evs.sort(key=lambda e: (e[0], e[1]))
    now = 0
    for tick, _, msg in evs:
        tr.append(msg.copy(time=tick - now))
        now = tick
    mid.save(str(path))


def render(song: Song, out_dir: Path) -> Path:
    """Render every part with FluidSynth, pan, mix and normalise. Returns the mix path."""
    import soundfile as sf

    if not FLUIDSYNTH.exists() or not SOUNDFONT.exists():
        raise RuntimeError("FluidSynth/soundfont missing: run scripts/setup.ps1 -Dev (test tools)")
    out_dir.mkdir(parents=True, exist_ok=True)
    total = int((song.bars * song.beats_per_bar * song.spb + 2.0) * SR)
    mix = np.zeros((total, 2), dtype=np.float32)
    for part in song.parts:
        mid = out_dir / f"{part.name}.mid"
        wav = out_dir / f"{part.name}.wav"
        _part_midi(song, part, mid)
        subprocess.run([str(FLUIDSYNTH), "-ni", "-q", "-g", "0.6", "-r", str(SR), "-F", str(wav),
                        str(SOUNDFONT), str(mid)], check=True, capture_output=True)
        y, _ = sf.read(str(wav), dtype="float32", always_2d=True)
        mono = y.mean(axis=1)[:total]
        theta = (part.pan + 1) * np.pi / 4  # constant-power pan
        mix[: len(mono), 0] += mono * np.cos(theta) * part.gain
        mix[: len(mono), 1] += mono * np.sin(theta) * part.gain
    mix /= max(1e-6, float(np.max(np.abs(mix)))) / 0.9
    path = out_dir / "mix.wav"
    sf.write(str(path), mix, SR)
    return path


# ---------------------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------------------

def _ref_notes(song: Song, roles: set[str]) -> tuple[np.ndarray, np.ndarray]:
    iv, ps = [], []
    for part in song.parts:
        if part.role in roles:
            for beat, dur, pitch, _ in part.notes:
                iv.append((beat * song.spb, (beat + dur) * song.spb))
                ps.append(pitch)
    return np.array(iv).reshape(-1, 2), np.array(ps, dtype=float)


def _note_f1(ref_iv, ref_p, est_notes) -> float:
    import mir_eval

    if not len(est_notes) or not len(ref_p):
        return 0.0
    est_iv = np.array([(n.onset, max(n.offset, n.onset + 0.02)) for n in est_notes])
    est_p = np.array([n.pitch for n in est_notes], dtype=float)
    hz = lambda m: 440.0 * 2 ** ((m - 69) / 12)  # noqa: E731
    _, _, f, _ = mir_eval.transcription.precision_recall_f1_overlap(
        ref_iv, hz(ref_p), est_iv, hz(est_p), onset_tolerance=0.05, offset_ratio=None)
    return float(f)


def score(song: Song, project) -> dict:
    import mir_eval

    from tabscribe.notation.build import arrange

    ir = project.load_ir()
    res = arrange(ir, project.meta.settings)
    out: dict = {}

    # beats
    ref_beats = np.arange(song.bars * song.beats_per_bar) * song.spb
    est_beats = np.array([b.t for b in ir.grid.beats])
    out["beat_f"] = float(mir_eval.beat.f_measure(ref_beats, est_beats))

    tracks = {t.id: t for t in ir.tracks}
    # drums per class
    if "drums" in tracks:
        est = tracks["drums"].notes
        fs = []
        # hi-hat vs ride is ambiguous for every drum transcriber; score cymbals together
        groups = {"kick": {"kick"}, "snare": {"snare"}, "cymbals": {"hihat", "cymbal"}}
        for cls, members in groups.items():
            ref_t = np.array(sorted(b * song.spb for p in song.parts if p.drums
                                    for b, _, n, _ in p.notes if DRUM_CLASS.get(n) in members))
            est_t = np.array(sorted(n.onset for n in est if n.drumClass in members))
            if len(ref_t):
                fs.append(mir_eval.onset.f_measure(ref_t, est_t, window=0.05)[0]
                          if len(est_t) else 0.0)
        out["drums_f1"] = float(np.mean(fs)) if fs else None
    if "bass" in tracks:
        out["bass_f1"] = _note_f1(*_ref_notes(song, {"bass"}), tracks["bass"].notes)
    gtr_notes = [n for t in ir.tracks if t.role == "guitar" for n in t.notes]
    if gtr_notes:
        out["guitar_f1"] = _note_f1(*_ref_notes(song, {"lead", "rhythm"}), gtr_notes)

    # tuning and lead/rhythm on the arranged result
    gtr_infos = [t for t in res.tracks if t.role in ("guitar", "lead_guitar", "rhythm_guitar")]
    gt_tunings = [res.detected.tuning.get(t.id) for t in gtr_infos]
    out["tuning_ok"] = float(bool(gt_tunings) and all(t == song.tuning for t in gt_tunings))
    split = any(t.role == "lead_guitar" for t in gtr_infos)
    out["split_ok"] = float(split == song.expect_split)
    if song.expect_split and split:
        out["role_accuracy"] = _role_accuracy(song, ir, res)

    if song.expect_other:
        from tabscribe.analysis.tagging import family_of

        labels = [t.instrument.label for t in ir.tracks if t.id in ("other", "keys")]
        out["other_tag_ok"] = float(song.expect_other in {family_of(x) for x in labels})
        out["other_label"] = ",".join(labels)
    return out


def _role_accuracy(song: Song, ir, res) -> float:
    """Share of reference lead/rhythm notes that ended up in the right split track."""
    from tabscribe.notation.build import expand_tracks
    from tabscribe.notation.grid import build_grid

    grid = build_grid(ir.grid, ir.source.durationSec)
    tracks, _ = expand_tracks(ir, res and _settings_of(ir), grid)
    by_role = {t.role: t.notes for t in tracks}
    lead = by_role.get("lead_guitar", [])
    rhythm = by_role.get("rhythm_guitar", [])
    correct = total = 0
    for part in song.parts:
        if part.role not in ("lead", "rhythm"):
            continue
        for beat, _, pitch, _ in part.notes:
            t = beat * song.spb
            in_lead = any(abs(n.onset - t) < 0.05 and n.pitch == pitch for n in lead)
            in_rhythm = any(abs(n.onset - t) < 0.05 and n.pitch == pitch for n in rhythm)
            if not (in_lead or in_rhythm):
                continue  # not transcribed at all; counted by guitar_f1 instead
            total += 1
            correct += in_lead if part.role == "lead" else in_rhythm
    return correct / total if total else 0.0


def _settings_of(ir):
    from tabscribe.project.settings import Settings

    return Settings()


# ---------------------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------------------

THRESHOLDS = {"beat_f": 0.90, "drums_f1": 0.80, "bass_f1": 0.75, "guitar_f1": 0.60}


def run(names: list[str], preset: str = "quality", keep: Path | None = None) -> dict:
    from tabscribe.jobs.stages import run_pipeline
    from tabscribe.project.store import ProjectStore, SourceSpec

    results: dict = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = keep or Path(tmp)
        store = ProjectStore(root / "projects")
        for name in names:
            song = SONGS[name]()
            mix = render(song, root / "renders" / name)
            p = store.create(SourceSpec(kind="file", path=str(mix)), song.name, preset)
            t0 = time.time()
            errors: list[str] = []
            run_pipeline(p, lambda ev: errors.append(f"{ev['stage']}: {ev.get('message')}")
                         if ev.get("status") == "failed" else None)
            r = score(song, p.reload())
            r["seconds"] = round(time.time() - t0, 1)
            results[name] = r
            print(f"{name:16s} " + " ".join(
                f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()),
                flush=True)
    return results


def compare_baseline(results: dict, baseline: dict, tol: float = 0.05) -> list[str]:
    problems = []
    for song, metrics in results.items():
        for k, v in metrics.items():
            if not isinstance(v, (int, float)) or k == "seconds":
                continue
            b = baseline.get(song, {}).get(k)
            if isinstance(b, (int, float)) and v < b - tol:
                problems.append(f"{song}.{k}: {v:.3f} < baseline {b:.3f}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", default="quality")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--update-baseline", action="store_true")
    ap.add_argument("--keep", type=Path, help="keep renders/projects in this folder")
    a = ap.parse_args()
    names = a.only or list(SONGS)
    results = run(names, a.preset, a.keep)
    EVAL_DIR.joinpath("results").mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    EVAL_DIR.joinpath("results", f"{stamp}-{a.preset}.json").write_text(
        json.dumps(results, indent=1))
    base_file = EVAL_DIR / f"baseline-{a.preset}.json"
    if a.update_baseline:
        base = json.loads(base_file.read_text()) if base_file.exists() else {}
        base.update(results)
        base_file.write_text(json.dumps(base, indent=1))
        print("baseline updated")
        return 0
    if base_file.exists():
        problems = compare_baseline(results, json.loads(base_file.read_text()))
        for pr in problems:
            print("REGRESSION", pr)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
