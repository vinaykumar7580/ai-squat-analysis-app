"""Step 9 - feedback: verdicts -> plain-language coaching text.

Two ways to write the same JSON (shape in skill/SKILL.md section 3):

    rules   always available. Built from the verdicts and the feedback text in
            skill/rules.yaml. Deterministic.
    gemini  used when GEMINI_API_KEY is set. The model gets skill/SKILL.md as
            its instructions, plus rules.yaml and the Step 8 verdicts, and
            writes friendlier text.

The model only writes words. Verdicts, numbers and page references are
checked against what it was given (validate()). If anything is off, it gets
one retry with the problems listed. If it still fails, or the call errors, the
rules text is used and the reason is reported.

Settings (environment, or backend/.env):
    GEMINI_API_KEY        key from aistudio.google.com (GOOGLE_API_KEY also works)
    GEMINI_MODEL          default gemini-3.5-flash-lite
    GEMINI_TIMEOUT_S      default 180
    FEEDBACK_PROVIDER     gemini (default) | rules

    python -m pipeline.feedback <assess.json> <out.json> [--rules-only]
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Callable

from pipeline.assess import load_skill

SKILL_DIR = Path(__file__).resolve().parents[2] / "skill"
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
TRANSIENT_WAITS_S = (3, 10)   # waits before retrying a busy / rate-limited call
TIMEOUT_S = 180            # the reply is long (one finding per rep and rule)

# A provider takes (system instructions, user message) and returns the raw reply text.
Provider = Callable[[str, str], str]


# --- settings -------------------------------------------------------------------

def load_env(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from backend/.env into the environment (no overwrite)."""
    path = path or ENV_FILE
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def gemini_provider(api_key: str, model: str) -> Provider:
    from google import genai
    from google.genai import types

    timeout_s = float(os.environ.get("GEMINI_TIMEOUT_S", TIMEOUT_S))
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))

    from google.genai import errors

    def call(system: str, user: str) -> str:
        # The free tier often answers 503 (busy) or 429 (rate limit): wait and retry.
        for wait in TRANSIENT_WAITS_S + (None,):
            try:
                resp = client.models.generate_content(
                    model=model, contents=user,
                    config=types.GenerateContentConfig(
                        system_instruction=system, response_mime_type="application/json", temperature=0.3))
                return resp.text or ""
            except errors.APIError as e:
                if wait is None or e.code not in (429, 500, 503):
                    raise
                time.sleep(wait)
    return call


def default_provider() -> tuple[Provider | None, str | None, str | None]:
    """-> (provider, model name, reason when none)."""
    load_env()
    if os.environ.get("FEEDBACK_PROVIDER", "gemini").lower() == "rules":
        return None, None, "rules_only_requested"
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        return None, None, "no_api_key"
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)
    try:
        return gemini_provider(key, model), model, None
    except Exception as e:     # SDK missing or bad settings
        return None, None, f"provider_unavailable: {type(e).__name__}: {e}"


# --- what the model gets ----------------------------------------------------------

def _rep_key(r: dict):
    return r["rep"] if r["rep"] else r["partial_id"]


def facts(assessment: dict) -> dict:
    """Compact version of the Step 8 output (SKILL.md section 2)."""
    return {
        "video": {"duration_s": assessment["video"]["duration_s"]},
        "summary": assessment["summary"],
        "verdict_rule": assessment["verdict_rule"],
        "rule_summary": [{k: s[k] for k in ("rule_id", "overall", "meets", "does_not_meet", "cannot_assess",
                                            "cannot_assess_reasons", "failed_reps", "fail_labels")}
                         for s in assessment["rules"]],
        "reps": [{
            "rep": _rep_key(r), "complete": r["complete"], "bottom_time_s": r["bottom_t"],
            "notes": r["notes"],
            "findings": [{
                "rule_id": v["rule_id"], "result": v["verdict"], "label": v["label"],
                "leaning": v["leaning"], "reason_code": v["reason"], "time_s": v["timestamp_s"],
                "measurement": v["measurement"]["text"] if v["measurement"] else None,
                "inputs": v["measurement"]["inputs"] if v["measurement"] else None,
                "uncertainty_sources": v["measurement"]["uncertainty_note"] if v["measurement"] else None,
                "our_bands": v.get("bands"),
                "caveats": v["caveats"],
            } for v in r["verdicts"]],
        } for r in assessment["reps"]],
        "not_checked": [{"rule_id": x["rule_id"], "reason_code": x["reason"]} for x in assessment["not_assessable"]],
    }


