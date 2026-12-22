"""Step 3 — Pose detection.

Model: RTMPose-m (Halpe26 keypoints: body + heels + toes) with a YOLOX-s person
detector (YOLOX-m optional via --detector m), run through rtmlib / onnxruntime
on CPU.

Why not MediaPipe: on barbell squats the plate hides the lifter's head, and
MediaPipe's face-anchored detector then fitted the skeleton upside down (feet
at the plate, shoulders at the knees) while still reporting ~0.99 visibility.
See evidence/pose_model_comparison.jpg.

Speed: the detector costs ~280 ms/frame on CPU (YOLOX-m ~700 ms), the pose
model ~50 ms. YOLOX-s was chosen after comparing against YOLOX-m on the main
test video: hip/knee/ankle/heel/toe moved 2-4 px median (<=10 px p95, thigh
~167 px), 30% faster overall. Detecting every 15 frames instead of 8 made the
plate-hidden shoulder wobble more (p95 30 -> 39 px), so 8 was kept. So the
detector runs only every DET_EVERY analysed frames (or sooner when pose
confidence drops, e.g. after a camera cut); between detections the person box
is the last detector box merged with the previous frame's keypoint box.
Frames are analysed at up to MAX_ANALYSIS_FPS.

Two robustness rules (added after testing on new videos, see
evidence/REPS_CHECK.md):
- Hold: if the detector finds nobody but the pose model saw a confident body
  in the previous frame, keep following the lifter (frame gets "held": true)
  for at most MAX_HOLD_S after the last detection. Fixes the plate hiding the
  head and torso at the bottom.
- Second person: an extra detector box counts as a person only if it is not
  tiny next to the lifter and the pose model finds a confident body in it.
  Fixes bags and rack parts being counted as people.

Output (pose.json):
{
  "video":  {"path", "width", "height", "fps", "frame_count", "duration_s"},
  "analysis": {"fps", "frame_stride"},
  "model":  {...},
  "landmark_names": [...],
  "frames": [
    {"i": 0, "t": 0.0, "n_people": 1, "det": true, "box": [x1,y1,x2,y2],
     "lm": {"left_hip": [x_px, y_px, score], ...},        # or "lm": null
     "body_score": 0.8, "held": true}                     # held only when set
  ],
  "stats": {...}
}
x/y are pixels in the original frame (origin top-left, y grows downward).
score is the model's keypoint confidence (0–1). Low score = the model is
guessing (occluded or out of frame). Later steps treat score below
quality_gates.min_landmark_visibility (skill/rules.yaml, 0.4) as "estimated"
rather than "observed".

Usage:
  python -m pipeline.pose <video.mp4> <out_pose.json> [--max-fps 15]
"""
from __future__ import annotations

import argparse
import json
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

MODELS_DIR = Path(__file__).resolve().parent.parent / "models" / "rtmpose"
DET_MODELS = {"m": MODELS_DIR / "yolox_m_humanart.onnx",
              "s": MODELS_DIR / "yolox_s_humanart.onnx"}
DEFAULT_DETECTOR = "s"
POSE_MODEL = MODELS_DIR / "rtmpose_m_halpe26_256x192.onnx"
MODEL_URL = "https://huggingface.co/Tau-J/RTMPose/tree/main/rtmposev1/onnx_sdk"

MAX_ANALYSIS_FPS = 15.0      # analyse at most this many frames per second
DET_EVERY = 8                # run the person detector every N analysed frames
REDETECT_SCORE = 0.35        # ...or sooner if mean body-keypoint score drops below this
SAME_PERSON_IOU = 0.3  # boxes overlapping less than this count as different people
# When the plate hides the head and torso at the bottom, the detector can lose
# the lifter for 1-2 s although the legs are clearly visible (Guijz7yhJtA).
# Keep the lifter's box while the pose model still finds a confident body in
# it, for at most MAX_HOLD_S after the detector last saw them.
MAX_HOLD_S = 3.0
# The detector also boxes bags and rack parts as people (Yb-L5XW-ZVI,
# 8xxdbR72Tl8). A second box counts as a person only if it is not tiny next to
# the lifter and the pose model finds a confident body in it.
MIN_OTHER_HEIGHT = 0.25      # x lifter box height
MIN_BOX_HEIGHT_FRAC = 0.15   # boxes shorter than this share of the frame are ignored
OTHER_PERSON_SCORE = 0.5     # mean body-keypoint score needed to count as a person

