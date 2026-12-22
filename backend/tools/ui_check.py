"""Drive the real web app in a browser and check it works (Step 11).

Needs the server running with the built frontend (uvicorn app.main:app) and
`pip install playwright` (uses the installed Microsoft Edge; no download).

    python -m tools.ui_check <base_url> <short_video> <out_dir> [--job <id>]

1. Upload page: choose a video, analyse, watch progress, land on results.
2. Results page on desktop (1440 px) and phone (390 px): no sideways
   scrolling, overlay draws on the video, a matrix cell opens its finding
   and seeks the video to it, no console errors.
Screenshots go to out_dir.
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail}")


def overlay_pixels(page) -> int:
    """Non-transparent pixels on the overlay canvas (0 = nothing drawn)."""
    return page.evaluate("""() => {
        const c = document.querySelector('canvas'); if (!c || !c.width) return 0;
        const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
        let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] > 0) n++; return n; }""")


def results_checks(page, label: str, out: Path) -> None:
    page.wait_for_selector("text=Every rule, every rep", timeout=60_000)
    page.wait_for_function("() => { const v = document.querySelector('video'); return v && v.readyState >= 2 }",
                           timeout=30_000)
    sw, iw = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    check(f"{label}: no sideways scrolling", sw <= iw, f"page {sw}px, screen {iw}px")
    check(f"{label}: overlay drawn on the video", overlay_pixels(page) > 500)

    # Pick the matrix cell for the last rep's bar-over-midfoot (or the last cell).
    cells = page.locator("table button")
    n = cells.count()
    check(f"{label}: matrix has cells", n > 0, f"{n} cells")
    if n:
        cell = page.locator("table button[aria-label*='Bar over the middle']").last
        if not cell.count():
            cell = cells.last
        aria = cell.get_attribute("aria-label")
        cell.click()
        page.wait_for_timeout(800)
        rep_title = page.locator("#rep-title").inner_text()
        check(f"{label}: cell opens its rep", rep_title.split()[0] in aria and rep_title.split()[-1] in aria,
              f"{aria!r} -> {rep_title!r}")
        hi = page.locator("article.ring-2")
        check(f"{label}: finding highlighted", hi.count() == 1)
        t = page.evaluate("() => document.querySelector('video').currentTime")
        check(f"{label}: video seeks to the rep bottom", t > 0.5, f"t={t:.2f}s")
        page.wait_for_timeout(500)
        check(f"{label}: overlay drawn at the bottom frame", overlay_pixels(page) > 500)
    page.screenshot(path=str(out / f"{label}.png"), full_page=True)


def main(argv: list[str]) -> None:
    base, video, out = argv[1], Path(argv[2]), Path(argv[3])
    job = argv[argv.index("--job") + 1] if "--job" in argv else None
    out.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)

        # 1. Upload flow (desktop).
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + "/#/")
        page.wait_for_selector("text=Choose a video")
        page.set_input_files("input[type=file]", str(video))
        page.wait_for_selector("text=Analyse this video")
        page.screenshot(path=str(out / "upload-chosen.png"))
        page.click("text=Analyse this video")
        page.wait_for_url("**/#/job/*", timeout=120_000)
        new_job = page.url.rsplit("/", 1)[-1]
        page.wait_for_selector("[role=progressbar]")
        page.screenshot(path=str(out / "progress.png"))
        seen = set()
        for _ in range(240):
            txt = page.locator("[aria-live=polite]").first.inner_text() if page.locator("[aria-live=polite]").count() else ""
            seen.add(txt.split("\n")[0])
            if page.locator("text=Every rule, every rep").count() or page.locator("text=Nothing could be measured").count():
                break
            page.wait_for_timeout(500)
        check("upload: progress stages shown", len(seen) >= 2, f"{sorted(s for s in seen if s)[:5]}")
        results_checks(page, "upload-result-desktop", out)
        page.close()

        # 2. A longer analysis on desktop and phone.
        target = job or new_job
        for label, ctx in (("desktop", {"viewport": {"width": 1440, "height": 1000}}),
                           ("phone", {**p.devices["iPhone 13"], "default_browser_type": None})):
            ctx.pop("default_browser_type", None)
            c = browser.new_context(**ctx)
            pg = c.new_page()
            pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(f"{base}/#/job/{target}")
            results_checks(pg, label, out)
            c.close()

        # 3. Errors are shown, not a blank page.
        pg = browser.new_page()
        pg.goto(base + "/#/job/" + "0" * 32)
        pg.wait_for_selector("text=We couldn't find this analysis", timeout=15_000)
        check("unknown job: friendly message", True)
        browser.close()

    real = [e for e in errors if "404" not in e]     # the unknown-job check expects one 404
    check("no console errors", not real, "; ".join(real[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main(sys.argv)
