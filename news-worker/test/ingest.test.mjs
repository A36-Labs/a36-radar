import test from "node:test";
import assert from "node:assert/strict";
import {promisify} from "node:util";
import {execFile} from "node:child_process";
import {createHash, createHmac, randomBytes} from "node:crypto";
import {fileURLToPath} from "node:url";
import {readFileSync} from "node:fs";
import worker from "../worker.mjs";
import {canonical, MAX_BYTES, publisherPolicy} from "../contract.mjs";
import {LocalDB} from "./local-db.mjs";

let v, sample;
test.before(async () => {
  const script = fileURLToPath(new URL("vectors.py", import.meta.url));
  const {stdout} = await promisify(execFile)(process.env.PYTHON || "python3", [script],
    {encoding:"utf8", maxBuffer:2**21});
  v = JSON.parse(stdout);
  sample = v.sample.body;
});
const origin = "https://a36-news-ingest.a36labs.workers.dev";
const sha = data => createHash("sha256").update(data).digest("hex");
const nonce = () => randomBytes(16).toString("hex");

function setup(t) {
  const db = new LocalDB();
  t.after(() => db.db.close());
  const clock = {now:v.now};
  t.mock.method(Date, "now", () => clock.now * 1000);
  const env = {
    NEWS_DB:db, INGEST_ENABLED:"true", INGEST_KEYS:JSON.stringify([["test-a",v.key]]),
    INGEST_AUDIENCE:"offline-test", PUBLISHERS:[v.source],
  };
  return {db, env, clock};
}

function seal(mutate, base=sample) {
  const body = JSON.parse(base);
  delete body.sha256;
  mutate(body);
  return canonical({...body, sha256:sha(canonical(body))});
}

// Independent Node signer for mutation tests. Fixed interop fixtures come from Python.
function sign(body=sample, options={}) {
  const {key=v.key, id="test-a", audience="offline-test", ts=v.now, n=nonce(),
         operation="snapshot-ingest", path=v.sample.path, method="POST"} = options;
  const mac = createHmac("sha256", Buffer.from(key,"hex"));
  for (const value of ["A36-NEWS-HMAC-v1",operation,method,path,audience,id,String(ts),n,sha(body)]) {
    const size = Buffer.alloc(4);
    size.writeUInt32BE(Buffer.byteLength(value));
    mac.update(size).update(value);
  }
  return {method, path, body, headers: {
    "Content-Type":"application/json", "X-News-Audience":audience, "X-News-Key":id,
    "X-News-Timestamp":String(ts), "X-News-Nonce":n, "X-News-Signature":mac.digest("hex"),
  }};
}

async function send(env, req=sign(), changes={}) {
  const {method, path, body, headers} = {...req, ...changes};
  const request = new Request(origin + path, {method, headers, body, duplex:"half"});
  const response = await worker.fetch(request, env);
  const result = await response.json();
  assert.equal(response.headers.get("cache-control"), "no-store");
  if (!response.ok) assert.deepEqual(result, {result:"rejected"});
  return [response.status, result.result];
}

test("disabled by default and invalid trusted settings fail closed", async t => {
  const {env,db} = setup(t);
  assert.deepEqual(await send({}), [404,"rejected"]);
  for (const override of [{INGEST_ENABLED:true}, {INGEST_ENABLED:"false"}, {NEWS_DB:null},
    {INGEST_KEYS:"[]"}, {INGEST_KEYS:"broken"}, {INGEST_KEYS:JSON.stringify([["x",v.key],["x",v.key]])},
    {INGEST_AUDIENCE:""}, {PUBLISHERS:[]}, {PUBLISHERS:[v.source,v.source]},
    {PUBLISHERS:[{...v.source,verified:false}]}]) {
    assert.notEqual((await send({...env,...override}))[0], 200);
  }
  assert.equal(db.nonces(),0);
});

