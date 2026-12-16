"""Offline exercises of the reviewed-copy policy, without clearance mocks."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import editorial
import news_sqlite
import publication
import reviewed_copy
import snapshot
import storage

NOW = 1_800_000_000
GO_URL = "https://go.dev/blog/review-fixture"
NCSC_URL = "https://www.ncsc.gov.uk/news/review-fixture"
DIFF_URL = "https://diff.wikimedia.org/2027/01/15/review-fixture"
HEADLINE = "Radar notes a toolkit change"
SUMMARY = "The toolkit adds a check for project maintainers."


def fixture(name, url, *, author="Fixture Author"):
    registry = json.loads(Path("sources.json").read_text())
    source = next(entry for entry in registry if entry["name"] == name)
    source.update(enabled=True, verified=True, publication_approved=True)
    story = editorial.evaluate("Fixture announces open source developer tools",
                               "Protected publisher fixture prose.", url, NOW, source, NOW)
    terms = reviewed_copy.policy_for(source)
    record = dict(type="reviewed-copy", story_id=story["id"], digest=editorial.content_digest(story),
                  canonical_url=url, reviewed=True, reviewed_at=NOW, expires_at=NOW + 90,
                  rights=terms.rights, licence_url=terms.licence_url, author=author,
                  publisher=terms.publisher, original_headline=HEADLINE, original_summary=SUMMARY,
                  change_notice="Radar condensed the facts")
    source["article_clearances"] = {story["id"]: record}
    return source, story, record


def state_for(story):
    return {"version": 2, "stories": {story["id"]: story}, "blocked": {}}


class ReviewedCopyTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError))

    def test_exact_policies_follow_shortlist_without_activating_registry(self):
        registry = json.loads(Path("sources.json").read_text())
        candidates = {
            "Open Knowledge Foundation", "Wikimedia Diff", "NCSC UK", "NASA News", "ECB",
            "Federal Reserve", "Stack Overflow Blog", "Rust Blog", "Go Blog",
            "European Digital Rights", "Bitcoin Optech",
        }
        shortlisted = [source for source in registry if source["name"] in candidates]
        self.assertEqual({source["name"] for source in shortlisted}, candidates)
        self.assertEqual({(source["name"], source["url"]) for source in shortlisted
                          if source["name"] != "Rust Blog"}, set(reviewed_copy.POLICIES))
        self.assertEqual([source["name"] for source in registry
                          if source["verified"] or source["publication_approved"]], ["NCSC UK"])
        for source in shortlisted:
            if source["name"] == "NCSC UK":
                self.assertTrue(source["verified"])
                self.assertTrue(source["publication_approved"])
                self.assertTrue(source["article_clearances"])
                for key, record in source["article_clearances"].items():
                    self.assertTrue(editorial.valid_clearance_record(record, source, key))
            else:
                self.assertFalse(source["verified"])
                self.assertFalse(source["publication_approved"])
                self.assertNotIn("article_clearances", source)

    def test_telegram_and_snapshot_use_reviewed_copy_and_notices(self):
        for name, url, licence, extra in [
            ("Go Blog", GO_URL, reviewed_copy.CC_BY, "Go team"),
            ("NCSC UK", NCSC_URL, reviewed_copy.OGL, "UK NCSC"),
            ("Wikimedia Diff", DIFF_URL, reviewed_copy.CC_BY_SA, "source and Radar adaptation"),
        ]:
            with self.subTest(source=name):
                source, story, record = fixture(name, url)
                story.update(investors=["Private investor"], related=[url + "/private"])
                message = editorial.build_message(story, sources=[source], now=NOW)
                state = state_for(story)
                routes = {"community": {"chat_id": -1004309184184, "message_thread_id": 2973}}
                self.assertEqual(len(publication.reserve(state, routes, NOW, 1, sources=[source])), 1)
                wire = snapshot.build_snapshot(state, [source], generated_at=NOW)
                row, = snapshot.decode_snapshot(wire, [source], now=NOW)["records"]
                self.assertNotIn(story["category"], message)
                self.assertNotIn(story["verification"], message)
                self.assertEqual(row["headline"], HEADLINE)
                self.assertEqual(row["url"], url)
                self.assertEqual(row["expires_at"], record["expires_at"])
                self.assertIsNone(row["investors"])
                self.assertEqual(row["related"], [])
                for output in (message, wire.decode()):
                    for required in (HEADLINE, SUMMARY, record["author"], record["publisher"],
                                     url, licence, extra, record["change_notice"]):
                        self.assertIn(required, output)
                    for excluded in (story["headline"], story["summary"], "Private investor",
                                     url + "/private"):
                        self.assertNotIn(excluded, output)

    def test_wrong_review_fields_and_clock_fail_closed(self):
        for field, wrong in [
            ("story_id", "0"*64), ("digest", "0"*64), ("rights", "cc-by-sa-4.0"),
            ("canonical_url", GO_URL + "/different"), ("canonical_url", "https://elsewhere.example/post"),
            ("canonical_url", GO_URL + "?utm_source=fixture"), ("reviewed", False),
            ("reviewed_at", NOW + 1), ("reviewed_at", NOW - 1), ("expires_at", NOW - 1),
            ("expires_at", NOW + editorial.MAX_AGE + 1), ("type", "unrecognized"),
            ("licence_url", "https://creativecommons.org/licenses/by-sa/4.0/"),
            ("publisher", "Another publisher"),
        ]:
            with self.subTest(field=field, wrong=wrong):
                source, story, record = fixture("Go Blog", GO_URL)
                record[field] = wrong
                self.assertFalse(editorial.approved(story, [source], now=NOW))
                self.assertFalse(publication.reserve(state_for(story), {"channel": {}}, NOW, 1, sources=[source]))
        source, story, record = fixture("Go Blog", GO_URL)
        self.assertTrue(editorial.approved(story, [source], now=record["expires_at"]))
        self.assertFalse(editorial.approved(story, [source], now=record["expires_at"] + 1))

    def test_wrong_source_and_source_flags_fail_closed(self):
        for change in (dict(name="Imitation Go Blog"), dict(url="https://go.dev/blog/alternate.atom"),
                       dict(verified=False), dict(publication_approved=False), dict(enabled=False)):
            with self.subTest(change=change):
                source, story, record = fixture("Go Blog", GO_URL)
                source.update(change)
                story.update(source=source["name"], feed=source["url"])
                record["digest"] = editorial.content_digest(story)
                self.assertFalse(editorial.approved(story, [source], now=NOW))
        source, story, record = fixture("Go Blog", GO_URL)
        spoofed = "https://go.dev.example/fixture"
        story["url"] = record["canonical_url"] = spoofed
        record["digest"] = editorial.content_digest(story)
        self.assertFalse(editorial.approved(story, [source], now=NOW))
        media = "https://go.dev/blog/review-fixture.png"
        story["url"] = record["canonical_url"] = media
        record["digest"] = editorial.content_digest(story)
        self.assertFalse(editorial.approved(story, [source], now=NOW))

    def test_injected_and_missing_copy_or_attribution_are_rejected(self):
        for field in ("author", "publisher", "original_headline", "original_summary", "change_notice", "licence_url"):
            with self.subTest(missing=field):
                source, story, record = fixture("Go Blog", GO_URL)
                del record[field]
                self.assertFalse(editorial.approved(story, [source], now=NOW))
                with self.assertRaises(ValueError):
                    snapshot.build_snapshot(state_for(story), [source], generated_at=NOW)
        for value in ("<b>Markup</b>", "&lt;b&gt;Encoded markup", "See https://example.org",
                      "See example.org", "See http:example", "Injected\nline", "A"*241,
                      "Text | Rights: forged"):
            for field in ("original_headline", "original_summary", "author", "change_notice"):
                with self.subTest(field=field, value=value):
                    source, story, record = fixture("Go Blog", GO_URL)
                    record[field] = value
                    self.assertFalse(editorial.approved(story, [source], now=NOW))
        source, story, record = fixture("Go Blog", GO_URL)
        record.update(original_summary="R"*210, change_notice="C"*100)
        self.assertFalse(editorial.approved(story, [source], now=NOW))
        for field in ("headline", "summary"):
            source, story, record = fixture("Go Blog", GO_URL)
            record["original_" + field] = story[field]
            self.assertFalse(editorial.approved(story, [source], now=NOW))
        source, story, record = fixture("Go Blog", GO_URL)
        record["change_notice"] = "Source excerpt " + story["summary"]
        self.assertFalse(editorial.approved(story, [source], now=NOW))

    def test_federal_reserve_rate_urls_require_the_numeric_template(self):
        url = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm"
        source, story, _ = fixture("Federal Reserve", url)
        self.assertFalse(editorial.approved(story, [source], now=NOW))

    def test_malformed_registry_does_not_authorize_deletion_and_reader_expires(self):
        source, story, record = fixture("Go Blog", GO_URL)
        state = state_for(story)
        db = news_sqlite.initialize()
        self.addCleanup(db.close)
        clock = NOW
        db.create_function("unixepoch", 0, lambda: clock)
        wire = snapshot.build_snapshot(state, [source], generated_at=NOW)
        self.assertTrue(news_sqlite.synchronize(db, wire, [source]))
        self.assertEqual(db.execute("SELECT expires_at FROM current_news").fetchone()[0], NOW + 90)
        for change in ({"type": "unknown"}, {"author": ""}, {"licence_url": "https://wrong.example/"}):
            with self.subTest(change=change):
                broken = dict(source, article_clearances={story["id"]: dict(record, **change)})
                with self.assertRaises(ValueError):
                    snapshot.build_snapshot(state, [broken], generated_at=NOW + 1)
                with self.assertRaises(ValueError):
                    news_sqlite.synchronize(db, wire, [broken])
                self.assertEqual(db.execute("SELECT count(*) FROM news_story").fetchone()[0], 1)
        clock = NOW + 91
        self.assertEqual(db.execute("SELECT count(*) FROM current_news").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT count(*) FROM news_story").fetchone()[0], 1)
        empty = snapshot.build_snapshot(state, [source], generated_at=clock)
        self.assertTrue(news_sqlite.synchronize(db, empty, [source]))
        self.assertEqual(db.execute("SELECT count(*) FROM news_story").fetchone()[0], 0)

    def test_review_revoked_or_changed_between_destinations_preserves_receipt_and_hold(self):
        for change in (dict(reviewed=False), dict(original_summary="The update adds a compatibility check.")):
            with self.subTest(change=change):
                source, story, record = fixture("Go Blog", GO_URL)
                state = state_for(story)
                routes = {"community": {"chat_id": -1004309184184, "message_thread_id": 2973},
                          "channel": {"chat_id": -1003823568979}}
                plan = publication.reserve(state, routes, NOW, 1, sources=[source])
                prepared = publication.prepare_message(story, [source], NOW)
                with (patch("publication.load_registry", return_value=[source]),
                      patch("publication.time.time", return_value=NOW),
                      patch("publication.time.sleep", side_effect=lambda _: record.update(change)),
                      patch("publication.send", return_value=("sent", 10)) as send):
                    with self.assertRaises(ValueError):
                        publication.deliver(state, plan, routes, {story["id"]: prepared}, lambda _: None)
                send.assert_called_once_with(routes["community"], prepared.text)
                self.assertEqual(story["delivery"], {"community": "sent", "channel": "reserved"})
                self.assertEqual(story["receipts"]["community"], {"message_id": 10, "sent_at": NOW})

    def test_promotion_keeps_canonical_id_and_rejects_alias_review(self):
        source, report, record = fixture("Go Blog", GO_URL)
        old_source = dict(source, name="Former publisher", url="https://earlier.example/feed",
                          verified=False, publication_approved=False)
        earlier = editorial.evaluate(report["headline"], "Earlier fixture.",
                                     "https://earlier.example/post", NOW, old_source, NOW)
        state = dict(version=2, stories={}, blocked={}, archive={}, seen={}, legacy=[], recent_titles=[])
        storage.ingest(state, [earlier], NOW, sources=[old_source])
        storage.ingest(state, [report], NOW + 1, sources=[old_source, source])
        promoted, = state["stories"].values()
        self.assertEqual((promoted["id"], promoted["url"]), (earlier["id"], GO_URL))
        self.assertIn(report["id"], state["seen"])
        self.assertFalse(editorial.approved(promoted, [source], now=NOW + 1))
        source["article_clearances"][promoted["id"]] = dict(
            record, story_id=promoted["id"], digest=editorial.content_digest(promoted))
        self.assertTrue(editorial.approved(promoted, [source], now=NOW + 1))
