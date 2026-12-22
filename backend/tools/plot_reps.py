"""Draw the depth signal of every usable segment with rep markers.

Usage: python -m tools.plot_reps <reps.json> <out.png> [--title TEXT]
Green band = standing (>= 0.75); line at 0 = hip level with knee (parallel).
Markers: S start, B bottom, E end. Complete reps green, partial movements orange.
"""
import argparse
import json

import cv2
import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("reps")
    ap.add_argument("out")
    ap.add_argument("--title", default="")
    args = ap.parse_args()
    d = json.load(open(args.reps))
    fps = d["video"]["fps"]
    dur = d["video"]["duration_s"]
    W, H, L, R, T, B = 1600, 420, 60, 20, 50, 40
    img = np.full((H, W, 3), 255, np.uint8)
    lo, hi = -0.4, 1.2

    def X(t): return int(L + (W - L - R) * t / dur)
    def Y(v): return int(T + (H - T - B) * (hi - v) / (hi - lo))

    cv2.rectangle(img, (L, Y(hi)), (W - R, Y(0.75)), (225, 245, 225), -1)
    for v in (0, 0.5, 1.0):
        cv2.line(img, (L, Y(v)), (W - R, Y(v)), (200, 200, 200), 1)
        cv2.putText(img, f"{v:+.1f}", (5, Y(v) + 4), 0, 0.45, (90, 90, 90), 1)
    cv2.putText(img, "parallel", (L + 4, Y(0) - 4), 0, 0.4, (90, 90, 90), 1)
    for t in range(0, int(dur) + 1, 5 if dur < 60 else 10):
        cv2.putText(img, f"{t}s", (X(t) - 8, H - 12), 0, 0.4, (90, 90, 90), 1)
    # unusable frames as grey ticks along the bottom
    for f in d["frames"]:
        if not f["usable"]:
            cv2.line(img, (X(f["t"]), H - B + 2), (X(f["t"]), H - B + 10), (190, 190, 190), 1)
    for seg in d["segments"]:
        pts = [(X(i / fps), Y(v)) for i, v in seg["depth_signal"]]
        cv2.polylines(img, [np.array(pts)], False, (180, 90, 20), 2)
    for r in d["reps"]:
        col = (40, 160, 40) if r["complete"] else (0, 140, 255)
        name = f"rep {r['rep']}" if r["complete"] else f"partial {r['partial_id']}"
        sig = {i: v for s in d["segments"] for i, v in s["depth_signal"]}
        for key, ch in (("start_i", "S"), ("bottom_i", "B"), ("end_i", "E")):
            x, y = X(r[key] / fps), Y(sig[r[key]])
            cv2.circle(img, (x, y), 5, col, -1)
            cv2.putText(img, ch, (x - 4, y - 8), 0, 0.4, col, 1)
        cv2.putText(img, name, (X(r["bottom_i"] / fps) - 20, Y(lo) + 14), 0, 0.42, col, 1)
    s = d["summary"]
    cv2.putText(img, f"{args.title}  depth signal = (knee_y - hip_y)/thigh   "
                f"{s['complete_reps']} complete reps, {s['partial_movements']} partial", (L, 30), 0, 0.6, (0, 0, 0), 1)
    cv2.imwrite(args.out, img)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