# Halpe26 keypoint indices we keep.
LANDMARKS = {
    "nose": 0,
    "left_ear": 3, "right_ear": 4,
    "left_shoulder": 5, "right_shoulder": 6,
    "left_elbow": 7, "right_elbow": 8,
    "left_wrist": 9, "right_wrist": 10,
    "left_hip": 11, "right_hip": 12,
    "left_knee": 13, "right_knee": 14,
    "left_ankle": 15, "right_ankle": 16,
    "left_big_toe": 20, "right_big_toe": 21,
    "left_small_toe": 22, "right_small_toe": 23,
    "left_heel": 24, "right_heel": 25,
}
BODY_IDX = [5, 6, 11, 12, 13, 14, 15, 16]  # shoulders, hips, knees, ankles


@lru_cache(maxsize=None)        # load once per process (the API runs many jobs)
def _load_models(detector: str):
    det_model = DET_MODELS[detector]
    for p in (det_model, POSE_MODEL):
        if not p.exists():
            raise FileNotFoundError(f"Model not found: {p}. Download from {MODEL_URL}")
    from rtmlib import YOLOX, RTMPose  # imported here: slow import
    det = YOLOX(str(det_model), model_input_size=(640, 640),
                backend="onnxruntime", device="cpu")
    pose = RTMPose(str(POSE_MODEL), model_input_size=(192, 256),
                   backend="onnxruntime", device="cpu")
    return det, pose


def _area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = _area(a) + _area(b) - inter
    return inter / union if union > 0 else 0.0


def _count_people(frame, boxes, lifter_box, pose) -> int:
    """People in the frame: the lifter plus every other box that is not a
    duplicate, not tiny next to the lifter, and in which the pose model finds
    a confident body (rejects bags, rack parts, plates)."""
    if lifter_box is None:
        return 0
    kept = [lifter_box]
    others = []
    min_h = MIN_OTHER_HEIGHT * (lifter_box[3] - lifter_box[1])
    for b in sorted(boxes, key=_area, reverse=True):
        if all(_iou(b, k) < SAME_PERSON_IOU for k in kept):
            kept.append(b)
            if b[3] - b[1] >= min_h:
                others.append(b)
    if not others:
        return 1
    _, scores = pose(frame, bboxes=others)
    return 1 + sum(1 for s in scores if float(np.mean(s[BODY_IDX])) >= OTHER_PERSON_SCORE)


def _keypoint_box(kps, scores, w, h, min_score=0.3, pad=0.15):
    good = kps[scores >= min_score]
    if len(good) < 4:
        return None
    x1, y1 = good.min(axis=0)
    x2, y2 = good.max(axis=0)
    px, py = (x2 - x1) * pad, (y2 - y1) * pad
    return [max(0, x1 - px), max(0, y1 - py), min(w, x2 + px), min(h, y2 + py)]


