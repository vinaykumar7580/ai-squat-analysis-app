"""Plot the tracked bar centre (x and y in pixels) over time (Step 6 check).

  python -m tools.plot_bar <bar.json> <out.png>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def main() -> None:
    bar_path, out = sys.argv[1], sys.argv[2]
    b = json.loads(Path(bar_path).read_text())
    fig, ax = plt.subplots(figsize=(12, 3.6))
    for src, col in (("observed", "#2a9d4b"), ("interpolated", "#e08a00")):
        f = [x for x in b["frames"] if x["source"] == src]
        ax.plot([x["t"] for x in f], [x["bar"][0] for x in f], ".", ms=4, color=col, label=f"x ({src})")
        ax.plot([x["t"] for x in f], [x["bar"][1] for x in f], "x", ms=4, color=col, label=f"y ({src})")
    for s in b["segments"]:
        fr = [x for x in b["frames"] if x["segment"] == s["segment"]]
        if fr and not s["bar_found"]:
            ax.axvspan(fr[0]["t"], fr[-1]["t"], color="#999", alpha=0.15)
    ax.invert_yaxis()
    ax.set_xlabel("time (s)"); ax.set_ylabel("pixels (y down)")
    found = sum(s["bar_found"] for s in b["segments"])
    ax.set_title(f"{b['video']['path']}: bar found in {found}/{len(b['segments'])} segments "
                 f"(grey = segment without a bar)")
    ax.grid(alpha=0.3); ax.legend(fontsize=8, ncol=4, loc="upper right")
    fig.tight_layout(); fig.savefig(out, dpi=80)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
