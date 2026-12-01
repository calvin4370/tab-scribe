from tabscribe.project.ir import RawNote
from tabscribe.transcription.lyrics import Word, align, syllabify


def n(i, on, off):
    return RawNote(id=f"v{i}", onset=on, offset=off, pitch=60)


def test_syllables_spread_over_notes_and_melisma():
    notes = [n(0, 0.0, 0.3), n(1, 0.3, 0.6), n(2, 0.6, 0.9), n(3, 1.0, 1.5), n(4, 1.5, 2.0)]
    words = [Word("singing", 0.0, 0.9), Word("love", 1.0, 2.0)]
    out = align(words, notes, "en")
    assert [(s.text, s.noteId) for s in out] == [("sin-", "v0"), ("ging", "v2"), ("love", "v3")]


def test_more_syllables_than_notes_are_joined():
    out = align([Word("beautiful", 0.0, 0.5)], [n(0, 0.0, 0.5)], "en")
    assert [s.text for s in out] == ["beautiful"]


def test_cjk_one_char_per_syllable():
    assert syllabify("空の", "ja") == ["空", "の"]
