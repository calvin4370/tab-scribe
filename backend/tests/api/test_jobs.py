"""Job manager robustness: cancellation, crashing workers, duplicate submissions."""

import time

import pytest

from tabscribe.devtools import fake_worker
from tabscribe.jobs.runner import JobManager
from tabscribe.project.store import ProjectStore, SourceSpec


@pytest.fixture
def project(tmp_path):
    return ProjectStore(tmp_path).create(SourceSpec(kind="file", path="x.wav"), "t")


def wait(job, statuses, timeout=30):
    t0 = time.time()
    while job.status not in statuses and time.time() - t0 < timeout:
        time.sleep(0.05)
    return job.status


def test_cancel_running_job(project):
    jm = JobManager(fake_worker.slow)
    job = jm.submit(project.id, project.root)
    assert wait(job, {"running"}) == "running"
    time.sleep(0.5)
    assert jm.cancel(job.id)
    assert job.status == "cancelled"
    assert not job.process.is_alive()
    assert project.reload().meta.status == "failed"


def test_crashing_worker_marks_job_failed(project):
    jm = JobManager(fake_worker.crash)
    job = jm.submit(project.id, project.root)
    assert wait(job, {"failed"}) == "failed"
    assert "exited unexpectedly" in job.error
    assert project.reload().meta.error


def test_duplicate_submission_returns_same_job_and_queue_runs_in_order(project, tmp_path):
    jm = JobManager(fake_worker.slow)
    a = jm.submit(project.id, project.root)
    assert jm.submit(project.id, project.root) is a
    other = ProjectStore(tmp_path).create(SourceSpec(kind="file", path="y.wav"), "u")
    b = jm.submit(other.id, other.root)
    assert wait(a, {"running"}) == "running"
    assert b.status == "queued"  # one GPU job at a time
    jm.cancel(a.id)
    assert wait(b, {"running"}) == "running"
    jm.cancel(b.id)
