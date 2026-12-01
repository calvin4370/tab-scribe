"""Vocal melody: f0 tracking (torchcrepe) and segmentation into notes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tabscribe.audio.io import read_audio
from tabscribe.config import device, free_gpu
from tabscribe.project.ir import RawNote

CREPE_SR = 16000
HOP_S = 0.01


@dataclass
class F0Track:
    times: np.ndarray
    midi: np.ndarray  # fractional MIDI, nan when unvoiced
    periodicity: np.ndarray


def track_f0(audio: Path, model: str = "full", voicing: float = 0.45, fmin: float = 65.0,
             fmax: float = 1100.0) -> F0Track:
    import torch
    import torchcrepe

    y, _ = read_audio(audio, mono=True, sr=CREPE_SR)
    x = torch.tensor(y, dtype=torch.float32)[None]
    hop = int(CREPE_SR * HOP_S)
    f0, per = torchcrepe.predict(x, CREPE_SR, hop, fmin=fmin, fmax=fmax, model=model,
                                 decoder=torchcrepe.decode.viterbi, return_periodicity=True,
                                 batch_size=2048, device=device())
    per = torchcrepe.filter.median(per, 3)
    f0 = torchcrepe.filter.mean(f0, 3)
    f0 = f0[0].cpu().numpy()
    per = per[0].cpu().numpy()
    free_gpu()
    # silence gate: frames well below the clip's loudness are unvoiced
    # crepe emits one frame past the end of the audio; clamp so no frame is empty
    frame_rms = np.array([np.sqrt(np.mean(y[min(i * hop, len(y) - hop):][:hop] ** 2) + 1e-12)
                          for i in range(len(f0))])
    loud = 20 * np.log10(frame_rms + 1e-9) > (20 * np.log10(np.max(frame_rms) + 1e-9) - 40)
    midi = 69 + 12 * np.log2(np.maximum(f0, 1e-3) / 440.0)
    midi[(per < voicing) | ~loud] = np.nan
    return F0Track(times=np.arange(len(f0)) * HOP_S, midi=midi, periodicity=per)


def segment_notes(f0: F0Track, boundaries: list[float] | None = None,
                  min_note: float = 0.08, max_gap: float = 0.04, jump: float = 0.7,
                  jump_hold: float = 0.06, id_prefix: str = "v") -> list[RawNote]:
    """Cut the f0 curve into notes at unvoiced gaps, sustained pitch jumps and the given
    boundary times (e.g. word starts); each note's pitch is the median of its frames."""
    t, m = f0.times, f0.midi
    n = len(t)
    voiced = ~np.isnan(m)
    cuts = np.zeros(n, dtype=bool)
    hold = max(1, int(round(jump_hold / HOP_S)))
    # pitch change detector: |median(after) - median(before)|, cut at its local maxima
    diff = np.zeros(n)
    for i in range(hold, n - hold):
        before, after = m[i - hold:i], m[i:i + hold]
        before, after = before[~np.isnan(before)], after[~np.isnan(after)]
        if len(before) >= hold // 2 + 1 and len(after) >= hold // 2 + 1:
            diff[i] = abs(float(np.median(after)) - float(np.median(before)))
    for i in range(1, n - 1):
        if diff[i] > jump and diff[i] >= diff[i - 1] and diff[i] > diff[i + 1]:
            cuts[i] = True
    for b in boundaries or []:
        i = int(round(b / HOP_S))
        if 0 < i < n:
            cuts[i] = True

    notes: list[RawNote] = []
    start = None
    gap = 0
    max_gap_f = int(round(max_gap / HOP_S))

    def close(s: int, e: int):
        seg = m[s:e]
        seg = seg[~np.isnan(seg)]
        dur = (e - s) * HOP_S
        if len(seg) == 0 or dur < min_note:
            return
        pitch = int(round(float(np.median(seg))))
        per = f0.periodicity[s:e]
        per = per[np.isfinite(per)]
        conf = float(per.mean()) if len(per) else 0.5
        notes.append(RawNote(id="", onset=float(t[s]), offset=float(t[s] + dur), pitch=pitch,
                             confidence=conf, velocity=int(np.clip(60 + conf * 60, 1, 127))))

    for i in range(n):
        if voiced[i]:
            if start is None:
                start = i
            elif cuts[i]:
                close(start, i - gap)
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > max_gap_f:
                close(start, i - gap + 1)
                start, gap = None, 0
    if start is not None:
        close(start, n - gap)

    # merge same-pitch neighbours separated by tiny gaps (unless a boundary lies between)
    merged: list[RawNote] = []
    bset = sorted(boundaries or [])
    for note in notes:
        if merged and merged[-1].pitch == note.pitch and note.onset - merged[-1].offset < 0.05 \
                and not any(merged[-1].offset - 0.02 <= b <= note.onset + 0.02 for b in bset):
            merged[-1].offset = note.offset
        else:
            merged.append(note)
    for i, note in enumerate(merged):
        note.id = f"{id_prefix}{i}"
    return merged