def _skill_instructions() -> str:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    return re.sub(r"^---.*?---\s*", "", text, flags=re.S)   # drop the front matter


def build_prompt(assessment: dict) -> tuple[str, str]:
    system = _skill_instructions() + """

---
Extra output rules for this app:
- `rep` in each finding is the rep number, or the partial-movement letter, exactly as given.
- If no rule has result `does_not_meet_standard`, `top_priority` must be null.
- Use only numbers that appear in the input (measurements, times, counts) or in rules.yaml.
- Every finding with a `measurement` must state it in `explanation`, with its ± as given
  (e.g. "Measured 0.67 ± 0.07 s at 3.1 s"), and say whether that is inside our band.
- `feedback` must match the result. For `meets_standard` use the rule's `meets` feedback;
  for `does_not_meet_standard` use the feedback for its `label`. For `cannot_assess`,
  never use a `meets` or fail feedback text: give null, or what the standard asks for
  (from `standard` or `quotes`).
- If a `cannot_assess` finding has a `leaning` that is a fail label, say the value leans
  that way but is too close to call; do not call it a fault.
- Plain English for a lifter, no jargon such as "landmark" or "uncertainty interval".
- Return the JSON object only.
"""
    user = ("rules.yaml:\n```yaml\n" + (SKILL_DIR / "rules.yaml").read_text(encoding="utf-8") + "\n```\n\n"
            "Analysis results (JSON):\n```json\n" + json.dumps(facts(assessment), ensure_ascii=False) + "\n```")
    return system, user


# --- checking the model's answer ---------------------------------------------------

NUM = re.compile(r"(?<![\w.])[-+−]?\d+(?:\.\d+)?")
PAGE = re.compile(r"(?:ref\s*)?pp?\.\s*(\d+)(?:\s*[–-]\s*(\d+))?", re.I)


def _tokens(text: str) -> list[str]:
    return [m.replace("−", "-").lstrip("+") for m in NUM.findall(text)]


def _numbers(text: str) -> set[float]:
    return {float(t) for t in _tokens(text)}


def _allowed_numbers(assessment: dict, skill_text: str) -> set[float]:
    src = json.dumps(facts(assessment), ensure_ascii=False) + skill_text
    nums = _numbers(src)
    return nums | {abs(x) for x in nums} | {0, 1, 2, 3}


def _num_ok(token: str, allowed: set[float]) -> bool:
    """A number written with d decimals is fine if it is within half a unit of
    its last digit of a number in the input ("62" for 62.157, "0.3" for 0.32)."""
    x = abs(float(token))
    d = len(token.split(".")[1]) if "." in token else 0
    tol = 0.5 * 10 ** -d + 1e-9
    return any(abs(x - a) <= tol for a in allowed)


