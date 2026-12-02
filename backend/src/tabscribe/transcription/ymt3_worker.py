"""Runs YourMT3+ (Apache-2.0) inside its own Python environment; see ymt3.py.

    python ymt3_worker.py <yourmt3 folder> <audio> <out.json> [<audio> <out.json> ...]

Uses the authors' own loader with the arguments from their demo. Not imported by the app.
"""
# ruff: noqa: E402, I001

import json
import os
import sys

import watch_parent  # noqa: F401  (same folder)

CHECKPOINT = "mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops@last.ckpt"
ARGS = ["-p", "2024", "-tk", "mc13_full_plus_256", "-dec", "multi-t5", "-nl", "26",
        "-enc", "perceiver-tf", "-sqr", "1", "-ff", "moe", "-wf", "4", "-nmoe", "8",
        "-kmoe", "2", "-act", "silu", "-epe", "rope", "-rp", "1", "-ac", "spec", "-hop", "300",
        "-atc", "1", "-pr", "16"]

space = os.path.abspath(sys.argv[1])
pairs = [(os.path.abspath(a), os.path.abspath(b)) for a, b in zip(sys.argv[2::2], sys.argv[3::2])]
os.chdir(space)
sys.path.insert(0, os.path.join(space, "amt", "src"))
sys.path.insert(0, space)

import soundfile as sf
import torch
import torchaudio
from model_helper import load_model_checkpoint
from utils.audio import slice_padded_array
from utils.event2note import merge_zipped_note_events_and_ties_to_notes
from utils.note2event import mix_notes

device = "cuda" if torch.cuda.is_available() else "cpu"
model = load_model_checkpoint(args=[CHECKPOINT, *ARGS], device="cpu").to(device)
inv = model.midi_output_inverse_vocab
frames, rate = model.audio_cfg["input_frames"], model.audio_cfg["sample_rate"]

for audio_path, out_path in pairs:
    y, sr = sf.read(audio_path, dtype="float32", always_2d=True)
    x = torch.from_numpy(y.mean(axis=1))[None]
    x = torchaudio.functional.resample(x, sr, rate)
    segs = torch.from_numpy(slice_padded_array(x, frames, frames).astype("float32"))
    segs = segs.to(device).unsqueeze(1)
    with torch.no_grad():
        pred, _ = model.inference_file(bsz=8, audio_segments=segs)
    starts = [frames * i / rate for i in range(segs.shape[0])]
    channels = []
    for ch in range(model.task_manager.num_decoding_channels):
        zipped, _, _ = model.task_manager.detokenize_list_batches(
            [a[:, ch, :] for a in pred], starts, return_events=True)
        channels.append(merge_zipped_note_events_and_ties_to_notes(zipped)[0])
    out = [{"onset": float(n.onset), "offset": float(n.offset), "pitch": int(n.pitch),
            "program": int(n.program if n.is_drum else inv.get(n.program, [n.program])[0]),
            "is_drum": bool(n.is_drum)} for n in mix_notes(channels)]
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    print("ok", audio_path, len(out), "notes", flush=True)
