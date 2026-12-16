import json,os,unittest
from pathlib import Path
from unittest.mock import patch
import editorial as e,publication as p,storage,snapshot,news_sqlite,radar
NOW=1726704000
URL="https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm"
class ClearanceTests(unittest.TestCase):
 def setUp(self):
  self.enterContext(patch("time.time",return_value=NOW))
  self.enterContext(patch("socket.getaddrinfo",side_effect=AssertionError))
  self.source=dict(name="Federal Reserve",url="https://www.federalreserve.gov/feeds/press_all.xml",
   hint="Markets, IPOs & M&A",priority=8,trust="primary",minutes=30,verified=True,publication_approved=True)
  self.story=e.evaluate("Federal Reserve announces interest rates cut","Protected feed description.",URL,NOW,self.source,NOW)
  self.record=dict(digest=e.content_digest(self.story),rights="board-original-public-domain",canonical_url=URL,
   reviewed=True,reviewed_at=NOW,expires_at=NOW+3600,lower_percent=475,upper_percent=500,change_bp=-50)
  self.source["article_clearances"]={self.story["id"]:self.record}
  self.sources=[self.source]
  self.state=dict(version=2,stories={self.story["id"]:self.story},blocked={})
  read_text = Path.read_text

  def read_registry(path, *args, **kwargs):
   if path == Path("sources.json"):
    return json.dumps(self.sources)
   return read_text(path, *args, **kwargs)

  self.enterContext(patch.object(Path, "read_text", autospec=True, side_effect=read_registry))
 def test_complete_pipeline(self):
  routes={"community":{"chat_id":-1004309184184,"message_thread_id":2973},
          "channel":{"chat_id":-1003823568979}}
  plan=p.reserve(self.state,routes,NOW,1,sources=self.sources)
  self.assertEqual(len(plan),2)
  prepared=p.prepare_message(self.story,self.sources,NOW)
  message=prepared.text
  self.assertNotIn("Protected",message)
  self.assertIn("50 basis points",message)
  self.assertIn("Board of Governors",message)
  calls=[]
  def request(url,headers=None,payload=None,**kw):
   calls.append(payload)
   result=dict(message_id=len(calls),chat={"id":payload["chat_id"]})
   if "message_thread_id" in payload:result["message_thread_id"]=payload["message_thread_id"]
   return 200,{},json.dumps(dict(ok=True,result=result)).encode()
  with patch.dict(os.environ,{"TELEGRAM_BOT_TOKEN":"123456:"+"x"*32}),patch("publication.request",side_effect=request),patch("publication.time.sleep"):
   p.deliver(self.state,plan,routes,{self.story["id"]:prepared},lambda state:None)
  self.assertEqual(len(calls),2)
  self.assertEqual(calls[0]["text"],calls[1]["text"])
  self.assertEqual(calls[0]["message_thread_id"],2973)
  self.assertNotIn("message_thread_id",calls[1])
  self.assertFalse(p.reserve(self.state,routes,NOW,1,sources=self.sources))
  wire=json.loads(snapshot.build_snapshot(self.state,self.sources,generated_at=NOW))
  self.assertEqual(len(wire["records"]),1)
  self.assertNotIn("Protected",json.dumps(wire))
  self.assertEqual(wire["records"][0]["id"],self.story["id"])
 def test_missing_or_revoked(self):
  for key,value in [("reviewed",False),("rights","unknown"),("digest","0"*64),("expires_at",NOW-1),("lower_percent","475"),("canonical_url",URL+"?x=1")]:
   with self.subTest(key=key):
    old=self.record[key];self.record[key]=value
    self.assertIsNone(e.cleared_copy(self.story,self.sources,NOW))
    self.assertFalse(p.reserve(self.state,{"community":{}},NOW,1,sources=self.sources))
    self.record[key]=old
 def test_mutation_and_expiry(self):
  for field in ("headline","summary","url","feed"):
   bad=dict(self.story);bad[field]+="changed"
   self.assertIsNone(e.cleared_copy(bad,self.sources,NOW))
  self.assertIsNone(e.cleared_copy(self.story,self.sources,NOW+3601))
 def test_unreviewed_and_current_registry(self):
  self.assertIsNone(e.cleared_copy(self.story,[],NOW))
  self.source["publication_approved"]=False
  self.assertIsNone(e.cleared_copy(self.story,self.sources,NOW))
  self.assertFalse(json.loads(snapshot.build_snapshot(self.state,self.sources,generated_at=NOW))["records"])
 def test_no_description_fallback(self):
  with patch("editorial.Path.read_text",return_value="[]"):
   with self.assertRaises(ValueError):e.build_message(self.story,"arbitrary text")

 def test_public_boundaries_use_supplied_evaluation_time(self):
  routes = {"channel": {"chat_id": -1003823568979}}
  with patch("time.time", return_value=NOW + 3601):
   self.assertFalse(e.approved(self.story, self.sources))
   self.assertTrue(e.approved(self.story, self.sources, now=NOW))
   self.assertEqual(len(p.reserve(self.state, routes, NOW, 1, sources=self.sources)), 1)
   row, = storage.qualified_since(self.state, 0, sources=self.sources, now=NOW)
   self.assertTrue(row["publication_eligible"])
   self.assertEqual(json.loads(snapshot.build_snapshot(
       self.state, self.sources, generated_at=NOW))["count"], 1)
   self.assertFalse(list(storage.qualified_since(
       self.state, 0, sources=self.sources, now=NOW + 3601)))
   self.assertEqual(json.loads(snapshot.build_snapshot(
       self.state, self.sources, generated_at=NOW + 3601))["count"], 0)

 def test_scheduled_run_rechecks_clearance_after_checkpoint(self):
  self.state.update(seen={self.story["id"]: NOW}, health={}, hosts={}, archive={},
                    legacy=[], recent_titles=[])
  for change in ("expiry", "revocation"):
   with self.subTest(change=change):
    self.story["delivery"].clear()
    self.record["reviewed"] = True
    env = {"DRY_RUN": "false", "TELEGRAM_CHANNEL_ENABLED": "true",
           "TELEGRAM_COMMUNITY_ENABLED": "false", "TELEGRAM_CHANNEL_CHAT_ID": "-1003823568979",
           "TELEGRAM_BOT_TOKEN": "123456:" + "x" * 32}
    def invalidate(_):
     if change == "expiry":
      clock.return_value = NOW + 3601
     else:
      self.record["reviewed"] = False

    with (patch.dict(os.environ, env, clear=True),
          patch("time.time", return_value=NOW) as clock,
          patch("radar.registry", return_value=self.sources),
          patch("radar.load_state", return_value=self.state),
          patch("radar.poll", return_value=[]),
          patch("radar.save_state", side_effect=invalidate) as checkpoint,
          patch("publication.request") as request):
     with self.assertRaisesRegex(ValueError, "Article clearance required"):
      radar.run()
     checkpoint.assert_called_once_with(self.state)
     request.assert_not_called()
    self.assertEqual(self.story["delivery"], {"channel": "reserved"})
    self.assertNotIn("receipts", self.story)

 def test_rechecks_after_delay_between_destinations(self):
  routes = {"community": {"chat_id": -1004309184184, "message_thread_id": 2973},
            "channel": {"chat_id": -1003823568979}}
  for invalidate in ("expiry", "revocation"):
   with self.subTest(change=invalidate):
    self.story["delivery"].clear()
    self.story.pop("receipts", None)
    self.record["reviewed"] = True
    plan = p.reserve(self.state, routes, NOW, 1, sources=self.sources)
    self.assertEqual(len(plan), 2)
    messages = {self.story["id"]: p.prepare_message(self.story, self.sources, NOW)}

    def delay(_):
     if invalidate == "expiry":
      clock.return_value = NOW + 3601
     else:
      self.record["reviewed"] = False

    first_route = routes["community"]
    receipt = dict(ok=True, result=dict(message_id=42, chat={"id": first_route["chat_id"]},
                                        message_thread_id=first_route["message_thread_id"]))
    with (patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123456:" + "x" * 32}),
          patch("time.time", return_value=NOW) as clock,
          patch("time.sleep", side_effect=delay) as sleep,
          patch("publication.request", return_value=(200, {}, json.dumps(receipt))) as request,
          patch("publication.load_registry", wraps=snapshot.load_registry) as registry):
     checkpoints = []
     with self.assertRaisesRegex(ValueError, "Article clearance required"):
      p.deliver(self.state, plan, routes, messages,
                lambda state: checkpoints.append(dict(self.story["delivery"])))
     sleep.assert_called_once()
     request.assert_called_once()
     self.assertEqual(registry.call_count, 2)
     self.assertEqual(request.call_args.kwargs["payload"]["message_thread_id"], 2973)
    self.assertEqual(checkpoints, [{"community": "sent", "channel": "reserved"}])
    self.assertEqual(self.story["receipts"], {"community": {"message_id": 42, "sent_at": NOW}})
    self.assertEqual(self.story["delivery"], {"community": "sent", "channel": "reserved"})

 def test_current_review_of_changed_content_cannot_replace_reservation(self):
  routes = {"channel": {"chat_id": -1003823568979}}
  plan = p.reserve(self.state, routes, NOW, 1, sources=self.sources)
  messages = {self.story["id"]: p.prepare_message(self.story, self.sources, NOW)}
  self.story["summary"] += " Revised feed description."
  self.record["digest"] = e.content_digest(self.story)
  self.assertEqual(e.build_message(self.story), next(iter(messages.values())).text)
  with patch("publication.request") as request:
   with self.assertRaisesRegex(ValueError, "Reserved article changed"):
    p.deliver(self.state, plan, routes, messages, lambda state: None)
   request.assert_not_called()
  self.assertEqual(self.story["delivery"], {"channel": "reserved"})

 def test_malformed_inputs_cannot_authorize_snapshot_deletion(self):
  db = news_sqlite.initialize()
  self.addCleanup(db.close)
  db.create_function("unixepoch", 0, lambda: NOW + 1)
  original = snapshot.build_snapshot(self.state, self.sources, generated_at=NOW)
  self.assertTrue(news_sqlite.synchronize(db, original, self.sources))

  def contents():
   return [row[0] for row in db.execute("SELECT id FROM news_story")]

  bad_records = ([], {self.story["id"]: None},
                 {self.story["id"]: dict(self.record, expires_at=str(NOW + 1))},
                 {self.story["id"]: dict(self.record, upper_percent=10000)})
  for records in bad_records:
   with self.subTest(records=records):
    sources = [dict(self.source, article_clearances=records)]
    with self.assertRaises(ValueError):
     news_sqlite.synchronize(db, original, sources)
    with self.assertRaises(ValueError):
     snapshot.build_snapshot(self.state, sources, generated_at=NOW + 1)
    self.assertEqual(contents(), [self.story["id"]])

  sources = [dict(self.source, article_clearances={})]
  for change in ({"category": "invalid"}, {"summary": None}, {"related": [None]},
                 {"currency": "USD"}, {"update": []}):
   with self.subTest(change=change):
    bad = dict(self.story, **change)
    with self.assertRaises(ValueError):
     snapshot.build_snapshot(dict(self.state, stories={bad["id"]: bad}),
                             sources, generated_at=NOW + 1)
    self.assertEqual(contents(), [self.story["id"]])
  self.assertEqual(db.execute("SELECT generated_at FROM news_sync").fetchone()[0], NOW)
  empty = snapshot.build_snapshot(self.state, sources, generated_at=NOW + 1)
  self.assertTrue(news_sqlite.synchronize(db, empty, sources))
  self.assertEqual(contents(), [])

 def test_promotion_keeps_canonical_identity_and_requires_new_exact_clearance(self):
  other = dict(self.source, name="Earlier publisher", url="https://example.org/rss",
               article_clearances={}, publication_approved=False)
  earlier = e.evaluate(self.story["headline"], "Earlier description.",
                       "https://example.org/report", NOW, other, NOW)
  state = dict(version=2, stories={}, blocked={}, archive={}, seen={}, legacy=[], recent_titles=[])
  storage.ingest(state, [earlier], NOW, sources=[other])
  key = earlier["id"]
  legacy_id = earlier["legacy_id"]
  old_digest = e.content_digest(earlier)
  old_seen = dict(state["seen"])
  storage.ingest(state, [self.story], NOW + 1, sources=[other, *self.sources])
  promoted, = state["stories"].values()
  self.assertEqual((promoted["id"], promoted["legacy_id"], promoted["discovered"]),
                   (key, legacy_id, NOW))
  self.assertEqual(promoted["url"], URL)
  self.assertEqual(promoted["alias_ids"], [self.story["id"]])
  self.assertTrue(old_seen.items() <= state["seen"].items())
  self.assertIn(self.story["id"], state["seen"])
  routes = {"channel": {"chat_id": -1003823568979}}
  for digest in (None, old_digest, self.record["digest"]):
   with self.subTest(digest=digest):
    if digest is not None:
     self.source["article_clearances"][key] = dict(self.record, digest=digest)
    self.assertFalse(p.reserve(state, routes, NOW + 1, 1, sources=self.sources))
    self.assertFalse(list(storage.qualified_since(state, 0, sources=self.sources, now=NOW + 1)))
    self.assertEqual(json.loads(snapshot.build_snapshot(
        state, self.sources, generated_at=NOW + 1))["count"], 0)
  self.source["article_clearances"][key] = dict(self.record, digest=e.content_digest(promoted))
  self.assertEqual(len(p.reserve(state, routes, NOW + 1, 1, sources=self.sources)), 1)
  row, = json.loads(snapshot.build_snapshot(
      state, self.sources, generated_at=NOW + 1))["records"]
  self.assertEqual(row["id"], key)
  self.assertEqual(row["related"], [])