def validate(out, assessment: dict, skill: dict) -> list[str]:
    problems = []
    if not isinstance(out, dict):
        return ["reply is not a JSON object"]
    for k in ("overall_summary", "top_priority", "findings", "not_checked"):
        if k not in out:
            problems.append(f"missing key '{k}'")
    if problems:
        return problems
    rules = {r["id"]: r for r in skill["rules"]}

    # Findings: exactly the given (rep, rule) pairs, results unchanged.
    given = {(str(_rep_key(r)), v["rule_id"]): v["verdict"] for r in assessment["reps"] for v in r["verdicts"]}
    seen = set()
    for f in out["findings"] if isinstance(out["findings"], list) else []:
        key = (str(f.get("rep")), f.get("rule_id"))
        if key not in given:
            problems.append(f"finding {key} was not in the input")
        elif f.get("result") != given[key]:
            problems.append(f"finding {key}: result changed to {f.get('result')!r}, must be {given[key]!r}")
        seen.add(key)
    for key in given.keys() - seen:
        problems.append(f"finding {key} is missing")

    # Top priority: a failed rule, or null when nothing failed.
    failed = {s["rule_id"] for s in assessment["rules"] if s["overall"] == "does_not_meet_standard"}
    tp = out["top_priority"]
    if failed and not (isinstance(tp, dict) and tp.get("rule_id") in failed):
        problems.append(f"top_priority must be one of the failed rules {sorted(failed)}")
    if not failed and tp is not None:
        problems.append("top_priority must be null: no rule failed")

    # Not checked: every not-assessable rule, once.
    want = {x["rule_id"] for x in assessment["not_assessable"]}
    got = [x.get("rule_id") for x in out["not_checked"]] if isinstance(out["not_checked"], list) else []
    if set(got) != want or len(got) != len(want):
        problems.append(f"not_checked must list exactly {sorted(want)}")

    # Text: no invented numbers, pages only from the cited rule (or any rule for the summary).
    skill_text = (SKILL_DIR / "rules.yaml").read_text(encoding="utf-8")
    allowed = _allowed_numbers(assessment, skill_text)

    def rule_pages(rid):
        r = rules.get(rid)
        if not r:
            return set()
        blob = json.dumps(r, ensure_ascii=False)
        pages = set(r["source"]["ref_pages"])
        for a, b in PAGE.findall(blob):
            pages.update(range(int(a), int(b or a) + 1))
        return pages
    all_pages = set().union(*(rule_pages(r) for r in rules))

    def check_text(where, text, pages):
        if not text:
            return
        if not isinstance(text, str):
            problems.append(f"{where}: not text")
            return
        if len(text) > 1200:
            problems.append(f"{where}: too long")
        for a, b in PAGE.findall(text):
            for p in {int(a), int(b or a)}:
                if p not in pages:
                    problems.append(f"{where}: cites ref p.{p}, not a page of this rule")
        cleaned = PAGE.sub(" ", text)
        for t in _tokens(cleaned):
            if not _num_ok(t, allowed):
                problems.append(f"{where}: number {t} is not in the input")

    check_text("overall_summary", out["overall_summary"], all_pages)
    if isinstance(tp, dict):
        check_text("top_priority", tp.get("why"), rule_pages(tp.get("rule_id")))
    # Feedback written for another verdict (e.g. the "meets" text on a borderline rep).
    def _norm(t):
        return re.sub(r"[^a-z0-9]+", " ", str(t).lower()).strip()

    def _wrong_text(f):
        r = rules.get(f.get("rule_id"))
        if not r:
            return None
        text = _norm(" ".join(str(f.get(k) or "") for k in ("explanation", "feedback")))
        given_label = labels.get((str(f.get("rep")), f.get("rule_id")))
        for label, fb in r.get("feedback", {}).items():
            if label == given_label:
                continue
            head = " ".join(_norm(fb).split()[:8])     # first 8 words identify the text
            if head and head in text:
                return label
        return None
    labels = {(str(_rep_key(r)), v["rule_id"]): v["label"] for r in assessment["reps"] for v in r["verdicts"]}
    for f in out["findings"] if isinstance(out["findings"], list) else []:
        wrong = _wrong_text(f)
        if wrong:
            problems.append(f"finding {f.get('rep')}/{f.get('rule_id')}: uses the '{wrong}' feedback, "
                            f"but the result is {f.get('result')}")

    measured = {(str(_rep_key(r)), v["rule_id"]): v["measurement"] for r in assessment["reps"]
                for v in r["verdicts"] if v["measurement"]}
    for f in out["findings"] if isinstance(out["findings"], list) else []:
        m = measured.get((str(f.get("rep")), f.get("rule_id")))
        if m:
            value = _tokens(m["text"])[0]
            expl = str(f.get("explanation") or "")
            if not any(_num_ok(t, {abs(float(value))}) for t in _tokens(expl)):
                problems.append(f"finding {f.get('rep')}/{f.get('rule_id')}: explanation must state the "
                                f"measured value ({m['text']})")
        for k in ("explanation", "feedback", "uncertainty"):
            check_text(f"finding {f.get('rep')}/{f.get('rule_id')}.{k}", f.get(k), rule_pages(f.get("rule_id")))
    for x in got and out["not_checked"]:
        for k in ("why", "self_check"):
            check_text(f"not_checked {x.get('rule_id')}.{k}", x.get(k), rule_pages(x.get("rule_id")))
    return problems


# --- rules-only text (the fallback) ------------------------------------------------

VERDICT_WORD = {"meets_standard": "met", "does_not_meet_standard": "did not meet", "cannot_assess": "could not be judged"}


def _reps_text(names: list[str]) -> str:
    """['rep 1', 'rep 2', 'partial C'] -> 'reps 1, 2; partial C'."""
    out = []
    for kind in ("rep", "partial"):
        ids = [n.split(" ", 1)[1] for n in names if n.startswith(kind + " ")]
        if ids:
            out.append(f"{kind}{'s' if len(ids) > 1 else ''} " + ", ".join(ids))
    return "; ".join(out)


