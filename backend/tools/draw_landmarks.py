"""Step 4 — Visual landmark check.

Draws the pose landmarks from a pose.json onto chosen frames of the video and
saves one contact-sheet image, so a human can check that the points sit on the
body.

Colours:  green dot  = score >= 0.5 (treated as "observed" by later steps)
          red dot    = score <  0.5 (treated as "estimated")
          cyan lines = near side (the side facing the camera)
          grey lines = far side
          yellow box = person box used for the pose model (solid if the
                       detector ran on this frame, thin if it was tracked)

Usage:
  python -m tools.draw_landmarks <video> <pose.json> <out.jpg>
         [--frames 60,175,360 | --times 5.9,11.8 | --count 12] [--cols 6]
"""
from __future__ import annotations

import argparse
import json

import cv2
import numpy as np

CHAIN = ["shoulder", "hip", "knee", "ankle", "heel", "big_toe"]
EXTRA = ["ear", "elbow", "wrist"]
OBSERVED = 0.5


def near_side(frames) -> str:
    """The side facing the camera has the higher mean score on the leg chain."""
    totals = {"left": 0.0, "right": 0.0}
    for f in frames:
        if f["lm"]:
            for side in totals:
                totals[side] += sum(f["lm"][f"{side}_{p}"][2] for p in CHAIN)
    return max(totals, key=totals.get)


def draw(frame, entry, near: str, scale: float):
    lm = entry["lm"]
    r = max(3, int(6 * scale))
    th = max(1, int(3 * scale))
    if entry.get("box"):
        x1, y1, x2, y2 = map(int, entry["box"])
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 220, 255), th if entry["det"] else 1)
    if not lm:
        return
    for side in ("left", "right"):
        is_near = side == near
        col = (255, 255, 0) if is_near else (140, 140, 140)
        pts = [lm[f"{side}_{p}"] for p in CHAIN]
        for a, b in zip(pts, pts[1:]):
            cv2.line(frame, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), col, th if is_near else 1)
        if is_near:
            for name in CHAIN + EXTRA:
                x, y, s = lm[f"{side}_{name}"]
                dot = (0, 200, 0) if s >= OBSERVED else (0, 0, 255)
                cv2.circle(frame, (int(x), int(y)), r, dot, -1)
                cv2.putText(frame, f"{name[:5]} {s:.2f}", (int(x) + r + 2, int(y) + 4),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45 * scale, dot, max(1, th // 2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("pose")
    ap.add_argument("out")
    ap.add_argument("--frames", help="comma-separated original frame indices")
    ap.add_argument("--times", help="comma-separated times in seconds")
    ap.add_argument("--count", type=int, default=12, help="evenly spaced frames")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--tile-width", type=int, default=320)
    args = ap.parse_args()

    data = json.load(open(args.pose))
    frames = data["frames"]
    by_i = {f["i"]: f for f in frames}
    fps = data["video"]["fps"]
    near = near_side(frames)

    def nearest(i):  # pose.json may only contain every Nth frame
        return min(by_i, key=lambda k: abs(k - i))

    if args.frames:
        wanted = [nearest(int(x)) for x in args.frames.split(",")]
    elif args.times:
        wanted = [nearest(int(float(x) * fps)) for x in args.times.split(",")]
    else:
        idx = np.linspace(0, len(frames) - 1, args.count).astype(int)
        wanted = [frames[k]["i"] for k in idx]
    wanted = sorted(set(wanted))

    # Read sequentially: seeking in H.264 can land on the wrong frame.
    cap = cv2.VideoCapture(args.video)
    tiles, i, todo = [], -1, list(wanted)
    w = data["video"]["width"]
    scale = max(1.0, w / 640)
    while todo:
        ok, img = cap.read()
        if not ok:
            break
        i += 1
        if i != todo[0]:
            continue
        todo.pop(0)
        e = by_i[i]
        draw(img, e, near, scale)
        label = f"f{i} t={e['t']:.1f}s people={e['n_people']}"
        if e.get("body_score") is not None:
            label += f" body={e['body_score']:.2f}"
        cv2.rectangle(img, (0, 0), (img.shape[1], int(34 * scale)), (0, 0, 0), -1)
        cv2.putText(img, label, (6, int(24 * scale)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.7 * scale, (0, 255, 255), max(1, int(2 * scale)))
        tw = args.tile_width
        tiles.append(cv2.resize(img, (tw, int(tw * img.shape[0] / img.shape[1]))))
    cap.release()

    cols = min(args.cols, len(tiles))
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    sheet = np.vstack([np.hstack(tiles[k:k + cols]) for k in range(0, len(tiles), cols)])
    cv2.imwrite(args.out, sheet)
    print(f"near side: {near}; wrote {len(wanted)} frames to {args.out}")


if __name__ == "__main__":
    main()
