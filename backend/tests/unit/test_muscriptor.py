from pathlib import Path

import tabscribe.jobs.stages as stages
from tabscribe.transcription import muscriptor_t as muscriptor


class _Ctx:
    def __init__(self):
        self.messages = []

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


def test_a_crash_is_tried_once_more(monkeypatch, tmp_path):
    calls = []

    class Done:
        def __init__(self, code):
            self.returncode, self.stderr = code, ""

    def run(cmd, **_k):
        calls.append(cmd)
        if len(calls) == 1:
            return Done(1)
        Path(cmd[4]).write_text('[{"onset": 0.5, "offset": 1.0, "pitch": 40}]')
        return Done(0)

    monkeypatch.setattr(muscriptor.subprocess, "run", run)
    out = muscriptor.transcribe(tmp_path / "a.flac", muscriptor.BASS, "b")
    assert len(calls) == 2 and [n.pitch for n in out] == [40]


def _notes(onsets):
    return muscriptor.to_notes([{"onset": o, "offset": o + 0.2, "pitch": 40} for o in onsets], "b")


def test_chords_are_not_a_bass_line():
    assert muscriptor.is_bass_line(_notes([i * 0.2 for i in range(50)]))
    assert not muscriptor.is_bass_line(_notes([i * 0.2 for i in range(50)] * 2))
    assert muscriptor.is_bass_line([])
