"""Lyrics: faster-whisper word timestamps -> syllables -> aligned to vocal notes."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from tabscribe.config import MODELS_DIR, device, free_gpu
from tabscribe.project.ir import RawNote, Syllable

WHISPER_MODEL = os.environ.get("TABSCRIBE_WHISPER", "large-v3")


@dataclass
class Word:
    text: str
    start: float
    end: float


def _add_cuda_dlls() -> None:
    """ctranslate2 needs cuBLAS/cuDNN DLLs; reuse the ones shipped inside torch."""
    if os.name != "nt":
        return
    try:
        import torch

        lib = Path(torch.__file__).parent / "lib"
        if lib.exists():
            os.add_dll_directory(str(lib))
            os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")
    except ImportError:
        pass


def transcribe_words(vocals: Path, language: str | None = None) -> tuple[list[Word], str]:
    _add_cuda_dlls()
    from faster_whisper import WhisperModel

    dev = device()
    model = WhisperModel(WHISPER_MODEL, device=dev,
                         compute_type="float16" if dev == "cuda" else "int8",
                         download_root=str(MODELS_DIR / "whisper"))
    segments, info = model.transcribe(str(vocals), language=language, word_timestamps=True,
                                      vad_filter=True, beam_size=5,
                                      condition_on_previous_text=False)
    words = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                words.append(Word(text=text, start=float(w.start), end=float(w.end)))
    del model
    free_gpu()
    return words, info.language


def syllabify(word: str, language: str) -> list[str]:
    """Split a word into syllables (pyphen dictionaries). CJK text: one char per syllable."""
    if any(_is_cjk(c) for c in word):
        return [c for c in word if not c.isspace()]
    import pyphen

    lang = {"en": "en_US", "de": "de_DE", "fr": "fr_FR", "es": "es_ES", "it": "it_IT",
            "pt": "pt_PT", "nl": "nl_NL"}.get(language, "en_US")
    try:
        dic = pyphen.Pyphen(lang=lang, left=1, right=1)
        parts = [p for p in dic.inserted(word).split("-") if p]
    except KeyError:
        parts = [word]
    if len(parts) <= 1:
        parts = _vowel_groups(word)
    return parts or [word]


_VOWELS = set("aeiouyAEIOUYàáâäèéêëìíîïòóôöùúûüÀÁÂÄÈÉÊËÌÍÎÏÒÓÔÖÙÚÛÜ")


def _vowel_groups(word: str) -> list[str]:
    """Fallback syllabifier: one syllable per vowel group (silent final 'e' ignored);
    split consonant clusters before their last consonant (V-CV, VC-CV)."""
    core = word.rstrip(".,!?;:\"')")
    tail = word[len(core):]
    groups: list[tuple[int, int]] = []
    i = 0
    while i < len(core):
        if core[i] in _VOWELS:
            j = i
            while j < len(core) and core[j] in _VOWELS:
                j += 1
            groups.append((i, j))
            i = j
        else:
            i += 1
    if len(groups) >= 2 and core.lower().endswith("e") and groups[-1] == (len(core) - 1,
                                                                            len(core)) \
            and not core.lower().endswith("le"):
        groups.pop()
    if len(groups) <= 1:
        return [word]
    cuts = []
    for (_, a_end), (b_start, _) in zip(groups, groups[1:], strict=False):
        cons = b_start - a_end
        cuts.append(a_end if cons <= 1 else b_start - 1)
    pieces, prev = [], 0
    for c in cuts:
        pieces.append(core[prev:c])
        prev = c
    pieces.append(core[prev:] + tail)
    return [p for p in pieces if p]


def _is_cjk(c: str) -> bool:
    o = ord(c)
    return 0x3040 <= o <= 0x30FF or 0x4E00 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF


def align(words: list[Word], notes: list[RawNote], language: str) -> list[Syllable]:
    """Assign syllables to notes word by word. Extra notes in a word are melisma; extra
    syllables are joined onto the last note; words with no notes snap to a note within
    200 ms or are dropped."""
    out: list[Syllable] = []
    notes = sorted(notes, key=lambda n: n.onset)
    used: set[str] = set()
    for w in words:
        sylls = syllabify(w.text, language)
        cands = [n for n in notes if w.start - 0.06 <= n.onset < w.end and n.id not in used]
        if not cands:
            near = [n for n in notes if abs(n.onset - w.start) < 0.2 and n.id not in used]
            if not near:
                continue
            cands = [min(near, key=lambda n: abs(n.onset - w.start))]
        k = len(sylls)
        if len(cands) >= k:
            assign = _dp_assign(sylls, cands, w)
        else:
            assign = list(zip(sylls[:len(cands) - 1], cands[:-1], strict=False))
            assign.append(("".join(sylls[len(cands) - 1:]), cands[-1]))
        for i, (text, n) in enumerate(assign):
            last = i == len(assign) - 1
            out.append(Syllable(text=text + ("" if last else "-"), start=n.onset, end=n.offset,
                                wordStart=i == 0, wordEnd=last, noteId=n.id))
            used.add(n.id)
    return out


def _dp_assign(sylls: list[str], cands: list[RawNote], w: Word):
    """Pick len(sylls) notes in order minimising distance to evenly spaced expected times."""
    k, m = len(sylls), len(cands)
    if k == 1:
        return [(sylls[0], cands[0])]
    exp = [w.start + (w.end - w.start) * i / k for i in range(k)]
    inf = float("inf")
    dp = [[inf] * (m + 1) for _ in range(k + 1)]
    choice = [[False] * (m + 1) for _ in range(k + 1)]
    for j in range(m + 1):
        dp[0][j] = 0.0
    for i in range(1, k + 1):
        for j in range(i, m + 1):
            skip = dp[i][j - 1]
            take = dp[i - 1][j - 1] + abs(cands[j - 1].onset - exp[i - 1])
            if take <= skip:
                dp[i][j], choice[i][j] = take, True
            else:
                dp[i][j] = skip
    res = []
    i, j = k, m
    while i > 0:
        if choice[i][j]:
            res.append((sylls[i - 1], cands[j - 1]))
            i -= 1
        j -= 1
    return res[::-1]
