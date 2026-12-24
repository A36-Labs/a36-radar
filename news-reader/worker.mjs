import { publisherPolicy, reviewedSummary } from "../news-worker/contract.mjs";

// The outer join preserves one metadata row for a fresh, empty view.
// Both the eligibility view and the generation guard use the same SQLite clock.
const projection = `
  SELECT s.generated_at, s.record_count, n.id, n.version, n.changed_at, n.published,
         n.expires_at, n.headline, n.summary, n.category, n.source, n.url,
         n.verification, n.independently_verified, n.update_kind, n.correction
    FROM news_sync AS s`;
const fresh = `
   WHERE s.singleton = 1 AND s.protocol = 1
     AND typeof(s.generated_at) = 'integer' AND s.generated_at > 0
     AND s.generated_at BETWEEN unixepoch() - 2699 AND unixepoch()
     AND typeof(s.record_count) = 'integer' AND s.record_count BETWEEN 0 AND 256
     AND length(s.digest) = 64 AND s.digest NOT GLOB '*[^0-9a-f]*'
`;
const recent = `${projection} LEFT JOIN current_news AS n ON 1
  ${fresh} ORDER BY n.published DESC, n.id ASC LIMIT 3`;

// Static query fragments only. Keep matching in the join so a fresh miss
// retains the generation row. instr treats every term literally.
const slots = ["q.a", "q.b", "q.c"];
const searchable = "lower(n.headline || char(10) || n.summary || char(10) || n.category || char(10) || n.source)";
const matches = slots.map(t => `(${t} IS NULL OR instr(${searchable}, ${t}) > 0)`).join(" AND ");
const score = slots.map(t => `CASE WHEN instr(lower(n.headline), ${t}) > 0 THEN 1 ELSE 0 END`).join(" + ");
const search = `${projection} CROSS JOIN (SELECT ? AS a, ? AS b, ? AS c) AS q
  LEFT JOIN current_news AS n ON ${matches}
  ${fresh} ORDER BY (${score}) DESC, n.published DESC, n.id ASC LIMIT 3`;

async function searchTerms(request) {
  const size = request.headers.get("content-length");
  if (size !== null && (!/^[1-9]\d*$/.test(size) || Number(size) > 512)) return null;
  const bytes = new Uint8Array(512);
  const reader = request.body.getReader();
  let length = 0;
  try {
    for (;;) {
      const {value,done} = await reader.read();
      if (done) break;
      if (!value.length || length + value.length > bytes.length) {
        await reader.cancel();
        return null;
      }
      bytes.set(value,length);
      length += value.length;
    }
  } finally {
    reader.releaseLock();
  }
  if (size !== null && Number(size) !== length) return null;
  const raw = new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(0,length));
  const {terms} = JSON.parse(raw);
  if (!Array.isArray(terms) || terms.length < 1 || terms.length > 3 ||
      new Set(terms).size !== terms.length || JSON.stringify({terms}) !== raw) return null;
  for (const term of terms) {
    if (typeof term !== "string" || Array.from(term).length > 32 || term !== term.normalize("NFC") ||
        /[A-Z]/.test(term) || !/^\p{L}[\p{L}\p{M}\p{Nd}]*$/u.test(term)) return null;
  }
  return terms;
}

function reply(status, value) {
  return Response.json(value, {status, headers: {"Cache-Control":"no-store"}});
}

function project(row, allow) {
  const {id, changed_at, published, expires_at, headline, summary, category,
    source, url, verification, update_kind, correction} = row;
  const headlineLink = row.version === 3;
  allow(url, source, headlineLink);
  if (typeof source !== "string" || row.independently_verified !== 0 ||
      ![0,1].includes(correction) || !Number.isSafeInteger(changed_at) ||
      changed_at < 1 || changed_at > row.generated_at ||
      !Number.isSafeInteger(published) || published < 1 || !Number.isSafeInteger(expires_at) ||
      (headlineLink ? expires_at !== published + 86400 || reviewedSummary(source, summary) :
        row.version !== 2 || expires_at > published + 50400 ||
        (reviewedSummary(source, summary) ? expires_at < row.generated_at : expires_at !== published + 50400)) ||
      !/^[a-f0-9]{64}$/.test(id) ||
      ![headline,summary,category].every(value => typeof value === "string")) {
    throw new Error("Invalid public row");
  }
  return {id, changed_at, published, expires_at, headline, summary, category, source, url,
    verification, independently_verified:false, update_kind, correction:correction === 1};
}

export default {
  async fetch(request, env) {
    const root = new URL(request.url).origin + "/v1/news/";
    const searching = request.url === root + "search" && env.ASK_RADAR_ENABLED === "true";
    if (env.NEWS_READ_ENABLED !== "true" || !request.url.startsWith("https://") ||
        (!searching && request.url !== root + "recent")) return reply(404, {error:"disabled_or_unknown"});
    if (request.method !== (searching ? "POST" : "GET")) return reply(405, {error:"method"});
    let terms;
    if (searching) {
      if (request.headers.get("content-type") !== "application/json" || request.headers.has("content-encoding")) {
        return reply(415, {error:"media"});
      }
      terms = await searchTerms(request).catch(() => null);
      if (!terms) return reply(400, {error:"invalid_search"});
    }
    try {
      const allow = publisherPolicy(env.PUBLISHERS);
      const statement = searching
        ? env.NEWS_DB.prepare(search).bind(terms[0], terms[1] ?? null, terms[2] ?? null)
        : env.NEWS_DB.prepare(recent);
      const {success, results} = await statement.all();
      if (!success || !Array.isArray(results) || results.length > 3) throw new Error();
      if (!results.length) return reply(503, {error:"sync_unavailable"});
      const {generated_at, record_count} = results[0];
      if (!Number.isSafeInteger(generated_at) || !Number.isSafeInteger(record_count) ||
          results.some(r => r.generated_at !== generated_at || r.record_count !== record_count)) {
        return reply(503, {error:"sync_unavailable"});
      }
      const empty = results.length === 1 && results[0].id === null;
      if (!empty && results.length > record_count) return reply(503, {error:"sync_unavailable"});
      const stories = empty ? [] : results.map(row => project(row, allow));
      const body = JSON.stringify({version:1, generated_at, stories});
      if (new TextEncoder().encode(body).length > 32768) throw new Error();
      return new Response(body, {headers: {"Content-Type":"application/json","Cache-Control":"no-store"}});
    } catch {
      return reply(503, {error:"reader_unavailable"});
    }
  },
};
