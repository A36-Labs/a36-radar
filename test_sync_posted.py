"""Test the Actions producer with no environment files or network traffic."""
import importlib.util
import os
from pathlib import Path
import sys
import tomllib
import unittest
from unittest.mock import patch


WORKER = Path(__file__).with_name("news-worker")
spec = importlib.util.spec_from_file_location("sync_posted", WORKER / "sync_posted.py")
producer = importlib.util.module_from_spec(spec)
with patch.object(sys, "path", [str(WORKER), *sys.path]):
    spec.loader.exec_module(producer)


SETTINGS = {
    "NEWS_INGEST_ENABLED": "true",
    "NEWS_INGEST_HOST": "a36-news-ingest.a36labs.workers.dev",
    "NEWS_INGEST_AUDIENCE": "a36-news-ingest",
    "NEWS_INGEST_KEY_ID": "fixture",
    "NEWS_INGEST_SIGNING_KEY": "01" * 32,
}


class SyncPostedTests(unittest.TestCase):
    def test_worker_templates_use_approved_ingress_and_private_reader(self):
        ingest = tomllib.loads((WORKER / "wrangler.toml").read_text())
        reader = tomllib.loads((WORKER.parent / "news-reader" / "wrangler.toml").read_text())
        self.assertEqual(f'{ingest["name"]}.a36labs.workers.dev', SETTINGS["NEWS_INGEST_HOST"])
        self.assertIs(ingest["workers_dev"], True)
        self.assertIs(ingest["preview_urls"], False)
        self.assertNotIn("route", ingest)
        self.assertNotIn("routes", ingest)
        self.assertEqual(ingest["vars"]["INGEST_ENABLED"], "false")
        self.assertEqual(ingest["vars"]["INGEST_AUDIENCE"], SETTINGS["NEWS_INGEST_AUDIENCE"])
        self.assertIs(reader["workers_dev"], False)
        self.assertIs(reader["preview_urls"], False)
        self.assertNotIn("route", reader)
        self.assertEqual(reader["routes"], [])
        self.assertEqual(reader["vars"]["NEWS_READ_ENABLED"], "false")
        self.assertEqual(reader["vars"]["ASK_RADAR_ENABLED"], "false")

    def test_disabled_skips_state_and_transport(self):
        with (patch.dict(os.environ, {}, clear=True), patch.object(producer, "load_state") as state,
              patch.object(producer, "request") as request):
            producer.synchronize()
        state.assert_not_called()
        request.assert_not_called()

    def test_sends_exact_confirmed_snapshot_once(self):
        wire = b'{"synthetic":"canonical"}'
        with (patch.dict(os.environ, SETTINGS, clear=True),
              patch.object(producer, "load_state", return_value={}),
              patch.object(producer, "load_registry", return_value=[]),
              patch.object(producer, "build_snapshot", return_value=wire) as build,
              patch.object(producer, "request", return_value=(200, {}, b'{"result":"committed"}')) as request):
            producer.synchronize()
            self.assertTrue(build.call_args.kwargs["published_only"])
            request.assert_called_once()
            self.assertEqual(
                request.call_args.args,
                ("https://a36-news-ingest.a36labs.workers.dev/v1/news/snapshot",),
            )
            self.assertEqual(request.call_args.kwargs["headers"]["X-News-Audience"], "a36-news-ingest")
            self.assertIs(request.call_args.kwargs["raw_json"], wire)
            self.assertEqual(request.call_args.kwargs["limit"], 1024)
            request.side_effect = TimeoutError
            request.reset_mock()
            with self.assertRaises(TimeoutError):
                producer.synchronize()
            request.assert_called_once()

    def test_rejects_invalid_destination_before_reading_state(self):
        with (patch.dict(os.environ, dict(SETTINGS, NEWS_INGEST_HOST=SETTINGS["NEWS_INGEST_HOST"] + "/extra"),
                         clear=True),
              patch.object(producer, "load_state") as state, self.assertRaises(ValueError)):
            producer.synchronize()
        state.assert_not_called()

    def test_dotted_hostname_is_rejected_as_audience_before_transport(self):
        with (patch.dict(os.environ, dict(SETTINGS, NEWS_INGEST_AUDIENCE=SETTINGS["NEWS_INGEST_HOST"]),
                         clear=True),
              patch.object(producer, "load_state", return_value={}),
              patch.object(producer, "load_registry", return_value=[]),
              patch.object(producer, "build_snapshot", return_value=b"{}"),
              patch.object(producer, "request") as request, self.assertRaises(ValueError)):
            producer.synchronize()
        request.assert_not_called()
