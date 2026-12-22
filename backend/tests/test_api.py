"""Tests for Step 10 (API). Runs the whole pipeline on a 3 s clip (~15 s)."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

import imageio_ffmpeg
import pytest
from fastapi.testclient import TestClient

from app import config, jobs
from app.main import app

EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"
MAIN_VIDEO = EVIDENCE / "videos" / "barbell_side_heavy_5reps.mp4"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    old = config.JOBS_DIR
    config.JOBS_DIR = tmp_path_factory.mktemp("jobs")
    with TestClient(app) as c:
        yield c
    config.JOBS_DIR = old


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """Rep 1 of the main video (4.5-8 s), re-encoded as a phone-style MOV."""
    if not MAIN_VIDEO.exists():
        pytest.skip("evidence videos not downloaded")
    out = tmp_path_factory.mktemp("clip") / "my squat.mov"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-ss", "4.5", "-t", "3.5",
                    "-i", str(MAIN_VIDEO), "-c:v", "libx264", "-preset", "veryfast", str(out)], check=True)
    return out


def wait(client, job_id, timeout=180):
    seen = []
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/api/jobs/{job_id}").json()
        seen.append((st["state"], st.get("stage"), st["progress"]))
        if st["state"] in ("done", "error"):
            return st, seen
        time.sleep(0.3)
    raise AssertionError(f"job did not finish: {seen[-3:]}")


def test_health(client):
    r = client.get("/api/health").json()
    assert r["ok"] and "ai_feedback" in r and r["limits"]["max_duration_s"] > 0


def test_full_job(client, clip, monkeypatch):
    monkeypatch.setenv("FEEDBACK_PROVIDER", "rules")       # no network in tests
    with open(clip, "rb") as f:
        r = client.post("/api/jobs", files={"file": (clip.name, f, "video/quicktime")})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["state"] in ("queued", "running") and job["original_filename"] == "my squat.mov"

    st, seen = wait(client, job["job_id"])
    assert st["state"] == "done", st
    progress = [p for _, _, p in seen]
    assert progress == sorted(progress)                     # never goes backwards
    assert {"pose", "bar"} <= {s for _, s, _ in seen if s}  # stages reported

    res = client.get(f"/api/jobs/{job['job_id']}/result").json()
    assert res["summary"]["complete_reps"] == 1
    assert res["feedback"]["source"] == "rules"
    v = res["assessment"]["reps"][0]["verdicts"]
    assert {x["rule_id"] for x in v} >= {"depth_below_parallel", "no_pause_at_bottom"}
    fr = res["overlay"]["frames"]
    assert len(fr) > 40 and fr[20]["lm"]["right_hip"][2] in (0, 1)
    assert any(f["bar"] for f in fr)

    vid = client.get(res["video"]["url"])
    assert vid.status_code == 200 and vid.headers["content-type"] == "video/mp4"
    part = client.get(res["video"]["url"], headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100          # seeking works

    again = client.post(f"/api/jobs/{job['job_id']}/reassess?ai=false")
    assert again.status_code == 200 and again.json()["summary"] == res["summary"]

    assert client.delete(f"/api/jobs/{job['job_id']}").status_code == 204
    assert client.get(f"/api/jobs/{job['job_id']}").status_code == 404


@pytest.mark.parametrize("name,data,ctype,code", [
    ("notes.txt", b"hello", "text/plain", "not_a_video"),
    ("empty.mp4", b"", "video/mp4", "empty_file"),
    ("fake.mp4", b"this is not really a video" * 100, "video/mp4", "unreadable_video"),
])
def test_bad_uploads(client, name, data, ctype, code):
    r = client.post("/api/jobs", files={"file": (name, data, ctype)})
    assert r.status_code in (400, 415, 422)
    assert r.json()["error"]["code"] == code and r.json()["error"]["message"]
    assert not any(config.JOBS_DIR.glob("*/upload*"))       # rejected uploads are not kept


def test_limits(client, clip, monkeypatch):
    monkeypatch.setattr(config, "MAX_DURATION_S", 2.0)
    with open(clip, "rb") as f:
        r = client.post("/api/jobs", files={"file": (clip.name, f, "video/quicktime")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "too_long"
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0.01)
    with open(clip, "rb") as f:
        r = client.post("/api/jobs", files={"file": (clip.name, f, "video/quicktime")})
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"


def test_no_file(client):
    r = client.post("/api/jobs")
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_file"


@pytest.mark.parametrize("path", ["/api/jobs/0123456789abcdef0123456789abcdef",
                                  "/api/jobs/..%2F..%2Fetc", "/api/jobs/nothex/result"])
def test_unknown_job(client, path):
    r = client.get(path)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_restart_marks_running_job_interrupted(client, tmp_path):
    job_id = "ab" * 16
    d = config.JOBS_DIR / job_id
    d.mkdir()
    jobs._write_json(d / "status.json", {"job_id": job_id, "state": "running", "progress": 0.4})
    st = client.get(f"/api/jobs/{job_id}").json()
    assert st["state"] == "error" and st["error"]["code"] == "interrupted"
