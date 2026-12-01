import sys
from pathlib import Path

import guitarpro as gp
import mido
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1] / "unit"))
from test_arrange import make_ir  # noqa: E402

from tabscribe.jobs.arrange_io import rebuild  # noqa: E402
from tabscribe.project.store import ProjectStore, SourceSpec  # noqa: E402
from tabscribe.server.app import TOKEN, create_app  # noqa: E402

H = {"X-Token": TOKEN}


class FakeJob:
    def __init__(self, pid):
        self.id = f"job-{pid}"
        self.project_id = pid


class FakeJobs:
    def __init__(self):
        self.jobs, self.submitted = {}, []

    def submit(self, pid, root, from_stage=None):
        self.submitted.append((pid, from_stage))
        return FakeJob(pid)

    def active_for(self, pid):
        return None

    def cancel(self, job_id):
        return True

    def shutdown(self):
        pass


@pytest.fixture
def env(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    jobs = FakeJobs()
    client = TestClient(create_app(store, jobs))
    p = store.create(SourceSpec(kind="file", path="x.mp3"), "Test Song")
    p.save_ir(make_ir())
    rebuild(p)
    return client, store, jobs, p


def test_auth_required(env):
    client, *_ = env
    assert client.get("/health").status_code == 200
    assert client.get("/projects").status_code == 401
    assert client.get("/projects", headers=H).status_code == 200


def test_create_project_from_file_submits_job(env, tmp_path):
    client, _, jobs, _ = env
    f = tmp_path / "song.mp3"
    f.write_bytes(b"fake")
    r = client.post("/projects", headers=H,
                    json={"source": {"kind": "file", "path": str(f)}, "preset": "fast"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["project"]["title"] == "song" and body["project"]["preset"] == "fast"
    assert jobs.submitted[-1][0] == body["project"]["id"]
    missing = client.post("/projects", headers=H,
                          json={"source": {"kind": "file", "path": str(tmp_path / "nope.mp3")}})
    assert missing.status_code == 400


def test_project_summary_and_preview(env):
    client, _, _, p = env
    s = client.get(f"/projects/{p.id}", headers=H).json()
    names = [t["name"] for t in s["arranged"]["tracks"]]
    assert names == ["Vocals", "Guitar", "Bass", "Drums"]
    r = client.get(f"/projects/{p.id}/preview.gp5", headers=H)
    assert r.status_code == 200 and r.content[1:25] == b"FICHIER GUITAR PRO v5.10"


def test_settings_roundtrip_capo(env, tmp_path):
    client, _, _, p = env
    settings = client.get(f"/projects/{p.id}/settings", headers=H).json()
    settings["tracks"]["guitar"] = {"capo": 3}
    r = client.put(f"/projects/{p.id}/settings", headers=H, json=settings)
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["revision"] == 1
    out = tmp_path / "pv.gp5"
    out.write_bytes(client.get(f"/projects/{p.id}/preview.gp5", headers=H).content)
    gtr = next(t for t in gp.parse(str(out), encoding="utf-8").tracks if t.name == "Guitar")
    assert gtr.offset == 3
    first = gtr.measures[0].voices[0].beats[0].notes[0]
    assert first.value + 3 + 40 == 40 + 12  # low E (40) now played at fret 9 with capo 3


def test_export_gp5_and_midi_respect_track_selection(env, tmp_path):
    client, _, _, p = env
    gp5 = tmp_path / "out.gp5"
    r = client.post(f"/projects/{p.id}/export", headers=H,
                    json={"format": "gp5", "path": str(gp5), "tracks": ["guitar", "bass"]})
    assert r.status_code == 200, r.text
    assert [t.name for t in gp.parse(str(gp5), encoding="utf-8").tracks] == ["Guitar", "Bass"]
    mid = tmp_path / "out.mid"
    r = client.post(f"/projects/{p.id}/export", headers=H,
                    json={"format": "midi", "path": str(mid)})
    assert r.status_code == 200, r.text
    m = mido.MidiFile(str(mid))
    names = [msg.name for tr in m.tracks for msg in tr if msg.type == "track_name"]
    assert names[1:] == ["Vocals", "Guitar", "Bass", "Drums"]
    drum_notes = [msg for msg in m.tracks[4] if msg.type == "note_on"]
    assert drum_notes and all(msg.channel == 9 for msg in drum_notes)


def test_invalid_settings_rejected_and_last_track_cannot_be_deleted(env):
    client, _, _, p = env
    s = client.get(f"/projects/{p.id}/settings", headers=H).json()
    for bad in ({"capo": 40}, {"tuning": [1, 2]}, {"fret": {"maxFret": 99}}):
        s2 = {**s, "tracks": {"guitar": bad}}
        assert client.put(f"/projects/{p.id}/settings", headers=H, json=s2).status_code == 422
    assert client.put(f"/projects/{p.id}/settings", headers=H,
                      json={**s, "transpose": 99}).status_code == 422
    all_gone = {**s, "tracks": {t: {"deleted": True} for t in ("vocals", "guitar", "bass",
                                                                "drums")}}
    r = client.put(f"/projects/{p.id}/settings", headers=H, json=all_gone)
    assert r.status_code == 422 and "At least one track" in r.json()["detail"]
    # rolled back: the project still renders with its previous settings
    summary = client.get(f"/projects/{p.id}", headers=H).json()
    assert summary["settings"]["revision"] == s["revision"]
    assert len(summary["arranged"]["tracks"]) == 4
