from pathlib import Path
from types import SimpleNamespace

import numpy as np
import soundfile as sf

import tabscribe.jobs.stages as stages
from tabscribe.transcription import muscriptor_t as muscriptor


class _Ctx:
    def __init__(self):
        self.messages = []
        self.fell_back = set()
        self.project = SimpleNamespace(meta=SimpleNamespace(preset="quality"))

    def progress(self, _stage, _p, msg=""):
        self.messages.append(msg)


CTX = _Ctx()


def test_files_do_not_hide_the_muscriptor_package():
    # the worker runs from this folder, which Python searches first
    assert not muscriptor.WORKER.with_name("muscriptor.py").exists()


def test_notes_are_sorted_and_have_a_length():
    out = muscriptor.to_notes([{"onset": 1.0, "offset": 1.0, "pitch": 40},
                               {"onset": 0.5, "offset": 0.9, "pitch": 45}], "g")
    assert [(n.id, n.onset, n.pitch) for n in out] == [("g0", 0.5, 45), ("g1", 1.0, 40)]
    assert all(n.offset > n.onset for n in out)


def test_missing_program_falls_back(monkeypatch, tmp_path):
    monkeypatch.setattr(muscriptor, "PYTHON", tmp_path / "missing.exe")
    assert stages._muscriptor(CTX, Path("x.flac"), "guitar", "g") == []


def test_failing_program_falls_back(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("no GPU")

    monkeypatch.setattr(muscriptor, "available", lambda: True)
    monkeypatch.setattr(muscriptor, "transcribe", boom)
    assert stages._muscriptor(CTX, Path("x.flac"), "bass", "b") == []
    assert "MuScriptor failed" in CTX.messages[-1]
    assert CTX.fell_back == {"bass"}


def test_a_crash_is_tried_once_more(monkeypatch, tmp_path):
    calls = []

    def run(cmd, _env, _timeout):
        calls.append(cmd)
        if len(calls) == 1:
            return 1, ""
        Path(cmd[5]).write_text('[{"onset": 0.5, "offset": 1.0, "pitch": 40}]')
        return 0, ""

    monkeypatch.setattr(muscriptor, "run_helper", run)
    out = muscriptor.transcribe(tmp_path / "a.flac", muscriptor.BASS, "b")
    assert len(calls) == 2 and [n.pitch for n in out] == [40]


def _notes(onsets):
    return muscriptor.to_notes([{"onset": o, "offset": o + 0.2, "pitch": 40} for o in onsets], "b")


def test_chords_are_not_a_bass_line():
    assert muscriptor.is_bass_line(_notes([i * 0.2 for i in range(50)]))
    assert not muscriptor.is_bass_line(_notes([i * 0.2 for i in range(50)] * 2))
    assert muscriptor.is_bass_line([])


def _n(onset, pitch):
    return {"onset": onset, "offset": onset + 0.3, "pitch": pitch}


def test_notes_most_runs_agree_on_are_kept_once():
    runs = [[_n(1.00, 40), _n(2.0, 52)],             # original
            [_n(1.02, 40), _n(3.0, 60)],             # left
            [_n(0.99, 40), _n(3.01, 60)],            # right
            [_n(5.0, 45)]]                           # lower copy, already moved back
    out = muscriptor.vote_notes(runs, 2)
    assert [(n["onset"], n["pitch"]) for n in out] == [(1.00, 40), (3.0, 60)]


def test_voting_runs_each_copy_and_moves_the_lower_one_back(monkeypatch, tmp_path):
    stem = tmp_path / "guitar.flac"
    t = np.arange(22050) / 22050
    sf.write(str(stem), np.stack([np.sin(440 * 6.283 * t), np.sin(330 * 6.283 * t)], 1) * .3, 22050)
    seen = []

    def run(cmd, _env, _timeout):
        pairs = cmd[4:]
        seen.append(len(pairs) // 2)
        for i, out in enumerate(pairs[1::2]):
            p = 41 if i == 3 else 42  # the lower copy hears everything a semitone lower
            Path(out).write_text(f'[{{"onset": 0.5, "offset": 1.0, "pitch": {p}}}]')
        return 0, ""

    monkeypatch.setattr(muscriptor, "run_helper", run)
    out = muscriptor.transcribe(stem, muscriptor.GUITAR, "g", vote=True)
    assert seen == [4] and [n.pitch for n in out] == [42]


def test_only_guitar_on_quality_votes():
    q = SimpleNamespace(meta=SimpleNamespace(preset="quality"))
    f = SimpleNamespace(meta=SimpleNamespace(preset="fast"))
    assert stages._votes(q, "guitar") and not stages._votes(q, "bass") and not stages._votes(f, "guitar")
