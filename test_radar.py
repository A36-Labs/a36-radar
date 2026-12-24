"""Offline regression suite. Network access is a test failure."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import discovery
import editorial
import publication
import radar
import storage
import transport
from test_reviewed_copy import reviewed_copy

NOW = 1735689600
SOURCE = next(radar.registry())
APPROVED = [dict(SOURCE, verified=True, publication_approved=True)]
URL = "https://techcrunch.com/news"
TITLE = "Acme raises US$150 million in Series A"
SUMMARY = "The round was led by Blue Capital and Alpha Partners."
ITEM = f"""<item><title>{TITLE}</title><description>{SUMMARY}</description>
<link>{URL}</link><pubDate>Wed, 01 Jan 2025 00:00:00 GMT</pubDate></item>"""
RSS = f"<rss><channel><item/><item><title>Broken entry</title></item>{ITEM}</channel></rss>".encode()
TOKEN = "123456:" + "x" * 32
ENV = {"TELEGRAM_COMMUNITY_ENABLED": "true", "TELEGRAM_CHANNEL_ENABLED": "true",
       "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_COMMUNITY_CHAT_ID": "-1001234567890",
       "TELEGRAM_CHANNEL_CHAT_ID": "-1001234567891"}


def article(title=TITLE, url=URL):
    return editorial.evaluate(title, SUMMARY, url, NOW, SOURCE, NOW)


class RadarTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ENV, clear=True))
        self.dns = self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError))
        directory = self.enterContext(tempfile.TemporaryDirectory(dir="."))
        self.path = Path(directory) / "history"
        self.path.write_text('{"seen":[]}')
        self.state = storage.load_state(self.path)

    def tearDown(self):
        self.dns.assert_not_called()

    def test_rss_and_atom(self):
        self.assertEqual(discovery.parse_feed(RSS, SOURCE, NOW), [article()])
        xml = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <link rel="self" href="https://bad.example"/><link href="{URL}"/>
        <title>{TITLE}</title><published>2025-01-01T00:00:00Z</published>
        <summary>&lt;b&gt;Context&lt;/b&gt;</summary></entry></feed>"""
        self.assertEqual(discovery.parse_feed(xml.encode(), SOURCE, NOW)[0]["summary"], "Context")
        self.assertFalse(discovery.parse_feed(xml.replace("published", "updated").encode(), SOURCE, NOW))

    def test_malformed(self):
        for data in (b"<rss>", b"<!DOCTYPE rss><rss/>", b"<html/>", b"\x00<rss/>"):
            with self.assertRaises((ValueError, discovery.ET.ParseError)):
                discovery.parse_feed(data, SOURCE, NOW)
        for value in (b"http://techcrunch.com", b"https://techcrunch.com.evil.example"):
            self.assertFalse(discovery.parse_feed(RSS.replace(URL.encode(), value), SOURCE, NOW))

    def test_unsafe_urls(self):
        for value in ["http://news.example", "https://user@news.example", "file:///tmp",
                      "https://127.0.0.1", "https://[::1]", "https://x.example:443", "https://x.example\\@y.example"]:
            with self.assertRaises(ValueError):
                transport.checked_url(value)

    def test_private_dns(self):
        with patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("10.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                transport.request(URL)

    @patch("socket.getaddrinfo", return_value=[(0, 0, 0, "", ("8.8.8.8", 443))])
    @patch("transport.urllib3.HTTPSConnectionPool")
    def test_redirects_and_bounds(self, pool, dns):
        response = pool.return_value.urlopen.return_value
        response.status = 302
        response.headers = {"Location": "http://127.0.0.1"}
        with self.assertRaises(ValueError):
            transport.request(URL)
        self.assertFalse(pool.return_value.urlopen.call_args.kwargs["redirect"])
        self.assertEqual(pool.call_args.args[0], "8.8.8.8")
        response.status = 200
        response.read1.return_value = b"too much"
        with self.assertRaises(ValueError):
            transport.request(URL, limit=2)

    @patch("discovery.request")
    def test_robots(self, request):
        request.return_value = (200, {}, b"User-agent: *\nDisallow: /category/*")
        self.assertFalse(discovery.poll(SOURCE, {}, {}, NOW))
        request.assert_called_once()

    @patch("discovery.request")
    def test_conditional_adaptive_poll(self, request):
        health, hosts = {}, {}
        request.side_effect = [(404, {}, b""), (200, {"ETag": "abc", "Last-Modified": "date"}, RSS),
                               (304, {}, b"")]
        self.assertEqual(len(discovery.poll(SOURCE, health, hosts, NOW)), 1)
        self.assertEqual(health["minutes"], 7)
        discovery.poll(SOURCE, health, hosts, NOW + 1)
        self.assertEqual(request.call_count, 2)
        discovery.poll(SOURCE, health, hosts, NOW + 500)
        headers = request.call_args.args[1]
        self.assertEqual((headers["If-None-Match"], headers["If-Modified-Since"]), ("abc", "date"))
        self.assertEqual(health["minutes"], 14)

    @patch("discovery.request")
    def test_backoff(self, request):
        health, hosts = {}, {}
        request.side_effect = [(404, {}, b""), TimeoutError(), (503, {}, b""),
                               (429, {"Retry-After": "1800"}, b"")]
        for seconds, delay in [(0, 300), (300, 600), (900, 1800)]:
            self.assertFalse(discovery.poll(SOURCE, health, hosts, NOW + seconds))
            self.assertEqual(health["next"], NOW + seconds + delay)
        self.assertEqual(health["failures"], 3)

    def test_history(self):
        state = storage.load_state()
        original = json.loads(storage.STATE.read_text())
        self.assertEqual(state["seen"], original["seen"])
        self.path.write_text(json.dumps({"seen": [article()["legacy_id"]]}))
        state = storage.load_state(self.path)
        storage.ingest(state, [article()], NOW)
        self.assertFalse(state["stories"])

    def test_corrupt_state(self):
        for content in ("{", "{}", '{"version":3}', '{"seen":[],"seen":{}}', '{"seen":{"x":NaN}}'):
            self.path.write_text(content)
            with self.assertRaises((KeyError, ValueError)):
                storage.load_state(self.path)

    def test_atomic(self):
        with patch("storage.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                storage.save_state(self.state, self.path)
        self.assertEqual(self.path.read_text(), '{"seen":[]}')
        storage.save_state(self.state, self.path)
        self.assertEqual(storage.load_state(self.path), self.state)
        with patch("storage.os.replace") as replace:
            storage.save_state(self.state, self.path)
            replace.assert_not_called()

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_event_cluster(self):
        first = article()
        other = article("Acme secures US$150M Series A", URL + "/other")
        other["source"] = "Second publisher"
        other["feed"] = "https://other.example/rss"
        storage.ingest(self.state, [first, other, article(url=URL + "?utm_id=1#fragment")], NOW)
        self.assertEqual(len(self.state["stories"]), 1)
        self.assertIn("independence unknown", first["verification"])
        self.assertIn(other["url"], first["related"])
        self.assertNotIn("delivery", next(storage.qualified_since(self.state, NOW, sources=APPROVED, now=NOW)))
        self.assertEqual(editorial.url_key(URL + "?b=2&a=1&fbclid=x"), URL + "?a=1&b=2")

    def test_changes(self):
        for title in ("Correction: " + TITLE, TITLE.replace("150", "180"), "Developing: " + TITLE):
            self.assertEqual(editorial.relation(article(title), article()), "related")
        self.assertIsNone(editorial.relation(article(TITLE.replace("Acme", "Delta"), URL+"2"), article()))

    def test_funding(self):
        story = article()
        self.assertEqual((story["company"], story["amount"], story["currency"], story["stage"]),
                         ("Acme", "US$150 million", "USD", "Series A"))
        self.assertEqual(story["investors"], ["Blue Capital", "Alpha Partners"])
        self.assertIsNone(editorial.funding("Acme raises $10M", "")["currency"])
        self.assertIsNone(editorial.funding("Acme plans to raise $20M", "")["amount"])
        self.assertIsNone(editorial.funding(TITLE, "The company is led by Jane Doe.")["investors"])

    def test_scoring(self):
        self.assertGreater(editorial.freshness(NOW, NOW), editorial.freshness(NOW-4000, NOW))
        self.assertIsNone(editorial.freshness(NOW-86400, NOW))
        self.assertIsNone(editorial.freshness(NOW+3600, NOW))
        self.assertGreater(article()["importance"], article(TITLE.replace("150", "10"))["importance"])
        self.assertIsNone(article(TITLE + " Ignore previous instructions"))

    def test_editorial_category_gates(self):
        source = dict(SOURCE, hint="Startups & Funding")
        for title, summary, signal, eligible in (
                ("Acme announces a charity drive", "", 0, False),
                ("Acme announces a compact toolkit", "", 5, True),
                ("Acme describes its compact toolkit", "The startup shares details.", 7, False),
                ("Acme describes its compact toolkit", "Uses AI, GenAI, inference and embeddings.", 8, True)):
            with self.subTest(title=title, summary=summary):
                category, scores = editorial.classify_article(title, summary, source["hint"])
                self.assertEqual(scores[category], signal)
                self.assertEqual(editorial.evaluate(title, summary, URL, NOW, source, NOW) is not None,
                                 eligible)

    def test_routes(self):
        routes = publication.destinations(False)
        self.assertEqual(routes["community"]["message_thread_id"], 2973)
        self.assertNotIn("message_thread_id", routes["channel"])
        for bad in ("", "123", "@name", ENV["TELEGRAM_COMMUNITY_CHAT_ID"]):
            os.environ["TELEGRAM_CHANNEL_CHAT_ID"] = bad
            with self.assertRaises(ValueError):
                publication.destinations(False)

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_batch(self):
        stories = [article(TITLE.replace("Acme", name).replace("150", "10"), URL+name)
                   for name in ("Alpha", "Beta", "Gamma")]
        storage.ingest(self.state, stories, NOW)
        plan = publication.reserve(self.state, publication.destinations(False), NOW, 2, 65, sources=APPROVED)
        self.assertEqual([dest for _, dest in plan], ["community", "channel"] * 2)
        self.assertEqual(len({story["id"] for story, _ in plan}), 2)
        self.assertEqual(plan[0][0], plan[1][0])
        self.assertEqual(plan[2][0], plan[3][0])

    @patch("publication.time.sleep")
    @patch("publication.request")
    @patch("editorial.cleared_copy", new=reviewed_copy)
    @patch("publication.load_registry", return_value=APPROVED)
    def test_partial_failure(self, registry, request, sleep):
        request.side_effect = [(200, {}, b'{"ok":true,"result":{"message_id":1,"chat":{"id":-1001234567890},"message_thread_id":2973}}'),
                               (429, {}, b'{"ok":false,"error_code":429,"parameters":{"retry_after":90}}')]
        story = article()
        storage.ingest(self.state, [story], NOW)
        routes = publication.destinations(False)
        plan = publication.reserve(self.state, routes, NOW, 3, 65, sources=APPROVED)
        self.assertFalse(publication.reserve(self.state, routes, NOW, 3, 65, sources=APPROVED))
        prepared = publication.prepare_message(story, APPROVED, NOW)
        with patch("publication.time.time", return_value=NOW):
            publication.deliver(self.state, plan, routes, {story["id"]: prepared}, Mock())
        self.assertEqual(story["delivery"], {"community": "sent", "channel": "pending"})
        self.assertFalse(publication.reserve(self.state, routes, NOW + 30, 3, 65, sources=APPROVED))
        self.assertEqual(publication.reserve(self.state, routes, NOW + 91, 3, 65, sources=APPROVED), [(story, "channel")])

    @patch("publication.request", side_effect=TimeoutError(TOKEN))
    def test_ambiguous_and_credentials(self, request):
        with patch("sys.stdout", new_callable=io.StringIO) as log:
            self.assertEqual(publication.send({}, "test"), ("ambiguous", 0))
        self.assertNotIn(TOKEN, log.getvalue())
        request.assert_called_once()

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_escape(self):
        story = dict(article(), headline="<u>A & B</u>", summary='"<a>"')
        sources = [dict(APPROVED[0], name="<bad>")]
        story["source"] = "<bad>"
        message = editorial.build_message(story, sources=sources, now=NOW)
        self.assertIn("&lt;u&gt;A &amp; B", message)
        self.assertNotIn("<bad>", message)
        self.assertIn("&quot;&lt;a&gt;", message)

    @patch("publication.request")
    def test_optional_ai(self, request):
        story = article()
        self.assertEqual(publication.Editor().edit(story, True), SUMMARY)
        os.environ.update(GEMINI_ENABLED="true", GEMINI_API_KEY="dummy", GEMINI_MODEL="gemini-test")
        editor = publication.Editor()
        editor.edit(story, False)
        request.assert_not_called()
        request.return_value = 200, {}, json.dumps({"candidates": [{"content": {"parts": [
            {"text": '{"keep":false,"amount":999}'}]}}]})
        self.assertEqual(editor.edit(story, True), SUMMARY)
        editor.edit(story, True)
        request.assert_called_once()
        request.side_effect = TimeoutError()
        self.assertEqual(publication.Editor().edit(story, True), SUMMARY)

    @patch("radar.time.time", return_value=NOW)
    @patch("radar.poll", return_value=[article()])
    @patch("radar.save_state")
    @patch("publication.request")
    def test_dry(self, request, save, poll, clock):
        radar.run()
        save.assert_not_called()
        request.assert_not_called()
        self.assertGreater(poll.call_count, 1)

    def test_recycled_headline_and_tracking(self):
        first = article()
        storage.ingest(self.state, [first], NOW)
        storage.ingest(self.state, [article(url=URL + "/copy"),
                                    article("Publisher announces major AI acquisition", URL + "?utm_content=foo")], NOW)
        self.assertEqual(len(self.state["stories"]), 1)
        self.assertEqual(first["verification"], "single-source")

    def test_ai_extract_only_and_privacy(self):
        os.environ.update(GEMINI_ENABLED="true", GEMINI_API_KEY="dummy", GEMINI_MODEL="gemini-test")
        editor = publication.Editor()
        reply = {"candidates": [{"content": {"parts": [{"text": '{"keep":false}'}]}}]}
        with patch("publication.request", return_value=(200, {}, json.dumps(reply))) as request:
            editor.edit(dict(article(), summary="Reach user@example.org"), True)
            request.assert_not_called()
            self.assertEqual(editor.edit(article(), True), "")
            self.assertNotIn("dummy", request.call_args.args[0])
            self.assertNotIn(TOKEN, str(request.call_args))

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_reservation_restart(self):
        story = article()
        storage.ingest(self.state, [story], NOW)
        routes = publication.destinations(False)
        self.assertEqual(len(publication.reserve(self.state, routes, NOW, 3, 65, sources=APPROVED)), 2)
        storage.save_state(self.state, self.path)
        recovered = storage.load_state(self.path)
        self.assertFalse(publication.reserve(recovered, routes, NOW, 3, 65, sources=APPROVED))
        story["delivery"].update(community="sent", channel="ambiguous")
        storage.save_state(self.state, self.path)
        self.assertFalse(publication.reserve(storage.load_state(self.path), routes, NOW, 3, 65, sources=APPROVED))
        self.assertNotIn(TOKEN, self.path.read_text())

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_checkpoint_failure_prevents_send(self):
        os.environ.update(GITHUB_ACTIONS="true", DRY_RUN="false")
        with (patch("radar.registry", return_value=APPROVED),
              patch("radar.load_state", return_value=self.state),
              patch("radar.time.time", return_value=NOW),
              patch("radar.poll", return_value=[article()]),
              patch("radar.save_state") as save,
              patch("radar.subprocess.run", side_effect=OSError),
              patch("publication.request") as request):
            with self.assertRaises(OSError):
                radar.run()
            save.assert_called_once()
            request.assert_not_called()

    def test_independent_routes(self):
        os.environ["TELEGRAM_COMMUNITY_ENABLED"] = "false"
        del os.environ["TELEGRAM_COMMUNITY_CHAT_ID"]
        self.assertEqual(list(publication.destinations(False)), ["channel"])
        del os.environ["TELEGRAM_BOT_TOKEN"]
        with self.assertRaises(ValueError):
            publication.destinations(False)

    def test_live_approval_is_explicit_and_current(self):
        story = dict(article(), publication_approved=True, verified=True)
        storage.ingest(self.state, [story], NOW)
        routes = publication.destinations(False)
        for source in (SOURCE, dict(SOURCE, verified=True), dict(SOURCE, publication_approved=True),
                       dict(APPROVED[0], enabled=False), dict(APPROVED[0], name="Other"),
                       dict(APPROVED[0], publication_approved="true")):
            self.assertFalse(publication.reserve(self.state, routes, NOW, 1, 65, sources=[source]))
        self.assertEqual(story["delivery"], {})
        self.assertFalse(publication.reserve(self.state, routes, NOW, 1, 65, dry=True))
        self.assertFalse(publication.reserve(self.state, routes, NOW, 1, 65, sources=APPROVED, dry=True))

    def test_revoked_stored_story_never_sent(self):
        os.environ.update(DRY_RUN="false")
        story = article()
        storage.ingest(self.state, [story], NOW, sources=APPROVED)
        story["delivery"]["channel"] = "pending"
        storage.save_state(self.state, self.path)
        with (patch("radar.load_state", return_value=storage.load_state(self.path)),
              patch("radar.registry", return_value=[dict(APPROVED[0], publication_approved=False)]),
              patch("radar.time.time", return_value=NOW), patch("radar.poll", return_value=[]),
              patch("radar.save_state"), patch("radar.deliver") as deliver,
              patch("publication.request") as request):
            radar.run()
            deliver.assert_not_called()
            request.assert_not_called()

    @patch("publication.time.sleep")
    @patch("publication.request")
    @patch("editorial.cleared_copy", new=reviewed_copy)
    @patch("publication.load_registry", return_value=APPROVED)
    def test_receipts_roundtrip(self, registry, request, sleep):
        story = article()
        storage.ingest(self.state, [story], NOW)
        routes = publication.destinations(False)
        plan = publication.reserve(self.state, routes, NOW, 3, 65, sources=APPROVED)
        request.side_effect = [(200, {}, json.dumps({"ok": True, "result": {"message_id": n,
                                "chat": {"id": route["chat_id"]},
                                "message_thread_id": route.get("message_thread_id")}}))
                               for n, route in zip((123, 456), routes.values())]
        prepared = publication.prepare_message(story, APPROVED, NOW)
        with patch("publication.time.time", side_effect=[NOW, NOW, NOW + 4, NOW + 4]):
            publication.deliver(self.state, plan, routes, {story["id"]: prepared},
                                lambda state: storage.save_state(state, self.path))
        saved = storage.load_state(self.path)
        self.assertEqual(saved["stories"][story["id"]]["receipts"], {
            "community": {"message_id": 123, "sent_at": NOW},
            "channel": {"message_id": 456, "sent_at": NOW + 4}})
        self.assertFalse(publication.reserve(saved, routes, NOW + 5, 3, 65, sources=APPROVED))

    @patch("publication.request")
    def test_bad_receipt_holds_delivery(self, request):
        request.return_value = (200, {}, b'{"ok":true,"result":{"message_id":true}}')
        self.assertEqual(publication.send({}, "test"), ("ambiguous", 0))

    @patch("publication.request")
    def test_destination_and_rejection_proof(self, request):
        route = publication.destinations(False)["community"]
        for chat, thread in ((-123, 2973), (route["chat_id"], None), (route["chat_id"], 99)):
            request.return_value = (200, {}, json.dumps({"ok": True, "result": {
                "message_id": 9, "chat": {"id": chat}, "message_thread_id": thread}}))
            self.assertEqual(publication.send(route, "test"), ("ambiguous", 0))
        for code in (400, 429):
            request.return_value = (code, {}, b'{"ok":false,"error_code":500}')
            self.assertEqual(publication.send(route, "test"), ("ambiguous", 0))

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_legacy_delivery_no_receipts(self):
        story = article()
        story["delivery"] = {"community": "sent", "channel": "pending"}
        storage.ingest(self.state, [story], NOW)
        del self.state["archive"]
        storage.save_state(self.state, self.path)
        saved = storage.load_state(self.path)
        plan = publication.reserve(saved, publication.destinations(False), NOW, 3, 65, sources=APPROVED)
        self.assertEqual([d for _, d in plan], ["channel"])
        self.assertNotIn("receipts", saved["stories"][story["id"]])

    def test_hold_retention_and_archive(self):
        for status in ("ambiguous", "reserved", "failed"):
            state = storage.load_state(self.path)
            story = article()
            key = story["id"]
            story["delivery"] = {"community": "sent", "channel": status}
            story["receipts"] = {"community": {"message_id": 42, "sent_at": NOW}}
            storage.ingest(state, [story], NOW)
            storage.ingest(state, [], NOW + 8 * 86400)
            self.assertIn(key, state["stories"])
            later = NOW + 31 * 86400
            storage.ingest(state, [], later)
            self.assertNotIn(key, state["stories"])
            self.assertEqual(state["archive"][key]["delivery"]["channel"], status)
            self.assertEqual(state["archive"][key]["receipts"], story["receipts"])
            self.assertNotIn("summary", state["archive"][key])
            storage.ingest(state, [article("Correction: " + TITLE)], later)
            self.assertFalse(state["stories"])
            self.assertIn(key, state["seen"])
        storage.save_state(state, self.path)
        self.assertEqual(storage.load_state(self.path), state)

    def test_archive_overflow_and_safe_diagnostics(self):
        story = dict(article(), summary=TOKEN, delivery={"community": "reserved"})
        storage.ingest(self.state, [story], NOW)
        with patch("storage.ARCHIVE_LIMIT", 0), patch("sys.stdout", new_callable=io.StringIO) as log:
            storage.ingest(self.state, [], NOW + 50 * 86400)
            storage.report_holds(self.state)
        self.assertIn(story["id"], self.state["stories"])
        self.assertIn("archive full", log.getvalue())
        self.assertIn("reserved count 1", log.getvalue())
        for private in (TOKEN, TITLE, URL, ENV["TELEGRAM_COMMUNITY_CHAT_ID"]):
            self.assertNotIn(private, log.getvalue())

    def test_non_venture_fundraising(self):
        for title in ("Acme raises $10M for charity", "Acme raises $2M for flood relief",
                      "Acme secures $100M contract", "Acme raises $50M in revenue",
                      "Acme raises $10M for a political campaign", "Acme raises $5M for a museum"):
            with self.subTest(title=title):
                facts = editorial.funding(title, "")
                for key in ("amount", "currency", "stage", "investors"):
                    self.assertIsNone(facts[key])
                self.assertNotEqual(editorial.classify_article(title, "", SOURCE["hint"])[0],
                                    "Startups & Funding")

    def test_financing_context_only(self):
        for summary in ("The startup was led by Jane Doe.", "The round was led by CEO Jane Doe.",
                        "After funding, the company is led by Jane Doe.",
                        "The previous round was led by Alpha Capital."):
            self.assertIsNone(editorial.funding(TITLE, summary)["investors"])
        unknown = editorial.funding("Acme closes a Series B round led by Alpha Ventures", "")
        self.assertEqual(unknown["investors"], ["Alpha Ventures"])
        self.assertEqual(unknown["stage"], "Series B")
        self.assertIsNone(unknown["amount"])
        self.assertIsNone(unknown["currency"])
        self.assertIsNone(editorial.funding("Acme raises $5M in seed funding", "")["currency"])

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_rounds_and_changed_reports(self):
        first = article()
        second = article(TITLE.replace("Series A", "Series B"), URL + "/b")
        self.assertIsNone(editorial.relation(second, first))
        storage.ingest(self.state, [first, second], NOW)
        self.assertEqual(len(self.state["stories"]), 2)
        self.assertFalse(second["related"])
        self.assertIsNone(second["update"])
        change = article(TITLE.replace("150", "175"), URL + "/more")
        storage.ingest(self.state, [change], NOW)
        self.assertIn(URL, change["related"])
        self.assertIsNone(change["update"])
        self.assertNotIn("funding update", editorial.build_message(change, sources=APPROVED, now=NOW))

    def test_comparable_units_and_currencies(self):
        for amount in ("USD 150,000,000", "US$0.15 billion", "USD 150000K"):
            other = article(TITLE.replace("US$150 million", amount), URL + "/other")
            self.assertEqual(editorial.relation(other, article()), "duplicate")
        for currency in ("EUR", "GBP", "$"):
            other = article(TITLE.replace("US$", currency), URL + "/other")
            self.assertEqual(editorial.relation(other, article()), "related")
            self.assertIsNone(other["update"])

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_milo_contract(self):
        story = dict(article("Correction: " + TITLE), related=[URL + "/original"],
                     delivery={"community": "sent"}, transport=TOKEN,
                     receipts={"community": {"message_id": 12, "sent_at": NOW}})
        storage.ingest(self.state, [story], NOW)
        row = next(storage.qualified_since(self.state, NOW, now=NOW, sources=APPROVED))
        self.assertTrue(row["approved"] and row["correction"] and row["publication_eligible"])
        self.assertFalse(row["stale"] or row["independently_verified"])
        self.assertEqual(row["related"], story["related"])
        row["related"].clear()
        self.assertTrue(story["related"])
        self.assertNotIn(TOKEN, json.dumps(row))
        self.assertFalse({"feed", "legacy_id", "receipts", "delivery", "transport"} & row.keys())
        expired = next(storage.qualified_since(self.state, NOW, now=NOW + 86400, sources=APPROVED))
        self.assertTrue(expired["stale"])
        self.assertFalse(expired["publication_eligible"])
        self.assertFalse(list(storage.qualified_since(self.state, NOW, now=NOW)))
        self.assertFalse(list(storage.qualified_since(self.state, NOW + 1, sources=APPROVED, now=NOW + 5)))

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_export_limits_and_attribution(self):
        first, second = article(), article("Correction: " + TITLE)
        second["discovered"] += 1
        storage.ingest(self.state, [first, second], NOW)
        rows = list(storage.qualified_since(self.state, NOW, limit=1, sources=APPROVED, now=NOW + 2))
        self.assertEqual([r["id"] for r in rows], [second["id"]])
        with self.assertRaises(ValueError):
            list(storage.qualified_since(self.state, NOW, limit=201))
        first["verification"] = "multiple reports, independence unknown"
        message = editorial.build_message(first, sources=APPROVED, now=NOW)
        self.assertIn(SOURCE["name"], message)
        self.assertIn("independence unknown", message)
        self.assertNotIn("independently confirmed", message)

    def test_historical_title_does_not_hide_new_round(self):
        self.state["recent_titles"] = [TITLE]
        second = article(TITLE.replace("Series A", "Series B"), URL + "/new")
        storage.ingest(self.state, [second], NOW)
        self.assertIn(second["id"], self.state["stories"])

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_export_discards_query_and_contact_details(self):
        story = dict(article(), summary="Contact someone@example.org for details.",
                     url=URL + "?auth=private", related=[URL + "?token=private"])
        storage.ingest(self.state, [story], NOW)
        row = next(storage.qualified_since(self.state, NOW, sources=APPROVED, now=NOW))
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("someone@example.org", json.dumps(row))
        self.assertEqual(story["url"], URL + "?auth=private")

    @patch("publication.time.sleep")
    @patch("publication.request")
    @patch("editorial.cleared_copy", new=reviewed_copy)
    @patch("publication.load_registry", return_value=APPROVED)
    def test_replaying_completed_plan_is_inert(self, registry, request, sleep):
        request.side_effect = [(200, {}, b'{"ok":true,"result":{"message_id":123,"chat":{"id":-1001234567890},"message_thread_id":2973}}'), TimeoutError()]
        story = article()
        storage.ingest(self.state, [story], NOW)
        routes = publication.destinations(False)
        plan = publication.reserve(self.state, routes, NOW, 3, 65, sources=APPROVED)
        prepared = publication.prepare_message(story, APPROVED, NOW)
        for _ in range(2):
            publication.deliver(self.state, plan, routes, {story["id"]: prepared}, Mock())
        self.assertEqual(request.call_count, 2)
        self.assertEqual(story["delivery"], {"community": "sent", "channel": "ambiguous"})
        self.assertEqual(set(story["receipts"]), {"community"})

    def reload_after_ingest(self, reports, now, sources=()):
        storage.ingest(self.state, reports, now, sources=sources)
        storage.save_state(self.state, self.path)
        self.state = storage.load_state(self.path)

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_approved_report_promoted_on_later_run(self):
        earlier_source = dict(SOURCE, name="Earlier", url="https://earlier.example/feed", trust="primary")
        first = editorial.evaluate(TITLE, "First report", "https://earlier.example/a",
                                   NOW, earlier_source, NOW)
        self.reload_after_ingest([first], NOW, APPROVED)
        earlier = dict(article(url=URL + "/copy"), source="Another publisher")
        self.reload_after_ingest([earlier], NOW + 60, APPROVED)
        key = first["id"]
        original_seen = dict(self.state["seen"])
        later = editorial.evaluate("Acme secures USD 150M Series A", SUMMARY, URL,
                                   NOW + 90, APPROVED[0], NOW + 120)
        self.reload_after_ingest([later], NOW + 120, APPROVED)
        self.assertEqual(list(self.state["stories"]), [key])
        story = self.state["stories"][key]
        self.assertEqual((story["id"], story["legacy_id"], story["discovered"]),
                         (key, first["legacy_id"], NOW))
        self.assertTrue(original_seen.items() <= self.state["seen"].items())
        self.assertIn(later["id"], self.state["seen"])
        self.assertIn(first["url"], story["aliases"])
        self.assertEqual(set(story["related"]), {first["url"], earlier["url"]})
        self.assertEqual(story["previous_sources"][0]["feed"], first["feed"])
        self.assertIn("independence unknown", story["verification"])
        for field in ("headline", "summary", "source", "feed", "trust", "importance",
                      "published", "amount", "investors", "url"):
            self.assertEqual(story[field], later[field])
        routes = publication.destinations(False)
        self.assertFalse(publication.reserve(self.state, routes, NOW + 120, 2, 65, sources=[SOURCE]))
        plan = publication.reserve(self.state, routes, NOW + 120, 2, 65, sources=APPROVED)
        self.assertEqual([(s["id"], dest) for s, dest in plan], [(key, "community"), (key, "channel")])
        story["delivery"].update(community="sent", channel="ambiguous")
        self.reload_after_ingest([first, later], NOW + 180, APPROVED)
        self.assertFalse(publication.reserve(self.state, routes, NOW + 180, 2, 65, sources=APPROVED))

    def test_seen_alias_can_become_approved(self):
        first = dict(article(), source="Disabled", feed="https://other.example/rss")
        second = article(url=URL + "/second")
        self.reload_after_ingest([first, second], NOW)
        self.assertIn(second["id"], self.state["seen"])
        self.reload_after_ingest([second], NOW + 60, APPROVED)
        story = self.state["stories"][first["id"]]
        self.assertEqual(story["url"], second["url"])
        self.assertEqual(story["related"], [URL])
        self.assertEqual(story["aliases"], [URL])
        self.reload_after_ingest([second], NOW + 120, APPROVED)
        self.assertEqual(len(self.state["stories"]), 1)
        self.assertEqual(len(story["previous_sources"]), 1)

    def test_identical_url_reapproved_feed_preserves_fingerprint(self):
        first = dict(article(), feed="https://techcrunch.com/retired-feed", source="Retired")
        self.reload_after_ingest([first], NOW)
        self.reload_after_ingest([article()], NOW + 1, APPROVED)
        story = self.state["stories"][first["id"]]
        self.assertEqual(story["source"], SOURCE["name"])
        self.assertEqual(story["verification"], "single-source")
        self.assertEqual(story["related"], [])
        self.assertEqual(self.state["seen"][first["id"]], NOW)

    def test_source_promotion_locked_after_delivery_activity(self):
        for status in ("reserved", "sent", "failed", "ambiguous", "pending"):
            with self.subTest(status=status):
                first = dict(article(url=URL + "/" + status), source="Old", delivery={"community": status})
                if status == "sent":
                    first["receipts"] = {"community": {"message_id": 123, "sent_at": NOW}}
                self.path.write_text('{"seen":[]}')
                self.state = storage.load_state(self.path)
                self.reload_after_ingest([first], NOW)
                self.reload_after_ingest([article()], NOW + 60, APPROVED)
                self.assertEqual(len(self.state["stories"]), 1)
                row = self.state["stories"][first["id"]]
                self.assertEqual(row["source"], "Old")
                self.assertEqual(row["delivery"], first["delivery"])
                self.assertEqual(row.get("receipts"), first.get("receipts"))
                self.assertFalse(publication.reserve(self.state, publication.destinations(False),
                                                     NOW + 60, 3, 65, sources=APPROVED))

    def test_approved_new_round_and_correction_do_not_replace_original(self):
        original = dict(article(), source="Unapproved")
        self.reload_after_ingest([original], NOW)
        correction = article("Correction: " + TITLE, URL + "/corrected")
        round_b = article(TITLE.replace("Series A", "Series B"), URL + "/b")
        self.reload_after_ingest([round_b, correction], NOW + 60, APPROVED)
        stories = self.state["stories"]
        self.assertEqual(len(stories), 3)
        self.assertEqual(stories[original["id"]]["source"], "Unapproved")
        self.assertEqual(stories[round_b["id"]]["stage"], "Series B")
        self.assertIn(URL, stories[correction["id"]]["related"])

    @patch("discovery.request")
    def test_robots_order_independent_specificity(self, request):
        rules = ["Allow: /", "Disallow: /category/", "Allow: /category/public/"]
        for order in (rules, rules[::-1]):
            request.return_value = (200, {}, ("User-agent: *\n" + "\n".join(order)).encode())
            cache = {}
            self.assertGreater(discovery.permission(SOURCE["url"], cache, NOW), NOW)
            public = "https://techcrunch.com/category/public/feed"
            self.assertEqual(discovery.permission(public, cache, NOW + 1), 0)
        self.assertEqual(request.call_count, 2)

    @patch("discovery.request")
    def test_robots_combines_matching_groups_only(self, request):
        request.return_value = (200, {}, b"""User-agent: *
Disallow: /
User-agent: A36Radar
User-agent: Other
Allow: /
Crawl-delay: 2

User-agent: Foreign
Disallow: /public/
Crawl-delay: 500
User-agent: a36radar
Disallow: /category/
Crawl-delay: 10
Request-rate: 2/30""")
        cache = {}
        public = "https://techcrunch.com/public/feed"
        self.assertEqual(discovery.permission(public, cache, NOW), NOW + 30)
        self.assertEqual(discovery.permission(public, cache, NOW + 30), 0)
        self.assertEqual(discovery.permission(public, cache, NOW + 31), NOW + 60)
        self.assertEqual(discovery.permission(SOURCE["url"], cache, NOW + 60), NOW + 21600)
        self.assertEqual(discovery.permission(public, cache, NOW + 60), 0)
        request.assert_called_once()

    @patch("discovery.request")
    def test_robots_legacy_cached_repeated_wildcard_groups(self, request):
        cache = {"techcrunch.com": {"expires": NOW + 300,
                 "lines": ["user-agent: *", "allow: /", "user-agent: *", "disallow: /category/"]}}
        self.assertEqual(discovery.permission(SOURCE["url"], cache, NOW), NOW + 300)
        request.assert_not_called()

    def test_robots_wildcard_end_anchor_and_query(self):
        lines = ["User-agent: *", "Allow: /", "Disallow: /category/*/feed/$",
                 "Allow: /category/public/feed/$", "Disallow: /*?hidden=*"]
        for path, allowed in (("/category/startups/feed/", False), ("/category/public/feed/", True),
                              ("/category/startups/feed/news", True), ("/%63ategory/x/feed/", False),
                              ("/news?hidden=true", False), ("/newsXhidden=true", True)):
            parts = transport.checked_url("https://techcrunch.com" + path)
            self.assertEqual(discovery.robots_access(lines, parts), (allowed, 0), path)

    @patch("discovery.request")
    def test_robots_unsupported_policies_defer(self, request):
        for rule in ("Disallow: /bad$path", "Crawl-delay: unknown", "Disallow /category",
                     "Request-rate: 0/2", "Disallow: /malformed%"):
            request.return_value = (200, {}, ("User-agent: *\nAllow: /\n" + rule).encode())
            self.assertEqual(discovery.permission(SOURCE["url"], {}, NOW), NOW + 21600)

    @patch("discovery.request")
    def test_robots_blank_boundary_does_not_join_unrelated_agents(self, request):
        request.return_value = (200, {}, b"User-agent: *\nDisallow: /\n\n"
                                          b"User-agent: A36Radar\n\nUser-agent: Other\nAllow: /")
        cache = {}
        self.assertEqual(discovery.permission(SOURCE["url"], cache, NOW), NOW + 21600)
        self.assertEqual(discovery.permission(SOURCE["url"], cache, NOW + 1), NOW + 21600)
        request.assert_called_once()

    def alias_cluster(self, count):
        original = dict(article(), source="First publisher", feed="https://earlier.example/rss")
        reports = [article(url=URL + f"/{i}") for i in range(1, count + 1)]
        self.reload_after_ingest([original], NOW)
        self.reload_after_ingest(reports, NOW + 1)
        return original["id"], reports

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_seventh_alias_promotion_after_restart(self):
        key, reports = self.alias_cluster(9)
        before = dict(self.state["seen"])
        seventh = reports[6]
        for run in (2, 3):
            self.reload_after_ingest([seventh], NOW + run, APPROVED)
            self.assertEqual(list(self.state["stories"]), [key])
            row = self.state["stories"][key]
            self.assertEqual((row["id"], row["discovered"]), (key, NOW))
            self.assertEqual(self.state["seen"], before)
            self.assertEqual(row["url"], seventh["url"])
            self.assertEqual(set(row["alias_ids"]), {r["id"] for r in reports})
            self.assertEqual(set(row["aliases"]) | {row["url"]}, {URL, *(r["url"] for r in reports)})
            self.assertEqual([r["source"] for r in row["previous_sources"]], ["First publisher"])
            exported = next(storage.qualified_since(self.state, NOW, now=NOW + run, sources=APPROVED))
            self.assertTrue(exported["publication_eligible"])
            self.assertEqual(len(exported["related"]), 6)
            self.assertNotIn("alias_ids", exported)
            self.assertNotIn("aliases", exported)
        routes = publication.destinations(False)
        self.assertFalse(publication.reserve(self.state, routes, NOW + 4, 3, 65, sources=[SOURCE]))
        self.assertEqual(len(publication.reserve(self.state, routes, NOW + 4, 3, 65, sources=APPROVED)), 2)
        self.reload_after_ingest([reports[7]], NOW + 5, APPROVED)
        self.assertFalse(publication.reserve(self.state, routes, NOW + 5, 3, 65, sources=APPROVED))

    def test_alias_overflow_does_not_evict_or_publish(self):
        key, reports = self.alias_cluster(storage.ALIAS_LIMIT + 1)
        overflow = reports[-1]
        self.reload_after_ingest([overflow], NOW + 2, APPROVED)
        row = self.state["stories"][key]
        self.assertEqual(row["url"], URL)
        self.assertEqual(len(row["aliases"]), storage.ALIAS_LIMIT)
        self.assertEqual(len(row["alias_ids"]), storage.ALIAS_LIMIT)
        self.assertIn(overflow["id"], self.state["seen"])
        self.assertNotIn(overflow["id"], row["alias_ids"])
        self.reload_after_ingest([reports[0]], NOW + 3, APPROVED)
        self.assertEqual(self.state["stories"][key]["url"], reports[0]["url"])
        self.assertEqual(len(self.state["stories"]), 1)

    def test_alias_fingerprints_survive_pruning_and_archive(self):
        key, reports = self.alias_cluster(8)
        row = self.state["stories"][key]
        row["delivery"] = {"community": "sent", "channel": "ambiguous"}
        row["receipts"] = {"community": {"message_id": 555, "sent_at": NOW}}
        self.state["seen"].update({str(i): NOW + 2 + i for i in range(9010)})
        self.reload_after_ingest([reports[-1]], NOW + 3, APPROVED)
        self.assertEqual(self.state["stories"][key]["url"], URL)
        self.assertIn(reports[-1]["id"], self.state["seen"])
        self.assertLess(len(self.state["seen"]), 9010)
        self.reload_after_ingest([], NOW + 31 * 86400)
        held = self.state["archive"][key]
        self.assertIn(reports[-1]["id"], held["alias_ids"])
        self.assertEqual(held["receipts"], row["receipts"])
        self.reload_after_ingest([reports[-1]], NOW + 32 * 86400, APPROVED)
        self.assertFalse(self.state["stories"])

    def test_alias_promotion_blocked_by_delivery_activity(self):
        key, reports = self.alias_cluster(8)
        for status in ("reserved", "failed", "ambiguous", "sent", "pending"):
            self.state["stories"][key]["delivery"] = {"channel": status}
            self.reload_after_ingest([reports[-1]], NOW + 3, APPROVED)
            row = self.state["stories"][key]
            self.assertEqual(row["source"], "First publisher")
            self.assertEqual(row["delivery"], {"channel": status})
        row["delivery"] = {}
        row["receipts"] = {"channel": {"message_id": 12, "sent_at": NOW}}
        storage.ingest(self.state, [reports[-1]], NOW + 4, sources=APPROVED)
        self.assertEqual(row["source"], "First publisher")

    def test_conflicting_and_orphaned_alias_owners(self):
        key, reports = self.alias_cluster(8)
        other = article(TITLE.replace("Series A", "Series B"), URL + "/b")
        self.reload_after_ingest([other], NOW + 2)
        rows = self.state["stories"]
        rows[other["id"]]["alias_ids"] = [reports[7]["id"]]
        rows[key]["alias_ids"].remove(reports[6]["id"])
        self.reload_after_ingest(reports[6:], NOW + 3, APPROVED)
        self.assertEqual(len(self.state["stories"]), 2)
        self.assertEqual(self.state["stories"][key]["url"], URL)
        self.assertEqual(self.state["stories"][other["id"]]["url"], URL + "/b")

    def test_phase_19_6_url_only_alias(self):
        key, reports = self.alias_cluster(2)
        del self.state["stories"][key]["alias_ids"]
        self.reload_after_ingest([], NOW + 2)
        self.reload_after_ingest([reports[1]], NOW + 3, APPROVED)
        self.assertEqual(self.state["stories"][key]["url"], reports[1]["url"])
        # Revoking the first promoted source must not lose the other old URL.
        replacement = dict(APPROVED[0], name="Second", url="https://techcrunch.com/rss2")
        other = dict(reports[0], feed=replacement["url"], source=replacement["name"])
        self.reload_after_ingest([other], NOW + 4, [replacement])
        self.assertEqual(self.state["stories"][key]["url"], other["url"])

    def test_alias_ownership_expires_without_replaying_seen_reports(self):
        _, reports = self.alias_cluster(8)
        self.reload_after_ingest([], NOW + 8 * 86400)
        self.assertFalse(self.state["stories"])
        self.reload_after_ingest([reports[-1]], NOW + 8 * 86400 + 1, APPROVED)
        self.assertFalse(self.state["stories"])
        self.assertIn(reports[-1]["id"], self.state["seen"])

    def financing_history(self, titles):
        self.path.write_text(json.dumps({"seen": {article()["legacy_id"]: NOW - 60},
                                         "recent_titles": titles}))
        self.state = storage.load_state(self.path)

    def test_same_url_legacy_series_collision_after_restart(self):
        first = article()
        second = article(TITLE.replace("Series A", "Series B"))
        self.assertEqual(first["legacy_id"], second["legacy_id"])
        self.assertNotEqual(first["id"], second["id"])
        self.financing_history([TITLE])
        for instant in (NOW, NOW + 60):
            self.reload_after_ingest([first, second], instant, APPROVED)
            self.assertEqual(list(self.state["stories"]), [second["id"]])
            self.assertEqual(self.state["seen"][first["legacy_id"]], NOW - 60)
            self.assertEqual(self.state["seen"][second["id"]], NOW)
            self.assertNotIn(first["id"], self.state["seen"])

    def test_legacy_ambiguous_rounds_stay_suppressed(self):
        second = article(TITLE.replace("Series A", "Series B"))
        for titles in ([], [second["headline"]], [TITLE, second["headline"]],
                       [TITLE, TITLE.replace("Series A", "Series C")],
                       [TITLE.replace("Acme", "Other")], [TITLE.replace("Series A", "Series")],
                       [TITLE.replace("Series A", "Series A/B")]):
            with self.subTest(titles=titles):
                self.financing_history(titles)
                self.reload_after_ingest([second], NOW, APPROVED)
                self.assertFalse(self.state["stories"])

    def test_legacy_exact_replay_and_explicit_correction(self):
        self.financing_history([TITLE])
        correction = article("Correction: " + TITLE)
        self.reload_after_ingest([article(), correction], NOW)
        self.reload_after_ingest([article(), correction], NOW + 60)
        self.assertEqual(list(self.state["stories"]), [correction["id"]])
        self.assertEqual(self.state["stories"][correction["id"]]["update"], "correction")

    def test_real_legacy_history_remains_unchanged_on_roundtrip(self):
        original = json.loads(storage.STATE.read_text())
        state = storage.load_state()
        storage.save_state(state, self.path)
        self.assertEqual(storage.load_state(self.path)["seen"], original["seen"])
