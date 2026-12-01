"""End-to-end accuracy on synthetic songs (slow: ~2 minutes on a GPU).

    pytest -m slow backend/tests/golden
"""

import json

import pytest

from tabscribe.devtools.golden import EVAL_DIR, FLUIDSYNTH, SONGS, SOUNDFONT, compare_baseline, run

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not FLUIDSYNTH.exists() or not SOUNDFONT.exists(),
                       reason="FluidSynth/soundfont not installed (scripts/setup.ps1 -Dev)"),
]

# absolute floors every song must meet (regressions vs the baseline are checked too)
FLOORS = {"beat_f": 0.90, "drums_f1": 0.80, "tuning_ok": 1.0, "split_ok": 1.0,
          "role_accuracy": 0.85, "other_tag_ok": 1.0}


@pytest.fixture(scope="module")
def results():
    return run(list(SONGS), "quality")


def test_floors(results):
    bad = [f"{song}.{k}={v:.3f}" for song, m in results.items() for k, v in m.items()
           if k in FLOORS and isinstance(v, float) and v < FLOORS[k]]
    assert not bad, bad


def test_no_regression_vs_baseline(results):
    base = json.loads((EVAL_DIR / "baseline-quality.json").read_text())
    assert not compare_baseline(results, base)
