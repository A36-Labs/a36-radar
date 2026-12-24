import os
import unittest
from unittest.mock import patch

import discovery
import editorial
import publication
import radar
import storage
from test_radar import NOW, SOURCE, URL
from test_reviewed_copy import reviewed_copy

DAY = 86400
PRIMARY = dict(SOURCE, trust="primary", hint="Builder Ecosystem",
               verified=True, publication_approved=True)


def announcement(label, age=DAY, stamp="2025-01-15T10:00Z", source=PRIMARY):
    return editorial.evaluate("Acme announces developer conference", f"{label}: {stamp}",
                              URL, NOW - age, source, NOW)


class DiscoveryTests(unittest.TestCase):
    def test_upcoming_windows(self):
        for label, days in (("Event starts", 3), ("Hackathon starts", 5),
                            ("Residency starts", 7), ("Application deadline", 2)):
            with self.subTest(label=label):
                story = announcement(label, days * DAY)
                self.assertIsNotNone(story)
                self.assertEqual(editorial.editorial_score(story, NOW + 1), 0)
                self.assertIsNone(announcement(label, days * DAY + 1))

    def test_no_unbounded_or_secondary_extension(self):
        for stamp in ("soon", "2025-01-02T12:00+00:90", "2025-02-30T12:00Z", "2025-01-10", "2025-01-01T00:00Z",
                      "2025-08-01T00:00Z", "2025-01-02T00:00Z canceled",
                      "2025-01-02T00:00Z Application deadline: 2025-01-01T01:00Z"):
            self.assertIsNone(announcement("Event starts", age=DAY + 1, stamp=stamp))
        self.assertIsNone(announcement("Event starts", age=DAY + 1,
                                       source=dict(PRIMARY, trust="journalism")))
        self.assertIsNotNone(announcement("Event starts", age=DAY, stamp="soon"))
        self.assertIsNone(announcement("Event starts", age=-301))
        self.assertIsNone(announcement("Event starts", stamp="2025-01-02T00:00Z sponsored"))

    def test_feed_to_reservation_and_milo_cutoff(self):
        data = f"""<rss><channel><item><title>Acme announces developer hackathon</title>
        <description>Hackathon starts: 2025-01-01T02:00+01:00</description>
        <link>{URL}</link><pubDate>Tue, 31 Dec 2024 00:00:00 GMT</pubDate>
        </item></channel></rss>"""
        story, = discovery.parse_feed(data.encode(), PRIMARY, NOW)
        state = {"stories": {story["id"]: story}, "blocked": {}}
        self.assertGreaterEqual(editorial.editorial_score(story, NOW), 34)
        self.assertIsNone(editorial.freshness(story["published"], NOW))
        self.assertFalse(list(storage.qualified_since(state, 0, sources=[PRIMARY], now=NOW)))
        self.assertFalse(publication.reserve(state, {"channel": {}}, NOW, 1, sources=[PRIMARY]))
        self.assertFalse(publication.reserve(state, {"channel": {}}, NOW + 3600, 1,
                                             sources=[PRIMARY]))

    @patch("editorial.cleared_copy", new=reviewed_copy)
    def test_equal_routes_independent_holds(self):
        story = announcement("Residency starts")
        self.assertLess(story["importance"], 65)
        state = {"stories": {story["id"]: story}, "blocked": {}}
        routes = {"community": {}, "channel": {}}
        self.assertFalse(publication.reserve(state, routes, NOW, 1, sources=[SOURCE]))
        plan = publication.reserve(state, routes, NOW, 1, sources=[PRIMARY])
        self.assertEqual([d for _, d in plan], list(routes))
        story["delivery"] = {"community": "ambiguous", "channel": "pending"}
        story["receipts"] = {"channel": {"message_id": 42, "sent_at": NOW}}
        self.assertFalse(publication.reserve(state, routes, NOW, 1, sources=[PRIMARY]))

    def test_oldest_due_first_and_bounded(self):
        sources = list(radar.registry())[:4]
        state = {"stories": {}, "health": {s["url"]: {"next": n}
                 for s, n in zip(sources, (NOW+1, NOW, NOW-1, NOW-2))}, "hosts": {}}
        with (patch.dict(os.environ, {"MAX_FEEDS_PER_RUN": "2"}, clear=True),
              patch("radar.registry", return_value=sources),
              patch("radar.load_state", return_value=state),
              patch("radar.time.time", return_value=NOW),
              patch("radar.poll", return_value=[]) as poll,
              patch("radar.ingest"), patch("radar.report_holds"),
              patch("radar.save_state") as save, patch("publication.request") as request):
            radar.run()
            self.assertEqual([call.args[0] for call in poll.call_args_list], sources[3:1:-1])
            save.assert_not_called()
            request.assert_not_called()