def _union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def detect_pose(video_path: str | Path, max_fps: float = MAX_ANALYSIS_FPS,
                detector: str = DEFAULT_DETECTOR, det_every: int = DET_EVERY,
                progress=None) -> dict:
    """Run pose detection. `progress(done, total)` is called as frames finish."""
    video_path = Path(video_path)
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    stride = max(1, int(round(fps / max_fps)))
    n_analysed_total = (total + stride - 1) // stride

    det, pose = _load_models(detector)
    frames = []
    started = time.perf_counter()
    det_box = None          # last detector box of the tracked person
    prev_kp_box = None      # keypoint box from the previous analysed frame
    since_det = det_every   # force detection on the first frame
    last_n_people = 0
    det_runs = 0
    held_frames = 0
    last_hit_t = None       # time the detector last found the lifter
    prev_body_score = 0.0

    i = -1
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i % stride:
            continue

        t = i / fps
        entry = {"i": i, "t": round(t, 4), "n_people": last_n_people,
                 "det": False, "box": None, "lm": None}

        held = False
        run_det = since_det >= det_every or det_box is None
        if run_det:
            boxes = [list(map(float, b)) for b in det(frame)]
            boxes = [b for b in boxes if b[3] - b[1] >= MIN_BOX_HEIGHT_FRAC * height]
            det_runs += 1
            since_det = 0
            entry["det"] = True
            ref = prev_kp_box or det_box
            match = ref is not None and boxes and max(_iou(b, ref) for b in boxes) > SAME_PERSON_IOU
            can_hold = (det_box is not None and prev_kp_box is not None
                        and prev_body_score >= REDETECT_SCORE
                        and last_hit_t is not None and t - last_hit_t <= MAX_HOLD_S)
            if match:
                # Same person as before: the box overlapping them most.
                det_box = max(boxes, key=lambda b: _iou(b, ref))
                last_hit_t = t
                last_n_people = _count_people(frame, boxes, det_box, pose)
            elif can_hold:
                # Detector lost the lifter (or only found someone else) but
                # the pose model still saw a confident body a moment ago:
                # keep following the lifter rather than jumping to a new box.
                held = True
                last_n_people = _count_people(frame, boxes + [det_box], det_box, pose)
            elif boxes:
                # New or lost person: the largest one in the frame.
                det_box = max(boxes, key=_area)
                last_hit_t = t
                last_n_people = _count_people(frame, boxes, det_box, pose)
            else:
                det_box = None
                last_n_people = 0
            entry["n_people"] = last_n_people

        box = det_box
        if box is not None and prev_kp_box is not None and (held or not run_det):
            box = _union(det_box, prev_kp_box)

        if box is not None:
            kps, scores = pose(frame, bboxes=[box])
            kps, scores = kps[0], scores[0]
            body_score = float(np.mean(scores[BODY_IDX]))

            # Low confidence on a tracked or held box: re-detect next frame.
            if (held or not run_det) and body_score < REDETECT_SCORE:
                since_det = det_every
            if held:
                entry["held"] = True
                held_frames += 1
            entry["box"] = [round(v, 1) for v in box]
            entry["lm"] = {name: [round(float(kps[idx][0]), 1),
                                  round(float(kps[idx][1]), 1),
                                  round(float(scores[idx]), 3)]
                           for name, idx in LANDMARKS.items()}
            entry["body_score"] = round(body_score, 3)
            prev_kp_box = _keypoint_box(kps, scores, width, height)
            prev_body_score = body_score
        else:
            prev_kp_box = None
            prev_body_score = 0.0

        since_det += 1
        frames.append(entry)
        if progress:
            progress(len(frames), n_analysed_total)
    cap.release()

    elapsed = time.perf_counter() - started
    n = len(frames)
    with_person = [f for f in frames if f["lm"]]
    mean_score = {name: round(float(np.mean([f["lm"][name][2] for f in with_person])), 3)
                  if with_person else 0.0 for name in LANDMARKS}
    return {
        "video": {"path": video_path.name, "width": width, "height": height,
                  "fps": fps, "frame_count": i + 1, "duration_s": round((i + 1) / fps, 3)},
        "analysis": {"fps": round(fps / stride, 3), "frame_stride": stride},
        "model": {"detector": DET_MODELS[detector].name, "pose": POSE_MODEL.name,
                  "keypoints": "Halpe26", "det_every": det_every},
        "landmark_names": list(LANDMARKS),
        "frames": frames,
        "stats": {
            "processing_s": round(elapsed, 2),
            "ms_per_analysed_frame": round(1000 * elapsed / max(n, 1), 1),
            "analysed_frames": n,
            "detector_runs": det_runs,
            "frames_with_person": len(with_person),
            "frames_held_without_detection": held_frames,
            "frames_with_multiple_people": sum(1 for f in frames if f["n_people"] > 1),
            "mean_score": mean_score,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Run pose detection on a video.")
    ap.add_argument("video")
    ap.add_argument("out")
    ap.add_argument("--max-fps", type=float, default=MAX_ANALYSIS_FPS)
    ap.add_argument("--detector", choices=list(DET_MODELS), default=DEFAULT_DETECTOR)
    ap.add_argument("--det-every", type=int, default=DET_EVERY)
    args = ap.parse_args()

    def show(done, total):
        if done % 20 == 0 or done == total:
            print(f"\r  {done}/{total} frames", end="", flush=True)

    data = detect_pose(args.video, args.max_fps, args.detector, args.det_every, progress=show)
    print()
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(data, separators=(",", ":")))
    s = data["stats"]
    print(f"  saved {args.out}: {s['analysed_frames']} analysed frames "
          f"@ {data['analysis']['fps']} fps, {s['frames_with_person']} with a person, "
          f"{s['frames_with_multiple_people']} with >1 person, "
          f"{s['frames_held_without_detection']} held, "
          f"{s['detector_runs']} detector runs, {s['processing_s']} s "
          f"({s['ms_per_analysed_frame']} ms/frame)")


if __name__ == "__main__":
    main()
