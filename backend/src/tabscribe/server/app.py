"""HTTP + WebSocket API used by the Electron app (localhost only, token protected)."""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import threading
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from tabscribe import __version__
from tabscribe.audio.io import read_json
from tabscribe.jobs.runner import JobManager
from tabscribe.jobs.stages import stage_plan
from tabscribe.project.settings import Settings
from tabscribe.project.store import Mode, Preset, Project, ProjectStore, SourceSpec

TOKEN = os.environ.get("TABSCRIBE_TOKEN") or secrets.token_urlsafe(24)


class CreateProject(BaseModel):
    source: SourceSpec
    preset: Preset = "quality"
    mode: Mode = "tabs"
    title: str | None = None


class RunRequest(BaseModel):
    fromStage: str | None = None


class ExportRequest(BaseModel):
    format: Literal["gp5", "midi", "stems"]
    path: str  # destination file (gp5/midi) or folder (stems)
    # track ids (stems: stem names) to include; default: settings.export (stems: all)
    tracks: list[str] | None = None


def create_app(store: ProjectStore | None = None, jobs: JobManager | None = None) -> FastAPI:
    app = FastAPI(title="tab-scribe", version=__version__)
    app.state.store = store or ProjectStore()
    app.state.jobs = jobs or JobManager()
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])

    def auth(request: Request) -> None:
        tok = request.headers.get("x-token") or request.query_params.get("token")
        if not secrets.compare_digest(tok or "", TOKEN):
            raise HTTPException(401, "bad token")

    def project_or_404(pid: str) -> Project:
        try:
            return app.state.store.get(pid)
        except KeyError:
            raise HTTPException(404, "no such project") from None

    def summary(p: Project) -> dict:
        tracks_file = p.path("derived", "tracks.json")
        sep = p.meta.cache.get("separate")
        job = app.state.jobs.active_for(p.id)
        return {
            **p.meta.model_dump(mode="json", exclude={"cache"}),
            "stages": {k: {"seconds": v.seconds, "finishedAt": v.finishedAt}
                       for k, v in p.meta.cache.items()},
            "arranged": read_json(tracks_file) if tracks_file.exists() else None,
            "stems": sep.outputs.get("play", {}) if sep else {},
            "activeJob": job.id if job else None,
        }

    @app.get("/health")
    def health() -> dict:
        from tabscribe.config import device

        return {"ok": True, "version": __version__, "device": device()}

    @app.get("/stages", dependencies=[Depends(auth)])
    def stages(mode: Mode = "tabs") -> list[dict]:
        return stage_plan(mode)

    @app.get("/projects", dependencies=[Depends(auth)])
    def list_projects() -> list[dict]:
        return [m.model_dump(mode="json", exclude={"cache", "settings"})
                for m in app.state.store.list()]

    @app.post("/projects", dependencies=[Depends(auth)])
    async def create_project(body: CreateProject) -> dict:
        title = body.title
        if body.source.kind == "youtube":
            if not body.source.url:
                raise HTTPException(400, "missing url")
            if not title:
                from tabscribe.audio.ingest import youtube_info

                try:
                    info = await run_in_threadpool(youtube_info, body.source.url)
                except Exception as e:  # noqa: BLE001
                    raise HTTPException(400, f"could not read YouTube video: {e}") from e
                title = info.get("track") or info.get("title") or "YouTube audio"
        else:
            if not body.source.path or not Path(body.source.path).is_file():
                raise HTTPException(400, "file not found")
            title = title or Path(body.source.path).stem
        p = app.state.store.create(body.source, title, body.preset, body.mode)
        job = app.state.jobs.submit(p.id, p.root)
        return {"project": summary(p), "jobId": job.id}

    @app.get("/projects/{pid}", dependencies=[Depends(auth)])
    def get_project(pid: str) -> dict:
        return summary(project_or_404(pid))

    @app.delete("/projects/{pid}", dependencies=[Depends(auth)])
    def delete_project(pid: str) -> dict:
        p = project_or_404(pid)
        job = app.state.jobs.active_for(pid)
        if job:
            app.state.jobs.cancel(job.id)
        shutil.rmtree(p.root, ignore_errors=True)
        return {"ok": True}

    @app.post("/projects/{pid}/run", dependencies=[Depends(auth)])
    def run(pid: str, body: RunRequest) -> dict:
        p = project_or_404(pid)
        job = app.state.jobs.submit(p.id, p.root, body.fromStage)
        return {"jobId": job.id}

    @app.post("/projects/{pid}/make-tabs", dependencies=[Depends(auth)])
    def make_tabs(pid: str) -> dict:
        """Continue a separate-only song with the full transcription."""
        p = project_or_404(pid)
        with p.lock():
            p.reload()
            p.meta.mode = "tabs"
            p.save()
        return {"jobId": app.state.jobs.submit(p.id, p.root).id}

    @app.patch("/projects/{pid}/preset", dependencies=[Depends(auth)])
    def set_preset(pid: str, body: dict) -> dict:
        p = project_or_404(pid)
        preset = body.get("preset")
        if preset not in ("quality", "fast"):
            raise HTTPException(400, "preset must be quality or fast")
        with p.lock():
            p.reload()
            p.meta.preset = preset
            p.save()
        job = app.state.jobs.submit(p.id, p.root)
        return {"jobId": job.id}

    @app.get("/jobs/{job_id}", dependencies=[Depends(auth)])
    def get_job(job_id: str) -> dict:
        job = app.state.jobs.jobs.get(job_id)
        if not job:
            raise HTTPException(404, "no such job")
        return job.summary()

    @app.post("/jobs/{job_id}/cancel", dependencies=[Depends(auth)])
    def cancel_job(job_id: str) -> dict:
        return {"ok": app.state.jobs.cancel(job_id)}

    @app.websocket("/ws/jobs/{job_id}")
    async def ws_job(ws: WebSocket, job_id: str):
        if not secrets.compare_digest(ws.query_params.get("token", ""), TOKEN):
            await ws.close(code=4401)
            return
        job = app.state.jobs.jobs.get(job_id)
        if not job:
            await ws.close(code=4404)
            return
        await ws.accept()
        q = app.state.jobs.subscribe(job)

        async def reader():
            while True:
                msg = await ws.receive_json()
                if msg.get("type") == "cancel":
                    app.state.jobs.cancel(job_id)

        reader_task = asyncio.create_task(reader())
        try:
            while True:
                ev = await q.get()
                await ws.send_json(ev)
                if ev.get("type") == "job" and ev.get("status") in ("done", "failed",
                                                                     "cancelled"):
                    break
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            reader_task.cancel()
            app.state.jobs.unsubscribe(job, q)
            try:
                await ws.close()
            except RuntimeError:
                pass

    @app.get("/projects/{pid}/settings", dependencies=[Depends(auth)])
    def get_settings(pid: str) -> dict:
        return project_or_404(pid).meta.settings.model_dump(mode="json")

    @app.put("/projects/{pid}/settings", dependencies=[Depends(auth)])
    async def put_settings(pid: str, body: Settings) -> dict:
        p = project_or_404(pid)
        if p.load_ir() is None:
            raise HTTPException(409, "project is not processed yet")
        with p.lock():
            p.reload()
            previous = p.meta.settings
            body.revision = previous.revision + 1
            p.meta.settings = body
            p.save()
        from tabscribe.jobs.arrange_io import rebuild

        from tabscribe.errors import UserFacingError

        try:
            await run_in_threadpool(rebuild, p)
        except UserFacingError as e:
            with p.lock():  # keep the last good settings
                p.reload()
                p.meta.settings = previous
                p.save()
            await run_in_threadpool(rebuild, p)
            raise HTTPException(422, str(e)) from e
        except Exception as e:  # noqa: BLE001
            with p.lock():
                p.reload()
                p.meta.settings = previous
                p.save()
            await run_in_threadpool(rebuild, p)
            raise HTTPException(422, f"Could not apply that change: {e}") from e
        return summary(p.reload())

    @app.get("/projects/{pid}/preview.gp5", dependencies=[Depends(auth)])
    def preview(pid: str):
        f = project_or_404(pid).path("derived", "preview.gp5")
        if not f.exists():
            raise HTTPException(404, "not arranged yet")
        return FileResponse(f, media_type="application/octet-stream",
                            headers={"Cache-Control": "no-store"})

    @app.get("/projects/{pid}/audio/{name}", dependencies=[Depends(auth)])
    def audio(pid: str, name: str):
        p = project_or_404(pid)
        if name == "mix":
            f = p.mix
        else:
            sep = p.meta.cache.get("separate")
            rel = sep.outputs.get("play", {}).get(name) if sep else None
            if not rel:
                raise HTTPException(404, "no such stem")
            f = p.path(rel)
        if not f.exists():
            raise HTTPException(404, "missing audio file")
        return FileResponse(f, media_type="audio/flac")

    @app.post("/projects/{pid}/export", dependencies=[Depends(auth)])
    async def export(pid: str, body: ExportRequest) -> dict:
        p = project_or_404(pid)
        return await run_in_threadpool(_export, p, body)

    @app.post("/projects/{pid}/score.gp5", dependencies=[Depends(auth)])
    async def score_bytes(pid: str, body: dict):
        """GP5 bytes for the selected tracks (the app converts them to .gp with alphaTab)."""
        import tempfile

        from tabscribe.export.gp5 import write_gp5

        p = project_or_404(pid)
        score = _filtered_score(p, body.get("tracks"))
        with tempfile.TemporaryDirectory() as d:
            out = write_gp5(score, Path(d) / "score.gp5", lyrics_mode="alphatab")
            data = out.read_bytes()
        from fastapi.responses import Response

        return Response(data, media_type="application/octet-stream")

    @app.post("/shutdown", dependencies=[Depends(auth)])
    def shutdown() -> JSONResponse:
        app.state.jobs.shutdown()
        threading.Timer(0.2, os._exit, args=(0,)).start()
        return JSONResponse({"ok": True})

    return app


