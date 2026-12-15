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
for file in sorted(pathlib.Path("migrations").glob("000[123]_*.sql")):
    statement = ""
    for line in file.read_text().splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            sql.append(statement.strip())
            statement = ""
    assert not statement.strip()
source = dict(name="Public Journal", url="https://journal.example/rss", verified=True,
              publication_approved=True, priority=8, minutes=15, trust="journalism",
              hint="Startups & Funding")
now = int(time.time()) - 10
item = evaluate("Acme raises US$150 million in Series A", "The round was led by Alpha Ventures.",
                "https://journal.example/article", now, source, now)
key = bytes(range(32))
def signed(stories, generation):
    wire = build_snapshot({"version":2,"stories":stories}, [source], generated_at=generation)
    req = sign_request(wire, key=key, audience="local", key_id="test")
    req["body"] = wire.decode()
    return req
print(json.dumps(dict(sql=sql, source=source, key=key.hex(),
                      first=signed({item["id"]:item},now), empty=signed({},now+1))))
`]);
const {sql,source,key,first,empty} = JSON.parse(stdout);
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
      d1Databases, bindings:{NEWS_READ_ENABLED:"true",PUBLISHERS:[source]}},
    {name:"milo", ...modules(milo,["worker.js","knowledge.js","topics.js","news.js"]),
      compatibilityDate:miloConfig.compatibility_date, compatibilityFlags:miloConfig.compatibility_flags, kvNamespaces:["MILO_KV"],
      bindings:{NEWS_READ_ENABLED:"true", TELEGRAM_BOT_TOKEN:"stub", TELEGRAM_WEBHOOK_SECRET:"offline",
        COMMUNITY_CHAT_ID:"-10", TOPIC_RADAR_ID:"17", BOT_USERNAME:"testbot"},
      serviceBindings:{NEWS_READER:"a36-news-reader"},
      outboundService:async req=>{
        outbound.push(req.url);
        if (req.url !== "https://api.telegram.org/botstub/sendMessage") return new Response(null,{status:403});
        messages.push(await req.json());
        return Response.json({ok:true,result:{}});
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
  const read = () => reader.fetch("https://a36-news-reader/v1/news/recent");
  assert.equal((await read()).status,503);
  for (const [index,req] of [first,empty].entries()) {
    const {path,...init} = req;
    const result = await ingest.fetch("https://ingest.example"+path,init);
    assert.equal((await result.json()).result,"committed");
    const data = await (await read()).json();
    assert.equal(data.stories.length,1-index);
    assert.equal(data.generated_at,JSON.parse(req.body).generated_at);
    const response = await bot.fetch("https://milo.example/webhook",{
      method:"POST",headers:{"content-type":"application/json","X-Telegram-Bot-Api-Secret-Token":"offline"},
      body:JSON.stringify({update_id:index+1,message:{message_id:10+index, text:"/news",
        chat:{type:"supergroup",id:-10},message_thread_id:17,from:{id:20+index}}}),
    });
    assert.equal(response.status,200);
    assert.equal(await response.text(),"ok");
    for (let i=0;i<100 && messages.length<=index;i++) await delay(25);
    assert.equal(messages.length,index+1,"outbound count "+outbound.length);
    const message = messages[index];
    assert.equal(message.message_thread_id,17);
    assert.equal(message.link_preview_options.is_disabled,true);
    assert.match(message.text,index ? /No recent stories/ : /Acme raises.*[\s\S]*Public Journal[\s\S]*journal\.example\/article/);
    console.log("PASS ingestion, private reader, bound /news and mocked Telegram, stories",1-index);
  }
  assert.equal(outbound.length,2);
} finally {
  await mf.dispose();
}
