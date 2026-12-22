"""Step 8 - rule engine: measurements -> verdicts.

Reads the skill (skill/rules.yaml, the single source of truth) and the
Step 7 measurements, and gives every rule a verdict for every rep:

    meets_standard          the whole value +/- uncertainty lies in the meets band
    does_not_meet_standard  the whole value +/- uncertainty lies in a fails band
    cannot_assess           anything else: borderline, or no measurement
                            (rep_incomplete, low_visibility, bar_not_tracked)

The interval rule (D15, evidence/MEASURE_CHECK.md) uses each value's own
uncertainty: a noisy measurement cannot get a verdict that a clean one would
not. Rules the skill marks not_assessable from a side view are listed once,
with their reason, so the user sees what was not checked.

Nothing here invents numbers: band limits come from rules.yaml (all
origin: implementation, and the output says so), and every verdict carries
its feedback text and reference pages from rules.yaml.

    python -m pipeline.assess <measure.json> <reps.json> <out.json>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

RULES_PATH = Path(__file__).resolve().parents[2] / "skill" / "rules.yaml"

UNIT = {"depth_margin": "thigh lengths", "back_angle": "°", "knee_toe_offset": "foot lengths",
        "heel_lift": "foot lengths", "bar_midfoot_offset": "foot lengths",
        "bar_horizontal_range": "foot lengths", "early_ascent_back_angle_change": "°",
        "bottom_dwell_seconds": "s"}
DECIMALS = {"back_angle": 0, "early_ascent_back_angle_change": 0, "bottom_dwell_seconds": 2}
VIEW_FLAG_DEG = 30          # show the camera angle when it is more than this off a side view

FRAME_REASON_TEXT = {
    "no_person": "no lifter detected",
    "body_out_of_frame": "part of the body (feet, knees or shoulders) out of frame",
    "not_side_view": "camera not side-on to the lifter",
    "low_confidence": "pose not clear enough (lighting, blur or occlusion)",
    "multiple_people": "more than one person in view",
    "camera_cut": "camera cut or jump",
    "not_upright": "lifter lying down / not on their feet",
    "hip_or_knee_hidden": "hip or knee hidden",
}
REJECT_TEXT = {"feet_moved": "a movement where the feet travelled (walk-out or re-rack), not a squat"}


def load_skill(path: Path = RULES_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- verdict logic -----------------------------------------------------------

def _in_band(lo: float, hi: float, band: dict) -> bool:
    """Whole interval [lo, hi] inside the band."""
    return (band.get("min") is None or lo >= band["min"]) and (band.get("max") is None or hi <= band["max"])


def _contains(x: float, band: dict) -> bool:
    return _in_band(x, x, band)


def decide(value: float, unc: float, assessment: dict) -> tuple[str, str | None, str | None]:
    """-> (verdict, label, leaning). label = 'meets' or a fails label when
    decided; leaning = the band the central value falls in when borderline."""
    lo, hi = value - unc, value + unc
    if _in_band(lo, hi, assessment["meets"]):
        return "meets_standard", "meets", None
    for f in assessment["fails"]:
        if _in_band(lo, hi, f):
            return "does_not_meet_standard", f["label"], None
    leaning = "meets" if _contains(value, assessment["meets"]) else next(
        (f["label"] for f in assessment["fails"] if _contains(value, f)), None)
    return "cannot_assess", None, leaning


def _band_text(b: dict, unit: str) -> str:
    if b.get("min") is not None and b.get("max") is not None:
        return f"{b['min']:g} to {b['max']:g} {unit}"
    if b.get("min") is not None:
        return f"≥ {b['min']:g} {unit}"
    return f"≤ {b['max']:g} {unit}"


def _fmt(metric: str, x: float) -> str:
    d = DECIMALS.get(metric, 2)
    s = f"{x:+.{d}f}" if metric not in ("back_angle", "bar_horizontal_range", "bottom_dwell_seconds") else f"{x:.{d}f}"
    return s


def _uncertainty_note(metric: str, m: dict, method: dict) -> str:
    """Plain-language list of where the +/- comes from."""
    parts = ["landmark position error", "frame-to-frame spread"]
    est = sorted(k for k, v in (m.get("inputs") or {}).items() if v in ("estimated", "interpolated"))
    if est:
        parts.append("estimated points (" + ", ".join(e.replace("_", " ") for e in est) + ") count double")
    if m.get("method") == "hip_to_bar":
        parts.append(f"shoulder hidden by the plate, so the torso line runs hip→bar "
                     f"(±{method.get('bar_torso_sigma_deg', 6):g}°)")
    if metric == "heel_lift":
        parts.append(f"heel point is estimated through the shoe (±{method.get('heel_sys_sigma_foot', 0.12):g} foot)")
    if metric == "bar_midfoot_offset":
        parts.append(f"bar may not be square to the camera (±{method.get('bar_yaw_sigma_foot', 0.1):g} foot)")
    if metric in ("bar_midfoot_offset", "bar_horizontal_range"):
        parts.append("bar tracking jitter")
    if m.get("view_sigma"):
        parts.append("camera angle off a true side view")
    if metric == "bottom_dwell_seconds":
        parts = ["one analysed frame"]
    return "; ".join(parts)


# --- per rep ------------------------------------------------------------------

def assess_rep(rep: dict, rules: list[dict], fps: float, method: dict, reason_text: dict) -> dict:
    view = rep.get("view") or {}
    notes = []
    if not rep["complete"]:
        notes.append("Partial movement (the video cuts in or out during the rep): "
                     "only the bottom position is assessed.")
    if (view.get("est_camera_angle_deg") or 0) > VIEW_FLAG_DEG:
        notes.append(f"The camera is about {view['est_camera_angle_deg']:.0f}° off a true side view; "
                     "angles and depth carry extra uncertainty.")

    verdicts = []
    for rule in rules:
        a = rule["assessment"]
        metric = a["metric"]
        m = rep["metrics"].get(metric) or {"value": None, "reason": "low_visibility"}
        unit = UNIT[metric]
        frames = m.get("frames") or []
        tr = [round(min(frames) / fps, 2), round(max(frames) / fps, 2)] if frames else None
        if a["phase"] == "full_rep":
            tr = [rep["start_t"], rep["end_t"]]
        ts = rep["bottom_t"] if a["phase"] == "bottom" else (tr[0] if tr else rep["bottom_t"])
        v = {
            "rule_id": rule["id"], "name": rule["name"], "category": rule["category"],
            "side_view": rule["side_view"], "standard": rule["standard"],
            "phase": a["phase"], "timestamp_s": round(ts, 2), "time_range_s": tr,
            "ref_pages": rule["source"]["ref_pages"],
        }
        caveats = []
        if rule["side_view"] == "partial":
            caveats.append(rule["partial_reason"])

        if m.get("value") is None:
            v.update(verdict="cannot_assess", label=None, leaning=None, reason=m.get("reason"),
                     reason_text=reason_text.get(m.get("reason"), ""), measurement=None,
                     feedback=None)
        else:
            val, unc = m["value"], m["uncertainty"]
            verdict, label, leaning = decide(val, unc, a)
            v.update(
                verdict=verdict, label=label, leaning=leaning,
                reason="borderline" if verdict == "cannot_assess" else None,
                reason_text=reason_text["borderline"] if verdict == "cannot_assess" else None,
                measurement={
                    "metric": metric, "value": val, "uncertainty": unc,
                    "interval": [round(val - unc, 3), round(val + unc, 3)],
                    "unit": unit, "unit_definition": a["unit"],
                    "text": f"{_fmt(metric, val)} ± {_fmt(metric, unc).lstrip('+')} {unit}",
                    "method": m.get("method"),
                    "inputs": m.get("inputs"),
                    "uncertainty_note": _uncertainty_note(metric, m, method),
                },
                bands={"meets": _band_text(a["meets"], unit),
                       "fails": {f["label"]: _band_text(f, unit) for f in a["fails"]},
                       "origin": "implementation (our tolerance, not a number from the document)",
                       # numbers for the band chart in the UI
                       "meets_range": {k: a["meets"].get(k) for k in ("min", "max")},
                       "fail_ranges": [{"label": f["label"], "min": f.get("min"), "max": f.get("max")}
                                       for f in a["fails"]]},
                feedback=rule["feedback"].get(label).strip() if label else None,
            )
            if verdict == "cannot_assess" and leaning and leaning != "meets":
                caveats.append(f"Leaning towards '{leaning}', but within measurement error of the boundary.")
            if "bar_forward" in (label, leaning) and rule.get("context_caveat"):
                cc = rule["context_caveat"]
                caveats.append("The load cannot be seen in the video. The document notes that "
                               f"\"{cc['text'].strip()}\" (ref p.{cc['ref_page']})")
        v["caveats"] = caveats
        verdicts.append(v)

    return {
        "rep": rep["rep"], "partial_id": rep["partial_id"], "complete": rep["complete"],
        "start_t": rep["start_t"], "bottom_t": rep["bottom_t"], "end_t": rep["end_t"],
        "bottom_in_view": rep["bottom_in_view"], "bar_found": rep.get("bar_found"),
        "view": view or None, "notes": notes, "verdicts": verdicts,
        "counts": {k: sum(x["verdict"] == k for x in verdicts)
                   for k in ("meets_standard", "does_not_meet_standard", "cannot_assess")},
    }


# --- whole video --------------------------------------------------------------

def _rule_summary(reps_out: list[dict], rules: list[dict]) -> list[dict]:
    out = []
    for rule in rules:
        vs = [(r, v) for r in reps_out for v in r["verdicts"] if v["rule_id"] == rule["id"]]
        meets = [r for r, v in vs if v["verdict"] == "meets_standard"]
        fails = [(r, v) for r, v in vs if v["verdict"] == "does_not_meet_standard"]
        ca = [v for _, v in vs if v["verdict"] == "cannot_assess"]
        reasons = {} if vs else {"no_rep_assessed": 1}
        for v in ca:
            reasons[v["reason"]] = reasons.get(v["reason"], 0) + 1
        # meets_standard only when every rep met it; some met and the rest
        # could not be assessed -> meets_where_assessed (not a full pass).
        overall = ("does_not_meet_standard" if fails else
                   "meets_standard" if meets and not ca else
                   "meets_where_assessed" if meets else "cannot_assess")
        out.append({
            "rule_id": rule["id"], "name": rule["name"], "side_view": rule["side_view"],
            "overall": overall,
            "meets": len(meets), "does_not_meet": len(fails), "cannot_assess": len(ca),
            "cannot_assess_reasons": reasons,
            "failed_reps": [_rep_name(r) for r, _ in fails],
            "fail_labels": sorted({v["label"] for _, v in fails}),
            "ref_pages": rule["source"]["ref_pages"],
        })
    return out


def _rep_name(r: dict) -> str:
    return f"rep {r['rep']}" if r["rep"] else f"partial {r['partial_id']}"


def _headline(reps_json: dict, reps_out: list[dict]) -> tuple[str, list[str]]:
    s = reps_json["summary"]
    complete = sum(r["complete"] for r in reps_out)
    partial = len(reps_out) - complete
    status = s["frame_status"]
    unusable = sorted(((k, v["share"]) for k, v in status.items() if k != "usable"), key=lambda x: -x[1])
    why = [f"{FRAME_REASON_TEXT.get(k, k)} ({share:.0%} of the video)" for k, share in unusable if share >= 0.05]
    for rj in reps_json.get("rejected", []):
        why.append(f"skipped {REJECT_TEXT.get(rj['reason'], rj['reason'])} at {rj['start_t']:.1f} s")
    if complete:
        head = f"{complete} complete rep{'s' if complete != 1 else ''} assessed"
        if partial:
            head += f", plus {partial} partial movement{'s' if partial != 1 else ''} (bottom only)"
        return head + ".", why
    if partial:
        return (f"No complete rep could be assessed; {partial} partial movement{'s' if partial != 1 else ''} "
                "had a visible bottom position, which is assessed on its own."), why
    seen = s.get("complete_reps", 0) + s.get("partial_movements", 0)
    if seen:
        return (f"No rep could be assessed: {seen} squat movement{'s were' if seen != 1 else ' was'} seen, "
                "but none with the bottom position clearly in view."), why
    return "No squat rep was found in this video.", why


def assess(measure: dict, reps_json: dict, skill: dict | None = None) -> dict:
    skill = skill or load_skill()
    rules = [r for r in skill["rules"] if r["side_view"] in ("assessable", "partial")]
    not_assessable = [r for r in skill["rules"] if r["side_view"] == "not_assessable"]
    reason_text = skill["reason_codes"]
    fps = measure["video"]["fps"]

    reps_out, skipped = [], 0
    for rep in measure["reps"]:
        if not rep["complete"] and all(m.get("value") is None for m in rep["metrics"].values()):
            skipped += 1      # nothing measurable (bottom not in view)
            continue
        reps_out.append(assess_rep(rep, rules, fps, measure.get("method", {}), reason_text))

    head, why = _headline(reps_json, reps_out)
    return {
        "skill_version": skill["skill_version"],
        "source_document": skill["source_document"],
        "video": measure["video"],
        "summary": {
            "headline": head,
            "video_issues": why,
            "complete_reps": sum(r["complete"] for r in reps_out),
            "partial_movements_assessed": sum(not r["complete"] for r in reps_out),
            "partial_movements_not_assessed": skipped,
            "rejected_movements": len(reps_json.get("rejected", [])),
            "usable_share": reps_json["summary"]["frame_status"].get("usable", {}).get("share", 0.0),
        },
        "verdict_rule": ("meets / does not meet only when the whole value ± uncertainty lies inside "
                         "the band; otherwise cannot assess (borderline)."),
        "rules": _rule_summary(reps_out, rules),
        "reps": reps_out,
        "not_assessable": [{
            "rule_id": r["id"], "name": r["name"], "verdict": "cannot_assess",
            "reason": r["cannot_assess_reason"], "reason_text": reason_text[r["cannot_assess_reason"]],
            "why": r["why"], "self_check": r.get("self_check"), "ref_pages": r["source"]["ref_pages"],
        } for r in not_assessable],
    }


SHORT = {"meets_standard": "MEETS", "does_not_meet_standard": "FAILS", "cannot_assess": "-"}


def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 4:
        sys.exit(__doc__)
    measure = json.loads(Path(argv[1]).read_text())
    reps_json = json.loads(Path(argv[2]).read_text())
    res = assess(measure, reps_json)
    Path(argv[3]).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(res["summary"]["headline"])
    for w in res["summary"]["video_issues"]:
        print("  -", w)
    for r in res["reps"]:
        cells = []
        for v in r["verdicts"]:
            tag = SHORT[v["verdict"]] if v["verdict"] != "cannot_assess" else f"?{v['reason']}"
            meas = v["measurement"]["text"] if v["measurement"] else ""
            cells.append(f"{v['rule_id']}: {tag} {v['label'] or v['leaning'] or ''} {meas}")
        print(f"{_rep_name(r)} @ {r['bottom_t']:.1f}s  " + " | ".join(cells))
    for s in res["rules"]:
        print(f"  {s['rule_id']:22s} {s['overall']:24s} meets {s['meets']} fails {s['does_not_meet']} "
              f"cannot {s['cannot_assess']} {s['cannot_assess_reasons']}")


if __name__ == "__main__":
    main(sys.argv)
