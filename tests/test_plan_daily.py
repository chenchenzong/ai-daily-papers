import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.plan_daily import decide, live_matches


class DailyPlanTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = datetime(2026, 12, 14, 0, 7, tzinfo=timezone.utc)
        self.matches = Mock(return_value=True)
        self.save("2026-12-14")

    def save(self, date, state="ok"):
        feed = {"edition": {"date": date, "papers": []}}
        status = {"editionDate": date, "status": state, "mode": "degraded"}
        (self.root / "feed.json").write_text(json.dumps(feed))
        (self.root / "status.json").write_text(json.dumps(status))

    def plan(self, event="schedule"):
        return decide(event, self.now, self.root, self.matches)

    def test_missed_or_failed_update_is_caught_up(self):
        self.save("2026-12-13")
        self.assertEqual(self.plan(), "update")
        self.assertEqual(self.plan("push"), "update")
        self.save("2026-12-14", state="error")
        self.assertEqual(self.plan(), "update")
        self.matches.assert_not_called()

    def test_backup_does_not_reprocess_completed_search(self):
        self.assertEqual(self.plan(), "skip")
        self.matches.assert_called_once()
        self.assertEqual(self.plan("push"), "deploy")
        self.assertEqual(self.plan("workflow_dispatch"), "update")
        self.matches.assert_called_once()

    def test_only_redeploy_after_a_partial_publish(self):
        self.matches.return_value = False
        self.assertEqual(self.plan(), "deploy")

    def test_shanghai_day_boundary(self):
        self.save("2026-12-13")
        self.now = datetime(2026, 12, 13, 23, 59, tzinfo=timezone.utc)
        self.assertEqual(self.plan(), "skip")
        self.assertEqual(self.plan("push"), "deploy")
        self.now = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(self.plan(), "update")

    @patch("scripts.plan_daily.urllib.request.urlopen", side_effect=TimeoutError)
    def test_live_probe_failure_cannot_trigger_more_inference(self, _):
        self.assertEqual(decide("schedule", self.now, self.root, live_matches), "deploy")
