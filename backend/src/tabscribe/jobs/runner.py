"""Job manager: runs pipelines in isolated worker processes, one GPU job at a time.

Workers report events through a multiprocessing queue; the manager keeps each job's event
history (so late subscribers can replay it) and fans events out to async subscribers.
"""

from __future__ import annotations

import asyncio
import multiprocessing as mp
import queue
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import psutil


def _worker_main(project_root: str, from_stage: str | None, q) -> None:
    """Entry point of the worker process."""
    try:
        from tabscribe.jobs.stages import run_pipeline
        from tabscribe.project.store import Project

        project = Project(Path(project_root))
        run_pipeline(project, q.put, from_stage=from_stage)
        q.put({"type": "finished", "ok": True})
    except Exception as e:  # noqa: BLE001
        from tabscribe.errors import UserFacingError

        msg = str(e) if isinstance(e, UserFacingError) else f"{type(e).__name__}: {e}"
        q.put({"type": "finished", "ok": False, "error": msg, "trace": traceback.format_exc()})


@dataclass
class Job:
    id: str
    project_id: str
    project_root: str
    from_stage: str | None
    status: str = "queued"  # queued | running | done | failed | cancelled
    events: list[dict] = field(default_factory=list)
    created: float = field(default_factory=time.time)
    error: str | None = None
    process: mp.Process | None = None
    subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = field(
        default_factory=list)

    def summary(self) -> dict:
        return {"id": self.id, "projectId": self.project_id, "status": self.status,
                "error": self.error, "created": self.created, "events": self.events}


class JobManager:
    def __init__(self, worker=None) -> None:
        self._worker = worker or _worker_main
        self.jobs: dict[str, Job] = {}
        self._queue: queue.Queue[Job] = queue.Queue()
        self._lock = threading.Lock()
        self._ctx = mp.get_context("spawn")
        self._thread = threading.Thread(target=self._loop, daemon=True, name="job-loop")
        self._thread.start()

    # ---- public API -------------------------------------------------------------
    def submit(self, project_id: str, project_root: Path, from_stage: str | None = None) -> Job:
        with self._lock:
            for j in self.jobs.values():
                if j.project_id == project_id and j.status in ("queued", "running"):
                    return j
            job = Job(id=uuid.uuid4().hex[:12], project_id=project_id,
                      project_root=str(project_root), from_stage=from_stage)
            self.jobs[job.id] = job
        self._set_project_status(job, "running")
        self._publish(job, {"type": "job", "status": "queued"})
        self._queue.put(job)
        return job

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or job.status not in ("queued", "running"):
            return False
        if job.status == "queued":
            job.status = "cancelled"
        elif job.process and job.process.is_alive():
            _kill_tree(job.process.pid)
            job.status = "cancelled"
        self._set_project_status(job, "failed", "cancelled")
        self._publish(job, {"type": "job", "status": "cancelled"})
        return True

    def active_for(self, project_id: str) -> Job | None:
        for j in self.jobs.values():
            if j.project_id == project_id and j.status in ("queued", "running"):
                return j
        return None

    def subscribe(self, job: Job) -> asyncio.Queue:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue = asyncio.Queue()
        with self._lock:
            for ev in job.events:
                q.put_nowait(ev)
            job.subscribers.append((loop, q))
        return q

    def unsubscribe(self, job: Job, q: asyncio.Queue) -> None:
        with self._lock:
            job.subscribers = [(lp, x) for lp, x in job.subscribers if x is not q]

    def shutdown(self) -> None:
        for j in self.jobs.values():
            if j.process and j.process.is_alive():
                _kill_tree(j.process.pid)

    # ---- internals --------------------------------------------------------------
    def _publish(self, job: Job, ev: dict) -> None:
        ev = {**ev, "jobId": job.id, "t": time.time()}
        with self._lock:
            job.events.append(ev)
            subs = list(job.subscribers)
        for loop, q in subs:
            loop.call_soon_threadsafe(q.put_nowait, ev)

    def _loop(self) -> None:
        while True:
            job = self._queue.get()
            if job.status == "cancelled":
                continue
            self._run(job)

    def _run(self, job: Job) -> None:
        q = self._ctx.Queue()
        proc = self._ctx.Process(target=self._worker,
                                 args=(job.project_root, job.from_stage, q), daemon=True)
        job.process = proc
        job.status = "running"
        self._publish(job, {"type": "job", "status": "running"})
        proc.start()
        finished = False
        while True:
            try:
                ev = q.get(timeout=0.5)
            except queue.Empty:
                if not proc.is_alive():
                    break
                continue
            if ev.get("type") == "finished":
                finished = True
                if ev.get("ok"):
                    job.status = "done"
                    self._publish(job, {"type": "job", "status": "done"})
                else:
                    job.status = "failed"
                    job.error = ev.get("error")
                    self._set_project_status(job, "failed", job.error)
                    self._publish(job, {"type": "job", "status": "failed", "error": job.error,
                                        "trace": ev.get("trace")})
                break
            self._publish(job, ev)
        proc.join(timeout=5)
        if not finished and job.status != "cancelled":
            job.status = "failed"
            job.error = f"worker exited unexpectedly (code {proc.exitcode})"
            self._set_project_status(job, "failed", job.error)
            self._publish(job, {"type": "job", "status": "failed", "error": job.error})

    @staticmethod
    def _set_project_status(job: Job, status: str, error: str | None = None) -> None:
        from tabscribe.project.store import Project

        try:
            p = Project(Path(job.project_root))
            with p.lock():
                p.reload()
                p.meta.status = status  # type: ignore[assignment]
                p.meta.error = error
                p.save()
        except Exception:  # noqa: BLE001 - status is best effort
            pass


def _kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=5)
