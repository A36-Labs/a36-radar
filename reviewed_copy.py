"""Publisher-specific policy for manually reviewed original Radar copy."""
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

from transport import checked_url

TYPE = "reviewed-copy"
ARTICLE_MARKER = " | Credit: "
FED_FEED = "https://www.federalreserve.gov/feeds/press_all.xml"
FED_RATE_URL = re.compile(
    r"https://www\.federalreserve\.gov/newsevents/pressreleases/monetary\d{8}a\.htm")
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
CC_BY_SA = "https://creativecommons.org/licenses/by-sa/4.0/"
OGL = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"


@dataclass(frozen=True)
class Terms:
    rights: str
    publisher: str
    label: str
    licence_url: str | None = None

    @property
    def notice(self):
        return f"{self.label} ({self.licence_url})" if self.licence_url else self.label


# FEEDS.md defines the narrow scope each rights value attests to. Rust Blog
# remains held because required MIT notices are not represented by this format.
POLICIES = {
    ("Open Knowledge Foundation", "https://blog.okfn.org/feed/"):
        Terms("cc-by-4.0", "Open Knowledge Foundation", "CC BY 4.0", CC_BY),
    ("Wikimedia Diff", "https://diff.wikimedia.org/feed/"):
        Terms("cc-by-sa-4.0", "Diff", "CC BY-SA 4.0 (source and Radar adaptation)", CC_BY_SA),
    ("NCSC UK", "https://www.ncsc.gov.uk/api/1/services/v1/all-rss-feed.xml"):
        Terms("crown-ogl-3.0", "UK NCSC", "Open Government Licence v3.0", OGL),
    ("NASA News", "https://www.nasa.gov/news-release/feed/"):
        Terms("nasa-original-factual-news", "NASA", "NASA original factual news"),
    ("ECB", "https://www.ecb.europa.eu/rss/press.html"):
        Terms("ecb-unsigned-institutional-release", "ECB", "ECB unsigned institutional release"),
    ("Federal Reserve", FED_FEED):
        Terms("board-original-public-domain", "Board of Governors of the Federal Reserve System",
              "Board-original public domain"),
    ("Stack Overflow Blog", "https://stackoverflow.blog/feed/"):
        Terms("cc-by-sa-4.0", "Stack Overflow", "CC BY-SA 4.0 (source and Radar adaptation)", CC_BY_SA),
    ("Go Blog", "https://go.dev/blog/feed.atom"):
        Terms("cc-by-4.0", "Go team", "CC BY 4.0", CC_BY),
    ("European Digital Rights", "https://edri.org/feed/"):
        Terms("cc-by-4.0", "EDRi", "CC BY 4.0", CC_BY),
    ("Bitcoin Optech", "https://bitcoinops.org/feed.xml"):
        Terms("optech-original-newsletter-public-domain", "Bitcoin Optech", "Optech-original public domain"),
}
COPY_FIELDS = {"author", "publisher", "original_headline", "original_summary", "change_notice"}
IMAGE_FIELDS = {"image_url", "image_credit"}
IMAGE_SECRET_PARAM = re.compile(r"auth|token|key|signatur|credential|password|secret|(?:^|[._-])sig(?:$|[._-])", re.I)
UNSAFE_TEXT = re.compile(
    r"[<>@|]|&(?:#[\w]+|[a-z]+);|//|\b(?:https?|ftp|file|mailto|tel|data|javascript):"
    r"|[\w-]+(?:\.[\w-]+)*\.[a-z]{2,63}\b"
    r"|\+?\d[\d ()-]{8,}\d|\bbearer\s+\S+"
    r"|\b(?:api[_-]?key|token|chat_id|message_thread_id|password)\s*[:=]", re.I
)


def policy_for(source):
    return POLICIES.get((source["name"], source["url"]))


def plain(value, maximum):
    return (isinstance(value, str) and 0 < len(value) <= maximum
            and value.strip() == value and value.isprintable()
            and UNSAFE_TEXT.search(value) is None)


