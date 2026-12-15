import {MAX_BYTES, decode, encoder, hash, publisherPolicy} from "./contract.mjs";
import {claim, synchronize} from "./database.mjs";

const PATH = "/v1/news/snapshot";
const KEY_ID = /^[a-z0-9-]{1,32}$/;
const HEX_256 = /^[0-9a-f]{64}$/;
const now = () => Math.floor(Date.now() / 1000);

function response(status, result = "rejected") {
  return Response.json({result}, {status, headers: {"Cache-Control": "no-store"}});
}

function bytes(hex) {
  return Uint8Array.from(hex.match(/../g), pair => Number.parseInt(pair, 16));
}

function keysFrom(secret) {
  if (typeof secret !== "string" || secret.length > 1024) throw new Error("Missing keyring");
  const entries = JSON.parse(secret);
  if (!Array.isArray(entries) || !entries.length || entries.length > 4) throw new Error("Keyring");
  const keys = new Map();
  for (const entry of entries) {
    if (!Array.isArray(entry) || entry.length !== 2) throw new Error("Keyring");
    const [id, key] = entry;
    if (typeof id !== "string" || !KEY_ID.test(id) || keys.has(id) ||
        typeof key !== "string" || !HEX_256.test(key)) throw new Error("Keyring");
    keys.set(id, bytes(key));
  }
  return keys;
}

async function readBody(request) {
  const size = request.headers.get("content-length");
  if (size !== null && !/^[1-9]\d*$/.test(size)) return response(400);
  if (Number(size) > MAX_BYTES) return response(413);
  if (!request.body) return response(400);
  const reader = request.body.getReader();
  const output = new Uint8Array(size === null ? MAX_BYTES : Number(size));
  let length = 0;
  try {
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      if (!(value instanceof Uint8Array) || value.length > output.length - length) {
        await reader.cancel();
        return response(413);
      }
      output.set(value, length);
      length += value.length;
    }
  } finally {
    reader.releaseLock();
  }
  if (!length || (size !== null && length !== Number(size))) return response(400);
  return output.subarray(0, length);
}

function framed(fields) {
  const chunks = fields.map(field => encoder.encode(field));
  const message = new Uint8Array(chunks.reduce((total, chunk) => total + 4 + chunk.length, 0));
  const view = new DataView(message.buffer);
  let offset = 0;
  for (const chunk of chunks) {
    view.setUint32(offset, chunk.length, false);
    message.set(chunk, offset + 4);
    offset += chunk.length + 4;
  }
  return message;
}

async function ingest(request, env) {
  if (env.INGEST_ENABLED !== "true") return response(404);
  const url = new URL(request.url);
  if (url.protocol !== "https:" || request.url !== url.origin + PATH) return response(404);
  if (request.method !== "POST") return response(405);
  const h = request.headers;
  if (h.get("content-type") !== "application/json" || h.has("content-encoding")) return response(415);

  const db = env.NEWS_DB;
  if (!db?.prepare || !db.batch || typeof env.INGEST_AUDIENCE !== "string" ||
      !/^[a-z0-9-]{1,64}$/.test(env.INGEST_AUDIENCE)) return response(503);
  const link = publisherPolicy(env.PUBLISHERS);
  const keys = keysFrom(env.INGEST_KEYS);
  const audience = h.get("x-news-audience"), id = h.get("x-news-key");
  const ts = h.get("x-news-timestamp"), nonce = h.get("x-news-nonce");
  const signature = h.get("x-news-signature");
  if (audience !== env.INGEST_AUDIENCE || !keys.has(id) || !/^[1-9]\d{0,11}$/.test(ts) ||
      Math.abs(now() - Number(ts)) > 300 || !/^[a-f0-9]{32}$/.test(nonce) ||
      !HEX_256.test(signature)) return response(401);

  const body = await readBody(request);
  if (body instanceof Response) return body;
  const message = framed(["A36-NEWS-HMAC-v1", "snapshot-ingest", request.method, PATH,
    audience, id, ts, nonce, await hash(body)]);
  const key = await crypto.subtle.importKey("raw", keys.get(id), {name:"HMAC", hash:"SHA-256"}, false, ["verify"]);
  if (!await crypto.subtle.verify("HMAC", key, bytes(signature), message)
      || Math.abs(now() - Number(ts)) > 300) return response(401);
  if (!await claim(db, nonce, Number(ts))) return response(409);

  let snapshot;
  try {
    snapshot = await decode(body, now(), link);
  } catch {
    return response(400);
  }
  const result = await synchronize(db, snapshot);
  return result === "conflict" ? response(409) : response(200, result);
}

export default {
  async fetch(request, env) {
    try {
      return await ingest(request, env);
    } catch {
      return response(503);
    }
  },
};