test("Python HMAC, canonical bytes, Unicode scalar ordering, nulls and row hashes", async t => {
  const {env,db} = setup(t);
  assert.equal(canonical(JSON.parse(sample)),sample);
  assert.deepEqual(await send(env,v.sample),[200,"committed"]);
  const rows = db.db.prepare("SELECT * FROM news_story ORDER BY id").all();
  assert.deepEqual(rows.map(r => r.row_digest),v.sample.row_hashes);
  const unicode = rows.find(r => !r.amount);
  assert.equal(unicode.investors,null);
  assert.equal(Array.from(unicode.headline).length,220);
  assert.deepEqual(JSON.parse(unicode.related),["https://journal.example/Ｚ","https://journal.example/𐀀"]);
  assert.equal(rows[0].independently_verified,0);
});

test("workers.dev ingress authenticates the configured audience and rejects nonce reuse", async t => {
  const {env,db} = setup(t);
  env.INGEST_AUDIENCE = "a36-news-ingest";
  const request = sign(sample, {audience:env.INGEST_AUDIENCE});
  assert.deepEqual(await send({...env, INGEST_AUDIENCE:new URL(origin).hostname}), [503,"rejected"]);
  assert.deepEqual(await send(env), [401,"rejected"]);
  assert.equal(db.nonces(),0);
  assert.deepEqual(await send(env, request), [200,"committed"]);
  assert.deepEqual(await send(env, request), [409,"rejected"]);
  assert.equal(db.nonces(),1);
});

test("signed empty Python fixture", async t => {
  const {env,db} = setup(t);
  assert.deepEqual(await send(env,v.empty),[200,"committed"]);
  assert.equal(db.head().record_count,0);
});

test("confirmed headline-link snapshot admits an enabled unapproved source at score 25", async t => {
  const {env,db,clock} = setup(t);
  const {source,body} = v.headline;
  env.PUBLISHERS = [source];
  for (const change of [
    {importance:24}, {version:2}, {expires_at:v.now+1}, {company:"Acme"},
    {related:["https://journal.example/other"]}, {url:"https://other.example/article"},
    {summary:"Example | Credit: Invalid"}, {url:"https://journal.example/toolkit?token=fixture"},
  ]) {
    assert.deepEqual(await send(env,sign(seal(s=>Object.assign(s.records[0],change),body))),
      [400,"rejected"]);
  }
  assert.equal(db.head(),undefined);
  assert.deepEqual(await send(env, v.headline), [200,"committed"]);
  const [story] = db.rows();
  assert.equal(story.version,3);
  assert.equal(story.importance,25);
  assert.equal(story.expires_at,story.published+86400);
  env.PUBLISHERS = [{...source,enabled:false}];
  assert.deepEqual(await send(env,sign(body)),[400,"rejected"]);
  env.PUBLISHERS = [source];
  clock.now = story.expires_at;
  assert.deepEqual(await send(env,sign(seal(s=>{s.generated_at=clock.now;},body),{ts:clock.now})),
    [200,"committed"]);
  assert.equal(db.rows().length,1);
  clock.now++;
  assert.equal(db.rows().length,0);
});

test("method, exact path, encoding and media type", async t => {
  const {env,db} = setup(t);
  for (const path of ["/","/admin",v.sample.path+"/",v.sample.path+"?x=1","/v1/news/%73napshot"]) {
    assert.equal((await send(env,v.sample,{path}))[0],404);
  }
  assert.equal((await send(env,v.sample,{method:"PUT"}))[0],405);
  for (const fields of [{"Content-Type":"text/plain"},{"Content-Type":"application/json; charset=utf-8"},
                        {"Content-Encoding":"gzip"}]) {
    assert.equal((await send(env,v.sample,{headers:{...v.sample.headers,...fields}}))[0],415);
  }
  assert.equal(db.nonces(),0);
});

