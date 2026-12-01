"""Compare a generated tab with a reference tab of the same song.

Both are read into NotatedScore; notes become (sixteenth index, pitch) events in their own
tick space. The best global offset (and optional x2 / /2 tempo-notation factor) is found
by maximising pitch overlap, then we report onset+pitch F1, pitch-class F1 and, for matched
notes, string/fret agreement.

    python -m tabscribe.devtools.compare generated.gp5 reference.gp5 [--track N] [--ref-track M]
"""

from __future__ import annotations

import argparse
from collections import Counter

import numpy as np

from tabscribe.export.gp_import import read_gp
from tabscribe.project.notated import TICKS_PER_QUARTER, NotatedScore

SIXTEENTH = TICKS_PER_QUARTER // 4


def events(score: NotatedScore, track: int | list[int], scale: float = 1.0):
    """(sixteenth, pitch, string, fret) for every attacked (non-tied, non-dead) note."""
    if isinstance(track, list):
        return sorted(e for i in track for e in events(score, i, scale))
    out = []
    t = score.tracks[track]
    for m in t.measures:
        for v in m.voices:
            for b in v.beats:
                for n in b.notes:
                    if n.tieIn or n.dead:
                        continue
                    out.append((int(round(b.startTick * scale / SIXTEENTH)), n.pitch, n.string,
                                n.fret))
    return out


def candidate_offsets(gen, ref, k: int = 10, max_shift: int = 16 * 64) -> list[int]:
    g = Counter((s, p) for s, p, _, _ in gen)
    r_by_pitch: dict[int, list[int]] = {}
    for s, p, _, _ in ref:
        r_by_pitch.setdefault(p, []).append(s)
    votes: Counter = Counter()
    for (s, p), c in g.items():
        for rs in r_by_pitch.get(p, []):
            d = rs - s
            if -max_shift <= d <= max_shift:
                votes[d] += c
    return [d for d, _ in votes.most_common(k)]


def best_offset(gen, ref, max_shift: int = 16 * 64) -> tuple[int, float]:
    g = Counter((s, p) for s, p, _, _ in gen)
    r_by_pitch: dict[int, list[int]] = {}
    for s, p, _, _ in ref:
        r_by_pitch.setdefault(p, []).append(s)
    votes: Counter = Counter()
    for (s, p), c in g.items():
        for rs in r_by_pitch.get(p, []):
            d = rs - s
            if -max_shift <= d <= max_shift:
                votes[d] += c
    if not votes:
        return 0, 0.0
    d, v = votes.most_common(1)[0]
    return d, v / max(1, len(gen))


def _match(a, b, tol: int):
    """Greedy onset+pitch matching with +-tol sixteenths."""
    index: dict[int, list[int]] = {}
    for s, p, *_ in b:
        index.setdefault(p, []).append(s)
    used: set[tuple[int, int]] = set()
    pairs = []
    for e in sorted(a):
        s, p = e[0], e[1]
        for rs in sorted(index.get(p, []), key=lambda x: abs(x - s)):
            if abs(rs - s) <= tol and (rs, p) not in used:
                used.add((rs, p))
                pairs.append((e, rs))
                break
            if abs(rs - s) > tol:
                break
    return pairs


def f1(gen: set, ref: set) -> tuple[float, float, float]:
    tp = len(gen & ref)
    p = tp / len(gen) if gen else 0.0
    r = tp / len(ref) if ref else 0.0
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def compare(gen_score: NotatedScore, ref_score: NotatedScore, gtrack: int | list[int] = 0,
            rtrack: int = 0, tol: int = 1) -> dict:
    ref = events(ref_score, rtrack)
    # try the most-voted alignments (and x2 / /2 notation scales); keep the best F1
    best = None
    for scale in (1.0, 2.0, 0.5):
        g0 = events(gen_score, gtrack, scale)
        for d in candidate_offsets(g0, ref):
            g = [(s + d, p, st, fr) for s, p, st, fr in g0]
            pairs = _match(g, ref, tol)
            fm = 2 * len(pairs) / (len(g) + len(ref)) if g and ref else 0.0
            if best is None or fm > best[2]:
                best = (scale, d, fm, g0)
    scale, d, _, gen = best
    gen = [(s + d, p, st, fr) for s, p, st, fr in gen]
    lo = min(s for s, *_ in ref)
    hi = max(s for s, *_ in ref)
    gen = [e for e in gen if lo - 16 <= e[0] <= hi + 16]

    pairs = _match(gen, ref, tol)
    prec = len(pairs) / len(gen) if gen else 0.0
    rec = len(pairs) / len(ref) if ref else 0.0
    fm = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    ref_sf = {(s, p): (st, fr) for s, p, st, fr in ref}
    same_pos = sum(1 for (e, rs) in pairs if ref_sf.get((rs, e[1])) == (e[2], e[3]))
    pc_p, pc_r, pc_f = f1({(s, p % 12) for s, p, *_ in gen}, {(s, p % 12) for s, p, *_ in ref})
    gt = gen_score.tracks[gtrack[0] if isinstance(gtrack, list) else gtrack]
    rt = ref_score.tracks[rtrack]
    return {
        "scale": scale, "offset16": d,
        "generated_notes": len(gen), "reference_notes": len(ref),
        "precision": round(prec, 3), "recall": round(rec, 3), "f1": round(fm, 3),
        "pitch_class_f1": round(pc_f, 3),
        "string_fret_agreement": round(same_pos / len(pairs), 3) if pairs else 0.0,
        "tuning": {"generated": gt.tuning, "reference": rt.tuning,
                   "match": gt.tuning == rt.tuning},
        "capo": {"generated": gt.capo, "reference": rt.capo},
        "tempo": {"generated": gen_score.measures[0].tempoBpm,
                  "reference": ref_score.measures[0].tempoBpm},
        "pitch_hist_corr": round(float(np.corrcoef(
            np.bincount([p for _, p, *_ in gen], minlength=128),
            np.bincount([p for _, p, *_ in ref], minlength=128))[0, 1]), 3),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("generated")
    ap.add_argument("reference")
    ap.add_argument("--track", type=int, default=None, help="generated track index")
    ap.add_argument("--ref-track", type=int, default=0)
    a = ap.parse_args()
    gen, ref = read_gp(a.generated), read_gp(a.reference)
    idxs = [a.track] if a.track is not None else [
        i for i, t in enumerate(gen.tracks) if t.kind == "fretted" and t.tuning[0] >= 33
        and len(t.tuning) >= 6]
    for i in idxs:
        print(gen.tracks[i].name, compare(gen, ref, i, a.ref_track))
    if len(idxs) > 1:
        print("ALL GUITARS MERGED", compare(gen, ref, idxs, a.ref_track))


if __name__ == "__main__":
    main()
