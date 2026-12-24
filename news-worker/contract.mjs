// Wire protocol 1. Only flat, fixed ASCII object keys are legal. Values retain
// their exact Unicode code points. Never use locale collation or URL rewriting.
export const MAX_BYTES = 524288;
export const encoder = new TextEncoder();
const categories = new Set([
  "AI & Agents", "Startups & Funding", "VC & Accelerators", "Open Source & DevTools",
  "Web3 & Digital Assets", "Cybersecurity & Cloud", "Frontier Tech", "Fintech & Payments",
  "Markets, IPOs & M&A", "Policy & Regulation", "Builder Ecosystem",
]);
const updates = new Set([null, "correction", "corrected", "update", "updated", "developing", "extends", "extension"]);
const envelope = ["protocol", "complete", "generated_at", "count", "records", "sha256"].sort();
const fields = [
  "id", "version", "headline", "summary", "category", "source", "url", "published",
  "discovered", "expires_at", "company", "amount", "currency", "stage", "investors",
  "related", "importance", "verification", "independently_verified", "update",
  "correction", "approved", "publication_eligible", "stale",
].sort();

function check(valid) {
  if (!valid) throw new Error("Invalid contract");
}

function exactFields(value, names) {
  // Keys are fixed ASCII and never integer indices. JSON.parse preserves their
  // insertion order, so require canonical order once before native stringify.
  check(value && typeof value === "object" && !Array.isArray(value));
  const keys = Object.keys(value);
  check(keys.length === names.length);
  for (let i = 0; i < keys.length; i++) check(keys[i] === names[i]);
}

function integer(value, min = 1, max = Number.MAX_SAFE_INTEGER) {
  check(Number.isSafeInteger(value) && value >= min && value <= max);
}

const hexPairs = Array.from({length:256}, (_, n) => n.toString(16).padStart(2, "0"));

export function hex(bytes) {
  let result = "";
  for (const n of new Uint8Array(bytes)) result += hexPairs[n];
  return result;
}

export async function hash(bytes) {
  return hex(await crypto.subtle.digest("SHA-256", bytes));
}

export function canonical(value) {
  return JSON.stringify(value, (_, v) => {
    if (!v || typeof v !== "object" || Array.isArray(v)) return v;
    return Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]]));
  });
}

function compare(a, b) {
  // Python sorts strings by Unicode scalar, JS by UTF-16 code unit.
  const x = Array.from(a), y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d) return d;
  }
  return x.length - y.length;
}

function fits(s, max) {
  // UTF-16 length is an upper bound on the number of Unicode code points.
  return typeof s === "string" && (s.length <= max ||
    (s.length <= 2 * max && Array.from(s).length <= max));
}

function printable(s) {
  check(!/[\p{C}\p{Z}]/u.test(s.replaceAll(" ", "")));
}

function text(s, max, packages = false, empty = false) {
  check(fits(s, max) && (empty || s.trim().length));
  printable(s);
  const scoped = /(?<!\S)@[a-z][a-z0-9-]{0,31}\/[a-z][a-z0-9-]{0,63}(?=[.,!?]?(?:\s|$))/g;
  if (s.includes("@")) check(packages && !s.replace(scoped, "").includes("@"));
  // Python re.I includes dotted/dotless I. Its word boundaries use Unicode.
  const folded = s.replace(/[İı]/g, "i");
  check(!/https?:\/\/|(?:bot)?\p{Nd}{6,}:[\p{L}\p{N}_-]{25,}|(?<![\p{L}\p{N}_])bearer\s+\S+|(?<![\p{L}\p{N}_])(?:api[_-]?key|token|chat_id|message_thread_id|password)\s*[:=]/iu.test(folded));
}

// Keep these rendered notices aligned with reviewed_copy.py. The signed
// producer validates the underlying source pair and review record.
const ccBy = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)";
const ccBySa = "CC BY-SA 4.0 (source and Radar adaptation) (https://creativecommons.org/licenses/by-sa/4.0/)";
const reviewedTerms = new Map([
  ["Open Knowledge Foundation", ["Open Knowledge Foundation", ccBy]],
  ["Wikimedia Diff", ["Diff", ccBySa]],
  ["NCSC UK", ["UK NCSC", "Open Government Licence v3.0 (https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)"]],
  ["NASA News", ["NASA", "NASA original factual news"]],
  ["ECB", ["ECB", "ECB unsigned institutional release"]],
  ["Federal Reserve", ["Board of Governors of the Federal Reserve System", "Board-original public domain"]],
  ["Stack Overflow Blog", ["Stack Overflow", ccBySa]],
  ["Go Blog", ["Go team", ccBy]],
  ["European Digital Rights", ["EDRi", ccBy]],
  ["Bitcoin Optech", ["Bitcoin Optech", "Optech-original public domain"]],
]);