def attribution(record, terms):
    return (f'{record["original_summary"]}{ARTICLE_MARKER}{record["author"]}; {terms.publisher}'
            f' | Changes: {record["change_notice"]} | Rights: {terms.notice}')


def canonical_article(url, source):
    parts = checked_url(url)
    feed = checked_url(source["url"])
    domain = source.get("domain", feed.hostname.removeprefix("www."))
    host = parts.hostname
    path = unquote(parts.path, errors="strict")
    if (not isinstance(domain, str) or "." not in domain
            or not (feed.hostname == domain or feed.hostname.endswith("." + domain))
            or not (host == domain or host.endswith("." + domain))
            or not path.strip("/") or "?" in url or "#" in url or not path.isprintable()
            or re.search(r"[\\?#%@\s]|(?:^|/)\.{1,2}(?:/|$)|\b(?:token|auth|key)=", path, re.I)
            or re.search(r"\.(?:avif|gif|jpe?g|png|svg|webp|mp[34]|wav|pdf|zip)/?$", path, re.I)
            or (host, path.rstrip("/")) == (feed.hostname, unquote(feed.path).rstrip("/"))):
        return False
    if source["name"] == "Federal Reserve":
        # Rate decisions retain the numeric template and its specific checks.
        return not re.fullmatch(r"/newsevents/pressreleases/monetary\d{8}a\.htm", path, re.I)
    if source["name"] == "Bitcoin Optech":
        return path.startswith("/en/newsletters/")
    if source["name"] == "ECB":
        return path.startswith("/press/pr/date/")
    return True


def valid_image(record, source):
    if not IMAGE_FIELDS.intersection(record):
        return True
    url, credit = record.get("image_url"), record.get("image_credit")
    if not isinstance(url, str) or len(url) > 500 or "#" in url or not plain(credit, 80):
        return False
    try:
        parts = checked_url(url)
        feed_host = urlsplit(source["url"]).hostname
        domain = source.get("domain", feed_host.removeprefix("www."))
        path = unquote(parts.path, errors="strict")
        if (not (parts.hostname == domain or parts.hostname.endswith("." + domain))
                or not path.isprintable() or re.search(r"[\\?#%]", path)
                or not path.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
            return False
        # Treat both common parameter delimiters as separators and inspect decoded names.
        pairs = parse_qsl(parts.query.replace(";", "&"), keep_blank_values=True, errors="strict")
        if any(not re.fullmatch(r"[a-zA-Z0-9_.-]+", name) or IMAGE_SECRET_PARAM.search(name)
               for name, _ in pairs):
            return False
        # NCSC Crown review cannot clear the excluded Getty image.
        return source["name"] != "NCSC UK" or "getty" not in (unquote(url) + credit).casefold()
    except (ValueError, TypeError):
        return False


def valid_reviewed_copy(record, source):
    terms = policy_for(source)
    if (terms is None or record["rights"] != terms.rights or record.get("publisher") != terms.publisher
            or record.get("licence_url") != terms.licence_url
            or not plain(record.get("original_headline"), 220)
            or not plain(record.get("original_summary"), 240)
            or not plain(record.get("author"), 80) or ";" in record["author"]
            or not plain(record.get("change_notice"), 100)
            or len(attribution(record, terms)) > 320):
        return False
    if source["name"] == "ECB" and record["author"] != terms.publisher:
        return False
    return canonical_article(record["canonical_url"], source) and valid_image(record, source)


def valid_attribution(summary, terms, source):
    if terms is None:
        return False
    parts = summary.split(" | ")
    if len(parts) != 4:
        return False
    original, credit, changes, rights = parts
    suffix = "; " + terms.publisher
    author = credit[len("Credit: "):-len(suffix)]
    return (plain(original, 240) and credit.startswith("Credit: ") and credit.endswith(suffix)
            and plain(author, 80) and ";" not in author
            and (source != "ECB" or author == terms.publisher)
            and changes.startswith("Changes: ") and plain(changes[len("Changes: "):], 100)
            and rights == "Rights: " + terms.notice)
