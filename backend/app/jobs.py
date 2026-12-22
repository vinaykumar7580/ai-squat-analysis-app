"""Jobs: one uploaded video and its analysis.

Each job is a folder in JOBS_DIR (no database):

    upload.<ext>        the file as uploaded
    video.mp4           prepared copy (H.264, rotation applied); analysed and played back
    status.json         state / stage / progress, for the progress bar
    pose.json reps.json bar.json measure.json assess.json feedback.json
    result.json         everything the frontend needs, in one file
    log.txt             error details (never shown to the user)

Videos are analysed one at a time on a single worker thread: pose detection
uses all CPU cores, so running two at once would only make both slower.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2

from app import config

STAGES = [  # key, label shown to the user, share of the total time
    ("prepare", "Preparing the video", 0.04),
    ("pose", "Finding the lifter's joints", 0.60),
    ("reps", "Finding the reps", 0.02),
    ("bar", "Tracking the barbell", 0.24),
    ("assess", "Measuring and checking the rules", 0.03),
    ("feedback", "Writing your feedback", 0.07),
]
_START = {}
_acc = 0.0
for _k, _label, _w in STAGES:
    _START[_k] = _acc
    _acc += _w
WEIGHT = {k: w for k, _, w in STAGES}
LABEL = {k: label for k, label, _ in STAGES}

JOB_ID = re.compile(r"^[0-9a-f]{32}$")


class UserError(Exception):
    """A problem with the video the user can fix (shown as is)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# --- status ----------------------------------------------------------------------

_lock = threading.Lock()
_status: dict[str, dict] = {}
_queue: list[str] = []
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analysis")


def job_dir(job_id: str) -> Path:
    if not JOB_ID.match(job_id or ""):
        raise KeyError(job_id)
    return config.JOBS_DIR / job_id


def _write_json(path: Path, data) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for _ in range(5):          # Windows: the target may be open by a reader for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, path)


def _set(job_id: str, **changes) -> None:
    with _lock:
        st = _status[job_id]
        st.update(changes, updated_at=time.time())
        snapshot = dict(st)
    _write_json(job_dir(job_id) / "status.json", snapshot)


def get_status(job_id: str) -> dict:
    d = job_dir(job_id)
    with _lock:
        st = dict(_status[job_id]) if job_id in _status else None
        position = _queue.index(job_id) + 1 if job_id in _queue else None
    if st is None:
        f = d / "status.json"
        if not f.exists():
            raise KeyError(job_id)
        st = json.loads(f.read_text(encoding="utf-8"))
        if st["state"] in ("queued", "running"):      # server restarted mid-job
            st.update(state="error", error={"code": "interrupted",
                                            "message": "The analysis was interrupted. Please upload the video again."})
    st["queue_position"] = position
    if st["state"] == "running" and st.get("started_at") and st.get("progress", 0) > 0.05:
        elapsed = time.time() - st["started_at"]
        st["eta_s"] = round(elapsed / st["progress"] * (1 - st["progress"]))
    return st


# --- upload checks ---------------------------------------------------------------

def probe(path: Path) -> dict:
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise UserError("unreadable_video", "This file could not be opened as a video. "
                            "Please upload an MP4 or MOV file.")
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        ok, _ = cap.read()
    finally:
        cap.release()
    if not ok or fps <= 0 or w <= 0:
        raise UserError("unreadable_video", "This file could not be read as a video. "
                        "Please upload an MP4 or MOV file.")
    duration = n / fps if n > 0 else 0
    if duration and duration < config.MIN_DURATION_S:
        raise UserError("too_short", "This video is shorter than a second. Please upload a video of at least one rep.")
    if duration > config.MAX_DURATION_S:
        raise UserError("too_long", f"This video is {duration:.0f} s long. The limit is "
                        f"{config.MAX_DURATION_S:.0f} s; please trim it to the set you want checked.")
    return {"fps": fps, "frames": int(n), "width": w, "height": h, "duration_s": round(duration, 2)}


