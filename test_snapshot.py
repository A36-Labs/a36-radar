"""Offline contract and SQLite tests. Never invoke the scheduled entry point."""
import json
import sqlite3
import unittest
from unittest.mock import Mock, patch
from xml.sax.saxutils import escape

import discovery
import editorial
import news_sqlite
import publication
import snapshot
import storage
from test_reviewed_copy import reviewed_copy

NOW = 1_800_000_000
SOURCE = dict(name="Public Journal", url="https://journal.example/rss", verified=True,
              publication_approved=True, priority=8, minutes=15, trust="journalism",
              hint="Startups & Funding")
OTHER = dict(SOURCE, name="Press Office", url="https://press.example/feed", trust="primary")


def story(i=0, source=SOURCE):
    return editorial.evaluate("Acme raises US$150 million in Series A",
                              "The round was led by Alpha Ventures.",
                              source["url"].rsplit("/", 1)[0] + f"/report/{i}",
                              NOW, source, NOW)


def rss_story(path, suffix="", summary=""):
    xml = f"""<rss><channel><item>
      <title>Acme launches open source developer tools{escape(suffix)}</title>
      <description>{escape(summary)}</description>
      <link>https://journal.example{escape(path)}</link>
      <pubDate>Fri, 15 Jan 2027 08:00:00 GMT</pubDate>
    </item></channel></rss>"""
    row, = discovery.parse_feed(xml.encode(), SOURCE, NOW)
    return row


def payload(rows, sources=None, now=NOW):
    state = {"version": 2, "stories": {s["id"]: s for s in rows}}
    with patch("editorial.cleared_copy", new=reviewed_copy):
        return snapshot.build_snapshot(state, [SOURCE] if sources is None else sources, generated_at=now)


