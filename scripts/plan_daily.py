"""Choose one update, a Pages repair, or no work for a daily trigger."""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo


BASE = "https://chenchenzong.github.io/ai-daily-papers/data/feed.json"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def live_matches(feed: dict) -> bool:
    request = urllib.request.Request(
        f"{BASE}?check={int(datetime.now().timestamp())}", headers={"Cache-Control": "no-cache"}
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            return json.load(response) == feed
    except (OSError, ValueError) as exc:
        print(f"Cannot verify live feed ({type(exc).__name__}). Redeploy existing data.")
        return False


def decide(event: str, now: datetime, root: Path, matches: Callable[[dict], bool] = live_matches) -> str:
    if event == "workflow_dispatch":
        return "update"
    local = now.astimezone(SHANGHAI)
    # A very late check from yesterday must not start a new edition before 08:00.
    if local.hour < 8:
        return "deploy" if event == "push" else "skip"
    today = local.date().isoformat()
    feed = json.loads((root / "feed.json").read_text(encoding="utf-8"))
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    if (feed["edition"]["date"] != today or status.get("editionDate") != today
            or status.get("status") != "ok"):
        return "update"
    # Empty editions and partial AI coverage still count as completed searches.
    # A failed deployment is repaired from the committed files without another inference.
    if event == "push" or not matches(feed):
        return "deploy"
    return "skip"


if __name__ == "__main__":
    now = datetime.now(SHANGHAI)
    plan = decide(os.environ["GITHUB_EVENT_NAME"], now, Path("public/data"))
    print(f"Beijing {now.isoformat(timespec='minutes')} · daily action: {plan}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"action={plan}", file=output)
