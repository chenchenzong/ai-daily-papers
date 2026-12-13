"""Regression coverage for the daily limit, the waiting list, and publication updates."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

from scripts.update_library import (
    AIEnricher, atomic_write_json, build_outputs, load_config, parse_atom_feed,
    refresh_publications, _sync_venues,
)
from scripts.content_validation import validate_paper
from scripts.venues import RANK_URL
from test_update_library import atom_feed, make_entry


NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)
CONFIG = load_config(Path(__file__).resolve().parents[1] / "config/topics.json")


class DailyPipelineTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.disabled = AIEnricher(account_id="", api_key="")

    def selection(self, rows, day=13):
        now = NOW.replace(day=day)
        outputs = build_outputs(
            config=CONFIG, data_root=self.root, edition_date=now.date(), generated_at=now,
            ranked=rows, ai=self.disabled, from_date=now.date().replace(day=7),
        )
        atomic_write_json(self.root/"library.json", outputs["library"])
        atomic_write_json(self.root/"editions"/f"{now.date()}.json", outputs["edition"])
        return outputs

    def test_new_cap_preserves_strong_matches_and_carries_only_unseen_work(self):
        rows = [(make_entry(f"2612.{10000+i}v1"), CONFIG.topics[0], 9.0) for i in range(21)]
        rows += [(make_entry("2612.20001v1"), CONFIG.topics[1], 8.5)]
        rows += [(make_entry("2612.20002v1"), CONFIG.topics[3], 2.0)]
        first = self.selection(rows)
        self.assertEqual(first["edition"]["selection"], {"candidates":23, "windowDays":7, "limit":18})
        self.assertEqual(first["status"]["selected"], 18)
        self.assertIn("openworld", {p["topic"] for p in first["edition"]["papers"]})
        self.assertEqual(first["edition"], first["feed"]["edition"])
        repeat = self.selection(list(reversed(rows)))
        self.assertEqual(repeat["edition"], first["edition"])
        second = self.selection(rows, 14)
        self.assertEqual(second["status"]["selected"], 4)
        first_ids = {p["id"] for p in first["edition"]["papers"]}
        self.assertFalse(first_ids.intersection(p["id"] for p in second["edition"]["papers"]))
        self.assertEqual(self.selection(rows, 15)["status"]["selected"], 0)

    def test_atom_metadata_is_used_but_the_abstract_is_not_venue_evidence(self):
        xml = atom_feed([{"id":"2612.12345v1","summary":"Accepted at CVPR 2026"}])
        raw = parse_atom_feed(xml)[0][0]
        self.assertNotIn("venue", self.selection([(raw, CONFIG.topics[0], 10)])["edition"]["papers"][0])
        xml = xml.replace(b"</entry>", b"""
            <arxiv:comment>Accepted by AAAI-27</arxiv:comment>
            <arxiv:doi>10.0000/foo</arxiv:doi>
            <arxiv:journal_ref>To appear in AAAI 2027</arxiv:journal_ref>
        </entry>""")
        record = parse_atom_feed(xml)[0][0]
        self.assertEqual(record.doi,"10.0000/foo")
        self.assertEqual(record.journal_ref, "To appear in AAAI 2027")
        updated = self.selection([(record, CONFIG.topics[0], 10)])
        card = updated["edition"]["papers"][0]
        self.assertEqual(card["venue"]["name"], "AAAI")
        self.assertEqual(card["venue"]["status"], "accepted")
        validate_paper(card, "test")

    def test_metadata_refresh_updates_archive_and_keeps_independent_evidence(self):
        entry = make_entry()
        outputs = self.selection([(entry,CONFIG.topics[0],10)])
        historical = json.loads(json.dumps(outputs["edition"]))
        client = Mock()
        client.fetch_by_ids.return_value = [replace(entry,comment="Accepted to NeurIPS 2026")]
        refresh_publications(outputs,client,[],"")
        self.assertEqual(outputs["status"]["venueRechecked"],1)
        self.assertTrue(_sync_venues(historical, {p["id"]:p for p in outputs["library"]["papers"]}))
        self.assertEqual(historical["papers"],outputs["edition"]["papers"])
        self.assertEqual(historical["papers"][0]["venue"]["status"],"accepted")
        paper = outputs["library"]["papers"][0]
        paper["venue"] = dict(name="ICML",year=2026,status="published",evidence="publisher",
                              rank="CCF A",rankUrl=RANK_URL,url="https://proceedings.mlr.press/example")
        refresh_publications(outputs,client,[entry],"")
        self.assertEqual(outputs["edition"]["papers"][0]["venue"]["status"],"published")
        self.assertEqual(outputs["status"]["ccfACount"],1)

    def test_history_fetch_errors_do_not_remove_existing_labels(self):
        entry = replace(make_entry(),comment="Accepted by AAAI-27")
        outputs = self.selection([(entry,CONFIG.topics[0],10)])
        client=Mock()
        client.fetch_by_ids.side_effect=TimeoutError()
        refresh_publications(outputs,client,[],"arxiv-2612.11111")
        self.assertEqual(outputs["status"]["venueCursor"],"arxiv-2612.11111")
        self.assertEqual(outputs["status"]["venueRechecked"],0)
        self.assertEqual(outputs["status"]["ccfACount"],1)
