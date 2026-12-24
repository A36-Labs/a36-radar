"""Offline headline + link coverage through selection and the bot payloads."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import publication
import radar
import storage
from test_discord import DISCORD, TELEGRAM, discord_reply, telegram_reply
from test_radar import NOW, SOURCE, TITLE, URL, article
from test_reviewed_clearance import GO_URL, NOW as REVIEW_TIME, SUMMARY as REVIEW_SUMMARY, fixture

ROUTES = {"channel": {}}


class HeadlineLinkTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.dns = self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "state.json"
        self.path.write_text('{"seen":[]}')
        self.state = storage.load_state(self.path)
        self.story = article()
        storage.ingest(self.state, [self.story], NOW)

    def tearDown(self):
        self.dns.assert_not_called()

    def test_bot_payloads_escape_text_and_suppress_previews(self):
        source = dict(SOURCE, name="Publisher & Partners")
        self.story.update(headline="Acme raises <b>new</b> & *Series A* @everyone",
                          url=URL + "?a=2&b=3", source=source["name"],
                          summary="feed excerpt", image_url=URL + "/media",
                          author="feed author", related=[URL + "/related"])
        with patch.dict(os.environ, TELEGRAM | DISCORD):
            routes = publication.destinations(False)
            plan = publication.reserve(self.state, routes, NOW, 1, sources=[source], headline_since=NOW)
            self.assertEqual([dest for _, dest in plan], list(routes))
            message = publication.prepare_message(self.story, [source], NOW, headline_since=NOW)
            self.assertEqual(message.text,
                             '<b>Acme raises &lt;b&gt;new&lt;/b&gt; &amp; *Series A* @everyone</b>\n\n'
                             'Startups &amp; Funding\n\n'
                             f'<a href="{URL}?a=2&amp;b=3">Publisher &amp; Partners · 2025-01-01 00:00 UTC</a>')
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW),
                  patch("publication.time.sleep"),
                  patch("publication.request", side_effect=lambda url, payload: telegram_reply(payload)) as tg,
                  patch("discord_delivery.request", return_value=discord_reply()) as discord):
                publication.deliver(self.state, plan, routes, {self.story["id"]: message},
                                    Mock(), headline_since=NOW)
                self.assertEqual(tg.call_count, 2)
                for call, dest in zip(tg.call_args_list, ("community", "channel")):
                    self.assertTrue(call.args[0].endswith("/sendMessage"))
                    self.assertEqual(call.kwargs["payload"],
                                     {**routes[dest], "parse_mode": "HTML", "disable_notification": True,
                                      "text": message.text, "link_preview_options": {"is_disabled": True}})
                self.assertEqual(discord.call_args.kwargs["payload"], {
                    "content": "**Acme raises ＜b＞new＜/b＞ & \\*Series A\\* ＠everyone**\n\n"
                               "Startups & Funding\n\n"
                               f"Publisher & Partners · 2025-01-01 00:00 UTC: <{URL}?a=2&b=3>",
                    "allowed_mentions": {"parse": []}, "flags": 4,
                })
            self.assertEqual(self.story["delivery"], dict.fromkeys(routes, "sent"))

    def test_current_source_and_canonical_publisher_link_required(self):
        paused = dict(SOURCE, enabled=False)
        for source in (paused, dict(SOURCE, name="Wrong Feed"), dict(SOURCE, url=URL + "/feed")):
            with self.subTest(source=source):
                self.assertFalse(publication.reserve(self.state, ROUTES, NOW, 1, sources=[source],
                                                     headline_since=NOW))
        for url in (SOURCE["url"], "https://other.example/news", URL + "?%74oken=abc", URL + "#fragment"):
            with self.subTest(url=url):
                self.story["url"] = url
                self.assertFalse(publication.reserve(self.state, ROUTES, NOW, 1, sources=[SOURCE],
                                                     headline_since=NOW))

    def test_gate_first_run_backlog_and_state_reset(self):
        recent = article("Ember raises US$75 million in Series B", URL + "/ember")
        self.story["published"] = NOW - 301
        with (patch("radar.registry", return_value=[SOURCE]), patch("radar.time.time", return_value=NOW),
              patch("radar.poll", return_value=[recent]), patch("radar.report_holds"),
              patch("radar.save_state") as save, patch("radar.deliver") as deliver,
              patch("radar.load_state", return_value=self.state),
              patch("radar.destinations", return_value=ROUTES)):
            radar.run()
            self.assertNotIn("headline_since", self.state)
            self.assertFalse(recent["delivery"])
            save.assert_not_called()
            deliver.assert_not_called()
            os.environ.update(HEADLINE_LINK_ENABLED="true", DRY_RUN="false")
            radar.run()
            self.assertEqual(self.state["headline_since"], NOW - 21600)
            self.assertEqual(self.story["delivery"], {"channel": "reserved"})
            self.assertEqual(recent["delivery"], {"channel": "reserved"})
            deliver.assert_called_once()
            storage.save_state(self.state, self.path)
            self.assertEqual(storage.load_state(self.path)["headline_since"], NOW - 21600)
            os.environ["HEADLINE_LINK_ENABLED"] = "false"
            radar.run()
            self.assertNotIn("headline_since", self.state)
            self.assertEqual(recent["delivery"], {"channel": "reserved"})
            os.environ["HEADLINE_LINK_ENABLED"] = "invalid"
            with self.assertRaises(ValueError):
                radar.run()

    def test_freshness_and_existing_dedup_and_holds(self):
        self.story["published"] = NOW - 21601
        self.assertFalse(publication.reserve(self.state, ROUTES, NOW, 1, sources=[SOURCE],
                                             headline_since=NOW - 25200))
        self.story["published"] += 1
        self.assertEqual(publication.reserve(self.state, ROUTES, NOW, 1, sources=[SOURCE],
                                             headline_since=NOW - 25200), [(self.story, "channel")])
        self.story["delivery"]["channel"] = "ambiguous"
        duplicate = article(TITLE, URL + "?utm_source=other")
        storage.ingest(self.state, [duplicate], NOW)
        self.assertEqual(len(self.state["stories"]), 1)
        self.assertFalse(publication.reserve(self.state, ROUTES, NOW, 1, sources=[SOURCE],
                                             headline_since=NOW - 25200))
        self.assertFalse(list(storage.qualified_since(self.state, 0, sources=[SOURCE], now=NOW)))

    def test_reviewed_copy_takes_precedence_and_mode_changes_stop_delivery(self):
        source, story, record = fixture("Go Blog", GO_URL)
        state = {"stories": {story["id"]: story}, "blocked": {}}
        plan = publication.reserve(state, ROUTES, REVIEW_TIME, 1, sources=[source],
                                   headline_since=REVIEW_TIME)
        cleared = publication.prepare_message(story, [source], REVIEW_TIME, headline_since=REVIEW_TIME)
        self.assertFalse(cleared.headline_link)
        self.assertIn(REVIEW_SUMMARY, cleared.text)
        record["reviewed"] = False
        headline = publication.prepare_message(story, [source], REVIEW_TIME, headline_since=REVIEW_TIME)
        self.assertTrue(headline.headline_link)
        self.assertNotIn(REVIEW_SUMMARY, headline.text)
        with (patch("publication.load_registry", return_value=[source]),
              patch("publication.time.time", return_value=REVIEW_TIME),
              patch("publication.send") as send, self.assertRaisesRegex(ValueError, "changed")):
            publication.deliver(state, plan, ROUTES, {story["id"]: cleared}, Mock(),
                                headline_since=REVIEW_TIME)
        send.assert_not_called()
        self.assertEqual(story["delivery"], {"channel": "reserved"})

    def test_default_feed_budget_rotates_by_due_time_regardless_of_approval(self):
        sources = list(radar.registry())
        approved = [s for s in sources if s["publication_approved"]]
        self.state["health"] = {s["url"]: {"next": NOW + 1} for s in approved}
        self.state["health"][approved[0]["url"]]["next"] = NOW
        with (patch("radar.load_state", return_value=self.state), patch("radar.time.time", return_value=NOW),
              patch("radar.poll", return_value=[]) as poll):
            radar.run()
        self.assertEqual(poll.call_count, len(sources))
        self.assertEqual({call.args[0]["url"] for call in poll.call_args_list}, {s["url"] for s in sources})
        self.assertNotIn("VentureBeat AI", {s["name"] for s in sources})
