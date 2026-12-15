"""Deterministic editorial rules and historical fingerprint compatibility."""
import hashlib
import html
import re
from decimal import Decimal
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def terms(value: str) -> set[str]:
    return {item.strip().lower() for item in value.split("|") if item.strip()}


CATEGORY_RULES: dict[str, set[str]] = {
    "AI & Agents": terms(
        "ai|artificial intelligence|generative ai|genai|ai agent|ai agents|agentic ai|"
        "foundation model|large language model|llm|multimodal model|reasoning model|"
        "machine learning|openai|anthropic|gemini|deepmind|mistral|hugging face|"
        "computer vision|inference|model training|ai safety"
    ),
    "Startups & Funding": terms(
        "startup|startups|seed round|pre-seed|series a|series b|series c|series d|"
        "funding round|fundraise|fundraising|raises|raised|valuation|venture-backed|"
        "unicorn|bootstrapped|scaleup|scale-up"
    ),
    "VC & Accelerators": terms(
        "venture capital|vc firm|venture fund|new fund|fund close|investment fund|"
        "accelerator|incubator|demo day|startup batch|cohort|startup school|"
        "y combinator|a16z|andreessen horowitz|sequoia|accel|techstars|antler|"
        "500 global|founders fund|general catalyst|lightspeed|index ventures"
    ),
    "Open Source & DevTools": terms(
        "open source|open-source|github|gitlab|developer tools|devtools|developer platform|"
        "software development kit|sdk|api platform|database|programming language|"
        "framework|compiler|code editor|ide|observability|devops|developer experience|"
        "package manager|container platform|kubernetes"
    ),
    "Web3 & Digital Assets": terms(
        "bitcoin|ethereum|crypto|cryptocurrency|blockchain|web3|stablecoin|tokenization|"
        "defi|layer 2|layer-2|mainnet|protocol|wallet|digital assets|crypto exchange|"
        "staking|rollup|real-world assets|rwa|onchain|on-chain|solana|zk proof|"
        "zero-knowledge|smart contract"
    ),
    "Cybersecurity & Cloud": terms(
        "cybersecurity|cyber security|ransomware|malware|data breach|security breach|"
        "zero-day|vulnerability|exploit|phishing|cloud security|identity security|"
        "threat intelligence|ddos|supply chain attack|passwordless|cloud infrastructure|"
        "data center|edge computing"
    ),
    "Frontier Tech": terms(
        "robotics|robot|humanoid|semiconductor|chipmaker|chips|gpu|quantum computing|"
        "space tech|spacetech|satellite|rocket|biotech|synthetic biology|healthtech|"
        "climate tech|climatetech|cleantech|deep tech|deeptech|defense tech|"
        "autonomous vehicle|electric vehicle|battery technology|fusion energy"
    ),
    "Fintech & Payments": terms(
        "fintech|payments|payment network|neobank|digital bank|banking platform|"
        "cross-border payments|remittance|embedded finance|buy now pay later|bnpl|"
        "insurtech|wealthtech|open banking|financial infrastructure"
    ),
    "Markets, IPOs & M&A": terms(
        "ipo|initial public offering|ipo filing|files for ipo|public listing|market debut|"
        "acquisition|acquires|acquired|merger|merges|takeover|buyout|bankruptcy|"
        "earnings|revenue|guidance|public markets|shares|stock exchange|spin-off|spinoff|"
        "invests|investment|interest rates|central bank|strategic investment"
    ),
    "Policy & Regulation": terms(
        "regulation|regulator|policy|law|legislation|enforcement|approval|approved|"
        "antitrust|competition authority|compliance|sec|ftc|eu commission|"
        "data protection|privacy law|executive order|licensing regime|sanctions"
    ),
    "Builder Ecosystem": terms(
        "hackathon|developer grant|grants program|builder program|developer program|"
        "fellowship|community program|open source grant|ecosystem fund|developer conference|"
        "startup competition|founder program|campus program|developer community"
    ),
}

EVENT_KEYWORDS = terms(
    "launch|launches|launched|release|releases|released|announce|announces|announced|"
    "unveil|unveils|unveiled|introduce|introduces|introduced|raises|raised|funding|"
    "invests|invested|investment|acquire|acquires|acquired|acquisition|merge|merger|"
    "partner|partners|partnership|open sources|open-sources|files for|filing|approves|"
    "approved|rejects|rejected|sues|lawsuit|settles|settlement|bans|banned|regulation|"
    "breach|breached|attack|attacked|patch|patched|vulnerability|shutdown|shuts down|"
    "expands|expanded|appoints|appointed|wins|awarded|secures|secured|debuts|debut|"
    "surpasses|cuts|layoffs|bankruptcy|breakthrough|demonstrates|deploys|deployed"
)

