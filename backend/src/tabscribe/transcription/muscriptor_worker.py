"""Runs MuScriptor inside its own Python environment; see muscriptor_t.py.

    python muscriptor_worker.py <model.safetensors> <instrument,...> <audio> <out.json> [<audio> <out.json> ...]

Loads the model once and writes the notes of each audio file to its own file. Not imported by the app.
"""

import json
import sys

import watch_parent  # noqa: F401  (same folder)
import torch
from muscriptor import NoteEndEvent, TranscriptionModel
from muscriptor import transcription_model as tm

weights, instruments, *pairs = sys.argv[1:]
if not pairs or len(pairs) % 2:
    sys.exit("expected pairs of <audio> <out.json>")

# Load the file into normal memory: two copies on a 12 GB card make loading take minutes.
_load_file = tm.load_file
tm.load_file = lambda path, device=None: _load_file(path, device="cpu")

cuda = torch.cuda.is_available()
model = TranscriptionModel.load_model(weights, device="cuda" if cuda else "cpu",
                                      dtype="bfloat16" if cuda else "float32")
if cuda:
    torch.cuda.empty_cache()
for audio, out in zip(pairs[::2], pairs[1::2]):
    events = model.transcribe(audio, instruments=instruments.split(","),
                              batch_size=4 if cuda else 1, prelude_forcing=False)
    notes = [{"onset": e.start_event.start_time, "offset": e.end_time, "pitch": e.start_event.pitch}
             for e in events if isinstance(e, NoteEndEvent)]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(notes, f)
