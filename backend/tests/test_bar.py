"""Regression test for Step 6 (barbell tracking).

Unlike test_reps.py this needs the video files (bash evidence/download_videos.sh);
a test is skipped when its video is missing. Takes about 2 minutes.

Expected outcomes were checked by eye on the overlay sheets in evidence/bar/
(evidence/BAR_CHECK.md).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pytest

from pipeline.bar import track_bar

EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"


@lru_cache(maxsize=None)
def run(name: str) -> dict:
    video = EVIDENCE / "videos" / f"{name}.mp4"
    if not video.exists():
        pytest.skip(f"missing {video} (run evidence/download_videos.sh)")
    pose = json.loads((EVIDENCE / "pose" / f"{name}.pose.json").read_text())
    reps = json.loads((EVIDENCE / "pose" / f"{name}.reps.json").read_text())
    return track_bar(video, pose, reps)


# Clear side views: bar found, almost every rep frame tracked, low jitter,
# and the bar moves up and down with the lifter.
@pytest.mark.parametrize("name", ["barbell_side_heavy_5reps", "facing_left_1rep",
                                  "synth_midrep_cut", "synth_long_pause"])
def test_clear_videos_track_the_bar(name):
    r = run(name)
    assert all(s["bar_found"] for s in r["segments"])
    for s in r["segments"]:
        assert s["observed_share"] >= 0.85
        assert s["jitter_thigh"] <= 0.08
        assert s["corr_with_shoulder_y"] >= 0.95
    complete = [x for x in r["reps"] if x["rep"]]
    assert complete and all(x["tracked_share"] >= 0.95 for x in complete)


def test_bar_drops_at_each_bottom():
    # Main video: bar is lower (larger y) at every rep bottom than at the
    # start of the rep, by at least one thigh length.
    r = run("barbell_side_heavy_5reps")
    reps = json.loads((EVIDENCE / "pose" / "barbell_side_heavy_5reps.reps.json").read_text())
    thigh = reps["segments"][0]["thigh_px"]
    at = {f["i"]: f["bar"] for f in r["frames"]}
    for m in reps["reps"]:
        assert at[m["bottom_i"]][1] - at[m["start_i"]][1] > thigh


def test_occluded_rack_found_with_high_uncertainty():
    # Rack upright crosses the plate when standing: bar found, but the jitter
    # is reported as large (Step 7/8 decide what that allows).
    s = run("rack_occluded_225lb_5reps")["segments"][0]
    assert s["bar_found"] and s["corr_with_shoulder_y"] >= 0.9
    assert s["jitter_thigh"] > 0.15


def test_cluttered_rack_mostly_found():
    r = run("rack_cluttered_80kg_5reps")
    assert sum(s["bar_found"] for s in r["segments"]) >= 4


@pytest.mark.parametrize("name", ["unsuitable_legs_only", "common_sample", "paused_backlit_3reps"])
def test_no_bar_claimed(name):
    # Legs only: bar out of frame. Common sample: no barbell at all.
    # Paused: angled camera puts the plate ~1.5 thighs from the body, outside
    # the search window; measuring from it would be wrong anyway.
    r = run(name)
    assert not any(s["bar_found"] for s in r["segments"])
    assert all(f["bar"] is None for f in r["frames"])