HIGH_SIGNAL_KEYWORDS = terms(
    "series a|series b|series c|series d|valuation|acquisition|merger|ipo|ipo filing|"
    "public listing|bankruptcy|new fund|fund close|foundation model|reasoning model|"
    "open source|open-source|zero-day|data breach|ransomware|antitrust|regulatory approval|"
    "stablecoin|tokenization|mainnet|developer platform|breakthrough|strategic partnership"
)

URGENT_KEYWORDS = terms(
    "breaking|acquisition|acquires|merger|files for bankruptcy|bankruptcy|shutdown|"
    "shuts down|data breach|security breach|cyberattack|ransomware|zero-day|"
    "regulator approves|sec approves|sec sues|antitrust lawsuit|ban|banned|"
    "ipo filing|files for ipo|emergency patch|critical vulnerability|major outage|"
    "launches new model|releases new model|open sources model"
)

BLOCKED_KEYWORDS = terms(
    "keyboard|gaming mouse|headphones|earbuds|smartwatch|phone case|product review|"
    "buying guide|discount|coupon|deal of the day|best price|celebrity|movie review|"
    "tv show|trailer|video game review|gaming review|price prediction|could reach|"
    "next 100x|moonshot|presale|airdrop guide|buy now|sponsored|partner content|"
    "stock picks|stocks to buy|analyst picks|daily price|price target|technical analysis|"
    "top gainers|top losers|market live|live updates|should you buy|buy sell or hold|"
    "opinion:|op-ed|podcast transcript|weekly roundup|newsletter roundup|horoscope|"
    "deal alert|shopping guide"
)

STOP_WORDS = terms(
    "a|an|and|are|as|at|be|been|by|for|from|has|have|in|is|it|its|of|on|or|"
    "that|the|this|to|with|will|after|into|over|new|says|said"
)


def normalize_title(value: str) -> str:
    value = re.sub(r"[^a-z0-9\s]", " ", html.unescape(value).lower())
    return " ".join(value.split())


@lru_cache(maxsize=1024)
def title_tokens(value: str) -> set[str]:
    return {
        token
        for token in normalize_title(value).split()
        if len(token) > 2 and token not in STOP_WORDS
    }


def titles_are_similar(first: str, second: str, threshold: float = 0.56) -> bool:
    first_tokens = title_tokens(first)
    second_tokens = title_tokens(second)
    if not first_tokens or not second_tokens:
        return False

    intersection = len(first_tokens & second_tokens)
    union = len(first_tokens | second_tokens)
    containment = intersection / max(1, min(len(first_tokens), len(second_tokens)))
    jaccard = intersection / max(1, union)
    return jaccard >= threshold or containment >= 0.72


def canonicalize_url(value: str) -> str:
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return value.strip()

    blocked_parameters = {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "gclid",
        "fbclid",
        "ref",
        "source",
    }
    query = urlencode(
        [(key, val) for key, val in parse_qsl(parts.query) if key.lower() not in blocked_parameters]
    )
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), query, ""))


def stable_article_id(title: str, link: str) -> str:
    title_key = " ".join(sorted(title_tokens(title)))
    raw = f"{title_key}|{canonicalize_url(link)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def has_keyword(text: str, keyword: str) -> bool:
    if len(keyword) <= 4 and keyword.isalnum():
        return re.search(rf"\b{re.escape(keyword)}\b", text) is not None
    return keyword in text


def contains_any(text: str, keywords: set[str]) -> bool:
    return any(has_keyword(text, keyword) for keyword in keywords)


def keyword_score(title: str, summary: str, keywords: set[str]) -> int:
    title_lower = title.lower()
    summary_lower = summary.lower()
    score = 0
    for keyword in keywords:
        if has_keyword(title_lower, keyword):
            score += 5
        elif has_keyword(summary_lower, keyword):
            score += 2
    return score