test("tampering and domain separation reject before nonce writes", async t => {
  const {env,db} = setup(t);
  for (const options of [{operation:"news-read"},{method:"PUT"},{path:"/other"},
                         {audience:"other"},{key:"00".repeat(32)},{id:"unknown"}]) {
    assert.equal((await send(env,sign(sample,options),{method:"POST",path:v.sample.path}))[0],401);
  }
  for (const change of [{"X-News-Nonce":nonce()},{"X-News-Timestamp":String(v.now+1)},
    {"X-News-Signature":"00".repeat(32)},{"X-News-Audience":"other"},{"X-News-Key":""}]) {
    assert.equal((await send(env,v.sample,{headers:{...v.sample.headers,...change}}))[0],401);
  }
  assert.equal((await send(env,v.sample,{body:sample+" "}))[0],401);
  assert.equal(db.nonces(),0);
});

test("five minute boundaries, inclusive last second and expired cleanup", async t => {
  const {env,clock,db} = setup(t);
  for (const offset of [-301,301]) assert.equal((await send(env,sign(sample,{ts:v.now+offset})))[0],401);
  const last = sign(sample,{ts:v.now-300});
  assert.equal((await send(env,last))[0],200);
  assert.equal((await send(env,last))[0],409);
  assert.equal((await send(env,sign(sample,{ts:v.now+300})))[0],200);
  assert.equal(db.nonces(),2);
  clock.now++;
  assert.equal((await send(env,last))[0],401);
  await send(env);
  assert.equal(db.nonces(),2);
});

test("concurrent nonce claims and fresh-nonce retry", async t => {
  const {env,db} = setup(t);
  const outcomes = await Promise.all(Array.from({length:8}, () => send(env,v.sample)));
  assert.equal(outcomes.filter(([code])=>code===200).length,1);
  assert.equal(outcomes.filter(([code])=>code===409).length,7);
  assert.equal(db.nonces(),1);
  const before = db.head();
  assert.deepEqual(await send(env),[200,"replay"]);
  assert.equal(db.newsBatches,1);
  assert.equal(db.nonces(),2);
  assert.deepEqual(db.head(),before);
});

test("rotation overlaps keys without partitioning nonce ownership", async t => {
  const {env} = setup(t);
  const next = {id:"next",key:randomBytes(32).toString("hex")};
  env.INGEST_KEYS=JSON.stringify([["test-a",v.key],[next.id,next.key]]);
  assert.equal((await send(env,v.sample))[0],200);
  assert.equal((await send(env,sign(sample,{...next,n:v.sample.headers["X-News-Nonce"]})))[0],409);
  env.INGEST_KEYS=JSON.stringify([[next.id,next.key]]);
  assert.equal((await send(env))[0],401);
  assert.deepEqual(await send(env,sign(sample,next)),[200,"replay"]);
});

test("stream cap, invalid lengths and empty body", async t => {
  const {env,db} = setup(t);
  let pulls = 0;
  const stream = new ReadableStream({pull(ctrl) {
    pulls++;
    ctrl.enqueue(new Uint8Array(65536));
  }});
  assert.equal((await send(env,v.sample,{body:stream}))[0],413);
  assert.ok(pulls <= 10);
  for (const length of ["524289","-1","1",String(sample.length+1000)]) {
    assert.ok([400,413].includes((await send(env,v.sample,
      {headers:{...v.sample.headers,"Content-Length":length}}))[0]));
  }
  assert.equal((await send(env,sign("")))[0],400);
  assert.equal(db.nonces(),0);
});

test("malformed JSON, invalid UTF-8, BOM, duplicate keys and numeric syntax", async t => {
  const {env,db} = setup(t);
  for (const body of ["{",Buffer.from([255,0]),"\uFEFF"+sample,sample+"\n",
    sample.replace('{"complete":true','{"complete":false,"complete":true'),
    sample.replace('"approved":true','"approved":false,"approved":true'),
    sample.replace('"count":2','"count":2.0'),sample.replace('"count":2','"count":2e0'),
    sample.replace('"version":2','"version":9007199254740993'),sample.replace("Acme","AcmE")]) {
    assert.equal((await send(env,sign(body)))[0],400);
  }
  assert.equal(db.newsBatches,0);
});

