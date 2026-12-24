"""Direct publisher feeds only. No article downloads or external XML resources."""
import html
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from fnmatch import fnmatchcase
from math import ceil
from urllib.parse import quote

from editorial import evaluate
from transport import checked_url, request, retry_after

AGENT = "A36Radar"


def feed_headers():
    agent = os.getenv("RSS_USER_AGENT") or "A36Radar/3.0 (+https://a36labs.com)"
    if not agent.startswith(AGENT) or not agent.isascii() or not agent.isprintable():
        raise ValueError
    return {"User-Agent": agent}


def clean(value):
    text = html.unescape(value[:4096])
    text = re.sub(r"(?is)<(?:script|style)\b.*?</(?:script|style)>", " ", text)
    text = re.sub(r"<[^>]*>|[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", text)
    return " ".join(text.split())


def timestamp(value):
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        date = parsedate_to_datetime(value)
    if date.tzinfo is None:
        raise ValueError
    return int(date.timestamp())


def parse_feed(data, source, now):
    xml = data.decode("utf-8-sig")
    if "\x00" in xml or re.search(r"<!DOCTYPE|<!ENTITY", xml, re.I) or xml.count("<") > 30000:
        raise ValueError
    if re.search(r"""xmlns(?::[\w.-]+)?\s*=\s*["'][^"']{512}""", xml):
        raise ValueError
    parser = ET.XMLPullParser(events=("start", "end"))
    parser.feed(xml)
    parser.close()
    depth = count = 0
    stories = []
    for event, node in parser.read_events():
        if event == "start":
            depth += 1
            if depth > 40:
                raise ValueError
            node.tag = node.tag.split("}")[-1]
            if depth == 1 and node.tag not in ("rss", "feed", "RDF"):
                raise ValueError
            continue
        depth -= 1
        if node.tag not in ("entry", "item") or count >= 35:
            continue
        count += 1
        try:
            title = clean(node.findtext("title") or "")
            if not 8 <= len(title) <= 220:
                continue
            link = next(item for item in node.findall("link")
                        if item.get("rel", "alternate") == "alternate")
            url = (link.get("href") or link.text or "").strip()
            parts = checked_url(url)
            if re.search(r"(?:^|&)(?:token|key|signature|auth|access_token|api_key)=", parts.query, re.I):
                continue
            host = parts.hostname
            domain = source.get("domain") or checked_url(source["url"]).hostname.removeprefix("www.")
            if host != domain and not host.endswith("." + domain):
                continue
            date = next(node.findtext(tag) for tag in ("published", "pubDate", "date")
                        if node.findtext(tag))
            summary = clean(node.findtext("summary") or node.findtext("description") or "")
            for match in re.finditer(r"[.!?]\s+", summary):
                word = summary[:match.start()].rsplit(" ", 1)[-1].casefold()
                if word not in {"jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs"} and not (len(word) == 1 and word.isalpha()):
                    summary = summary[:match.start() + 1]
                    break
            if len(summary) > 300:
                summary = summary[:297].rsplit(" ", 1)[0] + "…"
            story = evaluate(title, summary, url, timestamp(date), source, now)
            if story:
                stories.append(story)
        except (StopIteration, ValueError, TypeError, OverflowError, OSError):
            continue
    return stories


def robots_groups(lines):
    """Consecutive agent headers share rules. Later groups may repeat an agent."""
    agents, rules = set(), []
    for line in lines:
        line = line.strip()
        if not line:
            if rules:
                yield agents, rules
            agents, rules = set(), []
            continue
        field, separator, value = line.partition(":")
        field, value = field.lower().strip(), value.strip()
        if not separator:
            raise ValueError
        if field == "user-agent":
            if rules:
                yield agents, rules
                agents, rules = set(), []
            if not re.fullmatch(r"\*|[a-zA-Z0-9_-]+", value):
                raise ValueError
            agents.add(value.lower())
        elif field in ("allow", "disallow", "crawl-delay", "request-rate"):
            if not agents:
                raise ValueError
            rules.append((field, value))
        elif field != "sitemap":
            raise ValueError
    if rules:
        yield agents, rules


def robots_path(value):
    """Compare unreserved escapes literally and keep encoded reserved bytes distinct."""
    if re.search(r"%(?![0-9a-fA-F]{2})|[\s\\\x00-\x1f]", value):
        raise ValueError

    def normalize(match):
        char = chr(int(match[1], 16))
        return char if re.fullmatch(r"[A-Za-z0-9._~-]", char) else match[0].upper()

    return re.sub(r"%([0-9a-fA-F]{2})", normalize, quote(value, safe="/?&=:;+,%@!$'()*"))


