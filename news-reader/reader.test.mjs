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
      const stmt=local.prepare(sql);
      return {bind(...args) { stmt.bind(...args); return this; }, all:()=>stmt.execute()};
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

function searchFixture(t) {
  const f=fixture(t);
  f.env.ASK_RADAR_ENABLED="true";
  async function post(body,status=200,options={}) {
    const request=new Request("https://a36-news-reader/v1/news/search"+(options.suffix||""),{
      method:options.method||"POST",headers:{"content-type":"application/json",...options.headers},
      body,duplex:"half",
    });
    const res=await reader.fetch(request,f.env);
    assert.equal(res.status,status);
    assert.equal(res.headers.get("cache-control"),"no-store");
    return res.json();
  }
  return {...f,post,search:(terms,status)=>post(JSON.stringify({terms}),status)};
}

test("search requires separate opt-in, fixed method, path and media type",async t=>{
  const {env,post,search,queries}=searchFixture(t);
  for (const value of [undefined,false,true,"false"]) {
    env.ASK_RADAR_ENABLED=value;
    await search(["ai"],404);
  }
  env.ASK_RADAR_ENABLED="true";
  env.NEWS_READ_ENABLED="false";
  await search(["ai"],404);
  env.NEWS_READ_ENABLED="true";
  await post(undefined,405,{method:"GET"});
  await post("{}",404,{suffix:"?q=ai"});
  await post("{}",415,{headers:{"content-type":"text/plain"}});
  await post("{}",415,{headers:{"content-encoding":"gzip"}});
  assert.equal(queries.length,0);
});

test("malformed JSON, extra fields, SQL, wildcards and excessive input fail before D1",async t=>{
  const {post,search,queries}=searchFixture(t);
  for (const terms of [[],[""],[7],null,"query",["x","y","z","q"],["ai","ai"],["a".repeat(33)],
    ["AI"],["a b"],["%"],["a_b"],["*"],["' OR 1=1 --"],["a;delete"],["https://example.com"],
    ["foo@bar"],["123456"],["cafe\u0301"]]) await search(terms,400);
  for (const body of ["{","null",'{"terms":["ai"],"sql":"q"}','{"terms":[],"terms":["ai"]}',
    new Uint8Array([255]), " ".repeat(513)]) await post(body,400);
  await post("{}",400,{headers:{"content-length":"513"}});
  let pulls=0;
  await post(new ReadableStream({pull(c){pulls++;c.enqueue(new Uint8Array(256));}}),400);
  assert.ok(pulls<=4);
  assert.equal(queries.length,0);
});

test("one bound read finds the oldest eligible story in a full snapshot",async t=>{
  const {db,insert,commit,queries,get,search}=searchFixture(t);
  for (let i=1;i<=256;i++) insert(i,now-i);
  db.prepare("UPDATE news_story SET headline=? WHERE published=?").run("Quantum Computing",now-256);
  commit();
  db.exec("PRAGMA query_only=ON");
  const recent=await get();
  assert.deepEqual(recent.stories.map(r=>Number(r.id)),[1,2,3]);
  const data=await search(["quantum","agents","journal"]);
  assert.equal(data.generated_at,now);
  assert.deepEqual(data.stories.map(r=>Number(r.id)),[256]);
  assert.deepEqual(Object.keys(data.stories[0]),Object.keys(recent.stories[0]));
  assert.equal(queries.length,2);
  assert.ok(!queries[1].includes("quantum"));
  assert.deepEqual((await search(["quantum","missing"])).stories,[]);
  assert.deepEqual((await search(["example"])).stories,[]); // URL excluded
});

test("search ranks headline terms, then time and ID, preserving corrections",async t=>{
  const {db,insert,commit,search}=searchFixture(t);
  for (let i=1;i<=5;i++) insert(i,now-(i===5?60:i===4?10:0),i===5?"corrected":null);
  const update=db.prepare("UPDATE news_story SET headline=?,summary=? WHERE id=?");
  for (let i=1;i<=5;i++) update.run(i===5?"AI ROBOTS":i===1?"Launch":"Robots",
    "ai robots",String(i).padStart(64,"0"));
  commit();
  const data=await search(["ai","robots"]);
  assert.deepEqual(data.stories.map(r=>Number(r.id)),[5,2,3]);
  assert.equal(data.stories[0].correction,true);
  assert.deepEqual(await search(["robots","ai"]),data);
});