test("recomputed digest cannot bypass schema, order, flags or time checks", async t => {
  const {env,db} = setup(t);
  const invalid = [
    s=>s.records.reverse(),s=>s.records[1]=s.records[0],s=>s.count=3,s=>s.count=true,
    s=>s.complete=false,s=>s.protocol=2,s=>s.generated_at++,s=>s.policy=[v.source],
    s=>s.generated_at-=2700,s=>delete s.records[0].headline,
    s=>s.records.find(r=>r.related.length).related.reverse(),
  ];
  for (const patch of [{version:1},{approved:1},{stale:0},{publication_eligible:false},
    {importance:true},{importance:0},{independently_verified:true},{verification:"confirmed"},
    {correction:true},{discovered:v.now+1},{expires_at:v.now},{chat_id:123},{currency:"EUR"},
    {source:"Unknown"},{headline:"🚀".repeat(221)},{summary:"contact@example.org"},
    {summary:"token=private"},{summary:"apİ_key=private"},{summary:"@acme/sdk/secret"},{investors:[]},{stage:"Series AA"}]) {
    invalid.push(s=>Object.assign(s.records[0],patch));
  }
  for (const mutate of invalid) assert.equal((await send(env,sign(seal(mutate))))[0],400,String(mutate));
  assert.equal(db.newsBatches,0);
});

test("public URLs must survive strict raw and decoded path checks", async t => {
  const {env} = setup(t);
  for (const url of ["http://journal.example/x","https://other.example/x","https://user@journal.example/x",
    "https://journal.example:443/x","https://journal.example.evil.example/x",
    ...["/rss","/%72ss","/","/../x","/%2e%2e/x","/x%20y","/@acme","/%40me","/%25",
        "/%5c","/%00","/x?query","/x#part","/%zz","/%ff","/token=x"].map(p=>"https://journal.example"+p)]) {
    for (const patch of [{url},{related:[url]}]) {
      assert.equal((await send(env,sign(seal(s=>Object.assign(s.records[0],patch)))))[0],400);
    }
  }
});

test("revocation blocks replay and subsequent empty snapshot removes records", async t => {
  const {env,db,clock} = setup(t);
  await send(env);
  env.PUBLISHERS=[{...v.source,publication_approved:false}];
  assert.equal((await send(env))[0],400);
  assert.equal(db.rows().length,2);
  clock.now++;
  const empty = seal(s=>s.generated_at++,v.empty.body);
  assert.equal((await send(env,sign(seal(s=>s.complete=false,empty))))[0],400);
  assert.equal(db.rows().length,2);
  assert.equal((await send(env,sign(empty)))[0],200);
  assert.equal(db.rows().length,0);
});

test("stale generation, conflicting generation, unchanged data and immutable discovery", async t => {
  const {env,clock,db} = setup(t);
  await send(env);
  assert.equal((await send(env,sign(v.empty.body)))[0],409);
  clock.now++;
  const newer = seal(s=>s.generated_at++);
  assert.equal((await send(env,sign(newer)))[0],200);
  assert.equal(db.rows()[0].changed_at,v.now);
  assert.equal((await send(env))[0],409);
  clock.now++;
  const conflict = seal(s=>{ s.generated_at+=2; s.records[0].summary="New"; s.records[1].discovered++; });
  assert.equal((await send(env,sign(conflict)))[0],503);
  assert.equal(db.head().generated_at,v.now+1);
  assert.notEqual(db.rows()[0].summary,"New");
  clock.now=v.now+2701;
  assert.equal((await send(env,sign(newer,{ts:clock.now})))[0],400);
  assert.equal(db.rows().length,0);
});

test("database failures, rollback, lost acknowledgements and sanitized errors", async t => {
  const {env,db,clock} = setup(t);
  db.fail="auth";
  assert.equal((await send(env))[0],503);
  assert.equal(db.newsBatches,0);
  db.fail=null;
  await send(env);
  clock.now++;
  const empty = seal(s=>s.generated_at++,v.empty.body);
  db.fail="mid";
  assert.equal((await send(env,sign(empty)))[0],503);
  assert.equal(db.rows().length,2);
  db.fail="lost";
  assert.deepEqual(await send(env,sign(empty)),[200,"replay"]);
  assert.equal(db.rows().length,0);
  db.prepare=()=>{throw new Error(v.key+sample);};
  assert.deepEqual(await send(env),[503,"rejected"]);
});

