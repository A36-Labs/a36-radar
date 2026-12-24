"""Offline Discord destination, rendering and delivery regression tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import discord_delivery
import publication
import radar
import storage
from test_reviewed_clearance import GO_URL, IMAGE_CREDIT, IMAGE_URL, NOW, fixture, state_for

WEBHOOK_ID = 1000000000000000000
CHANNEL_ID = 1000000000000000001
MESSAGE_ID = 1000000000000000002
WEBHOOK = f"https://discord.com/api/webhooks/{WEBHOOK_ID}/" + "x"*68
DISCORD = {"DISCORD_ENABLED": "true", "DISCORD_WEBHOOK_URL": WEBHOOK}
TELEGRAM = {
    "TELEGRAM_BOT_TOKEN": "123456:" + "x"*32,
    "TELEGRAM_COMMUNITY_ENABLED": "true", "TELEGRAM_COMMUNITY_CHAT_ID": "-1001234567890",
    "TELEGRAM_CHANNEL_ENABLED": "true", "TELEGRAM_CHANNEL_CHAT_ID": "-1001234567891",
}


def discord_reply(**overrides):
    fields = dict(id=str(MESSAGE_ID), channel_id=str(CHANNEL_ID), webhook_id=str(WEBHOOK_ID))
    return 200, {}, json.dumps(dict(fields, **overrides)).encode()


def telegram_reply(payload):
    result = {"message_id": 11, "chat": {"id": payload["chat_id"]}}
    if "message_thread_id" in payload:
        result["message_thread_id"] = payload["message_thread_id"]
    return 200, {}, json.dumps(dict(ok=True, result=result)).encode()


class DiscordTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.getaddrinfo", side_effect=AssertionError))
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def test_route_config_is_independent_and_secret_safe(self):
        for env, expected in ((TELEGRAM, ("community", "channel")), (DISCORD, ("discord",)),
                              (TELEGRAM | DISCORD, ("community", "channel", "discord"))):
            with self.subTest(routes=expected), patch.dict(os.environ, env, clear=True):
                routes = publication.destinations(False)
                self.assertEqual(tuple(routes), expected)
                self.assertNotIn(WEBHOOK, repr(routes))
                if "discord" in routes:
                    self.assertEqual(routes["discord"], {"webhook_id": WEBHOOK_ID})
        with patch.dict(os.environ, TELEGRAM | {"DISCORD_WEBHOOK_URL": "invalid"}, clear=True):
            self.assertNotIn("discord", publication.destinations(False))

    def test_webhook_requires_canonical_url_and_enabled_flag(self):
        invalid_urls = ("", WEBHOOK.replace("https:", "http:"),
                        WEBHOOK.replace("discord.com", "discord.com.example"),
                        WEBHOOK.replace("discord.com", "discordapp.com"),
                        WEBHOOK.replace("discord.com", "user@discord.com"),
                        WEBHOOK.replace("discord.com", "discord.com:443"),
                        WEBHOOK.replace("/api/webhooks", "/webhooks"),
                        WEBHOOK.replace(str(WEBHOOK_ID), str(2**64)),
                        WEBHOOK.rsplit("/", 1)[0] + "/short",
                        WEBHOOK + "?wait=true", WEBHOOK + "#", WEBHOOK + "/")
        for url in invalid_urls:
            with self.subTest(url=url != ""), patch.dict(
                    os.environ, DISCORD | {"DISCORD_WEBHOOK_URL": url}, clear=True):
                with self.assertRaisesRegex(ValueError, "^Invalid Discord webhook configuration$"):
                    publication.destinations(False)
        with patch.dict(os.environ, {"DISCORD_ENABLED": "sometimes"}):
            with self.assertRaises(ValueError):
                publication.destinations(True)

    def test_dry_run_needs_no_secret_and_sends_nothing(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        state.update(seen={}, health={}, hosts={}, archive={}, legacy=[], recent_titles=[])
        with (patch.dict(os.environ, {"DISCORD_ENABLED": "true"}),
              patch("discord_delivery.webhook", side_effect=AssertionError) as webhook,
              patch("discord_delivery.request") as discord_request,
              patch("publication.request") as telegram_request,
              patch("radar.registry", return_value=[source]),
              patch("radar.load_state", return_value=state),
              patch("radar.poll", return_value=[]),
              patch("radar.time.time", return_value=NOW),
              patch("radar.save_state") as save):
            self.assertEqual(publication.destinations(True), {"discord": {}})
            radar.run()
        webhook.assert_not_called()
        discord_request.assert_not_called()
        telegram_request.assert_not_called()
        save.assert_not_called()
        self.assertEqual(story["delivery"], {"discord": "reserved"})

    def test_conversion_inerts_html_markdown_and_mentions(self):
        text = ('<b>*Heading* &lt;b&gt; @everyone</b>\n\n'
                '@here &lt;@123&gt; &lt;@&amp;456&gt; [text](https://example.org)\n\n'
                '<a href="https://go.dev/article?one=1&amp;two=2">Go Blog</a>'
                '\n\nImage: Fixture &amp; Go team')
        content = discord_delivery.render(text)
        self.assertTrue(content.startswith("**\\*Heading\\* ＜b＞ ＠everyone**"))
        for unsafe in ("<b>", "@everyone", "@here", "<@123>", "<@&456>", "[text]("):
            self.assertNotIn(unsafe, content)
        self.assertIn("<https://go.dev/article?one=1&two=2>", content)
        self.assertIn("Image: Fixture & Go team", content)
        with self.assertRaises(ValueError):
            discord_delivery.render(text.replace("&lt;b&gt;", "<script>"))

    def test_photo_webhook_payload_and_text_only_default(self):
        source, story, review = fixture("Go Blog", GO_URL)
        with patch.dict(os.environ, DISCORD):
            route = publication.destinations(False)["discord"]
            for image in (False, True):
                if image:
                    review.update(image_url=IMAGE_URL, image_credit=IMAGE_CREDIT)
                prepared = publication.prepare_message(story, [source], NOW)
                with patch("discord_delivery.request", return_value=discord_reply()) as request:
                    self.assertEqual(discord_delivery.send(route, prepared.text, image_url=prepared.image_url),
                                     ("sent", {"message_id": MESSAGE_ID, "channel_id": CHANNEL_ID}))
                request.assert_called_once()
                self.assertEqual(request.call_args.args, (WEBHOOK + "?wait=true",))
                payload = request.call_args.kwargs["payload"]
                self.assertEqual(payload["allowed_mentions"], {"parse": []})
                self.assertIn(review["original_headline"], payload["content"])
                self.assertIn(review["original_summary"], payload["content"])
                self.assertIn(f'<{review["licence_url"]}>', payload["content"])
                self.assertIn(review["change_notice"], payload["content"])
                self.assertIn(f"<{GO_URL}>", payload["content"])
                if image:
                    self.assertEqual(payload["embeds"], [{"image": {"url": IMAGE_URL}}])
                    self.assertIn(IMAGE_CREDIT, payload["content"])
                else:
                    self.assertNotIn("embeds", payload)
                    self.assertNotIn("Image:", payload["content"])

    def test_limits_are_per_destination_before_reservation(self):
        source, story, review = fixture("Go Blog", GO_URL + "a"*850)
        review.update(image_url=IMAGE_URL, image_credit=IMAGE_CREDIT)
        routes = {"community": {}, "discord": {}}
        plan = publication.reserve(state_for(story), routes, NOW, 1, sources=[source])
        self.assertEqual([dest for _, dest in plan], ["discord"])

        source, story, review = fixture("Go Blog", GO_URL + "a"*1390)
        review["original_headline"] = "*"*220
        plan = publication.reserve(state_for(story), routes, NOW, 1, sources=[source])
        self.assertEqual([dest for _, dest in plan], ["community"])

    def test_missing_or_mismatched_receipt_and_uncertain_outcomes_are_ambiguous(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        message = publication.prepare_message(story, [source], NOW).text
        with patch.dict(os.environ, DISCORD):
            route = publication.destinations(False)["discord"]
            uncertain = (discord_reply(id=str(2**64)), discord_reply(channel_id=8),
                         discord_reply(webhook_id=str(WEBHOOK_ID + 10)),
                         discord_reply(id=None), (204, {}, b""), (503, {}, b"{}"))
            for response in uncertain:
                with patch("discord_delivery.request", return_value=response) as request:
                    self.assertEqual(discord_delivery.send(route, message), ("ambiguous", 0))
                    request.assert_called_once()
            with patch("discord_delivery.request", side_effect=TimeoutError) as request:
                self.assertEqual(discord_delivery.send(route, message), ("ambiguous", 0))
                request.assert_called_once()

    def test_all_routes_checkpoint_distinct_receipts_and_reload(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        state.update(seen={story["id"]: NOW}, health={}, hosts={}, archive={}, legacy=[], recent_titles=[])
        with patch.dict(os.environ, TELEGRAM | DISCORD):
            routes = publication.destinations(False)
            plan = publication.reserve(state, routes, NOW, 1, sources=[source])
            messages = {story["id"]: publication.prepare_message(story, [source], NOW)}
            directory = self.enterContext(tempfile.TemporaryDirectory())
            path = Path(directory) / "state.json"
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW),
                  patch("publication.time.sleep"),
                  patch("discord_delivery.request", return_value=discord_reply()) as discord_request,
                  patch("publication.request", side_effect=lambda _, payload: telegram_reply(payload)) as telegram_request):
                publication.deliver(state, plan, routes, messages, lambda state: storage.save_state(state, path))
                publication.deliver(state, plan, routes, messages, Mock())
            discord_request.assert_called_once()
            self.assertEqual(telegram_request.call_count, 2)
            self.assertNotIn(WEBHOOK, path.read_text())
            self.assertNotIn("webhook_id", path.read_text())
            persisted = storage.load_state(path)["stories"][story["id"]]
            self.assertEqual(persisted["delivery"], dict.fromkeys(routes, "sent"))
            self.assertEqual(persisted["receipts"]["discord"],
                             {"message_id": MESSAGE_ID, "channel_id": CHANNEL_ID, "sent_at": NOW})
            self.assertEqual(persisted["receipts"]["community"], {"message_id": 11, "sent_at": NOW})

    def test_ambiguous_discord_is_held_while_telegram_completes(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        with patch.dict(os.environ, TELEGRAM | DISCORD):
            configured = publication.destinations(False)
            routes = {"discord": configured["discord"], "channel": configured["channel"]}
            plan = publication.reserve(state, routes, NOW, 1, sources=[source])
            messages = {story["id"]: publication.prepare_message(story, [source], NOW)}
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW), patch("publication.time.sleep"),
                  patch("discord_delivery.request", side_effect=TimeoutError) as request,
                  patch("publication.request",
                        side_effect=lambda _, payload: telegram_reply(payload)) as telegram_request):
                publication.deliver(state, plan, routes, messages, Mock())
                publication.deliver(state, plan, routes, messages, Mock())
            request.assert_called_once()
            telegram_request.assert_called_once()
            self.assertEqual(story["delivery"], {"discord": "ambiguous", "channel": "sent"})
            self.assertEqual(set(story["receipts"]), {"channel"})
            self.assertEqual(publication.reserve(state, routes, NOW + 1, 1, sources=[source]), [])

    def test_confirmed_discord_rate_limit_does_not_pause_telegram(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        with patch.dict(os.environ, TELEGRAM | DISCORD):
            configured = publication.destinations(False)
            routes = {"discord": configured["discord"], "channel": configured["channel"]}
            plan = publication.reserve(state, routes, NOW, 1, sources=[source])
            messages = {story["id"]: publication.prepare_message(story, [source], NOW)}
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW), patch("publication.time.sleep"),
                  patch("discord_delivery.request", return_value=(429, {}, b'{"retry_after":3.5}')),
                  patch("publication.request", side_effect=lambda _, payload: telegram_reply(payload))):
                publication.deliver(state, plan, routes, messages, Mock())
            self.assertEqual(state["blocked"], {"discord": NOW + 60})
            self.assertEqual(story["delivery"], {"discord": "pending", "channel": "sent"})
            self.assertEqual(publication.reserve(state, routes, NOW + 30, 1, sources=[source]), [])
            self.assertEqual(publication.reserve(state, routes, NOW + 60, 1, sources=[source]),
                             [(story, "discord")])

    def test_changed_clearance_or_image_holds_discord_after_telegram(self):
        for change in ({"reviewed": False}, {"image_url": "https://static.go.dev/other.webp"}):
            with self.subTest(change=change), patch.dict(os.environ, TELEGRAM | DISCORD):
                source, story, review = fixture("Go Blog", GO_URL)
                review.update(image_url=IMAGE_URL, image_credit=IMAGE_CREDIT)
                state = state_for(story)
                configured = publication.destinations(False)
                routes = {name: configured[name] for name in ("community", "discord")}
                plan = publication.reserve(state, routes, NOW, 1, sources=[source])
                prepared = publication.prepare_message(story, [source], NOW)
                with (patch("publication.load_registry", return_value=[source]),
                      patch("publication.time.time", return_value=NOW),
                      patch("publication.time.sleep", side_effect=lambda _: review.update(change)),
                      patch("publication.request", side_effect=lambda _, payload: telegram_reply(payload)),
                      patch("discord_delivery.request") as discord_request):
                    with self.assertRaises(ValueError):
                        publication.deliver(state, plan, routes, {story["id"]: prepared}, Mock())
                discord_request.assert_not_called()
                self.assertEqual(story["delivery"], {"community": "sent", "discord": "reserved"})
                self.assertEqual(set(story["receipts"]), {"community"})

    def test_confirmed_telegram_rate_limit_does_not_pause_discord(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        with patch.dict(os.environ, TELEGRAM | DISCORD):
            routes = publication.destinations(False)
            plan = publication.reserve(state, routes, NOW, 1, sources=[source])
            messages = {story["id"]: publication.prepare_message(story, [source], NOW)}
            response = (429, {}, b'{"ok":false,"error_code":429,"parameters":{"retry_after":90}}')
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW), patch("publication.time.sleep"),
                  patch("publication.request", return_value=response) as telegram_request,
                  patch("discord_delivery.request", return_value=discord_reply()) as discord_request):
                publication.deliver(state, plan, routes, messages, Mock())
            telegram_request.assert_called_once()
            discord_request.assert_called_once()
            self.assertEqual(state["blocked"], {"community": NOW + 90, "channel": NOW + 90})
            self.assertEqual(story["delivery"], {"community": "pending", "channel": "pending", "discord": "sent"})

    def test_webhook_identity_change_leaves_reservation_held(self):
        source, story, _ = fixture("Go Blog", GO_URL)
        state = state_for(story)
        with patch.dict(os.environ, DISCORD):
            routes = publication.destinations(False)
            plan = publication.reserve(state, routes, NOW, 1, sources=[source])
            messages = {story["id"]: publication.prepare_message(story, [source], NOW)}
            os.environ["DISCORD_WEBHOOK_URL"] = WEBHOOK.replace(str(WEBHOOK_ID), str(WEBHOOK_ID + 10))
            with (patch("publication.load_registry", return_value=[source]),
                  patch("publication.time.time", return_value=NOW),
                  patch("discord_delivery.request") as request):
                with self.assertRaisesRegex(ValueError, "Reserved Discord webhook changed"):
                    publication.deliver(state, plan, routes, messages, Mock())
            request.assert_not_called()
            self.assertEqual(story["delivery"], {"discord": "reserved"})
            self.assertNotIn("receipts", story)
