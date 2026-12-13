"""Synthetic papers exercise research relevance independently of arXiv traffic."""

import unittest
from dataclasses import replace
from pathlib import Path

from scripts.update_library import load_config, matched_research_terms, rank_entries, score_entry
from test_update_library import make_entry


CONFIG = load_config(Path(__file__).resolve().parents[1] / "config/topics.json")
TOPICS = {topic.id: topic for topic in CONFIG.topics}


class ResearchRankingTests(unittest.TestCase):
    def assert_daily_topic(self, title, abstract, expected):
        entry = make_entry(title=title, summary=abstract)
        ranked = rank_entries([entry], CONFIG)
        self.assertEqual(len(ranked), 1, title)
        _, topic, score = ranked[0]
        self.assertEqual(topic.id, expected, title)
        self.assertGreaterEqual(score, CONFIG.edition_min_score_by_topic[expected])
        self.assertEqual(score, score_entry(entry, topic, CONFIG.exclude_keywords))
        return matched_research_terms(entry, topic)

    def test_federated_and_open_set_learning_outrank_generic_active_learning(self):
        self.assert_daily_topic(
            "Federated Active Learning under Class Imbalance",
            "We study active learning on non-IID clients with a small annotation budget.",
            "federated",
        )
        self.assert_daily_topic(
            "Open-set active learning",
            "We study active learning for unknown classes under a label budget.",
            "openworld",
        )
        self.assert_daily_topic(
            "Generalized Category Discovery",
            "The discovery method identifies unlabeled categories.",
            "openworld",
        )

    def test_non_model_annotation_budget_and_noisy_labels_are_not_foundation(self):
        terms = self.assert_daily_topic(
            "Online Active-Learning with Audited Annotation Budgets",
            "Our query strategies reduce labelling costs under class imbalance.",
            "active",
        )
        self.assertEqual(terms[:2], ["active learning", "annotation budget"])
        self.assertIn("labeling cost", terms)
        self.assertIn("query strategy", terms)
        self.assert_daily_topic(
            "Robust learning with noisy labels",
            "We filter annotation noise by measuring label reliability.",
            "noise",
        )
        self.assert_daily_topic(
            "Learning from report-derived pseudo-labels",
            "Weak supervision uses annotations extracted via fixed rules.",
            "noise",
        )

    def test_annotation_and_confidence_need_research_evidence(self):
        self.assert_daily_topic(
            "Vision-language models as zero-shot annotators",
            "We use annotation confidence to measure label quality.",
            "foundation",
        )
        self.assert_daily_topic(
            "Confidence calibration and selective prediction",
            "The new estimator separates aleatoric uncertainty and epistemic uncertainty.",
            "uncertainty",
        )
        for title, summary in (
            ("Interactive learning games", "A proactive learning course."),
            ("Open-world video queries", "Video recordings are indexed for open-world queries."),
            ("Camera calibration", "We estimate camera calibration parameters."),
            ("Battery screening with active learning", "The active learner searches for new cathodes."),
            ("A benchmark for LLMs", "The LLM benchmark uses annotations from three datasets."),
            ("Pseudo-label guided token pruning", "A VLM uses a pseudo-label to prune redundant tokens."),
        ):
            with self.subTest(title=title):
                paper = make_entry(title=title, summary=summary)
                for _, topic, score in rank_entries([paper], CONFIG):
                    self.assertLess(score, CONFIG.edition_min_score_by_topic[topic.id])

    def test_scores_do_not_depend_on_query_order_or_discovery_source(self):
        entry = make_entry()
        alternate = replace(entry, discovered_in={"foundation", "federated"}, primary_category=None)
        self.assertEqual(rank_entries([entry], CONFIG)[0][1:], rank_entries([alternate], CONFIG)[0][1:])
        for invalid in (
            replace(entry, title="Active Learning in Financial Risk under a Label Budget"),
            replace(entry, categories=["math.ST"]),
        ):
            self.assertEqual(rank_entries([invalid], CONFIG), [])