test("competing generations cannot roll back a newer committed batch", async t => {
  const {env,db,clock} = setup(t);
  clock.now++;
  let resume, entered;
  const waiting = new Promise(resolve=>{entered=resolve;});
  const paused = new Promise(resolve=>{resume=resolve;});
  db.beforeNews = () => { db.beforeNews=null; entered(); return paused; };
  const older = send(env);
  await waiting;
  const newer = seal(s=>s.generated_at++,v.empty.body);
  assert.equal((await send(env,sign(newer)))[0],200);
  resume();
  assert.equal((await older)[0],409);
  assert.equal(db.head().generated_at,clock.now);
  assert.equal(db.rows().length,0);
});

test("maximum Python snapshot uses a single bounded news batch", async t => {
  const {env,db} = setup(t);
  assert.equal(Buffer.byteLength(v.maximum),MAX_BYTES);
  const batch = db.batch.bind(db);
  db.batch=commands=>{assert.ok(commands.length<=34); return batch(commands);};
  assert.deepEqual(await send(env,sign(v.maximum)),[200,"committed"]);
  assert.equal(db.rows().length,256);
  assert.equal(db.newsBatches,1);
  assert.deepEqual(await send(env,sign(v.maximum)),[200,"replay"]);
});

test("RSS format selector preserves feed exclusion and strict article URLs", () => {
  const base = "https://opensource.googleblog.com/feeds/posts/default";
  const source = {name:"Google Open Source", url:base+"?alt=rss", hint:"Builder Ecosystem",
    trust:"primary", priority:7, minutes:30, verified:true, publication_approved:true};
  const allow = publisherPolicy([source]);
  const article = "https://opensource.googleblog.com/example";
  allow(article, source.name);
  for (const url of [base, source.url, article+"?alt=rss", article+"?key=x"])
    assert.throws(() => allow(url, source.name));
  for (const url of [base+"?alt=rss&x=1", article+"?alt=rss", source.url+"#fragment"])
    assert.throws(() => publisherPolicy([{...source,url}]));
  assert.throws(() => publisherPolicy([source, {...source,name:"Alias",url:base}]));
});

test("current full registry accepts empty snapshots only", async t => {
  const {env} = setup(t);
  env.PUBLISHERS=JSON.parse(readFileSync(new URL("../../sources.json",import.meta.url),"utf8"));
  assert.equal((await send(env))[0],400);
  assert.equal((await send(env,v.empty))[0],200);
});

test("missing guard or nonce table fails closed", async t => {
  const {db,env} = setup(t);
  db.db.exec("DROP TRIGGER immutable_discovery");
  assert.equal((await send(env))[0],503);
  assert.equal(db.nonces(),1);
  db.db.exec("DROP TABLE news_ingest_nonce");
  assert.equal((await send(env))[0],503);
  assert.equal(db.newsBatches,0);
});

test("nonce retention cap refuses eviction of live claims", async t => {
  const {db,env,clock} = setup(t);
  db.db.exec("WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<4096) " +
    "INSERT INTO news_ingest_nonce SELECT printf('%032x',i),unixepoch() FROM n");
  assert.equal((await send(env))[0],409);
  assert.equal(db.nonces(),4096);
  assert.equal(db.newsBatches,0);
  clock.now++;
  assert.equal((await send(env))[0],200);
  assert.equal(db.nonces(),1);
});

