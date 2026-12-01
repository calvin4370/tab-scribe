"""Run the arrange stage for a project and persist its derived outputs."""

from __future__ import annotations

import time
from dataclasses import asdict

from tabscribe.audio.io import write_json
from tabscribe.export.gp5 import write_gp5
from tabscribe.notation.build import ArrangeResult, arrange
from tabscribe.project.store import Project


def rebuild(project: Project) -> ArrangeResult:
    ir = project.load_ir()
    if ir is None:
        raise RuntimeError("project has no IR yet; run the pipeline first")
    project.reload()
    t0 = time.time()
    res = arrange(ir, project.meta.settings)
    if not res.score.tracks:
        from tabscribe.errors import UserFacingError

        raise UserFacingError("At least one track must remain: restore a deleted track.")
    rev = project.meta.settings.revision
    write_gp5(res.score, project.path("derived", "preview.gp5"), lyrics_mode="alphatab")
    write_json(project.path("derived", "notated.json"), res.score.model_dump(mode="json"))
    write_json(project.path("derived", "tracks.json"), {
        "revision": rev,
        "seconds": time.time() - t0,
        "tracks": [asdict(t) for t in res.tracks],
        "detected": res.detected.model_dump(mode="json"),
        "measures": [{"number": m.number, "startSec": m.startSec, "startTick": m.startTick,
                      "timeSig": m.timeSig, "tempoBpm": m.tempoBpm}
                     for m in res.score.measures],
        # exact audio-time -> score-tick map used by the app to sync playback
        "grid": {"times": [round(float(t), 4) for t in res.grid.beat_times],
                 "ticks": [int(t) for t in res.grid.beat_ticks]} if res.grid else None,
        "tuningOffsetCents": ir.source.tuningOffsetCents,
        "bpm": ir.grid.bpmEstimate,
    })
    with project.lock():
        project.reload()
        project.meta.status = "ready"
        project.meta.error = None
        project.save()
    return res

