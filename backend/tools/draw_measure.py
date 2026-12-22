"""Bottom-frame sheet for the Step 7 measurements (visual check).

For each rep's bottom frame draws: heel (blue), big toe (red) and midfoot
(white) with a vertical white line, the bar centre with a vertical green line,
the torso line (yellow: hip to shoulder, or hip to bar when the shoulder is
hidden) with the back angle, and the hip/knee points
with a horizontal line through the knee (depth). Estimated points are drawn
hollow.

  python -m tools.draw_measure <video> <pose.json> <measure.json> <bar.json> <out.jpg>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    for a in ("video", "pose", "measure", "bar", "out"):
        ap.add_argument(a)
    ap.add_argument("--tile-height", type=int, default=480)
    a = ap.parse_args()
    pose = json.loads(Path(a.pose).read_text())
    meas = json.loads(Path(a.measure).read_text())
    bar = json.loads(Path(a.bar).read_text()) if Path(a.bar).exists() else {"frames": []}
    reps_json = json.loads(Path(a.pose.replace(".pose.json", ".reps.json")).read_text())
    seg = {s["segment"]: s for s in reps_json["segments"]}
    lm = {f["i"]: f["lm"] for f in pose["frames"]}
    barf = {f["i"]: f for f in bar["frames"]}

    picks = []
    for r in meas["reps"]:
        d = r["metrics"].get("depth_margin", {})
        if d.get("frames"):
            fr = d["frames"]
            picks.append((fr[len(fr) // 2], r))
    if not picks:
        raise SystemExit("no measured bottoms")
    want = {i: r for i, r in picks}
    cap = cv2.VideoCapture(a.video)
    tiles, i = [], -1
    while len(tiles) < len(want):
        ok, img = cap.read()
        if not ok:
            break
        i += 1
        if i not in want:
            continue
        r = want[i]
        s = seg[r["segment"]]["side"]
        L = lm[i]
        H = img.shape[0]; lw = max(2, H // 300)
        P = lambda n: tuple(int(v) for v in L[f"{s}_{n}"][:2])  # noqa: E731
        heel, toe = P("heel"), P("big_toe")
        mid = ((heel[0] + toe[0]) // 2, (heel[1] + toe[1]) // 2)
        cv2.line(img, (mid[0], 0), (mid[0], H), (255, 255, 255), lw)
        cv2.circle(img, heel, lw * 3, (255, 80, 0), -1)
        cv2.circle(img, toe, lw * 3, (0, 0, 255), -1)
        cv2.circle(img, mid, lw * 3, (255, 255, 255), -1)
        b = barf.get(i)
        if b and b["bar"]:
            bx, by = map(int, b["bar"])
            cv2.line(img, (bx, 0), (bx, H), (0, 220, 0), lw)
            cv2.circle(img, (bx, by), lw * 4, (0, 220, 0), -1)
        sh, hp, kn = P("shoulder"), P("hip"), P("knee")
        top = sh
        if r["metrics"]["back_angle"].get("method") == "hip_to_bar" and b and b["bar"]:
            top = (bx, by)   # torso line drawn to the bar when the shoulder is hidden
        cv2.line(img, top, hp, (0, 255, 255), lw)
        cv2.line(img, (kn[0] - 80, kn[1]), (kn[0] + 80, kn[1]), (255, 0, 255), lw)
        for n, c in (("shoulder", (0, 255, 255)), ("hip", (255, 0, 255)), ("knee", (255, 0, 255))):
            st = r["metrics"]["back_angle"]["inputs"].get(n) if n == "shoulder" else "observed"
            cv2.circle(img, P(n), lw * 4, c, lw if st == "estimated" else -1)
        k = a.tile_height / H
        img = cv2.resize(img, (int(img.shape[1] * k), a.tile_height))
        m = r["metrics"]
        name = f"rep {r['rep']}" if r["rep"] else f"part {r['partial_id']}"
        lines = [f"{name} {r['bottom_t']:.1f}s",
                 f"depth {m['depth_margin']['value']:+.2f}",
                 f"back {m['back_angle']['value']:.0f} deg"]
        if m["bar_midfoot_offset"]["value"] is not None:
            lines.append(f"bar-mid {m['bar_midfoot_offset']['value']:+.2f} ft")
        for j, t in enumerate(lines):
            cv2.putText(img, t, (5, 22 + 22 * j), 0, 0.6, (0, 0, 0), 4)
            cv2.putText(img, t, (5, 22 + 22 * j), 0, 0.6, (0, 255, 255), 2)
        tiles.append((i, img))
    tiles = [t for _, t in sorted(tiles, key=lambda x: x[0])]
    w = max(t.shape[1] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, 0, 0, w - t.shape[1], cv2.BORDER_CONSTANT) for t in tiles]
    cv2.imwrite(a.out, np.hstack(tiles))
    print(f"wrote {a.out} ({len(tiles)} bottoms)")


if __name__ == "__main__":
    main()
