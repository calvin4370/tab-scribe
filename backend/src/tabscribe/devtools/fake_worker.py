"""Stand-in pipeline workers for job-manager tests (must be importable by spawned processes)."""

import os
import time


def slow(project_root, from_stage, q) -> None:
    for i in range(100):
        q.put({"type": "progress", "stage": "fake", "status": "running", "progress": i / 100,
               "message": ""})
        time.sleep(0.05)
    q.put({"type": "finished", "ok": True})


def crash(project_root, from_stage, q) -> None:
    q.put({"type": "progress", "stage": "fake", "status": "running", "progress": 0.1,
           "message": ""})
    time.sleep(0.2)
    os._exit(3)  # simulates a hard crash (CUDA fault, OOM kill)


def quick(project_root, from_stage, q) -> None:
    q.put({"type": "finished", "ok": True})
