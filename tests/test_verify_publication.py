"""A small offline sample of the fields used in IEEE Crossref deposits."""

import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

from scripts.venues import RANK_URL, validate_venue
from scripts.verify_publication import can_verify, verify_publication


EXAMPLES = (
    (
        "TKDE", "10.1109/TKDE.2026.3759196",
        "Towards Robust Adaptation of Graph Foundation Models under Label Noise",
        "Rui Zhao", "IEEE Transactions on Knowledge and Data Engineering",
    ),
    (
        "TPAMI", "10.1109/TPAMI.2026.3759479",
        "Unknown-aware Dual-temperature Open-set Contrastive Graph Domain Adaptation",
        "Zhihao Chen", "IEEE Transactions on Pattern Analysis and Machine Intelligence",
    ),
)


def sample(index=0):
    name, doi, title, author, journal = EXAMPLES[index]
    entry = SimpleNamespace(title=title, authors=[author], doi=doi)
    claim = {
        "name": name, "rank": "CCF A", "rankUrl": RANK_URL,
        "status": "published" if index else "accepted",
        "evidence": "arxiv-journal" if index else "arxiv-comment",
    }
    record = {
        "type": "journal-article", "DOI": doi.lower(), "title": [title.title()],
        "author": [{"family": author.split()[-1]}], "container-title": [journal],
        "published": {"date-parts": [[2026]]},
    }
    return entry, claim, record


def mock_fetch(record):
    body = json.dumps({"status": "ok", "message": record}).encode()
    return Mock(return_value=io.BytesIO(body))


class VerifyPublicationTests(unittest.TestCase):
    def test_both_author_claims_can_be_independently_verified(self):
        for index in range(len(EXAMPLES)):
            entry, claim, record = sample(index)
            with self.subTest(journal=claim["name"]):
                before = claim.copy()
                fetch = mock_fetch(record)
                self.assertTrue(can_verify(entry, claim))
                result = verify_publication(entry, claim, opener=fetch)
                self.assertEqual(claim, before)
                self.assertEqual(result, {
                    "name": claim["name"], "rank": "CCF A", "rankUrl": RANK_URL,
                    "year": 2026, "url": f"https://doi.org/{entry.doi}",
                    "evidence": "publisher", "status": "published",
                })
                validate_venue(result)
                fetch.assert_called_once()
                request = fetch.call_args.args[0]
                self.assertEqual(request.full_url, f"https://api.crossref.org/works/{entry.doi}")
                self.assertIsNone(request.data)
                self.assertEqual(fetch.call_args.kwargs, {"timeout": 5})
                self.assertFalse(can_verify(entry, result))

    def test_rejects_ambiguous_or_unrelated_records(self):
        entry, claim, record = sample()
        for key, value in [
            ("DOI", "10.1109/TKDE.2026.3759197"), ("type", "proceedings-article"),
            ("title", [entry.title + " II"]), ("title", []),
            ("author", [{"family": "Hao"}, {"family": "Zhao"}]),
            ("author", []), ("author", [{"family": ""}]),
            ("container-title", ["IEEE Transactions on Image Processing"]),
            ("container-title", [record["container-title"][0] + " Letters"]),
            ("published", {"date-parts": [[2099]]}), ("published", None),
        ]:
            with self.subTest(field=key, value=value):
                fetch = mock_fetch({**record, key: value})
                self.assertIsNone(verify_publication(entry, claim, opener=fetch))

    def test_invalid_or_mismatched_dois_do_not_trigger_network_access(self):
        entry, claim, _ = sample()
        fetch = Mock()
        for venue in (None, {**claim, "name": "ICML"}, {**claim, "rank": "CCF B"}):
            self.assertFalse(can_verify(entry, venue))
            self.assertIsNone(verify_publication(entry, venue, opener=fetch))
        for doi in (None, "10.1109/TKDE.2026.3759196?x=y", "10.1109/TKDE.2026.5/../path",
                    "https://example.org/10.1109/TKDE.2026.3759196", "10.1109/TPAMI.2026.3759479"):
            entry.doi = doi
            self.assertFalse(can_verify(entry, claim))
            self.assertIsNone(verify_publication(entry, claim, opener=fetch))
        fetch.assert_not_called()

    def test_online_date_and_typographical_variations(self):
        entry, claim, record = sample(1)
        entry.title = entry.title.replace("-", "‑").replace(" ", "   ")
        entry.doi = "https://doi.org/" + entry.doi
        entry.authors = ["Chen, Zhihao"]
        record["published-online"] = {"date-parts": [[2026, 1, 1]]}
        record["published"] = {"date-parts": [[2099]]}
        self.assertEqual(verify_publication(entry, claim, opener=mock_fetch(record))["year"], 2026)

    def test_unavailable_crossref_leaves_existing_badge_untouched(self):
        entry, claim, _ = sample()
        for fetch in (
            Mock(side_effect=TimeoutError()), Mock(side_effect=HTTPError("https://api.crossref.org", 429, "", {}, None)),
            Mock(return_value=io.BytesIO(b"not JSON")), mock_fetch(None), mock_fetch({}),
        ):
            self.assertIsNone(verify_publication(entry, claim, opener=fetch))
            self.assertEqual(claim["evidence"], "arxiv-comment")
            fetch.assert_called_once()
