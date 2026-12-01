"""Vocal note segmentation on synthetic pitch curves (no model needed)."""

import numpy as np

from tabscribe.transcription.vocal_pitch import HOP_S, F0Track, segment_notes


def curve(parts):
    """parts: (seconds, midi or None, extra) where extra may be 'vibrato' or a glide target."""
    midi = []
    for dur, pitch, extra in parts:
        n = int(round(dur / HOP_S))
        if pitch is None:
            midi.extend([np.nan] * n)
        elif extra == "vibrato":
            t = np.arange(n) * HOP_S
            midi.extend(pitch + 0.4 * np.sin(2 * np.pi * 5.5 * t))  # +-40 cents at 5.5 Hz
        elif isinstance(extra, (int, float)):
            midi.extend(np.linspace(pitch, extra, n))  # portamento
        else:
            midi.extend([pitch] * n)
    m = np.array(midi, dtype=float)
    return F0Track(times=np.arange(len(m)) * HOP_S, midi=m,
                   periodicity=np.where(np.isnan(m), 0.0, 0.9))


def summary(notes):
    return [(round(n.onset, 2), round(n.offset, 2), n.pitch) for n in notes]


def test_vibrato_stays_one_note():
    notes = segment_notes(curve([(1.0, 67, "vibrato")]))
    assert [n.pitch for n in notes] == [67]


def test_portamento_splits_into_two_notes_at_the_glide():
    notes = segment_notes(curve([(0.5, 60, None), (0.08, 60, 64), (0.5, 64, None)]))
    assert [n.pitch for n in notes] == [60, 64]
    assert abs(notes[1].onset - 0.54) < 0.06


def test_short_gaps_bridge_long_gaps_split():
    short = segment_notes(curve([(0.4, 62, None), (0.03, None, None), (0.4, 62, None)]))
    assert [n.pitch for n in short] == [62]
    long = segment_notes(curve([(0.4, 62, None), (0.2, None, None), (0.4, 62, None)]))
    assert [n.pitch for n in long] == [62, 62]


def test_word_boundaries_split_repeated_notes():
    notes = segment_notes(curve([(0.8, 65, None)]), boundaries=[0.4])
    assert [(n.pitch, round(n.onset, 1)) for n in notes] == [(65, 0.0), (65, 0.4)]


def test_blips_are_dropped():
    notes = segment_notes(curve([(0.5, 60, None), (0.04, None, None), (0.05, 72, None),
                                 (0.04, None, None), (0.5, 60, None)]))
    assert 72 not in [n.pitch for n in notes]
