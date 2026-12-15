"""A36 Radar scheduled entry point. Run from the repository root."""
import fcntl
import json
import os
import subprocess
import time
from pathlib import Path

from discovery import poll
from editorial import CATEGORY_RULES, build_message
from publication import Editor, deliver, destinations, flag, number, reserve
from storage import load_state, save_state, ingest, report_holds
from transport import checked_url


def registry():
    sources = json.loads(Path("sources.json").read_text())
    seen = set()
    for source in sources:
        url = source["url"]
        host = checked_url(url).hostname
        domain = source.get("domain", host)
        if (url in seen or not (host == domain or host.endswith("." + domain))
                or source["trust"] not in ("primary", "journalism")
                or source["hint"] not in CATEGORY_RULES
                or not 1 <= source["priority"] <= 10 or not 5 <= source["minutes"] <= 60):
            raise ValueError
        seen.add(url)
        if source.get("enabled", True):
            yield source


def run():
    dry = flag("DRY_RUN", "true")
    routes = destinations(dry)
    batch = number("MAX_POSTS_PER_RUN", 3, 1, 10)
    threshold = number("CHANNEL_THRESHOLD", 65, 1, 100)
    state = load_state()
    sources = list(registry())
    candidates = []
    sources.sort(key=lambda s: state["health"].get(s["url"], {}).get("next", 0))
    started = time.monotonic()
    for source in sources:
        if time.monotonic() - started > 420:
            break
        health = state["health"].setdefault(source["url"], {})
        candidates.extend(poll(source, health, state["hosts"], int(time.time())))
    now = int(time.time())
    ingest(state, candidates, now, sources=sources)
    report_holds(state)
    plan = reserve(state, routes, now, batch, threshold, sources=sources, dry=dry)
    editor = Editor()
    messages = {}
    for story, _ in plan:
        if story["id"] in messages:
            continue
        eligible = any(s["url"] == story["feed"] and s["name"] == story["source"] and s["verified"] is True
                       and s.get("public_editorial") is True for s in sources)
        excerpt = story["summary"] if dry else editor.edit(story, eligible)
        messages[story["id"]] = build_message(story, excerpt)
    failures = sum(h.get("status") == "failed" for h in state["health"].values())
    print(f"Candidates {len(candidates)}, selected {len(messages)}, unhealthy feeds {failures}")
    if dry:
        return
    save_state(state)
    if plan and os.getenv("GITHUB_ACTIONS") == "true":
        subprocess.run(["bash", ".github/save-state.sh"], check=True)
    if plan:
        deliver(state, plan, routes, messages, save_state)
        report_holds(state)
    if any(s["delivery"][d] in ("ambiguous", "failed") for s, d in plan):
        raise RuntimeError


if __name__ == "__main__":
    try:
        with open(__file__, "rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run()
    except Exception:
        raise SystemExit("Radar stopped. Check configuration, state and delivery holds.") from None
