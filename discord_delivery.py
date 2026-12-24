"""Discord webhook delivery for prepared Radar messages."""
import html
import json
import os
import re
import time

from transport import checked_url, request, retry_after
from storage import discord_id

WEBHOOK = re.compile(r"https://discord\.com/api/webhooks/([1-9][0-9]{16,19})/[A-Za-z0-9_-]{60,100}")
MESSAGE = re.compile(
    r'<b>([^<>]+)</b>\n\n([^<>]+)\n\n<a href="([^"<>]+)">([^<>]+)</a>([^<>]*)'
)
HEADLINE_MESSAGE = re.compile(
    r"<b>([^<>\n]+)</b>\n\n([^<>\n]+)\n\n([^<>\n]+)\n\n"
    r"(Why it matters: [^<>\n]+)\n\n(Source: [^<>\n]+)\n([^<>\n]+)"
)
DISCORD_MAX_CONTENT = 2000
INERT_CHARACTERS = str.maketrans({"@": "＠", "<": "＜", ">": "＞"})


def webhook():
    url = os.getenv("DISCORD_WEBHOOK_URL", "")
    match = WEBHOOK.fullmatch(url)
    if not match or not discord_id(int(match[1])):
        raise ValueError("Invalid Discord webhook configuration")
    return url, int(match[1])


def markdown(value):
    text = html.unescape(value).translate(INERT_CHARACTERS)
    text = re.sub(r"([\\`*_\[\]{}()|~])", r"\\\1", text)
    text = re.sub(r"(?m)^([ \t]*)([#-])", r"\1\\\2", text)
    return re.sub(r"(?m)^([ \t]*[0-9]+)([.)])", r"\1\\\2", text)


def render(message):
    headline_match = HEADLINE_MESSAGE.fullmatch(message)
    if headline_match:
        headline, category, summary, significance, source, article_url = headline_match.groups()
    else:
        match = MESSAGE.fullmatch(message)
        if match is None:
            raise ValueError("Unsupported prepared message for Discord")
        headline, summary, article_url, source, footer = match.groups()
    article_url = html.unescape(article_url)
    checked_url(article_url)
    if "@" in article_url:
        raise ValueError("Discord article URL contains a mention character")
    if headline_match:
        content = "\n\n".join((f"**{markdown(headline)}**", markdown(category), markdown(summary),
                               markdown(significance), f"{markdown(source)}\n{article_url}"))
    else:
        # Wrap the article and licence links to suppress automatic previews.
        summary = re.sub(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9./-]*)?", r"<\g<0>>", markdown(summary))
        content = (f"**{markdown(headline)}**\n\n{summary}\n\n"
                   f"{markdown(source)}: <{article_url}>{markdown(footer)}")
    if len(content.encode("utf-16-le")) // 2 > DISCORD_MAX_CONTENT:
        raise ValueError("Discord message exceeds 2000 characters")
    return content


def response_id(value):
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{16,19}", value):
        result = int(value)
        if discord_id(result):
            return result
    return None


def send(route, message, *, image_url=None):
    url, webhook_id = webhook()
    if route["webhook_id"] != webhook_id:
        raise ValueError("Reserved Discord webhook changed")
    payload = {"content": render(message), "allowed_mentions": {"parse": []}}
    if image_url is not None:
        payload["embeds"] = [{"image": {"url": image_url}}]
    try:
        status, headers, data = request(url + "?wait=true", payload=payload)
        reply = json.loads(data)
        if not isinstance(reply, dict):
            return "ambiguous", 0
        if status == 200:
            message_id = response_id(reply.get("id"))
            channel_id = response_id(reply.get("channel_id"))
            if (message_id and channel_id and message_id != channel_id
                    and response_id(reply.get("webhook_id")) == webhook_id):
                return "sent", {"message_id": message_id, "channel_id": channel_id}
        elif not {"id", "channel_id", "webhook_id"}.intersection(reply):
            if status == 429:
                delay = reply.get("retry_after")
                if type(delay) in (int, float) and 0 <= delay <= 86400:
                    return "pending", max(60, delay, retry_after(headers, time.time()))
            if (status in (400, 401, 403, 404) and type(reply.get("code")) is int
                    and reply["code"] >= 0 and isinstance(reply.get("message"), str)):
                return "failed", 0
    except Exception:
        pass
    return "ambiguous", 0
