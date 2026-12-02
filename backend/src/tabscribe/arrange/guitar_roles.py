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
                layer=_layered_share(notes, min_chords=2),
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
        both = min(lead, rhythm) - 0.5 + 3.0 * f["layer"] * (max(lead, rhythm) - min(lead, rhythm) + 1)
        em[i] = [-5.0, rhythm, lead, both]
    path = [STATES[s] for s in _viterbi(em)]

    pan = _pan_split(notes)
    if pan is not None:
        rhythm, lead = pan
        if len(lead) >= min_lead_share * len(notes) and rhythm:
            return RoleSplit(rhythm, lead, path, False)

    stereo = _pitch_pan_split(notes)
    if stereo is not None and len(stereo[1]) >= min_lead_share * len(notes):
        return RoleSplit(*stereo, path, False)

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
    # Two guitars need evidence of two simultaneous parts: single notes sounding on top of
    # still-ringing chords, or two distinct stereo positions. A single guitarist
    # alternating between riffs and chords stays one track.
    simultaneous = _layered_share(notes) >= 0.3 or _pan_bimodal(notes)
    single = (not simultaneous or len(lead) < min_lead_share * len(notes)
              or lead_measures < min_lead_measures or not rhythm)
    if single:
        return RoleSplit(list(notes), [], path, True)
    return RoleSplit(rhythm, lead, path, False)


def _two_means(x: np.ndarray) -> tuple[float, float]:
    a, b = float(np.percentile(x, 25)), float(np.percentile(x, 75))
    for _ in range(30):
        low = np.abs(x - a) <= np.abs(x - b)
        if low.all() or not low.any():
            break
        a, b = float(x[low].mean()), float(x[~low].mean())
    return a, b


def _pitch_pan_split(notes: list[RawNote], min_spread: float = 0.12, min_gap: float = 12.0,
                     min_notes: int = 200):
    """Two guitars in a stereo recording: split by pitch, helped by stereo position.

    Only used when the guitar sound is spread across the stereo field and the notes fall
    into two registers about an octave apart. Returns (rhythm, lead) or None."""
    with_pan = [n for n in notes if n.pan is not None]
    if len(with_pan) < min_notes:
        return None
    pitch = np.array([n.pitch for n in with_pan], dtype=float)
    pan = np.array([n.pan for n in with_pan], dtype=float)
    spread = float(np.std(pan))
    lo, hi = _two_means(pitch)
    if spread < min_spread or hi - lo < min_gap:
        return None
    left, right = _two_means(pan)
    side = float(np.sign(np.corrcoef(pitch, pan)[0, 1]))  # where the higher notes sit
    weight = 2 * min(1.0, spread / 0.3)

    def score(n: RawNote) -> float:
        z = (n.pitch - (lo + hi) / 2) / 12
        return z + (weight * side * (n.pan - (left + right) / 2) if n.pan is not None else 0)

    rhythm, lead = [], []
    for c in _clusters(notes):
        for n in c:
            (lead if score(n) > 0 else rhythm).append(n)
    return (rhythm, lead) if rhythm else None


def _body_top(pitches: list[int], gap: int = 7) -> int:
    """Highest pitch of a chord's contiguous body; notes more than `gap` semitones above
    the rest are a melody riding on top."""
    ps = sorted(pitches)
    top = ps[0]
    for p in ps[1:]:
        if p - top > gap:
            break
        top = p
    return top