def robots_access(lines, parts):
    groups = list(robots_groups(lines))
    agent = AGENT.lower()
    if not any(agent in agents for agents, _ in groups):
        agent = "*"
    target = robots_path((parts.path or "/") + ("?" + parts.query if parts.query else ""))
    delay = 0
    best = (-1, False, False)
    for agents, rules in groups:
        if agent not in agents:
            continue
        for field, value in rules:
            if field == "crawl-delay":
                if not re.fullmatch(r"\d{1,9}(?:\.\d{1,6})?", value):
                    raise ValueError
                delay = max(delay, ceil(float(value)))
            elif field == "request-rate":
                rate = re.fullmatch(r"[1-9]\d{0,8}/([1-9]\d{0,8})", value)
                if not rate:
                    raise ValueError
                # One request per window also respects burst limits.
                delay = max(delay, int(rate[1]))
            elif value:
                anchored = value.endswith("$")
                path = value.removesuffix("$")
                if not path.startswith(("/", "*")) or "$" in path:
                    raise ValueError
                path = robots_path(path)
                # Only * is a glob. A query delimiter is a literal question mark.
                pattern = path.replace("?", "[?]") + ("" if anchored else "*")
                if fnmatchcase(target, pattern):
                    # More literal path bytes win. Deny equally specific conflicts.
                    length = len(re.sub(r"%[0-9A-F]{2}", "_", path.replace("*", "")))
                    best = max(best, (length, anchored, field == "disallow"))
    return not best[2], delay


def permission(url, cache, now):
    parts = checked_url(url)
    host = parts.hostname
    policy = cache.setdefault(host, {})
    if policy.get("next", 0) > now:
        return policy["next"]
    refresh = policy.get("expires", 0) <= now
    if refresh:
        status, headers, data = request(f"https://{host}/robots.txt", feed_headers(), limit=128000)
        if status not in (200, 404, 410):
            policy["next"] = now + max(3600, retry_after(headers, now))
            return policy["next"]
        rules = []
        if status == 200:
            try:
                lines = data.decode("utf-8-sig").splitlines()
            except UnicodeDecodeError:
                lines = ["invalid"]
            for line in lines:
                if line.lstrip().startswith("#"):
                    continue
                rule = line.partition("#")[0].strip()
                if rule or (rules and rules[-1]):
                    rules.append(rule)
        policy.update(lines=rules, expires=now + 21600)
    try:
        allowed, delay = robots_access(policy["lines"], parts)
    except ValueError:
        # Avoid retaining unrecognized response bodies in the shared state.
        policy["lines"] = ["user-agent: *", "disallow: /"]
        return policy["expires"]
    if not allowed:
        if refresh and delay:
            policy["next"] = now + delay
        return max(policy["expires"], policy.get("next", 0))
    policy["next"] = now + max(1, delay)
    return policy["next"] if refresh and delay else 0


def poll(source, health, hosts, now, force=False):
    if not force and now < health.get("next", 0):
        return []
    retry = 0
    try:
        url = source["url"]
        wait = permission(url, hosts, now)
        if wait:
            health.update(next=wait, status="deferred")
            return []
        headers = feed_headers()
        for key, field in (("ETag", "If-None-Match"), ("Last-Modified", "If-Modified-Since")):
            if health.get(key):
                headers[field] = health[key]
        status, response, data = request(url, headers)
        retry = retry_after(response, now)
        if status == 429 or retry:
            hosts[checked_url(url).hostname]["next"] = now + max(300, retry)
        if status not in (200, 304):
            raise ValueError
        stories = parse_feed(data, source, now) if status == 200 else []
        if status == 200:
            for key in ("ETag", "Last-Modified"):
                value = response.get(key, "")
                health[key] = value if value.isprintable() and len(value) <= 256 else ""
        previous = health.get("minutes", source["minutes"])
        latest = max((story["published"] for story in stories), default=0)
        active = latest > health.get("latest", 0)
        health["latest"] = max(latest, health.get("latest", 0))
        interval = max(5, previous // 2) if active else min(60, previous * 2)
        health.update(status=status, failures=0, success=now, minutes=interval,
                      next=now + max(interval * 60, retry))
        return stories
    except Exception:
        failures = health.get("failures", 0) + 1
        health.update(status="failed", failures=failures,
                      next=now + max(retry, min(3600, 300 * 2 ** min(4, failures - 1))))
        return []
