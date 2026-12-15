import { publisherPolicy } from "../news-worker/contract.mjs";

// The outer join preserves one metadata row for a fresh, empty view.
// Both the eligibility view and the generation guard use the same SQLite clock.
const recent = `
  SELECT s.generated_at, s.record_count, n.id, n.changed_at, n.published,
         n.expires_at, n.headline, n.summary, n.category, n.source, n.url,
         n.verification, n.independently_verified, n.update_kind, n.correction
    FROM news_sync AS s LEFT JOIN current_news AS n ON 1
   WHERE s.singleton = 1 AND s.protocol = 1
     AND typeof(s.generated_at) = 'integer' AND s.generated_at > 0
     AND s.generated_at BETWEEN unixepoch() - 2699 AND unixepoch()
     AND typeof(s.record_count) = 'integer' AND s.record_count BETWEEN 0 AND 256
     AND length(s.digest) = 64 AND s.digest NOT GLOB '*[^0-9a-f]*'
   ORDER BY n.published DESC, n.id ASC LIMIT 3`;

function reply(status, value) {
  return Response.json(value, {status, headers: {"Cache-Control":"no-store"}});
}

function project(row, allow) {
  const {id, changed_at, published, expires_at, headline, summary, category,
    source, url, verification, update_kind, correction} = row;
  allow(url, source);
  if (typeof source !== "string" || row.independently_verified !== 0 ||
      ![0,1].includes(correction) || !Number.isSafeInteger(changed_at) ||
      changed_at < 1 || changed_at > row.generated_at ||
      !Number.isSafeInteger(published) || published < 1 || expires_at !== published + 50400 ||
      !/^[a-f0-9]{64}$/.test(id) ||
      ![headline,summary,category].every(value => typeof value === "string")) {
    throw new Error("Invalid public row");
  }
  return {id, changed_at, published, expires_at, headline, summary, category, source, url,
    verification, independently_verified:false, update_kind, correction:correction === 1};
}

export default {
  async fetch(request, env) {
    if (env.NEWS_READ_ENABLED !== "true" ||
        request.url !== new URL(request.url).origin + "/v1/news/recent" ||
        !request.url.startsWith("https://")) return reply(404, {error:"disabled_or_unknown"});
    if (request.method !== "GET") return reply(405, {error:"method"});
    try {
      const allow = publisherPolicy(env.PUBLISHERS);
      const {success, results} = await env.NEWS_DB.prepare(recent).all();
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
