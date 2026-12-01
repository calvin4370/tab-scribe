"""GuitarSet evaluation (Xi et al., ISMIR 2018; CC-BY 4.0).

Real recordings of 6 guitarists with per-string note annotations, so it measures:
  - string/fret assignment: run our fretting on the *true* pitches and compare strings
  - tuning detection: everything in GuitarSet is E standard
  - transcription: Basic Pitch (+ our onset refinement) on the mono mic recordings

    python -m tabscribe.devtools.guitarset [--audio N]   (data in .tools/guitarset)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from tabscribe.arrange.fretting import assign_frets
from tabscribe.arrange.tuning_detect import detect_tuning
from tabscribe.config import REPO_ROOT

ROOT = REPO_ROOT / ".tools" / "guitarset"
E_STD = [40, 45, 50, 55, 59, 64]


def load(jams: Path) -> list[tuple[float, float, int, int]]:
    """(onset, offset, midi pitch, string index 0=low E .. 5=high E)"""
    j = json.loads(jams.read_text())
    out = []
    for a in j["annotations"]:
        if a["namespace"] != "note_midi":
            continue
        s = int(a["annotation_metadata"]["data_source"])
        for d in a["data"]:
            out.append((d["time"], d["time"] + d["duration"], int(round(d["value"])), s))
    return sorted(out)


def events_of(notes, window: float = 0.04):
    groups: list[list] = []
    for n in notes:
        if groups and n[0] - groups[-1][0][0] <= window:
            groups[-1].append(n)
        else:
            groups.append([n])
    return groups


def eval_fretting(files: list[Path]) -> dict:
    total = correct = tuning_ok = 0
    by_kind: dict[str, list[int]] = {"comp": [0, 0], "solo": [0, 0]}
    for f in files:
        notes = load(f)
        groups = events_of(notes)
        ev = [(g[0][0], sorted({n[2] for n in g})) for g in groups]
        res = assign_frets(ev, E_STD, 0)
        for g, fing in zip(groups, res.fingerings, strict=True):
            pred = {p: s for s, _, p in fing.notes}  # pitch -> GP string (1 = high E)
            for n in g:
                if n[2] in pred:
                    ok = pred[n[2]] == 6 - n[3]
                    correct += ok
                    total += 1
                    k = "comp" if "comp" in f.name else "solo"
                    by_kind[k][0] += ok
                    by_kind[k][1] += 1
        tuning_ok += detect_tuning(ev).tuning == E_STD
    return {"string_accuracy": correct / max(1, total),
            "string_accuracy_comp": by_kind["comp"][0] / max(1, by_kind["comp"][1]),
            "string_accuracy_solo": by_kind["solo"][0] / max(1, by_kind["solo"][1]),
            "tuning_e_standard": tuning_ok / max(1, len(files)), "files": len(files),
            "notes": total}


def eval_transcription(files: list[Path], refine: bool = True) -> dict:
    import mir_eval

    from tabscribe.transcription.basic_pitch_t import GUITAR, transcribe
    from tabscribe.transcription.postprocess import refine_onsets

    hz = lambda m: 440.0 * 2 ** ((np.asarray(m, float) - 69) / 12)  # noqa: E731
    f1s, f1s_raw = [], []
    for f in files:
        wav = ROOT / "audio_mono-mic" / f.name.replace(".jams", "_mic.wav")
        if not wav.exists():
            continue
        ref = load(f)
        ref_iv = np.array([(a, b) for a, b, _, _ in ref])
        ref_p = hz([p for _, _, p, _ in ref])
        raw = transcribe(wav, GUITAR, "g")
        for notes, acc in ((raw, f1s_raw), (refine_onsets(raw, wav) if refine else raw, f1s)):
            if not notes:
                acc.append((0.0, 0.0))
                continue
            est_iv = np.array([(n.onset, max(n.offset, n.onset + 0.02)) for n in notes])
            est_p = hz([n.pitch for n in notes])
            acc.append(tuple(mir_eval.transcription.precision_recall_f1_overlap(
                ref_iv, ref_p, est_iv, est_p, onset_tolerance=tol, offset_ratio=None)[2]
                for tol in (0.05, 0.1)))
    # GuitarSet labels onsets at the pitch onset (~20 ms after the attack); our refined
    # onsets sit at the attack start, so the 50 ms score is convention-sensitive.
    mean = lambda xs, i: float(np.mean([x[i] for x in xs])) if xs else None  # noqa: E731
    return {"note_f1_50ms": mean(f1s, 0), "note_f1_100ms": mean(f1s, 1),
            "raw_basic_pitch_f1_50ms": mean(f1s_raw, 0), "raw_basic_pitch_f1_100ms": mean(f1s_raw, 1),
            "files": len(f1s)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=int, default=0, help="transcribe every Nth file (0 = skip)")
    a = ap.parse_args()
    files = sorted((ROOT / "annotation").glob("*.jams"))
    print("fretting/tuning:", json.dumps(eval_fretting(files), indent=1))
    if a.audio:
        print("transcription:", json.dumps(eval_transcription(files[:: a.audio]), indent=1))


if __name__ == "__main__":
    main()
