import test from "node:test";
import assert from "node:assert/strict";
import reader from "./worker.mjs";
import {LocalDB} from "../news-worker/test/local-db.mjs";

const now = 1800000000;
const source = {name:"Journal", url:"https://journal.example/rss", verified:true,
  publication_approved:true, priority:8, minutes:15, trust:"journalism", hint:"AI & Agents"};

function fixture(t) {
  const local = new LocalDB();
  const db = local.db;
  t.after(()=>db.close());
  let clock = now;
  t.mock.method(Date,"now",()=>clock*1000);
  const queries = [];
  const env = {NEWS_READ_ENABLED:"true", PUBLISHERS:[{...source}], NEWS_DB:{
    prepare(sql) {
      queries.push(sql);
      assert.match(sql.trim(),/^SELECT /);
      return {all:()=>local.prepare(sql).execute()};
    },
  }};
  function insert(index, published=now, update=null, url="https://journal.example/article") {
    db.prepare(`INSERT INTO news_story(id, version, headline, summary, category, source,
      url, published, discovered, expires_at, related, importance, verification,
      independently_verified, update_kind, correction, approved, publication_eligible, changed_at, row_digest)
      VALUES (?,2,'Headline','Summary','AI & Agents','Journal',?,?,?,?,'[]',90,'single-source',
      0,?,?,1,1,?,?)`).run(String(index).padStart(64,"0"),url,published,now,published+50400,
        update,Number(update==="corrected"),now,"b".repeat(64));
  }
  function commit() {
    db.prepare("INSERT INTO news_sync SELECT 1,1,?,?,count(*) FROM news_story").run(now,"a".repeat(64));
  }
  async function get(status=200,path="/v1/news/recent",method="GET") {
    const result = await reader.fetch(new Request("https://a36-news-reader"+path,{method}),env);
    assert.equal(result.status,status);
    assert.equal(result.headers.get("Cache-Control"),"no-store");
    const body=await result.text();
    assert.ok(Buffer.byteLength(body)<=32768);
    return JSON.parse(body);
  }
  return {db,env,queries,insert,commit,get,advance:n=>{clock+=n;}};
}

test("reader disabled by default, exact path and GET only", async t=>{
  const {env,get,queries}=fixture(t);
  for (const path of ["/","/v1/news/recent/","/v1/news/recent?","/v1/news/recent?sql=x","/v1/news/%72ecent"]) {
    await get(404,path);
  }
  for (const method of ["POST","HEAD","PUT"]) await get(405,undefined,method);
  for (const flag of [undefined,true,"false"]) {
    env.NEWS_READ_ENABLED=flag;
    await get(404);
  }
  assert.equal(queries.length,0);
});

test("one read-only statement, deterministic order, public allowlist and revisions", async t=>{
  const {db,insert,commit,get,queries}=fixture(t);
  insert(4,now-5);
  insert(2,now,"updated");
  insert(1,now,"corrected");
  insert(3,now-1);
  commit();
  db.exec("PRAGMA query_only=ON");
  const data=await get();
  assert.equal(queries.length,1);
  assert.deepEqual(Object.keys(data),["version","generated_at","stories"]);
  assert.equal(data.generated_at,now);
  assert.deepEqual(data.stories.map(r=>Number(r.id)),[1,2,3]);
  const [a,b]=data.stories;
  assert.equal(a.correction,true);
  assert.equal(a.update_kind,"corrected");
  assert.equal(b.correction,false);
  assert.equal(b.update_kind,"updated");
  assert.equal(b.changed_at,now);
  assert.equal(b.independently_verified,false);
  assert.deepEqual(Object.keys(a).sort(),["category","changed_at","correction","expires_at","headline",
    "id","independently_verified","published","source","summary","update_kind","url","verification"]);
});

test("missing, future and stale generations differ from fresh empty", async t=>{
  const {get,commit,advance}=fixture(t);
  assert.equal((await get(503)).error,"sync_unavailable");
  commit();
  advance(-1);
  await get(503);
  advance(2700);
  assert.deepEqual(await get(),{version:1,generated_at:now,stories:[]});
  advance(1);
  assert.equal((await get(503)).error,"sync_unavailable");
});

test("inclusive expiry, then authoritative empty view", async t=>{
  const {insert,commit,get,advance}=fixture(t);
  insert(1,now-50400);
  commit();
  assert.equal((await get()).stories.length,1);
  advance(1);
  assert.equal((await get()).stories.length,0);
});

test("revoked, missing and malformed policy fail the whole response", async t=>{
  const {env,insert,commit,get}=fixture(t);
  insert(1);
  commit();
  await get();
  env.PUBLISHERS[0].publication_approved=false;
  assert.equal((await get(503)).error,"reader_unavailable");
  for (const policy of [undefined,[],[source,source],[{...source,verified:false}]]) {
    env.PUBLISHERS=policy;
    await get(503);
  }
});

test("domain mismatch cannot silently remove only one story", async t=>{
  const {insert,commit,get}=fixture(t);
  insert(1);
  insert(2,now,null,"https://elsewhere.example/story");
  commit();
  assert.deepEqual(await get(503),{error:"reader_unavailable"});
});

test("database failure, invalid generation and inconsistent rows are unavailable", async t=>{
  const {env,get}=fixture(t);
  env.NEWS_DB=null;
  await get(503);
  env.NEWS_DB={prepare(){throw new Error("sensitive");}};
  assert.deepEqual(await get(503),{error:"reader_unavailable"});
  for (const results of [[{generated_at:"bad",id:null}],
    [now,now-1].map(generated_at=>({generated_at,record_count:2}))]) {
    env.NEWS_DB={prepare:()=>({all:()=>({success:true,results})})};
    assert.equal((await get(503)).error,"sync_unavailable");
  }
});