test("ASCII case folds and non-ASCII text matches literally",async t=>{
  const {db,insert,commit,search}=searchFixture(t);
  insert(1);
  db.exec("UPDATE news_story SET summary='Café 東京 Web3'");
  commit();
  assert.equal((await search(["café","東京","web3"])).stories.length,1);
  assert.equal((await search(["cafÉ"])).stories.length,0);
});

test("search distinguishes a fresh miss from missing or stale sync and checks expiry",async t=>{
  const {insert,commit,advance,search}=searchFixture(t);
  assert.equal((await search(["headline"],503)).error,"sync_unavailable");
  insert(1,now-50400);
  commit();
  assert.equal((await search(["headline"])).stories.length,1);
  advance(1);
  assert.deepEqual(await search(["headline"]),{version:1,generated_at:now,stories:[]});
  advance(2699);
  await search(["absent"],503);
});

test("search rejects revoked, mismatched and unavailable publisher policy or D1",async t=>{
  const {insert,commit,env,db,search}=searchFixture(t);
  insert(1);
  commit();
  await search(["headline"]);
  env.PUBLISHERS[0].publication_approved=false;
  assert.equal((await search(["headline"],503)).error,"reader_unavailable");
  env.PUBLISHERS=[source];
  db.exec("UPDATE news_story SET url='https://other.example/news'");
  await search(["headline"],503);
  env.PUBLISHERS=[];
  await search(["missing"],503);
  env.PUBLISHERS=[source];
  env.NEWS_DB=null;
  await search(["headline"],503);
});

test("reviewed copy retains its licence notice and disappears at the review cutoff", async t=>{
  const {db,env,insert,commit,get,advance}=fixture(t);
  const summary="An original summary. | Credit: Fixture Author; Go team | Changes: Condensed the facts"
    +" | Rights: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)";
  env.PUBLISHERS=[{...source,name:"Go Blog",url:"https://go.dev/blog/feed.atom"}];
  insert(1,now,null,"https://go.dev/blog/review-fixture");
  db.prepare("UPDATE news_story SET source=?, summary=?, review_expires_at=?")
    .run("Go Blog",summary,now+60);
  commit();
  const [story]=(await get()).stories;
  assert.equal(story.summary,summary);
  assert.equal(story.expires_at,now+60);
  db.prepare("UPDATE news_story SET summary=?").run(summary.replace("creativecommons.org","example.org"));
  assert.deepEqual(await get(503),{error:"reader_unavailable"});
  db.prepare("UPDATE news_story SET summary=?").run(summary);
  advance(60);
  assert.equal((await get()).stories.length,1);
  advance(1);
  assert.equal((await get()).stories.length,0);
});

test("recent and search serve the same confirmed headline link past 14 hours", async t=>{
  const {env,db,insert,commit,get,advance}=fixture(t);
  env.ASK_RADAR_ENABLED="true";
  env.PUBLISHERS=[{...source,verified:false,publication_approved:false}];
  insert(1,now-86400);
  db.exec("UPDATE news_story SET headline_link=1, importance=25");
  commit();
  const expected=await get();
  assert.equal(expected.stories.length,1);
  assert.equal(expected.stories[0].expires_at,now);
  const response=await reader.fetch(new Request("https://a36-news-reader/v1/news/search",{
    method:"POST", headers:{"Content-Type":"application/json"}, body:'{"terms":["headline"]}',
  }),env);
  assert.equal(response.status,200);
  assert.deepEqual(await response.json(),expected);
  env.PUBLISHERS[0].enabled=false;
  await get(503);
  env.PUBLISHERS[0].enabled=true;
  advance(1);
  assert.deepEqual((await get()).stories,[]);
});
