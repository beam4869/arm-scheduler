"""Package precomputed experiments as a standalone HTML replay."""

import json
from pathlib import Path

from .audit import audit


def render(folder, destination, lang="en"):
    folder = Path(folder)
    audit(folder)
    data = json.loads((folder / "plans.json").read_text())
    extra = folder / "stability.json"
    data["stability"] = (
        json.loads(extra.read_text()) if extra.exists() else {"cases": {}}
    )
    assets = Path(__file__).parent / "assets"

    def asset(name):
        return (assets / name).read_text(encoding="utf-8")

    template = asset("replay.html")
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=True).replace(
        "<", r"\u003c"
    )
    html = (
        template.replace("@@CSS@@", asset("style.css"))
        .replace("@@JS@@", asset("replay.js"))
        .replace("@@LANG@@", lang)
        .replace("@@DATA@@", payload)
    )
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    print(f"Offline replay: {target}")