test("publisher promotion and bound editorial changes preserve identity", async t => {
  const {db,env,clock} = setup(t);
  await send(env);
  const first=db.rows()[0];
  const promoted={...v.source,name:"Second",url:"https://second.example/rss"};
  env.PUBLISHERS.push(promoted);
  clock.now++;
  const summary="'); DELETE FROM news_story; --";
  const revised=seal(s=>{
    s.generated_at++;
    Object.assign(s.records[0],{source:promoted.name,url:"https://second.example/article",
      summary,correction:true,update:"corrected"});
  });
  assert.deepEqual(await send(env,sign(revised)),[200,"committed"]);
  const [row,other]=db.rows();
  assert.equal(row.id,first.id);
  assert.equal(row.discovered,first.discovered);
  assert.equal(row.changed_at,clock.now);
  assert.equal(row.source,promoted.name);
  assert.equal(row.summary,summary);
  assert.equal(row.correction,1);
  assert.equal(other.changed_at,v.now);
});

test("two authenticated transports racing an identical generation commit only once", async t => {
  const {db,env} = setup(t);
  let release;
  const paused=new Promise(resolve=>{ release=resolve; });
  db.beforeNews=()=>{ db.beforeNews=release; return paused; };
  const results=await Promise.all([send(env),send(env)]);
  assert.deepEqual(results.sort(),[[200,"committed"],[200,"replay"]]);
  assert.equal(db.newsBatches,2);
  assert.equal(db.rows().length,2);
});

test("row and record limits apply independently of wire length", async t => {
  const {env,db}=setup(t);
  const largeRow=seal(s=>{
    s.records[0].related=Array.from({length:6},(_,i)=>"https://journal.example/"+i+"a".repeat(1400));
  });
  const many=seal(s=>{
    s.count=257;
    s.records=Array.from({length:257},(_,i)=>({...s.records[0],id:i.toString(16).padStart(64,"0")}));
  });
  for (const body of [largeRow,many]) {
    assert.ok(Buffer.byteLength(body)<MAX_BYTES);
    assert.equal((await send(env,sign(body)))[0],400);
  }
  assert.equal(db.newsBatches,0);
});

test("validation and commit failures consume authentication nonces", async t => {
  const {env,db}=setup(t);
  const malformed=sign("{");
  assert.equal((await send(env,malformed))[0],400);
  assert.equal((await send(env,malformed))[0],409);
  db.fail="mid";
  assert.equal((await send(env,v.sample))[0],503);
  db.fail=null;
  assert.equal((await send(env,v.sample))[0],409);
  assert.equal(db.head(),undefined);
  assert.deepEqual(await send(env),[200,"committed"]);
});

test("reordered keys and equivalent escapes cannot pass canonical validation", async t => {
  const {env,db}=setup(t);
  const s=JSON.parse(sample);
  const reversed=obj=>Object.fromEntries(Object.entries(obj).reverse());
  for (const body of [
    JSON.stringify(reversed(s)),
    JSON.stringify({...s,records:[reversed(s.records[0]),s.records[1]]}),
    sample.replace("Acme","\\u0041cme"),
    sample.replace("🚀","\\ud83d\\ude80"),
    sample.replace('"headline"', '"head\\u006cine"'),
  ]) {
    assert.notEqual(body,sample);
    assert.equal((await send(env,sign(body)))[0],400);
  }
  assert.equal(db.newsBatches,0);
});

test("decoded URL restrictions and Unicode scalar length apply to both link types", async t => {
  const {env,db}=setup(t);
  const prefix="https://journal.example/";
  const limit=prefix+"🚀".repeat(1500-prefix.length);
  for (const url of [limit+"x",prefix+"%61uth%3Dvalue",prefix+"KEY%3dvalue",prefix+"token=value"]) {
    for (const patch of [{url},{related:[url]}]) {
      assert.equal((await send(env,sign(seal(s=>Object.assign(s.records[0],patch)))))[0],400);
    }
  }
  assert.equal(db.newsBatches,0);
  assert.equal((await send(env,sign(seal(s=>s.records[0].url=limit))))[0],200);
});

function nineStories() {
  return seal(s=>{
    s.records=s.records.slice(0,9);
    s.count=9;
    s.records[8].summary='Quoted "}" and \\, 中文 🚀 @acme/sdk';
  },v.maximum);
}