def create_job(original_name: str) -> tuple[str, Path]:
    job_id = uuid.uuid4().hex
    d = config.JOBS_DIR / job_id
    d.mkdir(parents=True)
    ext = Path(original_name or "").suffix.lower()
    return job_id, d / f"upload{ext if ext in config.VIDEO_EXTENSIONS else '.mp4'}"


def submit(job_id: str, upload: Path, original_name: str, info: dict) -> dict:
    with _lock:
        _status[job_id] = {
            "job_id": job_id, "state": "queued", "stage": None, "stage_label": "Waiting to start",
            "progress": 0.0, "error": None, "original_filename": original_name[:200],
            "input": info, "created_at": time.time(), "updated_at": time.time(), "started_at": None,
        }
        _queue.append(job_id)
    _write_json(upload.parent / "status.json", _status[job_id])
    _executor.submit(_run, job_id, upload)
    return get_status(job_id)


def delete_job(job_id: str) -> None:
    d = job_dir(job_id)
    with _lock:
        st = _status.get(job_id)
        if st and st["state"] in ("queued", "running"):
            raise UserError("busy", "This video is still being analysed.")
        _status.pop(job_id, None)
    if not d.exists():
        raise KeyError(job_id)
    shutil.rmtree(d, ignore_errors=True)


def cleanup_old_jobs() -> int:
    """Delete finished jobs older than JOB_TTL_HOURS (uploads are personal videos)."""
    if not config.JOBS_DIR.exists():
        return 0
    cutoff = time.time() - config.JOB_TTL_HOURS * 3600
    n = 0
    for d in config.JOBS_DIR.iterdir():
        if d.is_dir() and JOB_ID.match(d.name) and d.stat().st_mtime < cutoff:
            with _lock:
                if _status.get(d.name, {}).get("state") in ("queued", "running"):
                    continue
                _status.pop(d.name, None)
            shutil.rmtree(d, ignore_errors=True)
            n += 1
    return n


# --- the pipeline ------------------------------------------------------------------

def _stage(job_id: str, key: str, frac: float = 0.0) -> None:
    _set(job_id, stage=key, stage_label=LABEL[key],
         progress=round(min(1.0, _START[key] + WEIGHT[key] * frac), 3))


def prepare_video(src: Path, dst: Path, info: dict) -> None:
    import imageio_ffmpeg
    fps = min(config.PREP_MAX_FPS, round(info["fps"]) or config.PREP_MAX_FPS)
    m = config.PREP_MAX_SIDE
    scale = (f"scale='if(gte(iw,ih),trunc(min({m},iw)/2)*2,-2)':"
             f"'if(gte(iw,ih),-2,trunc(min({m},ih)/2)*2)'")
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-an", "-vf", f"fps={fps},{scale}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not dst.exists():
        raise UserError("unreadable_video", "This video could not be converted for analysis. "
                        "Please upload an MP4 or MOV file.") from RuntimeError(r.stderr[-2000:])


def analyse(job_id: str, d: Path, video: Path, use_ai: bool = True) -> dict:
    """Pose -> reps -> bar -> measure -> assess -> feedback, saving each step."""
    from pipeline.bar import track_bar
    from pipeline.pose import detect_pose
    from pipeline.reps import detect_reps

    _stage(job_id, "pose")
    pose = detect_pose(video, progress=lambda done, total: _stage(job_id, "pose", done / max(1, total)))
    _write_json(d / "pose.json", pose)

    _stage(job_id, "reps")
    reps = detect_reps(pose)
    _write_json(d / "reps.json", reps)

    _stage(job_id, "bar")
    bar = track_bar(video, pose, reps, progress=lambda done, total: _stage(job_id, "bar", done / max(1, total)))
    _write_json(d / "bar.json", bar)

    return reassess(job_id, d, use_ai, pose, reps, bar)


