// Local-only integration. Explicit modules, disposable storage, no production configs.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {resolve} from "node:path";
import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {setTimeout as delay} from "node:timers/promises";

const [tools,milo] = process.argv.slice(2);
// Read only compatibility settings. All resource bindings remain synthetic.
const miloConfig = JSON.parse(readFileSync(resolve(milo,"wrangler.jsonc"),"utf8")
  .replace(/^\s*\/\/.*$/gm,""));
assert.equal(typeof miloConfig.compatibility_date,"string");
assert.ok(Array.isArray(miloConfig.compatibility_flags));
assert.ok(miloConfig.compatibility_flags.includes("fetch_redirect_error"));
const {Miniflare,convertV4MiniflareOptions} = createRequire(resolve(tools,"package.json"))("miniflare");
const {stdout} = await promisify(execFile)(process.env.PYTHON, ["-B","-c",`
import json, pathlib, sqlite3, sys, time
sys.path.insert(0, "news-worker")
from signing import sign_request
from snapshot import build_snapshot
from editorial import evaluate

sql = []
for file in sorted(pathlib.Path("migrations").glob("000[1234]_*.sql")):
    statement = ""
    for line in file.read_text().splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            sql.append(statement.strip())
            statement = ""
    assert not statement.strip()
# Synthetic local-only clearance fixtures.
source = dict(
    name="Federal Reserve",
    url="https://www.federalreserve.gov/feeds/press_all.xml",
    verified=True, publication_approved=True,
    priority=8, minutes=30, trust="primary",
    hint="Markets, IPOs & M&A",
    article_clearances={}
)
from editorial import content_digest

now = int(time.time()) - 10

def fixture(i, lower, change):
    url = (
        "https://www.federalreserve.gov/newsevents/"
        f"pressreleases/monetary202409{18+i}a.htm"
    )
    stamp = now+i
    story = evaluate(
        "Federal Reserve announces interest rates cut",
        "Protected synthetic fixture description.",
        url, stamp, source, stamp
    )
    assert story is not None
    source["article_clearances"][story["id"]] = dict(
        digest=content_digest(story),
        rights="board-original-public-domain",
        canonical_url=url,
        reviewed=True,
        reviewed_at=stamp,
        expires_at=stamp+3600,
        lower_percent=lower,
        upper_percent=lower+25,
        change_bp=change
    )
    return story

item = fixture(0, 475, -50)
collection = {item["id"]:item}
for i in range(1,4):
    fresh = fixture(i, 400-i*25, 25)
    collection[fresh["id"]] = fresh
key = bytes(range(32))
def signed(stories, generation):
    wire = build_snapshot({"version":2,"stories":stories}, [source], generated_at=generation)
    req = sign_request(wire, key=key, audience="local", key_id="test")
    req["body"] = wire.decode()
    return req
print(json.dumps(dict(sql=sql, source=source, key=key.hex(),
                      first=signed({item["id"]:item},now), expanded=signed(collection,now+4), empty=signed({},now+5))))
`]);
const {sql,source,key,first,expanded,empty} = JSON.parse(stdout);
const messages = [], outbound = [];
function modules(root, names) {
  return {modulesRoot:resolve(root), modules:names.map(name=>({
    type:"ESModule", path:resolve(root,name), contents:readFileSync(resolve(root,name),"utf8"),
  })), compatibilityDate:"2025-06-01", outboundService:async () => {
    outbound.push("unexpected");
    return new Response(null,{status:403});
  }};
}
const d1Databases = {NEWS_DB:"isolated-news-test"};
const mf = new Miniflare(convertV4MiniflareOptions({
  host:"127.0.0.1", port:0, cf:false, workers:[
    {name:"ingest", ...modules("news-worker",["worker.mjs","contract.mjs","database.mjs"]),
      d1Databases, bindings:{INGEST_ENABLED:"true", INGEST_AUDIENCE:"local",
        INGEST_KEYS:JSON.stringify([["test",key]]), PUBLISHERS:[source]}},
    {name:"a36-news-reader", ...modules(".",["news-reader/worker.mjs","news-worker/contract.mjs"]),
      d1Databases, bindings:{NEWS_READ_ENABLED:"true", ASK_RADAR_ENABLED:"true",PUBLISHERS:[source]}},
    {name:"milo", ...modules(milo,["worker.js","knowledge.js","topics.js","news.js"]),
      compatibilityDate:miloConfig.compatibility_date, compatibilityFlags:miloConfig.compatibility_flags, kvNamespaces:["MILO_KV"],
      durableObjects:{MILO_CLAIMS:{className:"MiloClaims",useSQLite:true}},
      bindings:{NEWS_READ_ENABLED:"true", ASK_RADAR_ENABLED:"true", NEWS_BRIEFINGS_ENABLED:"true", TOPIC_GENERAL_ID:"3", TELEGRAM_BOT_TOKEN:"stub", TELEGRAM_WEBHOOK_SECRET:"offline",
        COMMUNITY_CHAT_ID:"-10", TOPIC_RADAR_ID:"17", BOT_USERNAME:"testbot"},
      serviceBindings:{NEWS_READER:"a36-news-reader"},
      outboundService:async req=>{
        outbound.push(req.url);
        if (req.url !== "https://api.telegram.org/botstub/sendMessage") return new Response(null,{status:403});
        messages.push(await req.json());
        return Response.json({ok:true,result:{message_id:messages.length,chat:{id:-10},message_thread_id:messages.at(-1).message_thread_id}});
      }},
  ],
}));
try {
  await mf.ready;
  const db = await mf.getD1Database("NEWS_DB","ingest");
  assert.ok((await db.batch(sql.map(s=>db.prepare(s)))).every(r=>r.success));
  const ingest = await mf.getWorker("ingest");
  const reader = await mf.getWorker("a36-news-reader");
  const bot = await mf.getWorker("milo");
  const kv = await mf.getKVNamespace("MILO_KV","milo");
  for (const k of ["daily_enabled","holidays_enabled"]) await kv.put("config:"+k,"false");
  const read = () => reader.fetch("https://a36-news-reader/v1/news/recent");
  assert.equal((await read()).status,503);
  async function commit(req) {
    const {path,...init} = req;
    const result = await ingest.fetch("https://ingest.example"+path,init);
    assert.equal((await result.json()).result,"committed");
    const data = await (await read()).json();
    assert.equal(data.generated_at,JSON.parse(req.body).generated_at);
    return data;
  }
  async function command(text) {
    const index = messages.length;
    const response = await bot.fetch("https://milo.example/webhook",{
      method:"POST",headers:{"content-type":"application/json","X-Telegram-Bot-Api-Secret-Token":"offline"},
      body:JSON.stringify({update_id:index+1,message:{message_id:10+index, text,
        chat:{type:"supergroup",id:-10},message_thread_id:17,from:{id:20+index}}}),
    });
    assert.equal(response.status,200);
    assert.equal(await response.text(),"ok");
    for (let i=0;i<100 && messages.length<=index;i++) await delay(25);
    assert.equal(messages.length,index+1,"outbound count "+outbound.length);
    const message = messages[index];
    assert.equal(message.message_thread_id,17);
    assert.equal(message.link_preview_options.is_disabled,true);
    return message.text;
  }
  {
    const data = await commit(first);
    assert.equal(data.stories.length,1);
    const slot = Math.floor(Date.now()/10800000);
    const scheduledTime = slot * 10800000 + (Date.now()%10800000 >= 1800000 ? 1800000 : 0);
    const event = {scheduledTime,cron:"30 * * * *"};
    assert.equal((await bot.scheduled(event)).outcome,"ok");
    for(let i=0;i<100 && !messages.length;i++) await delay(25);
    assert.equal(messages.length,1);
    const message = messages.shift();
    assert.equal(message.message_thread_id,3);
    assert.equal(String(message.chat_id),"-10");
    assert.equal(message.link_preview_options.is_disabled,true);
    assert.match(message.text,/Selected news/);
    assert.ok(message.text.includes(data.stories[0].url));
    const key = "news:briefing:v1:"+slot;
    const hold = JSON.parse(await kv.get(key));
    assert.deepEqual(hold.items,[[data.stories[0].id,data.stories[0].changed_at]]);
    assert.equal(await kv.get(key+":outcome"),hold.attempt+":confirmed");
    await bot.scheduled(event);
    assert.equal(outbound.length,1);
    console.log("PASS scheduled General, confirmed KV receipt, repeated event suppressed");
  }
  assert.match(await command("/news"),/Federal Reserve policy rate decision[\s\S]*monetary20240918a\.htm/);
  const recent = await commit(expanded);
  assert.equal(recent.stories.length,3);
  assert.ok(recent.stories.every(r=>!r.url.includes("monetary20240918a.htm")));
  const latest = await command("/news");
  assert.doesNotMatch(latest,/monetary20240918a/);
  assert.match(latest,/Federal Reserve/);
  const answer = await command("/askradar@testbot lowered");
  assert.match(answer,/Federal Reserve policy rate decision[\s\S]*monetary20240918a\.htm/);
  assert.doesNotMatch(answer,/monetary202409(19|20|21)a/);
  assert.match(await command("/askradar missing"),/No matching recent stories/);
  console.log("PASS three newer stories, bound Ask Radar retrieves fourth, fresh miss");
  assert.equal((await commit(empty)).stories.length,0);
  assert.match(await command("/news"),/No recent stories/);
  assert.equal(outbound.length,6);
  console.log("PASS ingestion, private reader, populated and empty /news with mocked Telegram");
} finally {
  await mf.dispose();
}