def _skyline(notes: list[RawNote]) -> tuple[list[RawNote], list[RawNote]]:
    """In mixed measures: chord bodies -> rhythm; notes above the chord bodies -> lead;
    ambiguous single notes are resolved by stereo pan when it is informative."""
    rhythm, lead = [], []
    cl = _clusters(notes)
    tops = [_body_top([x.pitch for x in c]) for c in cl if len({x.pitch for x in c}) >= 2]
    ceiling = float(np.median(tops)) if tops else None
    rpans = [x.pan for c in cl if len(c) >= 2 for x in c if x.pan is not None]
    rpan = float(np.mean(rpans)) if rpans else None
    for c in cl:
        if len({x.pitch for x in c}) >= 2:
            top = _body_top([x.pitch for x in c])
            for x in c:
                (rhythm if x.pitch <= top else lead).append(x)
            continue
        n = c[0]
        if ceiling is None or n.pitch > ceiling + 2:
            lead.append(n)
        elif rpan is not None and n.pan is not None and abs(n.pan - rpan) > 0.4:
            lead.append(n)
        else:
            rhythm.append(n)
    return rhythm, lead


def _pan_bimodal(notes: list[RawNote], min_sep: float = 0.4) -> bool:
    return _pan_split(notes, min_sep) is not None


def _pan_split(notes: list[RawNote], min_sep: float = 0.4):
    """When note pans form two well separated clusters that play *different* parts, return
    (rhythm_notes, lead_notes, threshold) else None. Double-tracked guitars (the same part
    panned hard left/right) don't count."""
    with_pan = [n for n in notes if n.pan is not None]
    pans = np.array([n.pan for n in with_pan])
    if len(pans) < 50 or np.std(pans) < 0.15:
        return None
    a, b = np.percentile(pans, 25), np.percentile(pans, 75)
    for _ in range(20):  # 1-D 2-means
        is_left = np.abs(pans - a) <= np.abs(pans - b)
        if is_left.all() or not is_left.any():
            return None
        a, b = pans[is_left].mean(), pans[~is_left].mean()
    small = min(is_left.sum(), (~is_left).sum()) / len(pans)
    if abs(a - b) <= min_sep or small <= 0.10:
        return None
    left = [n for n, f in zip(with_pan, is_left, strict=True) if f]
    right = [n for n, f in zip(with_pan, is_left, strict=True) if not f]

    def profile(ns):
        cl = _clusters(ns)
        chord = sum(1 for c in cl if len({x.pitch for x in c}) >= 2) / max(1, len(cl))
        return chord, float(np.median([n.pitch for n in ns]))

    (ca, pa), (cb, pb) = profile(left), profile(right)
    if not (abs(ca - cb) > 0.3 or abs(pa - pb) > 7):
        return None
    # the more chordal / lower cluster is the rhythm part
    left_is_rhythm = (ca - cb) + (pb - pa) / 12 > 0
    no_pan = [n for n in notes if n.pan is None]
    rhythm = (left if left_is_rhythm else right) + no_pan
    lead = right if left_is_rhythm else left
    return sorted(rhythm, key=lambda n: n.onset), sorted(lead, key=lambda n: n.onset)


def _layered_share(notes: list[RawNote], min_chords: int = 8) -> float:
    """Share of single (non-chord) notes that start while a chord is still sounding and
    sit above that chord: the signature of a second guitar playing over a rhythm part."""
    cl = _clusters(notes)
    chords = [(c[0].onset, max(x.offset for x in c), _body_top([x.pitch for x in c]),
               {x.pitch % 12 for x in c})
              for c in cl if len({x.pitch for x in c}) >= 2]
    singles = [c[0] for c in cl if len({x.pitch for x in c}) == 1]
    if len(chords) < min_chords or not singles:
        return 0.0
    starts = np.array([c[0] for c in chords])
    layered = 0
    for n in singles:
        i = int(np.searchsorted(starts, n.onset, side="right")) - 1
        if i < 0:
            continue
        onset, offset, top, pcs = chords[i]
        # above the chord body and not one of its pitch classes: overtones of a distorted
        # chord repeat its own notes, a second guitar's line moves through other notes
        if (n.onset - onset > CHORD_WINDOW and n.onset < offset - 0.05 and n.pitch > top
                and n.pitch % 12 not in pcs):
            layered += 1
    return layered / len(singles)