def reassess(job_id: str | None, d: Path, use_ai: bool = True, pose=None, reps=None, bar=None) -> dict:
    """Measure -> assess -> feedback from the saved pose / bar files. Used after
    a rules.yaml change: no need to process the video again."""
    from pipeline.assess import assess
    from pipeline.feedback import write_feedback
    from pipeline.measure import measure

    load = lambda name: json.loads((d / name).read_text(encoding="utf-8"))  # noqa: E731
    pose = pose or load("pose.json")
    reps = reps or load("reps.json")
    bar = bar or load("bar.json")
    if job_id:
        _stage(job_id, "assess")
    m = measure(pose, reps, bar)
    _write_json(d / "measure.json", m)
    a = assess(m, reps)
    _write_json(d / "assess.json", a)
    if job_id:
        _stage(job_id, "feedback")
    fb = write_feedback(a, use_ai=use_ai)
    _write_json(d / "feedback.json", fb)
    result = build_result(d.name, pose, reps, bar, a, fb)
    _write_json(d / "result.json", result)
    return result


def _run(job_id: str, upload: Path) -> None:
    d = upload.parent
    with _lock:
        if job_id in _queue:
            _queue.remove(job_id)
    _set(job_id, state="running", started_at=time.time())
    try:
        _stage(job_id, "prepare")
        info = _status[job_id]["input"]
        prepare_video(upload, d / "video.mp4", info)
        _set(job_id, video=probe(d / "video.mp4"))   # length check again: some files report none before
        analyse(job_id, d, d / "video.mp4")
        _set(job_id, state="done", stage=None, stage_label="Done", progress=1.0)
    except UserError as e:
        _log(d, e)
        _set(job_id, state="error", error={"code": e.code, "message": e.message})
    except Exception as e:     # noqa: BLE001 - any failure must reach the user as a message
        _log(d, e)
        _set(job_id, state="error", error={
            "code": "analysis_failed",
            "message": "Something went wrong while analysing this video. Please try again, "
                       "or try a different video."})


def _log(d: Path, e: BaseException) -> None:
    with open(d / "log.txt", "a", encoding="utf-8") as f:
        f.write("".join(traceback.format_exception(e)))
        if e.__cause__:
            f.write(f"cause: {e.__cause__}\n")


# --- the frontend's single file -------------------------------------------------------

OVERLAY_POINTS = ["nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
                  "left_wrist", "right_wrist", "left_hip", "right_hip", "left_knee", "right_knee",
                  "left_ankle", "right_ankle", "left_heel", "right_heel", "left_big_toe", "right_big_toe"]


def build_result(job_id: str, pose: dict, reps: dict, bar: dict, assessment: dict, feedback: dict) -> dict:
    """Per-frame points for the video overlay, marked observed (o=1) or
    estimated (o=0) the same way as the measurements (D4): score below the
    visibility gate, a held frame, or inside the tracked plate."""
    from pipeline.reps import load_gates
    min_vis = load_gates()["min_landmark_visibility"]
    gate = {g["i"]: g for g in reps["frames"]}
    bar_by_i = {b["i"]: b for b in bar.get("frames", [])}
    frames = []
    for f in pose["frames"]:
        g = gate.get(f["i"], {})
        b = bar_by_i.get(f["i"])
        bxy = b["bar"] if b and b.get("bar") else None
        pts = {}
        for name in OVERLAY_POINTS if f.get("lm") else []:
            x, y, s = f["lm"][name]
            est = s < min_vis or f.get("held") or (
                bxy and ((x - bxy[0]) ** 2 + (y - bxy[1]) ** 2) ** 0.5 < b["r"])
            pts[name] = [round(x, 1), round(y, 1), 0 if est else 1]
        frames.append({
            "t": round(f["t"], 3), "ok": bool(g.get("usable")), "why": g.get("reason"), "side": g.get("side"),
            "lm": pts or None,
            "bar": [round(bxy[0], 1), round(bxy[1], 1), round(b["r"], 1), 1 if b["source"] == "observed" else 0]
            if bxy else None,
        })
    return {
        "job_id": job_id,
        "video": {"url": f"/api/jobs/{job_id}/video", **{k: pose["video"][k] for k in
                                                          ("width", "height", "fps", "duration_s")}},
        "summary": assessment["summary"],
        "assessment": assessment,
        "feedback": feedback,
        "overlay": {"analysed_fps": pose["analysis"]["fps"], "points": OVERLAY_POINTS, "frames": frames},
        "processing": {"pose_s": pose["stats"].get("processing_s"),
                       "bar_s": bar.get("summary", {}).get("processing_s")},
    }
