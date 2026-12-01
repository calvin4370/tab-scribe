"""Robustness: awkward inputs must either produce tabs or fail with a readable message.

Slow (runs the real pipeline, fast preset): pytest -m slow backend/tests/robustness
"""

import json
import shutil

import numpy as np
import pytest
import soundfile as sf

from tabscribe.devtools.golden import FLUIDSYNTH, Part, Song, render, song_rock
from tabscribe.errors import UserFacingError
from tabscribe.jobs.stages import run_pipeline
from tabscribe.project.store import ProjectStore, SourceSpec

pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(not FLUIDSYNTH.exists(), reason="FluidSynth not installed")]
SR = 44100


@pytest.fixture(scope="module")
def work(tmp_path_factory):
    d = tmp_path_factory.mktemp("robust")
    rock = render(song_rock(), d / "rock")
    y, _ = sf.read(str(rock))
    return d, rock, y


def run(work_dir, path, name):
    store = ProjectStore(work_dir / "projects")
    p = store.create(SourceSpec(kind="file", path=str(path)), name, "fast")
    failed = []
    run_pipeline(p, lambda ev: failed.append(ev) if ev.get("status") == "failed" else None)
    return json.loads(p.path("derived", "tracks.json").read_text(encoding="utf-8"))


def expect_user_error(work_dir, path, name, *contains):
    with pytest.raises(UserFacingError) as e:
        run(work_dir, path, name)
    assert any(c in str(e.value) for c in contains), str(e.value)
    assert "Traceback" not in str(e.value)


def test_silence_gives_clear_message(work):
    d, _, _ = work
    sf.write(d / "silence.wav", np.zeros((SR * 8, 2), np.float32), SR)
    expect_user_error(d, d / "silence.wav", "silence", "No instruments")


def test_corrupt_file_gives_clear_message(work):
    d, _, _ = work
    (d / "corrupt.mp3").write_bytes(np.random.default_rng(0).bytes(100_000))
    expect_user_error(d, d / "corrupt.mp3", "corrupt", "does not contain audio",
                      "Could not read this audio file")


def test_very_short_clip(work):
    d, _, y = work
    sf.write(d / "short.wav", y[: 2 * SR], SR)
    out = run(d, d / "short.wav", "short")
    assert out["measures"]


def test_unknown_extension_mono_low_rate(work):
    d, _, y = work
    import librosa

    mono = librosa.resample(y.mean(axis=1), orig_sr=SR, target_sr=22050)
    sf.write(d / "mono.wav", mono, 22050)
    shutil.copy(d / "mono.wav", d / "song.weird")
    out = run(d, d / "song.weird", "weird")
    assert {"Bass", "Drums"} <= {t["name"] for t in out["tracks"]}


def test_unicode_path_with_spaces(work):
    d, rock, _ = work
    target = d / "日本語 フォルダ" / "ロック song (1).wav"
    target.parent.mkdir()
    shutil.copy(rock, target)
    out = run(d, target, "unicode")
    assert out["tracks"]


def test_tempo_change_is_two_sections(work):
    d, _, _ = work
    parts = song_rock().parts[2:4]  # bass + drums
    a, _ = sf.read(str(render(Song("a", 100, 8, parts, tuning=[]), d / "a")))
    b, _ = sf.read(str(render(Song("b", 140, 8, parts, tuning=[]), d / "b")))
    sf.write(d / "tc.wav", np.concatenate([a, b]), SR)
    tempos = {m["tempoBpm"] for m in run(d, d / "tc.wav", "tc")["measures"]}
    assert tempos == {100, 140}


def test_drumless_rubato(work):
    d, _, _ = work
    notes = [(b * 4 + k + 0.15 * np.sin(b + k), 0.9, p, 80) for b in range(12)
             for k, p in enumerate([60, 64, 67, 72])]
    mix = render(Song("rubato", 72, 12, [Part("Piano", 0, notes, role="keys")], tuning=[]),
                 d / "rubato")
    out = run(d, mix, "rubato")
    assert [t["role"] for t in out["tracks"]] == ["keys"]
    assert abs(out["measures"][1]["tempoBpm"] - 72) <= 4