def rules_feedback(assessment: dict, skill: dict) -> dict:
    rules = {r["id"]: r for r in skill["rules"]}
    summ = assessment["rules"]
    parts = [assessment["summary"]["headline"]]
    if assessment["reps"]:
        met = [rules[s["rule_id"]]["name"] for s in summ if s["overall"] == "meets_standard"]
        some = [rules[s["rule_id"]]["name"] for s in summ if s["overall"] == "meets_where_assessed"]
        bad = [f"{rules[s['rule_id']]['name']} ({_reps_text(s['failed_reps'])})"
               for s in summ if s["overall"] == "does_not_meet_standard"]
        unclear = [rules[s["rule_id"]]["name"] for s in summ if s["overall"] == "cannot_assess"]
        if bad:
            parts.append("Needs work: " + "; ".join(bad) + ".")
        if met:
            parts.append("Met the standard on every rep: " + "; ".join(met) + ".")
        if some:
            parts.append("Met where it could be measured: " + "; ".join(some) + ".")
        if unclear:
            parts.append("Too close to call or not measurable: " + "; ".join(unclear) + ".")
    elif assessment["summary"]["video_issues"]:
        parts.append("Main problems: " + "; ".join(assessment["summary"]["video_issues"][:3]) + ".")
        parts.append("For best results film from the side, with the whole body and the bar in view.")
    parts.append(f"{len(assessment['not_assessable'])} points from the document can't be checked from a side view.")

    failed = sorted((s for s in summ if s["overall"] == "does_not_meet_standard"),
                    key=lambda s: -s["does_not_meet"])
    top = None
    if failed:
        s = failed[0]
        top = {"rule_id": s["rule_id"],
               "why": " ".join(rules[s["rule_id"]]["feedback"][s["fail_labels"][0]].split())}

    findings = []
    for r in assessment["reps"]:
        for v in r["verdicts"]:
            m = v["measurement"]
            if m:
                expl = (f"Measured {m['text']} at {v['timestamp_s']:.1f} s. "
                        f"Our measurement band for meeting the standard is {v['bands']['meets']}.")
            else:
                expl = v["reason_text"]
            if v["verdict"] == "cannot_assess" and m:
                expl += " " + v["reason_text"]
            unc = []
            if m:
                unc.append("The ± comes from: " + m["uncertainty_note"] + ".")
            unc += v["caveats"]
            findings.append({
                "rep": _rep_key(r), "rule_id": v["rule_id"], "result": v["verdict"],
                "explanation": expl,
                "feedback": " ".join(v["feedback"].split()) if v["feedback"] else None,
                "uncertainty": " ".join(unc) or None,
            })
    not_checked = [{"rule_id": x["rule_id"], "why": x["why"], "self_check": x["self_check"]}
                   for x in assessment["not_assessable"]]
    return {"overall_summary": " ".join(parts), "top_priority": top,
            "findings": findings, "not_checked": not_checked}


# --- main entry --------------------------------------------------------------------

def _parse(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


def write_feedback(assessment: dict, skill: dict | None = None,
                   provider: Provider | None = None, model: str | None = None,
                   use_ai: bool = True) -> dict:
    skill = skill or load_skill()
    fallback = rules_feedback(assessment, skill)
    reason, problems = None, []
    if not use_ai:
        reason = "rules_only_requested"
    elif provider is None:
        provider, model, reason = default_provider()

    if provider is not None:
        system, user = build_prompt(assessment)
        for attempt in range(2):
            try:
                out = _parse(provider(system, user))
            except Exception as e:
                problems = [f"{type(e).__name__}: {str(e)[:300]}"]
                reason = "provider_error" if not isinstance(e, json.JSONDecodeError) else "invalid_output"
                if reason == "provider_error":
                    break
                continue
            problems = validate(out, assessment, skill)
            if not problems:
                return {"source": "ai", "model": model, "fallback_reason": None,
                        "validation_problems": [], "attempts": attempt + 1, **out}
            reason = "invalid_output"
            user += ("\n\nYour previous reply was rejected for these reasons; fix them and reply again:\n- "
                     + "\n- ".join(problems[:20]))
    return {"source": "rules", "model": None, "fallback_reason": reason,
            "validation_problems": problems, "attempts": 0, **fallback}


def main(argv: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    assessment = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    res = write_feedback(assessment, use_ai="--rules-only" not in argv)
    Path(args[1]).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"source: {res['source']} {res['model'] or ''}  fallback: {res['fallback_reason']}")
    for p in res["validation_problems"][:10]:
        print("  problem:", p)
    print(res["overall_summary"])
    if res["top_priority"]:
        print("Top priority:", res["top_priority"]["rule_id"], "-", res["top_priority"]["why"])


if __name__ == "__main__":
    main(sys.argv)
