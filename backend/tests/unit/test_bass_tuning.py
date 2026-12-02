from tabscribe.arrange.tuning_detect import detect_tuning


def _bass(low: int, share: float) -> list[tuple[float, list[int]]]:
    """400 notes; `share` of them at pitch `low`, the rest between E1 and G2."""
    every = round(1 / share)
    return [(i * 0.25, [low if i % every == 0 else 28 + (i * 5) % 16]) for i in range(400)]


def test_regular_low_notes_need_a_five_string():
    assert detect_tuning(_bass(24, 0.05), bass=True, polyphonic=False).name == "5-string B"


def test_a_rare_low_mistake_does_not():
    g = detect_tuning(_bass(24, 0.005), bass=True, polyphonic=False)
    assert g.name == "E Standard"
