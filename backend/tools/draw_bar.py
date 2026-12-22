"""Contact sheet of the tracked bar (Step 6 visual check).

Draws, per frame: the plate circle and centre (green = observed in this
frame, orange = interpolated), the near-side shoulder (cyan) and the bar path
so far in the segment (white).

  python -m tools.draw_bar <video> <bar.json> <pose.json> <out.jpg>
         [--times 1.0 2.5 ...] [--count 12] [--cols 6] [--tile-height 360]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video"); ap.add_argument("bar"); ap.add_argument("pose"); ap.add_argument("out")
    ap.add_argument("--times", type=float, nargs="*")
    ap.add_argument("--count", type=int, default=12)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--tile-height", type=int, default=360)
    a = ap.parse_args()
    bar = json.loads(Path(a.bar).read_text())
    pose = json.loads(Path(a.pose).read_text())
    side = {}
    seg_side = {}
    reps = Path(a.pose.replace(".pose.json", ".reps.json"))
    if reps.exists():
        seg_side = {s["segment"]: s["side"] for s in json.loads(reps.read_text())["segments"]}
    lm = {f["i"]: f["lm"] for f in pose["frames"]}
    frames = bar["frames"]
    if not frames:
        raise SystemExit("no segment frames in bar.json")
    if a.times:
        pick = [min(frames, key=lambda f: abs(f["t"] - t))["i"] for t in a.times]
    else:
        idx = np.linspace(0, len(frames) - 1, a.count).round().astype(int)
        pick = [frames[k]["i"] for k in idx]
    by_i = {f["i"]: f for f in frames}

    cap = cv2.VideoCapture(a.video)
    tiles, i, want = [], -1, set(pick)
    while want:
        ok, img = cap.read()
        if not ok:
            break
        i += 1
        if i not in want:
            continue
        want.discard(i)
        f = by_i[i]
        H = img.shape[0]; lw = max(2, H // 250)
        path = [g["bar"] for g in frames if g["segment"] == f["segment"] and g["i"] <= i and g["bar"]]
        for p, q in zip(path, path[1:]):
            cv2.line(img, tuple(map(int, p)), tuple(map(int, q)), (255, 255, 255), lw)
        if f["bar"]:
            col = (0, 220, 0) if f["source"] == "observed" else (0, 140, 255)
            c = tuple(map(int, f["bar"]))
            cv2.circle(img, c, int(f["r"]), col, lw)
            cv2.circle(img, c, lw * 3, col, -1)
        s = seg_side.get(f["segment"])
        if s and lm.get(i):
            sh = lm[i][f"{s}_shoulder"]
            cv2.circle(img, (int(sh[0]), int(sh[1])), lw * 3, (255, 255, 0), -1)
        k = a.tile_height / H
        img = cv2.resize(img, (int(img.shape[1] * k), a.tile_height))
        cv2.putText(img, f"{f['t']:.1f}s {f['source']}", (5, 22), 0, 0.6, (0, 255, 255), 2)
        tiles.append((i, img))
    tiles = [t for _, t in sorted(tiles)]
    w = max(t.shape[1] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, 0, 0, w - t.shape[1], cv2.BORDER_CONSTANT) for t in tiles]
    while len(tiles) % a.cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[r:r + a.cols]) for r in range(0, len(tiles), a.cols)]
    cv2.imwrite(a.out, np.vstack(rows))
    print(f"wrote {a.out} ({len(pick)} frames)")


if __name__ == "__main__":
    main()
