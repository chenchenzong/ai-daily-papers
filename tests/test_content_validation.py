from __future__ import annotations

import copy
import unittest

from scripts.content_validation import ValidationError, validate_edition, validate_library


def paper(identifier: str = "arxiv-2612.12345") -> dict:
    arxiv = identifier.removeprefix("arxiv-")
    return {
        "id": identifier,
        "title": "Active Learning",
        "titleZh": "主动学习",
        "authors": ["Alice"],
        "hasMoreAuthors": False,
        "date": "2026-12-11",
        "dateType": "arXiv 首次提交",
        "paperUrl": f"https://arxiv.org/abs/{arxiv}",
        "pdfUrl": f"https://arxiv.org/pdf/{arxiv}",
        "codeUrl": None,
        "topic": "active",
        "tags": ["主动学习"],
        "priority": "focus",
        "readBasis": "abstract",
        "summary": "Summary",
        "relevance": "Relevant",
        "readingHint": "Read it",
        "publicationNote": "Preprint",
        "sources": [f"https://arxiv.org/abs/{arxiv}"],
        "analysisStatus": "metadata-only",
        "score": 8.5,
        "updatedAt": "2026-12-12T00:00:00Z",
        "abstract": "Abstract",
    }


def edition() -> dict:
    return {
        "date": "2026-12-13",
        "generatedAt": "2026-12-13T00:00:00Z",
        "headline": "Today",
        "summary": "Summary",
        "searchWindow": "Window",
        "papers": [paper()],
    }


class ContentValidationTests(unittest.TestCase):
    def test_accepts_valid_edition(self):
        self.assertEqual(validate_edition(edition())["date"], "2026-12-13")

    def test_rejects_paper_after_edition(self):
        value = edition()
        value["papers"][0]["date"] = "2026-12-14"
        with self.assertRaisesRegex(ValidationError, "after edition"):
            validate_edition(value)

    def test_rejects_version_normalized_duplicate(self):
        value = edition()
        duplicate = copy.deepcopy(value["papers"][0])
        duplicate["id"] = "arxiv-other"
        duplicate["paperUrl"] = "https://arxiv.org/abs/2612.12345v3"
        value["papers"].append(duplicate)
        with self.assertRaisesRegex(ValidationError, "duplicates normalized ID"):
            validate_edition(value)

    def test_rejects_insecure_source(self):
        value = edition()
        value["papers"][0]["sources"] = ["http://example.com/paper"]
        with self.assertRaisesRegex(ValidationError, "HTTPS"):
            validate_edition(value)

    def test_library_requires_ui_compatible_fields(self):
        value = {
            "schemaVersion": 1,
            "generatedAt": "2026-12-13T00:00:00Z",
            "papers": [paper()],
        }
        validate_library(value)
        del value["papers"][0]["titleZh"]
        with self.assertRaisesRegex(ValidationError, "titleZh"):
            validate_library(value)

    def test_library_rejects_future_paper(self):
        value = {
            "schemaVersion": 1,
            "generatedAt": "2026-12-13T00:00:00Z",
            "papers": [paper()],
        }
        value["papers"][0]["date"] = "2026-12-14"
        with self.assertRaisesRegex(ValidationError, "after edition"):
            validate_library(value)


if __name__ == "__main__":
    unittest.main()
