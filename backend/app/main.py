"""HTTP API for the squat analysis app.

    uvicorn app.main:app --port 8000        (run from backend/)

    GET    /api/health                  is the server up; is AI feedback on
    POST   /api/jobs                    upload a video (multipart field "file") -> job
    GET    /api/jobs/{id}               status: queued / running (stage, progress, eta) / done / error
    GET    /api/jobs/{id}/result        everything the page shows (when done)
    GET    /api/jobs/{id}/video         the prepared video (H.264 MP4, supports seeking)
    POST   /api/jobs/{id}/reassess      re-run the rules and feedback from saved data (?ai=false)
    DELETE /api/jobs/{id}               delete the upload and all results

Errors are JSON: {"error": {"code": "...", "message": "text for the user"}}.
If frontend/dist exists it is served at /.
"""
from __future__ import annotations

import json
import os
import shutil
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import config, jobs

CHUNK = 1 << 20


@asynccontextmanager
async def lifespan(_app):
    config.JOBS_DIR.mkdir(parents=True, exist_ok=True)
    jobs.cleanup_old_jobs()
    yield


app = FastAPI(title="Squat analysis", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2048)   # result.json ~0.5 MB -> ~0.1 MB
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


def fail(status: int, code: str, message: str):
    raise HTTPException(status, detail={"code": code, "message": message})


@app.exception_handler(StarletteHTTPException)     # also unknown URLs, wrong methods
async def _http_error(_req: Request, exc: StarletteHTTPException):
    if isinstance(exc.detail, dict):
        detail = exc.detail
    elif exc.status_code == 404:
        detail = {"code": "not_found", "message": "Not found."}
    else:
        detail = {"code": "error", "message": str(exc.detail)}
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def _bad_request(_req: Request, exc: RequestValidationError):
    missing_file = any(e.get("loc", [None])[-1] == "file" for e in exc.errors())
    msg = "Please choose a video file to upload." if missing_file else "The request was not valid."
    return JSONResponse({"error": {"code": "no_file" if missing_file else "bad_request", "message": msg}},
                        status_code=400)


def _dir(job_id: str):
    try:
        d = jobs.job_dir(job_id)
    except KeyError:
        fail(404, "not_found", "This analysis was not found. It may have been deleted.")
    if not d.exists():
        fail(404, "not_found", "This analysis was not found. It may have been deleted.")
    return d


@app.get("/api/health")
def health():
    from pipeline.feedback import DEFAULT_MODEL, load_env
    load_env()
    ai = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")) and \
        os.environ.get("FEEDBACK_PROVIDER", "gemini").lower() != "rules"
    return {"ok": True, "ai_feedback": ai, "model": os.environ.get("GEMINI_MODEL", DEFAULT_MODEL) if ai else None,
            "limits": {"max_upload_mb": config.MAX_UPLOAD_MB, "max_duration_s": config.MAX_DURATION_S}}


@app.post("/api/jobs", status_code=202)
def create_job(file: UploadFile = File(...)):
    name = file.filename or "video"
    ext = os.path.splitext(name)[1].lower()
    if ext not in config.VIDEO_EXTENSIONS and not (file.content_type or "").startswith("video/"):
        fail(415, "not_a_video", "Please upload a video file (MP4, MOV, WebM).")
    jobs.cleanup_old_jobs()
    job_id, path = jobs.create_job(name)
    limit = config.MAX_UPLOAD_MB * (1 << 20)
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    fail(413, "too_large", f"This file is larger than {config.MAX_UPLOAD_MB:.0f} MB. "
                                           "Please trim the video or record at a lower resolution.")
                out.write(chunk)
        if size == 0:
            fail(400, "empty_file", "The uploaded file is empty.")
        info = jobs.probe(path)
    except jobs.UserError as e:
        shutil.rmtree(path.parent, ignore_errors=True)
        fail(422, e.code, e.message)
    except HTTPException:
        shutil.rmtree(path.parent, ignore_errors=True)
        raise
    return jobs.submit(job_id, path, name, info)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    _dir(job_id)
    try:
        return jobs.get_status(job_id)
    except KeyError:
        fail(404, "not_found", "This analysis was not found.")


@app.get("/api/jobs/{job_id}/result")
def job_result(job_id: str):
    d = _dir(job_id)
    st = jobs.get_status(job_id)
    if st["state"] == "error":
        fail(409, st["error"]["code"], st["error"]["message"])
    f = d / "result.json"
    if st["state"] != "done" or not f.exists():
        fail(409, "not_ready", "The analysis is not finished yet.")
    return JSONResponse(json.loads(f.read_text(encoding="utf-8")))


@app.get("/api/jobs/{job_id}/video")
def job_video(job_id: str):
    f = _dir(job_id) / "video.mp4"
    if not f.exists():
        fail(404, "not_ready", "The video is not ready yet.")
    return FileResponse(f, media_type="video/mp4")


@app.post("/api/jobs/{job_id}/reassess")
def job_reassess(job_id: str, ai: bool = True):
    d = _dir(job_id)
    if jobs.get_status(job_id)["state"] != "done":
        fail(409, "not_ready", "The analysis is not finished yet.")
    return jobs.reassess(None, d, use_ai=ai)


@app.delete("/api/jobs/{job_id}", status_code=204)
def job_delete(job_id: str):
    _dir(job_id)
    try:
        jobs.delete_job(job_id)
    except jobs.UserError as e:
        fail(409, e.code, e.message)


if config.FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIST, html=True), name="frontend")
