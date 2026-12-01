"""Instrument identification on a stem with PANNs (Cnn14, AudioSet tags).

Used to (a) name what is in the leftover "other" stem and (b) pick the right General MIDI
program for the keys stem (piano vs e-piano vs organ vs synth).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tabscribe.audio.io import read_audio, rms_db
from tabscribe.config import device, free_gpu
from tabscribe.models_dl import ensure
from tabscribe.project.ir import InstrumentGuess

PANNS_SR = 32000

# AudioSet label -> (display name, GM program 0-based, family)
WHITELIST: dict[str, tuple[str, int, str]] = {
    "Piano": ("Piano", 0, "keys"),
    "Electric piano": ("Electric Piano", 4, "keys"),
    "Organ": ("Organ", 16, "keys"),
    "Hammond organ": ("Hammond Organ", 16, "keys"),
    "Electronic organ": ("Organ", 16, "keys"),
    "Harpsichord": ("Harpsichord", 6, "keys"),
    "Synthesizer": ("Synth", 81, "synth"),
    "Keyboard (musical)": ("Keyboard", 0, "keys"),
    "Accordion": ("Accordion", 21, "keys"),
    "Harmonica": ("Harmonica", 22, "wind"),
    "Violin, fiddle": ("Violin", 40, "strings"),
    "Cello": ("Cello", 42, "strings"),
    "Double bass": ("Contrabass", 43, "strings"),
    "Bowed string instrument": ("Strings", 48, "strings"),
    "String section": ("Strings", 48, "strings"),
    "Orchestra": ("Orchestra", 48, "strings"),
    "Harp": ("Harp", 46, "strings"),
    "Brass instrument": ("Brass", 61, "brass"),
    "Trumpet": ("Trumpet", 56, "brass"),
    "Trombone": ("Trombone", 57, "brass"),
    "French horn": ("French Horn", 60, "brass"),
    "Saxophone": ("Saxophone", 65, "wind"),
    "Flute": ("Flute", 73, "wind"),
    "Clarinet": ("Clarinet", 71, "wind"),
    "Wind instrument, woodwind instrument": ("Woodwinds", 73, "wind"),
    "Bagpipes": ("Bagpipes", 109, "wind"),
    "Banjo": ("Banjo", 105, "plucked"),
    "Ukulele": ("Ukulele", 24, "plucked"),
    "Mandolin": ("Mandolin", 25, "plucked"),
    "Sitar": ("Sitar", 104, "plucked"),
    "Electric guitar": ("Electric Guitar", 29, "guitar"),
    "Acoustic guitar": ("Acoustic Guitar", 25, "guitar"),
    "Guitar": ("Guitar", 25, "guitar"),
    "Steel guitar, slide guitar": ("Steel Guitar", 25, "guitar"),
    "Choir": ("Choir", 52, "voice"),
    "Singing": ("Voice", 53, "voice"),
    "Glockenspiel": ("Glockenspiel", 9, "mallets"),
    "Vibraphone": ("Vibraphone", 11, "mallets"),
    "Marimba, xylophone": ("Marimba", 12, "mallets"),
    "Bell": ("Bells", 14, "mallets"),
}


@dataclass
class StemActivity:
    significant: bool
    active_fraction: float
    energy_db: float


def stem_activity(stem: Path, mix_db: float, gate_db: float = -45.0,
                  min_fraction: float = 0.20, max_below_mix_db: float = 18.0) -> StemActivity:
    y, sr = read_audio(stem, mono=True)
    hop = sr
    frames = [y[i:i + hop] for i in range(0, len(y), hop)]
    act = np.array([rms_db(f) > gate_db for f in frames if len(f)])
    frac = float(act.mean()) if len(act) else 0.0
    gated = np.concatenate([f for f, a in zip(frames, act, strict=False) if a]) if act.any() \
        else np.zeros(1)
    energy = rms_db(gated)
    significant = bool(frac >= min_fraction and energy >= mix_db - max_below_mix_db)
    return StemActivity(significant, float(frac), float(energy))


def tag_stem(stem: Path, families: set[str] | None = None,
             gate_db: float = -45.0) -> InstrumentGuess:
    """Average clip-level AudioSet probabilities over active 10 s windows and return the
    most likely whitelisted instrument (optionally restricted to some families)."""
    ensure("panns_labels")
    ckpt = ensure("panns_cnn14")
    from panns_inference import AudioTagging, labels

    y, _ = read_audio(stem, mono=True, sr=PANNS_SR)
    win = 10 * PANNS_SR
    chunks = [y[i:i + win] for i in range(0, max(1, len(y) - win // 2), win)]
    chunks = [c for c in chunks if len(c) > PANNS_SR and rms_db(c) > gate_db] or [y[:win]]
    batch = np.stack([np.pad(c, (0, win - len(c))) for c in chunks]).astype(np.float32)
    at = AudioTagging(checkpoint_path=str(ckpt), device=device())
    probs = []
    for i in range(0, len(batch), 8):
        clip, _ = at.inference(batch[i:i + 8])
        probs.append(clip)
    del at
    free_gpu()
    p = np.concatenate(probs).mean(axis=0)
    scored = []
    for label, (name, prog, fam) in WHITELIST.items():
        if families and fam not in families:
            continue
        if label in labels:
            scored.append((float(p[labels.index(label)]), name, prog))
    scored.sort(reverse=True)
    if not scored:
        return InstrumentGuess(label="unknown", gmProgram=0, confidence=0.0)
    best = scored[0]
    total = sum(s for s, _, _ in scored[:5]) or 1.0
    return InstrumentGuess(
        label=best[1], gmProgram=best[2], confidence=float(best[0] / total),
        alternatives=[(n, round(s / total, 3)) for s, n, _ in scored[1:4]],
    )


def family_of(label: str) -> str | None:
    for name, _, fam in WHITELIST.values():
        if name == label:
            return fam
    return None
