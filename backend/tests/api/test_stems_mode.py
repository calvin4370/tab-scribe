"""Separate-only songs: no tabs until asked, and single tracks can be saved."""

import pytest
from fastapi.testclient import TestClient

from tabscribe.devtools import fake_worker
from tabscribe.jobs import stages
from tabscribe.jobs.runner import JobManager
from tabscribe.project.store import ProjectStore, SourceSpec, StageRecord
from tabscribe.server import app as server


@pytest.fixture
def env(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    jobs = JobManager(fake_worker.slow)
    client = TestClient(server.create_app(store, jobs), headers={"X-Token": server.TOKEN})
    yield store, jobs, client, tmp_path
    for j in list(jobs.jobs.values()):
        jobs.cancel(j.id)


def _with_stems(store):
    p = store.create(SourceSpec(kind="file", path="x.wav"), "song", mode="stems")
    for n in ("vocals", "bass"):
        p.path(f"{n}.flac").write_bytes(b"x")
    p.meta.cache["separate"] = StageRecord(
        key="k", outputs={"play": {"vocals": "vocals.flac", "bass": "bass.flac"}})
    p.save()
    return p


def test_stage_list_is_short(env):
    _, _, client, _ = env
    names = [s["stage"] for s in client.get("/stages?mode=stems").json()]
    assert names == ["ingest", "tuning", "separate"]
    assert client.get("/stages").json()[-1]["stage"] == "arrange"


def test_create_in_stems_mode(env):
    _, _, client, tmp = env
    wav = tmp / "a.wav"
    wav.write_bytes(b"RIFF")
    r = client.post("/projects", json={"source": {"kind": "file", "path": str(wav)},
                                       "mode": "stems"})
    assert r.status_code == 200 and r.json()["project"]["mode"] == "stems"


def test_make_tabs_switches_mode_and_starts_a_job(env):
    store, _, client, _ = env
    p = _with_stems(store)
    r = client.post(f"/projects/{p.id}/make-tabs")
    assert r.status_code == 200 and r.json()["jobId"]
    assert store.get(p.id).meta.mode == "tabs"


def test_save_one_track_only(env):
    store, _, client, tmp = env
    p = _with_stems(store)
    r = client.post(f"/projects/{p.id}/export", json={
        "format": "stems", "path": str(tmp / "out"), "tracks": ["bass"]})
    assert [f.name for f in (tmp / "out").iterdir()] == ["song - bass.flac"]
    assert len(r.json()["written"]) == 1


def test_pipeline_stops_after_separating(env, monkeypatch):
    store, _, _, _ = env
    p = store.create(SourceSpec(kind="file", path="x.wav"), "song", mode="stems")
    ran = []
    fakes = [stages.Stage(s.name, s.label, s.version, s.deps,
                          lambda c, d, n=s.name: ran.append(n) or {}) for s in stages.STAGES]
    monkeypatch.setattr(stages, "STAGES", fakes)
    monkeypatch.setattr(stages, "STAGE_BY_NAME", {s.name: s for s in fakes})
    stages.run_pipeline(p, lambda e: None)
    assert ran == ["ingest", "tuning", "separate"]


def test_old_projects_without_a_mode_are_tab_projects(env):
    store, _, _, _ = env
    p = store.create(SourceSpec(kind="file", path="x.wav"), "song")
    assert p.meta.mode == "tabs"
