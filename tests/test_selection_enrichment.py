"""Quota and consistency checks for daily selection, with no network calls."""

import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from scripts.update_library import (
    ArxivEntry,
    atomic_write_json,
    build_outputs,
    load_config,
    paper_from_entry,
)

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)
CONFIG = load_config(Path(__file__).resolve().parents[1] / "config/topics.json")
TOPIC = CONFIG.topics[0]
ANALYSIS = {
    "titleZh": "中文标题",
    "summary": "中文摘要",
    "relevance": "标注成本可比性",
    "readingHint": "核实对比预算",
    "tags": ["主动学习"],
    "priority": "focus",
}


def entry(number):
    identifier = f"2612.{number:05}"
    url = f"https://arxiv.org/abs/{identifier}"
    return ArxivEntry(
        raw_id=url, arxiv_id=identifier, version=1, title="Active Learning",
        summary="Active learning with an annotation budget.", authors=["Example"],
        published=NOW - timedelta(days=2), updated=NOW - timedelta(days=1),
        categories=["cs.LG"], primary_category="cs.LG", comment=None,
        paper_url=url, pdf_url=None,
    )


class SelectionEnrichmentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ai = Mock(enabled=True, halted=False)
        self.ai.enrich.return_value = ANALYSIS

    def run_pipeline(self, ranked, config=CONFIG, now=NOW):
        day = now.date()
        result = build_outputs(
            config=config, data_root=self.root, edition_date=day, generated_at=now,
            from_date=day - timedelta(days=6), ranked=ranked, ai=self.ai,
        )
        atomic_write_json(self.root / "library.json", result["library"])
        atomic_write_json(self.root / "editions" / f"{day}.json", result["edition"])
        cards = result["edition"]["papers"]
        self.assertEqual(result["feed"]["edition"]["papers"], cards)
        self.assertEqual(result["status"]["selected"], len(cards))
        for card in cards:
            self.assertIn(card, result["library"]["papers"])
        return cards, result["status"]

    def test_only_final_cards_use_quota_and_rerunning_reuses_them(self):
        known = paper_from_entry(entry(1), TOPIC, 15, self.ai, allow_ai=False)
        atomic_write_json(self.root / "library.json", {"papers": [known]})
        ranked = [(entry(i), TOPIC, 16 - i) for i in (1, 3, 2, 2)]
        config = replace(CONFIG, edition_max_papers=1)
        first, status = self.run_pipeline(ranked, config)
        self.assertEqual([p["id"] for p in first], ["arxiv-2612.00002"])
        self.assertEqual(status["aiEnriched"], 1)
        again, status = self.run_pipeline(ranked, config)
        self.assertEqual(first, again)
        self.assertEqual(status["aiAttempted"], 0)
        self.ai.enrich.assert_called_once_with(entry(2), TOPIC, 14)

    def test_reruns_keep_published_cards_but_next_day_is_fresh(self):
        config = replace(CONFIG, edition_max_papers=2, ai_max_papers_per_run=1)
        first, status = self.run_pipeline([(entry(i), TOPIC, 12 - i) for i in (1, 2)], config)
        self.assertEqual(status["aiAttempted"], 1)
        self.assertEqual(status["mode"], "degraded")
        again, status = self.run_pipeline([(entry(3), TOPIC, 20)], config)
        self.assertEqual([p["id"] for p in first], [p["id"] for p in again])
        self.assertEqual(status["aiAttempted"], 1)
        self.assertEqual(status["mode"], "ai-enriched")
        tomorrow = NOW + timedelta(days=1)
        new, status = self.run_pipeline([
            (entry(1), TOPIC, 11), (replace(entry(2), updated=tomorrow), TOPIC, 10),
            (entry(4), TOPIC, 12),
        ], replace(config, ai_max_papers_per_run=2), now=tomorrow)
        self.assertEqual([p["id"] for p in new], ["arxiv-2612.00004", "arxiv-2612.00002"])
        self.assertEqual(status["aiEnriched"], 2)

    def test_prior_review_wins_over_raw_edition_and_new_version(self):
        original = entry(1)
        raw = paper_from_entry(original, TOPIC, 9, self.ai, allow_ai=False)
        review = dict(raw, **ANALYSIS, analysisStatus="human-reviewed")
        del review["score"], review["updatedAt"]
        atomic_write_json(self.root / "editions/2026-12-12.json", {
            "date": "2026-12-12", "papers": [review],
        })
        atomic_write_json(self.root / "editions/2026-12-13.json", {
            "date": "2026-12-13", "papers": [raw],
        })
        for batch in ([], [(replace(original, updated=NOW), TOPIC, 9)]):
            cards, status = self.run_pipeline(batch)
            self.assertEqual(cards[0]["analysisStatus"], "human-reviewed")
            self.assertEqual(cards[0]["summary"], ANALYSIS["summary"])
            self.assertEqual(status["aiAttempted"], 0)
        self.ai.enrich.assert_not_called()

    def test_failed_revision_preserves_last_analysis_then_retries_stored_abstract(self):
        original = entry(1)
        updated = replace(original, summary="Revised abstract.", updated=NOW)
        self.run_pipeline([(original, TOPIC, 10)])
        self.ai.enrich.return_value = None
        cards, status = self.run_pipeline([(updated, TOPIC, 10)])
        self.assertEqual(status["mode"], "degraded")
        self.assertEqual(status["aiEnriched"], 0)
        self.assertEqual(cards[0]["summary"], ANALYSIS["summary"])
        self.assertNotEqual(cards[0]["analysisUpdatedAt"], cards[0]["updatedAt"])
        self.ai.enrich.return_value = dict(ANALYSIS, summary="新版解读")
        cards, status = self.run_pipeline([])
        self.assertEqual(self.ai.enrich.call_args.args[0].summary, updated.summary)
        self.assertEqual(cards[0]["summary"], "新版解读")
        self.assertEqual(cards[0]["analysisUpdatedAt"], cards[0]["updatedAt"])
        self.assertEqual(status["aiEnriched"], 1)

    def test_quota_error_stops_calls_then_missing_cards_can_be_completed(self):
        def exhausted(*args):
            self.ai.halted = True
            return None

        self.ai.enrich.side_effect = exhausted
        cards, status = self.run_pipeline([(entry(i), TOPIC, 10) for i in (1, 2, 3)])
        self.assertEqual(status["mode"], "degraded")
        self.assertEqual(status["aiAttempted"], 1)
        self.assertTrue(all(p["analysisStatus"] == "metadata-only" for p in cards))
        self.ai.halted = False
        self.ai.enrich.side_effect = None
        cards, status = self.run_pipeline([])
        self.assertEqual(status["aiEnriched"], 3)
        self.assertEqual(status["mode"], "ai-enriched")

    def test_missing_raw_abstract_waits_for_fetched_metadata(self):
        raw = paper_from_entry(entry(1), TOPIC, 10, self.ai, allow_ai=False)
        del raw["abstract"]
        atomic_write_json(self.root / "editions/2026-12-13.json", {
            "date": "2026-12-13", "papers": [raw],
        })
        cards, status = self.run_pipeline([])
        self.assertEqual(cards, [raw])
        self.assertEqual(status["mode"], "degraded")
        self.ai.enrich.assert_not_called()
        cards, status = self.run_pipeline([(entry(1), TOPIC, 10)])
        self.assertEqual(status["aiEnriched"], 1)
        self.ai.enabled = False
        cached, status = self.run_pipeline([])
        self.assertEqual(cached, cards)
        self.assertEqual(status["aiAttempted"], 0)
        self.ai.enrich.assert_called_once()

    def test_empty_day_reports_zero_and_does_not_use_ai(self):
        cards, status = self.run_pipeline([(entry(1), TOPIC, 2)])
        self.assertFalse(cards)
        self.assertEqual(status["aiAttempted"], 0)
        self.assertEqual(status["mode"], "metadata-only")
        self.ai.enrich.assert_not_called()