def _export(p: Project, body: ExportRequest) -> dict:
    from tabscribe.export.gp5 import write_gp5
    from tabscribe.export.midi import write_midi

    dst = Path(body.path)
    if body.format == "stems":
        sep = p.meta.cache.get("separate")
        if not sep:
            raise HTTPException(409, "no stems yet")
        dst.mkdir(parents=True, exist_ok=True)
        written = []
        for name, rel in sep.outputs.get("play", {}).items():
            if body.tracks is not None and name not in body.tracks:
                continue
            out = dst / f"{p.meta.title[:60]} - {name}.flac".replace("/", "-")
            shutil.copy2(p.path(rel), out)
            written.append(str(out))
        return {"written": written}

    score = _filtered_score(p, body.tracks)
    out = write_gp5(score, dst) if body.format == "gp5" else write_midi(score, dst)
    return {"written": [str(out)]}


def _filtered_score(p: Project, tracks: list[str] | None):
    from tabscribe.project.notated import NotatedScore

    nf = p.path("derived", "notated.json")
    if not nf.exists():
        raise HTTPException(409, "not arranged yet")
    score = NotatedScore.model_validate(read_json(nf))
    settings = p.meta.settings
    keep = set(tracks) if tracks is not None else {
        t.id for t in score.tracks
        if settings.tracks.get(t.id, None) is None or settings.tracks[t.id].export}
    score.tracks = [t for t in score.tracks if t.id in keep]
    if score.lyricsTrackId not in keep:
        score.lyricsTrackId = None
    if not score.tracks:
        raise HTTPException(400, "no tracks selected")
    return score