def seal(body):
    unsigned = {k: v for k, v in body.items() if k != "sha256"}
    return snapshot.canonical(dict(unsigned, sha256=snapshot.digest(unsigned)))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.dns = self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError))
        self.now = NOW
        self.db = news_sqlite.initialize()
        self.addCleanup(self.db.close)
        self.db.create_function("unixepoch", 0, lambda: self.now)
        self.row = story()
        row = {field: self.row[field] for field in storage.EXPORT_FIELDS}
        row.update(version=2, approved=True, stale=False, expires_at=NOW + editorial.MAX_AGE,
                   publication_eligible=True, independently_verified=False, correction=False)
        self.wire = seal(dict(protocol=snapshot.PROTOCOL, generated_at=NOW, complete=True,
                              count=1, records=[row]))

    def tearDown(self):
        self.dns.assert_not_called()

    def sync(self, data, sources=None):
        return news_sqlite.synchronize(self.db, data, [SOURCE] if sources is None else sources)

    def current(self):
        return self.db.execute("SELECT * FROM current_news ORDER BY id").fetchall()

    def test_first_migration(self):
        self.assertEqual(self.current(), [])
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.sync(self.wire)
        row, = self.current()
        self.assertEqual((row["id"], row["version"], row["changed_at"]), (self.row["id"], 2, NOW))
        self.assertEqual(json.loads(row["investors"]), ["Alpha Ventures"])
        self.assertEqual(row["independently_verified"], 0)
        self.assertEqual(self.db.execute("SELECT record_count FROM news_sync").fetchone()[0], 1)

    def test_posted_headline_link_retains_confirmed_copy_only_at_score_25(self):
        source = dict(SOURCE, verified=False, publication_approved=False)
        row = story(source=source)
        row.update(published=NOW - 23 * 3600, importance=24, delivery={})
        routes = {"channel": {}}
        state = {"version": 2, "stories": {row["id"]: row}, "blocked": {}}
        since = NOW - editorial.SELECTION_MAX_AGE
        plan = publication.reserve(state, routes, NOW, 1, sources=[source], headline_since=since)
        message = publication.prepare_message(row, [source], NOW, headline_since=since)

        def posted(sources=(source,)):
            return snapshot.build_snapshot(state, list(sources), generated_at=NOW, published_only=True)

        self.assertEqual(json.loads(posted())["records"], [])
        with (patch("publication.load_registry", return_value=[source]),
              patch("publication.time.time", return_value=NOW),
              patch("publication.send", return_value=("sent", 42)) as send):
            publication.deliver(state, plan, routes, {row["id"]: message}, Mock(), headline_since=since)
        send.assert_called_once_with({}, message.text, image_url=None, headline_link=True)
        projected, = json.loads(posted())["records"]
        self.assertEqual((projected["version"], projected["importance"]), (3, 25))
        for field in ("headline", "summary", "source"):
            self.assertEqual(projected[field], message.public_copy[field])
        self.assertEqual(projected["url"], row["url"])
        self.assertEqual((projected["company"], projected["related"]), (None, []))
        self.sync(posted(), [source])
        self.now += 3600
        # Refresh generation separately from story expiry.
        wire = snapshot.build_snapshot(state, [source], generated_at=self.now, published_only=True)
        self.sync(wire, [source])
        self.assertEqual(len(self.current()), 1)
        self.now += 1
        self.assertFalse(self.current())
        self.assertEqual(json.loads(posted([dict(source, enabled=False)]))["records"], [])
        del row["public_post"]
        self.assertEqual(json.loads(posted())["records"], [])

    def test_deterministic_and_replay(self):
        self.assertEqual(payload([story(2), story(1)]), payload([story(1), story(2)]))
        self.assertTrue(self.sync(self.wire))
        before = self.db.total_changes
        self.assertFalse(self.sync(self.wire))
        self.assertEqual(self.db.total_changes, before)
        self.now += 900
        self.assertTrue(self.sync(payload([self.row], now=self.now)))
        self.assertEqual(self.db.total_changes, before + 1)
        self.assertEqual(self.current()[0]["changed_at"], NOW)

    def test_changed_publisher_preserves_canonical_id(self):
        self.sync(self.wire)
        sources = [dict(SOURCE, publication_approved=False), OTHER]
        storage.merge_duplicate(self.row, story(2, OTHER), sources)
        self.now += 900
        self.sync(payload([self.row], sources, self.now), sources)
        row, = self.current()
        self.assertEqual((row["source"], row["id"], row["changed_at"]),
                         (OTHER["name"], story()["id"], self.now))
        self.assertNotIn(SOURCE["name"], str(dict(row)))

    def test_late_approval_beyond_discovery_window_and_page(self):
        rows = [dict(story(i, OTHER), discovered=NOW + 1) for i in range(210)] + [self.row]
        denied = dict(OTHER, publication_approved=False)
        self.now += 10801
        self.sync(payload(rows, [SOURCE, denied], self.now), [SOURCE, denied])
        self.assertEqual([r["id"] for r in self.current()], [self.row["id"]])
        self.now += 60
        self.sync(payload(rows, [SOURCE, OTHER], self.now), [SOURCE, OTHER])
        self.assertEqual(len(self.current()), 211)

    def test_revocation_removal_and_empty(self):
        self.sync(payload([story(), story(1)]))
        self.now += 1
        self.sync(payload([story()], now=self.now))
        self.assertEqual(len(self.current()), 1)
        self.now += 1
        revoked = [dict(SOURCE, publication_approved=False)]
        with self.assertRaises(ValueError):
            self.sync(self.wire, revoked)
        empty = payload([story()], revoked, self.now)
        self.assertTrue(json.loads(empty)["complete"])
        self.assertEqual(json.loads(empty)["count"], 0)
        self.sync(empty, revoked)
        self.assertFalse(self.current())
        self.assertEqual(self.db.execute("SELECT count(*) FROM news_story").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            self.sync(self.wire)
        self.assertFalse(self.current())

    def test_incomplete_or_corrupt_never_clears_store(self):
        self.sync(self.wire)
        self.now += 1
        empty = json.loads(payload([], now=self.now))
        for bad in (b"", self.wire[:-2], self.wire + b" ", b"{}",
                    seal(dict(empty, complete=False)), seal(dict(empty, count=1)),
                    seal(dict(empty, unexpected=1)), seal(dict(empty, protocol=2)),
                    snapshot.canonical(dict(empty, sha256="0"*64)),
                    self.wire.replace(b'"complete":true', b'"complete":false,"complete":true')):
            with self.assertRaises(ValueError):
                self.sync(bad)
        self.assertEqual(len(self.current()), 1)

    def test_invalid_registry_fails_closed(self):
        for sources in (None, [], [{}], [SOURCE, SOURCE], [dict(SOURCE, verified=False)],
                        [dict(SOURCE, enabled=1)], [dict(SOURCE, publication_approved="true")],
                        [dict(SOURCE, url="http://journal.example/rss")]):
            with self.assertRaises(ValueError):
                snapshot.build_snapshot({"version": 2, "stories": {}}, sources, generated_at=NOW)
            with self.assertRaises(ValueError):
                snapshot.decode_snapshot(self.wire, sources, now=NOW)
        with self.assertRaises(ValueError):
            self.sync(self.wire, [dict(SOURCE, enabled=False)])

    def test_bounds(self):
        rows = [story(i) for i in range(snapshot.MAX_RECORDS)]
        self.sync(payload(rows))
        self.assertEqual(len(self.current()), snapshot.MAX_RECORDS)
        with self.assertRaises(ValueError):
            payload(rows + [story(999)])
        for row in rows:
            row["related"] = ["https://journal.example/" + str(i) + "x"*1050 for i in range(2)]
        with self.assertRaises(ValueError):
            payload(rows)
        with self.assertRaises(ValueError):
            self.sync(b"x" * (snapshot.MAX_BYTES + 1))
        rows[0]["related"] *= 3
        rows[0]["related"] = [url+str(i)+"z"*300 for i, url in enumerate(rows[0]["related"])]
        with self.assertRaises(ValueError):
            payload(rows[:1])
        self.assertEqual(len(self.current()), snapshot.MAX_RECORDS)

    def test_duplicate_conflict_and_order(self):
        body = json.loads(self.wire)
        row = body["records"][0]
        for second in (row, dict(row, headline="Different story")):
            with self.assertRaises(ValueError):
                self.sync(seal(dict(body, records=[row, second], count=2)))
        self.sync(self.wire)
        with self.assertRaises(ValueError):
            self.sync(payload([story(2)]))
        self.now += 1
        self.sync(payload([story(3)], now=self.now))
        with self.assertRaises(ValueError):
            self.sync(self.wire)
        self.assertEqual(self.current()[0]["id"], story(3)["id"])

    def test_freshness_clock_uses_generation_not_receipt(self):
        with self.assertRaises(ValueError):
            self.sync(payload([], now=NOW+1))
        self.now += snapshot.MAX_SYNC_AGE - 1
        self.sync(self.wire)
        self.assertEqual(len(self.current()), 1)
        self.now += 1
        self.assertFalse(self.current())
        with self.assertRaises(ValueError):
            self.sync(self.wire)
        self.assertEqual(self.db.execute("SELECT count(*) FROM news_story").fetchone()[0], 1)

    def test_expiry_and_score_decay_without_cleanup(self):
        old = dict(story(), published=NOW-editorial.MAX_AGE+1)
        marginal = dict(story(3), importance=14, published=NOW-2519)
        self.sync(payload([old, marginal]))
        self.assertEqual(len(self.current()), 2)
        self.now += 1
        self.assertEqual([r["id"] for r in self.current()], [old["id"]])
        self.now += 1
        self.assertFalse(self.current())
        self.assertEqual(self.db.execute("SELECT count(*) FROM news_story").fetchone()[0], 2)
        self.sync(payload([old, marginal], now=self.now))
        self.assertEqual(self.db.execute("SELECT count(*) FROM news_story").fetchone()[0], 0)

    def test_rollback_after_delete_and_insert(self):
        self.sync(self.wire)
        self.db.execute("""CREATE TRIGGER fail_final BEFORE UPDATE ON news_sync
                           BEGIN SELECT RAISE(ABORT, 'simulated failure'); END""")
        self.now += 1
        with self.assertRaises(sqlite3.IntegrityError):
            self.sync(payload([story(2)], now=self.now))
        self.assertFalse(self.db.in_transaction)
        self.assertEqual([r["id"] for r in self.current()], [self.row["id"]])
        self.assertFalse(self.sync(self.wire))

    def test_metadata_race_guard(self):
        self.sync(self.wire)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE news_sync SET generated_at=generated_at-1")

    def test_bound_sql_values_and_nulls(self):
        title = "Acme'); DROP TABLE news_story; --"
        row = dict(story(), headline=title, amount=None, currency=None, stage=None, investors=None,
                   company=None, update="correction")
        self.sync(payload([row]))
        saved, = self.current()
        self.assertEqual(saved["headline"], title)
        self.assertEqual(saved["correction"], 1)
        for field in ("amount", "currency", "stage", "investors", "company"):
            self.assertIsNone(saved[field])

    def test_malformed_rows_even_with_valid_digest(self):
        body = json.loads(self.wire)
        for field, value in (("id","bad"), ("version", True), ("chat_id", 1), ("importance", 1.0),
                             ("summary", None), ("url", "https://evil.example/path"),
                             ("url", SOURCE["url"]), ("url", "https://journal.example/post?token=x"),
                             ("url", "https://user@journal.example/path"), ("approved", False),
                             ("publication_eligible", False), ("independently_verified", True),
                             ("verification", "confirmed"), ("correction", True), ("expires_at", NOW),
                             ("published", NOW + 301), ("discovered", NOW + 1), ("currency", "GBP"),
                             ("related", ["https://evil.example/feed"]), ("investors", ["a@b.example"])):
            with self.subTest(field=field):
                row = dict(body["records"][0], **{field: value})
                with self.assertRaises(ValueError):
                    self.sync(seal(dict(body, records=[row])))
        self.assertFalse(self.current())

    def test_data_minimization(self):
        row = dict(story(), url=story()["url"] + "?utm_source=PRIVATE", aliases=["PRIVATE"],
                   related=["https://press.example/news", "https://journal.example/a?utm_source=PRIVATE"],
                   receipts={"channel": "PRIVATE"}, delivery={"community": "reserved"},
                   legacy_id="PRIVATE", chat_id="PRIVATE", private_text="PRIVATE",
                   summary="Contact editor@example.org")
        wire = payload([row])
        self.assertNotIn(b"PRIVATE", wire)
        self.assertNotIn(b"editor@example.org", wire)
        self.assertNotIn(SOURCE["url"].encode(), wire)
        record = json.loads(wire)["records"][0]
        self.assertEqual(record["related"], ["https://journal.example/a"])
        self.assertEqual(record["summary"], "Contact [redacted]")
        self.assertNotIn("delivery", record)
        self.assertEqual(row["chat_id"], "PRIVATE")

    def test_real_history_read_only(self):
        before = storage.STATE.read_bytes()
        state = storage.load_state()
        registry = snapshot.load_registry()
        # Isolate historical state so future scheduled runs can add live stories.
        legacy = dict(state, stories={})
        self.sync(snapshot.build_snapshot(legacy, registry, generated_at=NOW), registry)
        self.assertFalse(self.current())
        self.assertTrue(set(state["legacy"]).issubset(state["seen"]))
        self.assertEqual(before, storage.STATE.read_bytes())

    def test_atomic_count_guard(self):
        self.sync(self.wire)
        self.db.execute("""CREATE TRIGGER drop_one BEFORE INSERT ON news_story
                           BEGIN SELECT RAISE(IGNORE); END""")
        self.now += 1
        with self.assertRaises(sqlite3.IntegrityError):
            self.sync(payload([story(2)], now=self.now))
        self.assertEqual(self.current()[0]["id"], self.row["id"])

    def test_invalid_story_input_is_not_a_clear(self):
        for invalid in (dict(story(), version=2), dict(story(), id="bad"),
                        dict(story(), discovered=NOW+1), dict(story(), importance=True),
                        dict(story(), related=["https://journal.example/x"]*7)):
            with self.assertRaises(ValueError):
                payload([invalid])
        with self.assertRaises(ValueError):
            snapshot.build_snapshot({"version": 2, "stories": dict.fromkeys(range(1201))},
                                    [SOURCE], generated_at=NOW)

    def test_three_hour_and_category_queries(self):
        self.sync(payload([story(), dict(story(2), update="corrected")]))
        rows = self.db.execute("""SELECT id FROM current_news
            WHERE category=? AND changed_at > unixepoch()-10800 AND correction=1
            ORDER BY changed_at DESC, id LIMIT ?""", (self.row["category"], 20))
        self.assertEqual([r[0] for r in rows], [story(2)["id"]])

    def test_rss_scoped_package_and_email(self):
        row = rss_story("/sdk", " for @acme/sdk", "Use @acme/sdk, contact editor@example.org")
        wire = payload([row])
        self.sync(wire)
        saved, = self.current()
        self.assertEqual(saved["headline"], "Acme launches open source developer tools for @acme/sdk")
        self.assertEqual(saved["summary"], "Use @acme/sdk, contact [redacted]")
        self.assertNotIn(b"editor@example.org", wire)
        self.assertEqual(row["summary"], "Use @acme/sdk, contact editor@example.org")

    def test_package_exception_is_narrow(self):
        for label in ("@acme", "@acme/sdk/extra", "@acme/sdk?key=abc", "@example.org/sdk",
                      "token=@acme/sdk", "password: @acme/sdk", "Bearer @acme/sdk",
                      "123456:" + "x" * 28, "person@acme/sdk", "person@example.org"):
            with self.subTest(label=label):
                body = json.loads(self.wire)
                body["records"][0]["summary"] = label
                with self.assertRaises(ValueError):
                    self.sync(seal(body))
        for field in ("company", "investors"):
            with self.assertRaises(ValueError):
                payload([dict(self.row, **{field: ["@acme/sdk"] if field == "investors" else "@acme/sdk"})])
        with self.assertRaises(ValueError):
            payload([rss_story("/sdk", " for @acme/sdk", "token=PRIVATE")])

    def test_rss_distinct_query_identities_never_collapse(self):
        rows = [rss_story("/news?article=123", " for browsers"),
                rss_story("/news?article=456", " for servers")]
        self.assertNotEqual(rows[0]["id"], rows[1]["id"])
        with self.assertLogs("snapshot", level="WARNING") as logs:
            wire = payload(rows)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("articles=2 related_links=0", logs.output[0])
        self.assertTrue(json.loads(wire)["complete"])
        self.assertEqual(json.loads(wire)["records"], [])
        self.sync(self.wire)
        self.now += 1
        with self.assertLogs("snapshot"):
            self.sync(payload(rows, now=self.now))
        self.assertFalse(self.current())

    def test_rss_tracking_only_and_mixed_query(self):
        tracked = rss_story("/tool?utm_source=PRIVATE&fbclid=abc")
        self.assertEqual(tracked["url"], "https://journal.example/tool")
        self.assertEqual(payload([tracked]), payload([rss_story("/tool")]))
        mixed = rss_story("/tool?utm_source=PRIVATE&article=123")
        self.assertIn("article=123", mixed["url"])
        with self.assertLogs("snapshot"):
            self.assertEqual(json.loads(payload([mixed]))["count"], 0)

    def test_rss_root_query_does_not_block_mixed_snapshot_or_replay(self):
        root = rss_story("/?article=123")
        package = rss_story("/sdk", " for @acme/sdk")
        self.assertTrue(editorial.source_approved(root, [SOURCE]))
        with self.assertLogs("snapshot") as logs:
            wire = payload([root, package])
        self.assertIn("articles=1 related_links=0", logs.output[0])
        self.assertEqual(wire, payload([package]))
        self.assertTrue(self.sync(wire))
        changes = self.db.total_changes
        self.assertFalse(self.sync(wire))
        self.assertEqual(self.db.total_changes, changes)
        self.assertEqual(self.current()[0]["id"], package["id"])

    def test_sensitive_and_related_url_exclusions(self):
        private = dict(story(9), url="https://journal.example/news?key=PRIVATE")
        row = dict(story(), related=["https://journal.example/news?article=123",
                                     "https://journal.example/?article=456",
                                     "https://journal.example/a?key=PRIVATE",
                                     "https://journal.example/b?utm_campaign=PRIVATE",
                                     "https://press.example/item", SOURCE["url"]])
        with self.assertLogs("snapshot") as logs:
            wire = payload([row, private])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("articles=1 related_links=5", logs.output[0])
        self.assertEqual(json.loads(wire)["records"][0]["related"], ["https://journal.example/b"])
        for marker in ("PRIVATE", "journal.example", "article=", row["id"], private["id"]):
            self.assertNotIn(marker, logs.output[0])
        self.assertNotIn(b"PRIVATE", wire)
        self.assertNotIn(b"?", wire)

    def test_policy_exclusion_cannot_mask_failed_build(self):
        excluded = rss_story("/?article=123")
        for bad in (dict(excluded, category="unknown"), dict(excluded, currency="USD"),
                    dict(excluded, url="http://invalid.example/?article=123"),
                    dict(excluded, related=["https://user@journal.example/path"]),
                    dict(excluded, headline="password: PRIVATE")):
            with self.assertRaises(ValueError), self.assertNoLogs("snapshot"):
                payload([bad])
        with patch("snapshot.qualified_since", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                payload([excluded])

    def test_discovery_immutable_for_stored_id(self):
        self.sync(self.wire)
        self.now += 900
        for discovered in (NOW-1, NOW+1):
            with self.assertRaisesRegex(sqlite3.IntegrityError, "discovery timestamp"):
                self.sync(payload([dict(self.row, discovered=discovered)], now=self.now))
            row, = self.current()
            self.assertEqual((row["discovered"], row["changed_at"]), (NOW, NOW))
            self.assertFalse(self.sync(self.wire))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE news_story SET discovered=discovered-1")

    def test_discovery_conflict_rolls_back_earlier_rows_and_generation(self):
        first, middle, last = sorted([story(i) for i in range(3)], key=lambda r: r["id"])
        self.sync(payload([first, last]))
        before = self.current()
        metadata = self.db.execute("SELECT * FROM news_sync").fetchone()
        self.now += 60
        rows = [dict(first, summary="Revision"), middle, dict(last, discovered=NOW+1)]
        with self.assertRaises(sqlite3.IntegrityError):
            self.sync(payload(rows, now=self.now))
        self.assertFalse(self.db.in_transaction)
        self.assertEqual(self.current(), before)
        self.assertEqual(self.db.execute("SELECT * FROM news_sync").fetchone(), metadata)

    def test_promotion_revision_refresh_and_replay_keep_discovery(self):
        self.sync(self.wire)
        self.now += 60
        sources = [dict(SOURCE, publication_approved=False), OTHER]
        storage.merge_duplicate(self.row, dict(story(2, OTHER), discovered=self.now), sources)
        self.sync(payload([self.row], sources, self.now), sources)
        self.assertEqual(self.current()[0]["source"], OTHER["name"])
        self.now += 60
        self.row["summary"] = "Updated editorial context."
        self.sync(payload([self.row], sources, self.now), sources)
        changed = self.now
        self.now += 60
        wire = payload([self.row], sources, self.now)
        before = self.db.total_changes
        self.assertTrue(self.sync(wire, sources))
        self.assertFalse(self.sync(wire, sources))
        self.assertEqual(self.db.total_changes, before + 1)
        row, = self.current()
        self.assertEqual((row["discovered"], row["changed_at"]), (NOW, changed))
        self.assertEqual(row["summary"], self.row["summary"])

    def test_reintroduced_id_after_physical_removal(self):
        self.sync(self.wire)
        self.now += 60
        self.sync(payload([], now=self.now))
        self.now += 60
        self.sync(payload([dict(self.row, discovered=NOW+1)], now=self.now))
        self.assertEqual(self.current()[0]["discovered"], NOW+1)
        with self.assertRaises(ValueError):
            self.sync(self.wire)

    def test_incomplete_projection_cannot_authorize_deletion(self):
        self.sync(self.wire)
        with patch("snapshot.qualified_since", return_value=()), self.assertNoLogs("snapshot"):
            with self.assertRaises(ValueError):
                payload([self.row, rss_story("/news?article=123")], now=NOW + 1)
        self.assertEqual(self.current()[0]["id"], self.row["id"])

    UNSHARED_PATHS = ("/@acme/report", "/report%20release", "/report%40acme")

    def test_rss_unsupported_paths_are_policy_exclusions(self):
        for path in self.UNSHARED_PATHS:
            with self.subTest(path=path):
                row = rss_story(path)
                self.assertEqual(row["url"], "https://journal.example" + path)
                self.assertTrue(editorial.source_approved(row, [SOURCE]))
                with self.assertLogs("snapshot", level="WARNING") as logs:
                    wire = payload([row])
                self.assertEqual(wire, payload([]))
                self.assertEqual(logs.output, [
                    "WARNING:snapshot:Public URL exclusions: articles=1 related_links=0"])

    def test_mixed_rss_paths_preserve_shareable_story(self):
        good = rss_story("/public")
        excluded = [rss_story(path) for path in self.UNSHARED_PATHS]
        with self.assertLogs("snapshot") as logs:
            wire = payload([*excluded, good])
        self.assertEqual(wire, payload([good]))
        self.assertIn("articles=3 related_links=0", logs.output[0])
        self.sync(wire)
        self.assertEqual(self.current()[0]["url"], good["url"])

    def test_related_path_exclusions_retain_parent_and_valid_links(self):
        safe = "https://journal.example/public"
        row = dict(self.row, related=[safe] + [rss_story(p)["url"] for p in self.UNSHARED_PATHS])
        with self.assertLogs("snapshot") as logs:
            wire = payload([row])
        self.assertEqual(wire, payload([dict(self.row, related=[safe])]))
        self.assertEqual(logs.output, [
            "WARNING:snapshot:Public URL exclusions: articles=0 related_links=3"])

    def test_unapproved_unsupported_paths_do_not_block_or_count(self):
        sources = [dict(SOURCE, publication_approved=False), OTHER]
        good = story(1, OTHER)
        rows = [dict(rss_story(p), related=["https://journal.example/@private"])
                for p in self.UNSHARED_PATHS]
        with self.assertNoLogs("snapshot"):
            self.assertEqual(payload([good, *rows], sources), payload([good], sources))
            self.assertEqual(payload(rows, sources), payload([], sources))

    def test_unsafe_structure_precedes_path_exclusion(self):
        for url in ("http://journal.example/@acme", "https://user@journal.example/@acme",
                    "https://journal.example/raw space", "https://journal.example/@a/%2e%2e/x",
                    "https://journal.example/@a/%00", "https://journal.example/@a/%ZZ",
                    "https://journal.example/@a/%5C", "https://journal.example/@a/token=x",
                    "https://journal.example/@a/%FF"):
            for row in (dict(self.row, url=url), dict(self.row, related=[url])):
                with self.subTest(url=url), self.assertNoLogs("snapshot"), self.assertRaises(ValueError):
                    payload([row])
        with self.assertRaises(ValueError):
            payload([dict(self.row, url="https://journal.example/@a/%00")],
                    [dict(SOURCE, publication_approved=False)])

    def test_receiver_rejects_unsupported_primary_and_related_paths(self):
        self.sync(self.wire)
        self.now += 1
        for path in self.UNSHARED_PATHS:
            url = "https://journal.example" + path
            for change in ({"url": url}, {"related": [url]}):
                body = json.loads(payload([self.row], now=self.now))
                body["records"][0].update(change)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.sync(seal(body))
        self.assertFalse(self.sync(self.wire))

    def test_failed_path_build_cannot_clear_but_complete_exclusions_can(self):
        self.sync(self.wire)
        self.now += 1
        excluded = rss_story("/@acme/report")
        with self.assertNoLogs("snapshot"), self.assertRaises(ValueError):
            payload([excluded, dict(story(2), url="https://journal.example/%00")], now=self.now)
        self.assertEqual(len(self.current()), 1)
        with self.assertLogs("snapshot"):
            wire = payload([excluded], now=self.now)
        self.assertTrue(json.loads(wire)["complete"])
        self.assertTrue(self.sync(wire))
        self.assertFalse(self.current())