def classify_article(title: str, summary: str, hint: str) -> tuple[str, dict[str, int]]:
    scores: dict[str, int] = {}
    for category, keywords in CATEGORY_RULES.items():
        scores[category] = keyword_score(title, summary, keywords)
        if category == hint:
            scores[category] += 5

    # Specific categories should win over generic funding language when both are
    # present, while funding remains visible for stories led by the financing event.
    title_lower = title.lower()
    if contains_any(title_lower, terms("raises|raised|funding|series a|series b|series c|seed round")):
        scores["Startups & Funding"] += 8
    if contains_any(title_lower, terms("ipo|acquires|acquisition|merger|bankruptcy")):
        scores["Markets, IPOs & M&A"] += 8
    if contains_any(title_lower, terms("regulator|regulation|sec|antitrust|ban|approval")):
        scores["Policy & Regulation"] += 7

    if NON_VENTURE.search(title + " " + summary) or (
            re.search(r"\b(?:raises|raised|fundrais\w*)\b", title, re.I)
            and not re.search(rf"\b{FINANCE}\b", title + " " + summary, re.I)):
        scores["Startups & Funding"] = 0
    category = max(scores, key=scores.get)
    return category, scores


MAX_AGE = 14 * 3600
TRACKING = {"mc_cid", "mc_eid", "msclkid", "igshid", "dclid", "ref_src"}


def url_key(url):
    parts = urlsplit(canonicalize_url(url))
    params = sorted((k, v) for k, v in parse_qsl(parts.query)
                    if not k.lower().startswith("utm_") and k.lower() not in TRACKING)
    return parts._replace(query=urlencode(params)).geturl()


SUBJECT = r"[A-Z][\w.&'-]*(?: [A-Z][\w.&'-]*){0,5}"
DEAL = re.compile(
    rf"^(?P<company>{SUBJECT}) (?:raises|raised|secures|secured|closes|closed) "
    r"(?P<amount>(?:US\$|USD|EUR|GBP|[$€£])\s?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
    r"(?:\s?(?:million|billion|thousand|[MBKmbk]))?\b(?![.,]\d))?"
)
STAGE = r"(?:series [a-z]\d?|(?:pre-)?seed(?: round)?)"
FINANCE = rf"(?:{STAGE}|round|funding|financing|venture capital|equity investment)"
NON_VENTURE = re.compile(
    r"\b(?:charit\w*|donat\w*|non-?profit|crowdfund\w*|fundraiser\w*|philanthrop\w*|"
    r"relief|scholarships?|campaigns?|election|political|grants?|contracts?|sales|revenue|"
    r"debt|loans?|bonds?|disaster|aid|gofundme|sponsorships?|pledges?)\b", re.I
)
LEAD = re.compile(
    rf"(?i:\b{FINANCE}\b,? (?:was |is )?led by )({SUBJECT}(?: and {SUBJECT})?)(?=[.,;]|$)"
)


def amount_value(amount):
    """Nominal units only. Currency comparison is a separate decision."""
    text = amount.lower().replace(",", "")
    number = Decimal(re.search(r"\d+(?:\.\d+)?", text)[0])
    for suffix, power in ((("billion", "b"), 9), (("million", "m"), 6), (("thousand", "k"), 3)):
        if text.endswith(suffix):
            return number.scaleb(power)
    return number


def funding(title, summary):
    text = re.sub(r"^(?:Correction|Updated?|Developing):\s*", "", title, flags=re.I)
    fields = dict(company=None, amount=None, currency=None, stage=None, investors=None)
    deal = DEAL.match(text)
    if not deal:
        subject = re.match(rf"^({SUBJECT}) (?:launches|acquires|releases|announces|invests in) ", text)
        if subject:
            fields["company"] = subject[1]
        return fields
    if (NON_VENTURE.search(text + " " + summary)
            or re.search(r"\b(?:rumor|reportedly|may|could|plans|valuation)\b|\?", text, re.I)):
        return fields
    details = text[deal.end():] + "."
    if not re.search(r"\b(?:previous|earlier|prior|last|formerly|not|rumored)\b", summary, re.I):
        details += " " + summary
    if not re.search(rf"\b{FINANCE}\b", details, re.I):
        return fields
    amount = deal["amount"]
    currency = next((code for symbol, code in (("€", "EUR"), ("£", "GBP"), ("US$", "USD"),
                                               ("USD", "USD"), ("EUR", "EUR"), ("GBP", "GBP"))
                     if amount and amount.startswith(symbol)), None)
    fields.update(company=deal["company"], amount=amount, currency=currency)
    stage = re.search(rf"\b{STAGE}\b", details, re.I)
    if stage:
        fields["stage"] = stage[0]
    lead = LEAD.search(details)
    if lead and not re.search(r"\b(?:C[A-Z]O|founder|president|director|chair\w*|chief|executive)\b",
                              lead[1], re.I):
        fields["investors"] = lead[1].rstrip(".").split(" and ")
    return fields