test("unchanged validated array reuses digests, editorial changes invalidate them", async t => {
  const {env,db,clock}=setup(t);
  const digest=t.mock.method(crypto.subtle,"digest");
  const stored=()=>db.db.prepare("SELECT row_digest FROM news_story ORDER BY id").all().map(r=>r.row_digest);
  const expected=body=>JSON.parse(body).records.map(r=>sha(canonical(r)));
  const first=nineStories();
  assert.equal((await send(env,sign(first)))[0],200);
  assert.deepEqual(stored(),expected(first));
  clock.now++;
  const refresh=seal(s=>s.generated_at++,first);
  digest.mock.resetCalls();
  assert.deepEqual(await send(env,sign(refresh)),[200,"committed"]);
  // Wire digest, unsigned snapshot digest and canonical records-array digest.
  assert.equal(digest.mock.callCount(),3);
  assert.deepEqual(stored(),expected(refresh));
  assert.ok(db.rows().every(row=>row.changed_at===v.now));
  clock.now++;
  const change=seal(s=>{s.generated_at++; s.records[8].summary+=" revised";},refresh);
  assert.deepEqual(await send(env,sign(change)),[200,"committed"]);
  assert.deepEqual(stored(),expected(change));
  assert.equal(db.rows()[8].changed_at,clock.now);
  assert.equal(db.rows()[7].changed_at,v.now);
});

test("digest reuse cannot override current policy, completeness or freshness", async t => {
  const {env,db,clock}=setup(t);
  env.PUBLISHERS=[{...v.source}];
  const first=nineStories();
  assert.equal((await send(env,sign(first)))[0],200);
  clock.now++;
  const refresh=seal(s=>s.generated_at++,first);
  env.PUBLISHERS[0].publication_approved=false;
  for (const body of [first,refresh]) assert.equal((await send(env,sign(body)))[0],400);
  env.PUBLISHERS[0].publication_approved=true;
  assert.equal((await send(env,sign(seal(s=>s.complete=false,refresh))))[0],400);
  clock.now+=50401;
  const stale=seal(s=>s.generated_at=clock.now,first);
  assert.equal((await send(env,sign(stale,{ts:clock.now})))[0],400);
  assert.equal(db.newsBatches,1);
  assert.equal(db.head().generated_at,v.now);
});

test("reviewed-copy attribution admits only its fixed licence and carries the shorter expiry", async t => {
  const {env,db,clock} = setup(t);
  env.PUBLISHERS = [{...v.source, name:"Go Blog", url:"https://go.dev/blog/feed.atom"}];
  const summary = "Radar describes the update. | Credit: Fixture Author; Go team | Changes: Radar condensed the facts"
    + " | Rights: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)";
  const reviewed = seal(s=>{
    s.count=1;
    s.records=[{...s.records[0], source:"Go Blog", headline:"Toolkit update", summary,
      url:"https://go.dev/blog/review-fixture", expires_at:v.now+60, related:[],
      company:null, amount:null, currency:null, stage:null, investors:null}];
  });
  for (const mutate of [
    r=>r.summary=r.summary.replace("creativecommons.org","example.org"),
    r=>r.summary="https://example.org "+r.summary,
    r=>r.summary=r.summary.replace("Fixture Author","<b>Fixture Author</b>"),
    r=>r.summary=r.summary.replace("Go team","Other team"),
    r=>r.summary="Radar describes the update.",
    r=>r.related=["https://go.dev/blog/unreviewed"],
    r=>r.expires_at=v.now-1,
  ]) {
    assert.equal((await send(env,sign(seal(s=>mutate(s.records[0]),reviewed))))[0],400);
  }
  assert.deepEqual(await send(env,sign(reviewed)),[200,"committed"]);
  assert.equal(db.rows()[0].expires_at,v.now+60);
  clock.now+=61;
  assert.equal(db.rows().length,0);
  assert.equal(db.db.prepare("SELECT count(*) AS count FROM news_story").get().count,1);
});
