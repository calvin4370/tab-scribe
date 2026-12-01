"""Split one transcribed guitar part into lead and rhythm guitar (heuristic).

Per measure we compute features (chordiness, register, density, bends, repetition, pan),
score rhythm vs lead vs both, smooth the labels with a small HMM, then assign notes:
whole measures go to one role, "both" measures are split with a skyline rule (single
notes above the chord cluster go to lead) and stereo pan as a tie-breaker.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tabscribe.project.ir import RawNote

CHORD_WINDOW = 0.04  # seconds: notes this close together form a chord
STATES = ["N", "R", "L", "B"]  # none, rhythm, lead, both


@dataclass
class RoleSplit:
    rhythm: list[RawNote]
    lead: list[RawNote]
    measure_labels: list[str]
    single_track: bool


def _clusters(notes: list[RawNote]) -> list[list[RawNote]]:
    out: list[list[RawNote]] = []
    for n in sorted(notes, key=lambda n: n.onset):
        if out and n.onset - out[-1][0].onset <= CHORD_WINDOW:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def _features(notes: list[RawNote], n_beats: int, prev_patterns: list[np.ndarray]):
    if not notes:
        return None
    cl = _clusters(notes)
    chord_frac = sum(1 for c in cl if len({x.pitch for x in c}) >= 2) / len(cl)
    singles = [c[0].pitch for c in cl if len(c) == 1]
    med = float(np.median(singles)) if singles else float(np.median([n.pitch for n in notes]))
    density = len(cl) / max(1, n_beats)
    bends = sum(1 for n in notes if any(abs(b.semitones) >= 0.75 for b in n.bends))
    # pitch-class pattern for repetition
    pat = np.zeros(12)
    for n in notes:
        pat[n.pitch % 12] += n.offset - n.onset
    norm = np.linalg.norm(pat)
    pat = pat / norm if norm else pat
    rep = max((float(pat @ p) for p in prev_patterns if p.any()), default=0.0)
    pans = [n.pan for n in notes if n.pan is not None]
    return dict(chord=chord_frac, pitch=med, density=density, bends=bends, rep=rep,
                pan=float(np.mean(pans)) if pans else None, pattern=pat)


def _viterbi(emissions: np.ndarray, stay: float = 0.85) -> list[int]:
    n, k = emissions.shape
    trans = np.full((k, k), (1 - stay) / (k - 1))
    np.fill_diagonal(trans, stay)
    logt = np.log(trans)
    dp = emissions[0].copy()
    back = np.zeros((n, k), dtype=int)
    for i in range(1, n):
        scores = dp[:, None] + logt
        back[i] = np.argmax(scores, axis=0)
        dp = scores[back[i], range(k)] + emissions[i]
    path = [int(np.argmax(dp))]
    for i in range(n - 1, 0, -1):
        path.append(int(back[i][path[-1]]))
    return path[::-1]


def split_roles(notes: list[RawNote], measure_bounds: list[tuple[float, float, int]],
                min_lead_share: float = 0.10, min_lead_measures: int = 4) -> RoleSplit:
    """measure_bounds: (start_sec, end_sec, n_beats) per measure."""
    if not notes:
        return RoleSplit([], [], [], True)
    by_measure: list[list[RawNote]] = [[] for _ in measure_bounds]
    starts = np.array([b[0] for b in measure_bounds])
    for n in notes:
        i = int(np.searchsorted(starts, n.onset, side="right")) - 1
        by_measure[max(0, min(i, len(by_measure) - 1))].append(n)

    all_pitch = np.array([n.pitch for n in notes], dtype=float)
    mu, sd = float(np.mean(all_pitch)), float(np.std(all_pitch) or 1.0)
    feats = []
    patterns: list[np.ndarray] = []
    for ms, (_, _, nb) in zip(by_measure, measure_bounds, strict=True):
        f = _features(ms, nb, patterns[-4:])
        feats.append(f)
        patterns.append(f["pattern"] if f else np.zeros(12))

    # emissions: log-scores for N, R, L, B
    em = np.zeros((len(feats), 4))
    for i, f in enumerate(feats):
        if f is None:
            em[i] = [0.0, -4.0, -4.0, -6.0]
            continue
        z = (f["pitch"] - mu) / sd
        lead = 1.5 * (1 - f["chord"]) + 1.0 * z + 0.3 * f["density"] + 1.2 * min(f["bends"], 3) \
            - 1.0 * f["rep"]
        rhythm = 2.0 * f["chord"] - 0.8 * z + 0.6 * f["rep"]
        both = min(lead, rhythm) + 0.8 * f["chord"] * (1 - f["chord"]) * 4 - 0.5
        em[i] = [-5.0, rhythm, lead, both]
    path = [STATES[s] for s in _viterbi(em)]

    rhythm, lead = [], []
    for label, ms in zip(path, by_measure, strict=True):
        if label in ("R", "N"):
            rhythm.extend(ms)
        elif label == "L":
            lead.extend(ms)
        else:
            r, ld = _skyline(ms)
            rhythm.extend(r)
            lead.extend(ld)

    lead_measures = sum(1 for p in path if p in ("L", "B"))
    single = len(lead) < min_lead_share * len(notes) or lead_measures < min_lead_measures \
        or not rhythm
    if single:
        return RoleSplit(list(notes), [], path, True)
    return RoleSplit(rhythm, lead, path, False)


def _skyline(notes: list[RawNote]) -> tuple[list[RawNote], list[RawNote]]:
    """In mixed measures, chords -> rhythm; single notes well above the recent chord top
    -> lead; ambiguous single notes are resolved by stereo pan when it is informative."""
    rhythm, lead = [], []
    cl = _clusters(notes)
    chord_tops = [max(x.pitch for x in c) for c in cl if len({x.pitch for x in c}) >= 2]
    top = float(np.median(chord_tops)) if chord_tops else None
    rpans = [x.pan for c in cl if len(c) >= 2 for x in c if x.pan is not None]
    rpan = float(np.mean(rpans)) if rpans else None
    for c in cl:
        if len({x.pitch for x in c}) >= 2:
            rhythm.extend(c)
            continue
        n = c[0]
        if top is not None and n.pitch > top + 2:
            lead.append(n)
        elif rpan is not None and n.pan is not None and abs(n.pan - rpan) > 0.4:
            lead.append(n)
        elif top is None:
            lead.append(n)
        else:
            rhythm.append(n)
    return rhythm, lead
