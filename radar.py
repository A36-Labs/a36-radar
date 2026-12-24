"""A36 Radar scheduled entry point. Run from the repository root."""
import fcntl
import json
import os
import subprocess
import time
from pathlib import Path

from discovery import poll
from editorial import CATEGORY_RULES
from publication import deliver, destinations, flag, number, prepare_message, reserve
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
        if source.get("enabled", True) is True:
            yield source


def run():
    dry = flag("DRY_RUN", "true")
    headline_enabled = flag("HEADLINE_LINK_ENABLED")
    routes = destinations(dry)
    batch = number("MAX_POSTS_PER_RUN", 3, 1, 10)
    feed_limit = number("MAX_FEEDS_PER_RUN", 91, 1, 91)
    state = load_state()
    if headline_enabled:
        # Allow one schedule interval of lookback on the first enabled run.
        headline_since = int(time.time()) - 6 * 3600
        state["headline_since"] = headline_since
    else:
        state.pop("headline_since", None)
        headline_since = None
    sources = list(registry())
    candidates = []
    sources.sort(key=lambda s: state["health"].get(s["url"], {}).get("next", 0))
    started = time.monotonic()
    due = sources if feed_limit >= len(sources) else (
        s for s in sources if state["health"].get(s["url"], {}).get("next", 0) <= time.time())
    for index, source in enumerate(due):
        if index >= feed_limit or time.monotonic() - started > 180:
            break
        health = state["health"].setdefault(source["url"], {})
        candidates.extend(poll(source, health, state["hosts"], int(time.time()), force=feed_limit >= len(sources)))
    now = int(time.time())
    ingest(state, candidates, now, sources=sources)
    report_holds(state)
    plan = reserve(state, routes, now, batch, sources=sources, dry=dry, headline_since=headline_since)
    messages = {}
    for story, _ in plan:
        if story["id"] not in messages:
            messages[story["id"]] = prepare_message(
                story, sources, now, check_caption=False, headline_since=headline_since)
    failures = sum(h.get("status") == "failed" for h in state["health"].values())
    print(f"Candidates {len(candidates)}, selected {len(messages)}, unhealthy feeds {failures}")
    if dry:
        return
    save_state(state)
    if plan and os.getenv("GITHUB_ACTIONS") == "true":
        subprocess.run(["bash", ".github/save-state.sh"], check=True)
    if plan:
        deliver(state, plan, routes, messages, save_state, headline_since=headline_since)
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