function originalText(value, max) {
  text(value, max);
  check(value.trim() === value && !/[<>|]|&(?:#[\w]+|[a-z]+);|\/\/|\b(?:https?|ftp|file|mailto|tel|data|javascript):|[\p{L}\p{N}_-]+(?:\.[\p{L}\p{N}_-]+)*\.[a-z]{2,63}\b|\+?\p{Nd}[\p{Nd} ()-]{8,}\p{Nd}/iu.test(value));
}

export function reviewedSummary(source, summary) {
  if (typeof summary !== "string" || !summary.includes(" | Credit: ")) return false;
  const terms = reviewedTerms.get(source);
  const parts = summary.split(" | ");
  check(terms && fits(summary, 320) && parts.length === 4);
  const [publisher, notice] = terms;
  const [original, credit, changes, rights] = parts;
  const suffix = "; " + publisher;
  check(credit.startsWith("Credit: ") && credit.endsWith(suffix)
    && changes.startsWith("Changes: ") && rights === "Rights: " + notice);
  const author = credit.slice("Credit: ".length, -suffix.length);
  check(!author.includes(";") && (source !== "ECB" || author === publisher));
  originalText(author, 80);
  originalText(original, 240);
  originalText(changes.slice("Changes: ".length), 100);
  return true;
}

// Validate the original authority and path before any WHATWG normalization.
function address(value, feed = false) {
  check(fits(value, 1500)
    && !/[\s\x00-\x1f\x7f\\<>"\u202e]/u.test(value));
  const match = /^https:\/\/((?:[a-z0-9-]+\.)+[a-z]{2,63})(\/[^?#]*)?$/i.exec(value);
  check(match && value.startsWith("https://"));
  const host = match[1].toLowerCase();
  check(!/\.(local|internal|localhost|home\.arpa)$/.test(host));
  const rawPath = match[2] || "";
  const path = rawPath.includes("%") ? decodeURIComponent(rawPath) : rawPath;
  printable(path);
  check(!/[\\?#%@\s]|(?:^|\/)\.{1,2}(?:\/|$)/u.test(path));
  if (path.includes("=")) check(!/(?<![\p{L}\p{N}_])(?:token|auth|key)=/iu.test(path));
  const trimmed = path.replace(/\/+$/, "");
  check(feed || trimmed);
  return [host, trimmed];
}

const within = (host, domain) => host === domain || host.endsWith("." + domain);

export function publisherPolicy(sources) {
  check(Array.isArray(sources) && sources.length > 0 && sources.length <= 128);
  const feeds = new Set(), names = new Set(), publishers = new Map(), headlinePublishers = new Map();
  for (const s of sources) {
    text(s.name, 100);
    // Match Python's feed identity for the reviewed Blogger RSS selector.
    // No other query or public article URL receives this exception.
    const feed = s.url === "https://opensource.googleblog.com/feeds/posts/default?alt=rss"
      ? s.url.split("?")[0] : s.url;
    const [host, path] = address(feed, true);
    const domain = Object.hasOwn(s, "domain") ? s.domain : host.replace(/^www\./, "");
    check(typeof domain === "string" && domain.includes(".") && within(host, domain));
    check(!names.has(s.name) && !feeds.has(host + path));
    check(["journalism", "primary"].includes(s.trust) && categories.has(s.hint));
    integer(s.priority, 1, 10);
    integer(s.minutes, 5, 60);
    check((!Object.hasOwn(s, "enabled") || typeof s.enabled === "boolean")
      && typeof s.verified === "boolean" && typeof s.publication_approved === "boolean"
      && (!s.publication_approved || s.verified));
    if (s.enabled !== false && s.publication_approved) publishers.set(s.name, domain);
    if (s.enabled !== false) headlinePublishers.set(s.name, domain);
    names.add(s.name);
    feeds.add(host + path);
  }
  const domains = [...publishers.values()];
  return (url, publisher, headline = false) => {
    const [host, path] = address(url);
    check(!feeds.has(host + path));
    if (publisher === undefined) check(domains.some(d => within(host, d)));
    else {
      const allowed = headline ? headlinePublishers : publishers;
      check(allowed.has(publisher) && within(host, allowed.get(publisher)));
    }
  };
}

function funding(r) {
  if (r.company !== null) text(r.company, 220);
  if (r.stage !== null) {
    text(r.stage, 32);
    check(/^(?:series [a-z]\p{Nd}?|(?:pre-)?seed(?: round)?)$/iu.test(r.stage.replace(/[İı]/g, "i")));
  }
  if (r.investors !== null) {
    check(Array.isArray(r.investors) && r.investors.length >= 1 && r.investors.length <= 8
      && new Set(r.investors).size === r.investors.length);
    for (const name of r.investors) text(name, 160);
  }
  if (r.amount === null) return check(r.currency === null);
  text(r.amount, 64);
  const money = /^(US\$|USD|EUR|GBP|[$€£]) ?(?:\p{Nd}{1,3}(?:,\p{Nd}{3})+|\p{Nd}+)(?:\.\p{Nd}+)?(?: ?(?:million|billion|thousand|[MBKmbk]))?$/u.exec(r.amount);
  check(money && r.currency === ({"US$":"USD", "€":"EUR", "£":"GBP", "$":null,
    USD:"USD", EUR:"EUR", GBP:"GBP"})[money[1]]);
}

function validateRow(r, generated, link) {
  exactFields(r, fields);
  check([2, 3].includes(r.version) && typeof r.id === "string" && /^[0-9a-f]{64}$/.test(r.id));
  integer(r.published);
  integer(r.expires_at);
  integer(r.discovered, 1, generated);
  integer(r.importance, 0, 100);
  const age = generated - r.published;
  const headline = r.version === 3;
  check(age >= -300 && (headline ? age <= 86400 && r.importance >= 25 :
    age <= 50400 && r.importance + 20 - Math.floor(Math.max(0, age) / 2520) >= 34));
  check(r.approved === true && r.publication_eligible === true && r.stale === false
    && r.independently_verified === false && categories.has(r.category)
    && ["single-source", "multiple reports, independence unknown"].includes(r.verification)
    && updates.has(r.update) && r.correction === ["correction", "corrected"].includes(r.update));
  if (headline) {
    check(r.expires_at === r.published + 86400 && Array.isArray(r.related) && r.related.length === 0
      && [r.company, r.amount, r.currency, r.stage, r.investors].every(field => field === null));
    text(r.headline, 220, true);
    text(r.summary, 300, true);
    check(!r.summary.includes(" | Credit: "));
  } else if (reviewedSummary(r.source, r.summary)) {
    originalText(r.headline, 220);
    check(r.published <= generated && generated <= r.expires_at && r.expires_at <= r.published + 50400
      && Array.isArray(r.related) && r.related.length === 0
      && [r.company, r.amount, r.currency, r.stage, r.investors].every(field => field === null));
  } else {
    check(r.expires_at === r.published + 50400);
    text(r.headline, 220, true);
    text(r.summary, 320, true, true);
  }
  text(r.source, 100);
  link(r.url, r.source, headline);
  check(Array.isArray(r.related) && r.related.length <= 6);
  for (const [index, url] of r.related.entries()) {
    link(url);
    if (index) check(compare(r.related[index-1], url) < 0);
  }
  funding(r);
  const json = JSON.stringify(r);
  const bytes = encoder.encode(json);
  check(bytes.length <= 8192);
  return {json, bytes};
}

export async function decode(bytes, now, link) {
  check(bytes.length > 0 && bytes.length <= MAX_BYTES);
  const raw = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true}).decode(bytes);
  const s = JSON.parse(raw);
  exactFields(s, envelope);
  check(s.protocol === 1 && s.complete === true && typeof s.sha256 === "string"
    && /^[a-f0-9]{64}$/.test(s.sha256));
  integer(s.generated_at, Math.max(1, now - 2699), now);
  integer(s.count, 0, 256);
  check(Array.isArray(s.records) && s.records.length === s.count);
  const rows = [];
  let last = "";
  for (const r of s.records) {
    rows.push(validateRow(r, s.generated_at, link));
    check(r.id > last);
    last = r.id;
  }
  // Exact round-trip equality rejects duplicate keys, noncanonical numbers,
  // alternate escapes, whitespace and any precision loss during JSON.parse.
  // Only validated integers and canonical objects enter this fixed v1 frame.
  const recordsJSON = "[" + rows.map(row => row.json).join(",") + "]";
  const prefix = `{"complete":true,"count":${s.count},"generated_at":${s.generated_at},` +
    `"protocol":1,"records":${recordsJSON}`;
  check(raw === prefix + `,"sha256":"${s.sha256}"}`);
  check(await hash(encoder.encode(prefix + "}")) === s.sha256);
  return {snapshot:s, rows, recordsJSON};
}
