"""Generate the README figure from one archived schedule. Uses only Python's stdlib."""

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY = "08-010-outage"
LANES = ("Arm A", "Arm B", "Mill 1", "Mill 2", "Gauge", "Aisle")
INK = "#15363e"


def figure(case, stable):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="426" viewBox="0 0 1100 426" role="img">',
        "<title>Dual-arm schedule after the outage, with machine and time changes minimized</title>",
        '<g font-family="Arial,Helvetica,sans-serif">',
    ]

    def rect(x, y, w, h, color, radius=0):
        parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{color}"/>'
        )

    def label(x, y, s, size=15, color=INK, weight=500, anchor="start"):
        parts.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(s))}</text>'
        )

    row = stable["row"]
    p = case["problem"]
    old = {s["task"]: s for s in case["reference"]}
    fixed = {s["task"] for s in p["frozen"]}
    tasks = {t["id"]: t for t in p["tasks"]}
    outage = p["outages"][0]

    def x(t):
        return 127 + 18.6 * t

    rect(0, 0, 1100, 426, "#f5f9f8", 15)
    rect(0, 0, 1100, 79, "#112f36", 15)
    rect(0, 46, 1100, 33, "#112f36")
    label(30, 31, "DUAL-ARM WORKCELL    /    RECOVERY", 14, "#84eed5", 700)
    label(
        30,
        60,
        f"{outage['machine']} unavailable from {outage['start']} to {outage['end']} s",
        21,
        "#ffffff",
        700,
    )
    label(766, 31, "FINISH", 13, "#a3cece", 700)
    label(766, 60, f"{row['span_s']} s", 24, "white", 700)
    label(905, 31, "TASKS CHANGED", 13, "#a3cece", 700)
    label(905, 60, f"{row['prior_changed']} → {row['changed']}", 24, "white", 700)
    label(30, 110, "Time (s)", 14, "#4e6873")
    for t in range(0, 51, 5):
        label(x(t), 110, t, 14, "#4e6873", 500, "middle")
        rect(x(t), 118, 1, 244, "#d6e4e3")
    rect(x(p["now"]) - 1, 118, 2, 246, "#e27036")
    for i, r in enumerate(LANES):
        y = 124 + 41 * i
        label(30, y + 20, r, 16, INK, 700)
        rect(x(0), y + 34, 930, 1, "#dce8e6")
        if r == outage["machine"]:
            a, b = x(outage["start"]), x(outage["end"])
            rect(a + 1, y, b - a - 2, 28, "#ffdcc9", 4)
            label((a + b) / 2, y + 19, "Outage", 14, "#913a17", 700, "middle")
        for s in stable["plan"]:
            k = s["task"]
            if s["machine"] != r and tasks[k]["zone"] != r:
                continue
            fill, fg = (
                ("#d9e3e7", "#405761")
                if k in fixed
                else (("#b5ebdc", "#035b4d") if s == old[k] else ("#356096", "white"))
            )
            a, b = x(s["start"]), x(s["end"])
            rect(a + 1, y, b - a - 2, 28, fill, 4)
            label((a + b) / 2, y + 19, tasks[k]["job"], 13, fg, 700, "middle")
    for idx, (color, name) in enumerate(
        [
            ("#d9e3e7", "Already started"),
            ("#b5ebdc", "Unchanged"),
            ("#356096", "New start or machine"),
        ]
    ):
        left = 30 + idx * 187
        rect(left, 387, 15, 15, color, 3)
        label(left + 23, 400, name, 14)
    label(1057, 400, f"{KEY}   /   CP-SAT second pass", 14, "#4e6873", 500, "end")
    return "\n".join(parts + ["</g></svg>\n"])


def main():
    results = ROOT / "results"
    case = next(
        c
        for c in json.loads((results / "plans.json").read_text())["cases"]
        if c["id"] == KEY
    )
    stable = json.loads((results / "stability.json").read_text())["cases"][KEY]
    (ROOT / "docs" / "recovery.svg").write_text(figure(case, stable), encoding="utf-8")


if __name__ == "__main__":
    main()