def freshness(published, now):
    age = now - published
    if -300 <= age <= MAX_AGE:
        return 20 - int(max(0, age) * 20 / MAX_AGE)
    return None


def approved(story, sources):
    """Publication requires current registry permission, never stored flags."""
    for source in sources:
        if (source.get("enabled", True) is True and source.get("verified") is True
                and source.get("publication_approved") is True
                and (source["name"], source["url"]) == (story["source"], story["feed"])):
            domain = source.get("domain") or urlsplit(source["url"]).hostname.removeprefix("www.")
            host = urlsplit(story["url"]).hostname
            return host == domain or host.endswith("." + domain)
    return False


def editorial_score(story, now):
    fresh = freshness(story["published"], now)
    return 0 if fresh is None else story["importance"] + fresh


def evaluate(title, summary, url, published, source, now):
    fresh = freshness(published, now)
    text = (title + " " + summary).lower()
    if (fresh is None or contains_any(text, BLOCKED_KEYWORDS)
            or re.search(r"ignore (?:all |the )?(?:previous|prior)|system prompt|"
                         r"guaranteed returns|sell now|click here|!!|https?://|"
                         r"last year|throwback|year in review", text)):
        return
    category, scores = classify_article(title, summary, source["hint"])
    if max(scores.values()) < 7 or not contains_any(text, EVENT_KEYWORDS | HIGH_SIGNAL_KEYWORDS):
        return
    facts = funding(title, summary)
    major = contains_any(title.lower(), URGENT_KEYWORDS - {"breaking"})
    if facts["amount"]:
        major = major or amount_value(facts["amount"]) >= 100_000_000
    importance = (source["priority"] * 3 + min(15, max(scores.values())) +
                  (10 if source["trust"] == "primary" else 0) + (35 if major else 0))
    update = re.search(r"\b(correction|corrected|updated?|developing|extends|extension)\b", title, re.I)
    if importance + fresh < 34:
        return
    key = hashlib.sha256(f"{title.casefold()}|{url_key(url)}".encode()).hexdigest()
    return dict(version=1, id=key, legacy_id=stable_article_id(title, url), headline=title, summary=summary,
                url=url_key(url), source=source["name"], feed=source["url"], trust=source["trust"],
                published=published, discovered=now, category=category, importance=importance,
                verification="single-source", related=[], update=update[0].lower() if update else None,
                delivery={}, **facts)


def relation(a, b):
    exact = (a["url"] == b["url"] or a["url"] in b.get("aliases", [])
             or a["headline"].casefold() == b["headline"].casefold())
    financing = all(s["company"] and (s["amount"] or s["stage"]) for s in (a, b))
    if financing:
        if a["company"].casefold() != b["company"].casefold():
            return "duplicate" if exact else None
        stages = {(s["stage"] or "").lower().removesuffix(" round") for s in (a, b)}
        if "" not in stages and len(stages) > 1:
            corrected = any(s["update"] in ("correction", "corrected") for s in (a, b))
            return "related" if corrected and exact else None
    elif not exact and not titles_are_similar(a["headline"], b["headline"]):
        return
    if a["headline"] != b["headline"] and a["update"] != b["update"]:
        return "related"
    if financing and not exact and not a["stage"] and not b["stage"]:
        if abs(a["published"] - b["published"]) > 86400:
            return None
    if financing and a["amount"] and b["amount"]:
        if a["currency"] != b["currency"] or amount_value(a["amount"]) != amount_value(b["amount"]):
            return "related"
    return "duplicate"


def build_message(story, summary=None):
    escape = html.escape
    lines = [f'<b>{escape(story["headline"])}</b>', escape(story["category"])]
    context = story["summary"] if summary is None else summary
    if context and context.casefold() != story["headline"].casefold():
        lines.append(escape(context))
    if story["stage"] and story["stage"] not in context + story["headline"]:
        lines.append(escape(story["stage"]))
    if story["investors"] and not all(i in context + story["headline"] for i in story["investors"]):
        lines.append("Led by " + escape(" and ".join(story["investors"])))
    lines.append(f'<a href="{escape(story["url"])}">{escape(story["source"])}</a>')
    status = story["verification"]
    if status not in ("single-source", "multiple reports, independence unknown"):
        status = "verification unknown"
    lines[-1] += " · " + status
    return "\n\n".join(lines)
