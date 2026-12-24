import {encoder, hash} from "./contract.mjs";

// Separate atomic bookkeeping. Expire strictly AFTER the last valid second.
// A full live set, clock mismatch or duplicate returns no claim.
const CLEAN = "DELETE FROM news_ingest_nonce WHERE expires_at < unixepoch()";
const CLAIM = [
  "INSERT INTO news_ingest_nonce(nonce,expires_at)",
  "SELECT ?, ? + 300 WHERE abs(unixepoch() - ?) <= 300",
  "AND (SELECT count(*) FROM news_ingest_nonce) < 4096",
  "ON CONFLICT(nonce) DO NOTHING RETURNING 1 AS claimed",
].join(" ");

async function batch(db, statements) {
  const results = await db.batch(statements);
  if (!Array.isArray(results) || results.length !== statements.length ||
      results.some(r => r?.success !== true)) throw new Error("Unconfirmed batch");
  return results.at(-1).results;
}

export async function claim(db, nonce, timestamp) {
  const rows = await batch(db, [db.prepare(CLEAN), db.prepare(CLAIM).bind(nonce, timestamp, timestamp)]);
  if (rows.length === 0) return false;
  if (rows.length !== 1 || rows[0].claimed !== 1) throw new Error("Unconfirmed claim");
  return true;
}

// Fixed SQL identifiers only. SQLite JSON extraction binds booleans as 0/1,
// arrays as JSON text and JSON null as SQL NULL.
const columns = [
  "id", "version", "headline", "summary", "category", "source", "url", "published",
  "discovered", "expires_at", "company", "amount", "currency", "stage", "investors",
  "related", "importance", "verification", "independently_verified", "update_kind",
  "correction", "approved", "publication_eligible", "changed_at", "row_digest", "review_expires_at",
  "headline_link",
];
const select = columns.map(c => {
  if (c === "expires_at") return "json_extract(value, '$.published') + 50400";
  if (c === "version") return "2";
  if (c === "headline_link") return "json_extract(value, '$.version') = 3";
  if (c === "review_expires_at") return "CASE WHEN json_extract(value, '$.version') = 2 THEN json_extract(value, '$.expires_at') END";
  return "json_extract(value, '$." + (c === "update_kind" ? "update" : c) + "')";
});
const assignments = columns.slice(1).map(c => c + "=excluded." + c);
const UPSERT = [
  "INSERT INTO news_story(" + columns.join(",") + ")",
  "SELECT " + select.join(",") + " FROM json_each(?) WHERE 1",
  "ON CONFLICT(id) DO UPDATE SET " + assignments.join(","),
  "WHERE news_story.row_digest <> excluded.row_digest",
].join(" ");
const REMOVE = "DELETE FROM news_story WHERE id NOT IN (SELECT value FROM json_each(?))";
const ADVANCE = [
  "INSERT INTO news_sync(singleton,protocol,generated_at,digest,record_count) VALUES(1,?,?,?,?)",
  "ON CONFLICT(singleton) DO UPDATE SET protocol=excluded.protocol,",
  "generated_at=excluded.generated_at,digest=excluded.digest,record_count=excluded.record_count",
  "RETURNING generated_at,digest",
].join(" ");

// Use primary reads. Never reconcile an uncertain commit against a stale replica.
async function status(db, s) {
  const head = await db.prepare([
    "SELECT unixepoch() AS clock, generated_at, digest, record_count, protocol,",
    "(SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name IN",
    "('reject_old_sync','validate_sync','immutable_discovery')) AS guards",
    "FROM (SELECT 1) LEFT JOIN news_sync ON singleton=1",
  ].join(" ")).first();
  if (head?.guards !== 3 || !Number.isSafeInteger(head.clock)) throw new Error("Missing guards");
  const age = head.clock - s.generated_at;
  if (age < 0 || age >= 2700) return "conflict";
  if (head.generated_at === null || head.generated_at < s.generated_at) return "new";
  if (head.generated_at === s.generated_at && head.digest === s.sha256 &&
      head.record_count === s.count && head.protocol === s.protocol) return "replay";
  return "conflict";
}

// One isolate-local memo of SHA-256 outputs only. Never retain public text,
// permissions or a commit decision. A miss or isolate restart costs only CPU.
let lastDigests;

export async function synchronize(db, {snapshot:s, rows, recordsJSON}) {
  const prior = await status(db, s);
  if (prior !== "new") return prior;
  // Unchanged stories often span several generations. Bind reuse to the
  // entire validated canonical array, including order and every field.
  const key = rows.length >= 8 ? await hash(encoder.encode(recordsJSON)) : null;
  const cached = key && lastDigests?.key === key ? lastDigests.values : null;
  const values = cached ?? [];
  const commands = [];
  // Up to 32 statements, each with one JSON parameter of at most 67 KiB.
  for (let i = 0; i < s.count; i += 8) {
    // Reuse canonical bytes for hashing. Append only local numeric and hex
    // metadata to the validated object, keeping the whole array bound as data.
    const group = rows.slice(i, i + 8);
    if (!cached) values.push(...await Promise.all(group.map(row => hash(row.bytes))));
    const chunk = group.map(({json}, j) =>
      json.slice(0, -1) + `,"changed_at":${s.generated_at},"row_digest":"${values[i + j]}"}`);
    commands.push(db.prepare(UPSERT).bind("[" + chunk.join(",") + "]"));
  }
  commands.push(db.prepare(REMOVE).bind(JSON.stringify(s.records.map(row => row.id))));
  commands.push(db.prepare(ADVANCE).bind(s.protocol, s.generated_at, s.sha256, s.count));
  try {
    const receipt = await batch(db, commands);
    if (receipt.length === 1 && receipt[0].generated_at === s.generated_at &&
        receipt[0].digest === s.sha256) {
      lastDigests = key ? {key, values} : undefined;
      return "committed";
    }
  } catch {
    // Lost acknowledgement or competing writer. Never blindly resubmit.
  }
  const observed = await status(db, s);
  if (observed === "new") throw new Error("Unconfirmed synchronization");
  return observed;
}
