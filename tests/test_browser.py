"""Synthetic browser observations; these tests never connect to Chrome."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from career_agent import browser
from career_agent.cli import main
from career_agent.workspace import init, read, write


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = init(Path(self.temp.name).resolve() / ".career-private")
        self.file = self.root / "intake/browser-check.json"
        self.check = {"browser": "chrome", "connection": "connected", "profile_label": "Fictional profile",
                      "sites": {"linkedin": "signed_in", "x": "sign_in_required"},
                      "observed_at": "2000-01-01T00:00:00+00:00", "tool_receipt_ref": "synthetic-test-observation"}

    def tearDown(self):
        self.temp.cleanup()

    def test_blank_install_does_not_claim_a_connected_browser(self):
        result = browser.status(self.root)
        self.assertFalse(result["last_recorded_ready"])
        self.assertEqual(result["channels_needing_setup"], ["linkedin", "x"])

    def test_signed_in_sites_are_distinct_from_live_readiness(self):
        write(self.file, self.check)
        result = browser.record_check(self.root, self.file)
        self.assertEqual(result["channels_needing_setup"], ["x"])
        self.assertFalse(result["last_recorded_ready"])
        self.check["sites"]["x"] = "signed_in"
        write(self.file, self.check)
        result = browser.record_check(self.root, self.file)
        self.assertTrue(result["last_recorded_ready"])
        self.assertIn("not a live", result["note"])
        self.assertFalse(read(self.root / "permissions.json")["submit"])

    def test_bad_or_secret_observations_do_not_change_state(self):
        before = (self.root / browser.CONFIG).read_bytes()
        for changes in ({"cookie": "synthetic forbidden input"}, {"observed_at": "2000-01-01"},
                        {"observed_at": "2999-01-01T00:00:00Z"}, {"connection": "unavailable"},
                        {"sites": {"linkedin": "signed_in"}}, {"tool_receipt_ref": ""}):
            with self.subTest(changes=changes):
                write(self.file, {**self.check, **changes})
                with self.assertRaises(ValueError):
                    browser.record_check(self.root, self.file)
                self.assertEqual((self.root / browser.CONFIG).read_bytes(), before)

    def test_unsupported_python_stops_before_creating_workspace(self):
        missing = self.root.parent / "not-created/.career-private"
        errors = StringIO()
        with patch("career_agent.cli.sys.version_info", (3, 9)), redirect_stderr(errors):
            self.assertEqual(main(["--workspace", str(missing), "onboard"]), 2)
        self.assertIn("Python 3.10", errors.getvalue())
        self.assertFalse(missing.exists())
