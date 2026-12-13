"""CCF 2026 venue labels from public bibliographic evidence."""

import unittest

from scripts.venues import RANK_URL, infer_venue, validate_venue


URL = "https://arxiv.org/abs/2612.09536"


def infer(comment=None, reference=None, doi=None):
    result = infer_venue(comment=comment, journal_ref=reference, doi=doi, paper_url=URL)
    if result is not None:
        validate_venue(result, paper_url=URL)
    return result


class VenueTests(unittest.TestCase):
    def test_author_reported_acceptance_is_distinct_from_publication(self):
        for text, expected, year in (
            ("Accepted by AAAI-27", "AAAI", 2027),
            ("Accepted at the 41st AAAI Conference on Artificial Intelligence (AAAI-27)", "AAAI", 2027),
            ("Accepted to AAAI2027 (Main Technical Track). Extended version.", "AAAI", 2027),
            ("Extended version of the paper accepted at AAAI 2027, with appendix", "AAAI", 2027),
            ("Accepted at the 40th Conference on Neural Information Processing Systems (NeurIPS 2026)",
             "NeurIPS", 2026),
            ("NIPS 2017, to appear", "NeurIPS", 2017),
            ("Accepted to NeurIPS 2026. Code https://github.com/example/ICLR", "NeurIPS", 2026),
            ("Accepted for presentation at the 33rd ACM SIGKDD Conference on Knowledge Discovery "
             "and Data Mining (KDD 2027)", "KDD", 2027),
            ("Accepted by ACM Multimedia 2026 (ACM MM 2026)", "ACM MM", 2026),
            ("Accepted at ACL 2026 (long paper)", "ACL", 2026),
            ("Accepted at ICLR 2026", "ICLR", 2026),
            ("Published at CVPR 2026, main track", "CVPR", 2026),
            ("To appear in ICCV 2025", "ICCV", 2025),
        ):
            with self.subTest(text=text):
                self.assertEqual(infer(text), {
                    "name": expected, "year": year, "status": "accepted", "rank": "CCF A",
                    "evidence": "arxiv-comment", "url": URL, "rankUrl": RANK_URL,
                })

    def test_no_badge_for_ambiguous_or_ineligible_entries(self):
        for text in (
            "NeurIPS 2026", "NeurIPS 2026 poster", "Submitted to CVPR 2027", "Under review in TPAMI",
            "Not yet accepted at ICML", "Accepted to AAAI-27 workshop on learning",
            "Accepted at the AI4Mat Workshop at NeurIPS 2026", "Accepted as a short paper by ACL 2026",
            "Accepted at AAAI AISI 2027", "Accepted at a different conference, based on an ICML paper",
            "Accepted for publication in Findings of the Association for Computational Linguistics: ACL 2026",
            "Accepted to EACL 2027", "Accepted in TACL 2026", "Accepted to ACL demo track",
            "Accepted at AAAI 2027, extended abstract", "Accepted at NeurIPS E&D 2026",
            "Accepted at NeurIPS 2026 (Track on Evaluations and Datasets)",
            "Accepted to NeurIPS Position Paper Track, 2026", "Accepted at IJCAI 2026",
            "Accepted at ECCV 2026", "Accepted at EMNLP 2026", "Accepted at PAKDD 2026",
            "Accepted at ACM Multimedia Asia 2026", "Accepted to AAAI 2027 and ICML 2026",
            "Accepted at another conference. Previously presented at ICML 2026.",
            "Accepted at this project: https://example.com/cvpr/2026",
        ):
            with self.subTest(text=text):
                self.assertIsNone(infer(text))
        for text in (
            "EIML@ICML 2026",
            "International Conference on Machine Learning Technologies (ICMLT) 2026",
            "International Conference on Soft Computing and Intelligent Systems (SCIS-ISIS 2026)",
            "Journal of Artificial Intelligence Research 87, Article 18 (2026)",
            "ACM Transactions on Multimedia Computing, Communications and Applications (2026)",
            "Submitted to JMLR 2025",
        ):
            with self.subTest(text=text):
                self.assertIsNone(infer(reference=text))

    def test_doi_never_creates_a_claim_or_proves_publication(self):
        doi = "10.1109/TKDE.2026.3759196"
        self.assertIsNone(infer(doi=doi))
        self.assertIsNone(infer("Submitted to IEEE TKDE", doi=doi))
        card = infer("Accepted to IEEE TKDE", doi=doi)
        self.assertEqual(card["year"], 2026)
        self.assertEqual(card["status"], "accepted")
        self.assertEqual(card["url"], URL)
        self.assertNotIn("year", infer("Accepted to ICLR", doi=doi))
        self.assertIsNone(infer("Accepted by ACL", doi="10.18653/2026.findings-acl.512"))

    def test_journal_reference_needs_publication_evidence(self):
        for reference, name in (
            ("IEEE Transactions on Pattern Analysis and Machine Intelligence, 2026", "TPAMI"),
            ("International Journal of Computer Vision, vol. 131 (2026)", "IJCV"),
            ("JMLR 27(123):1-33, 2026", "JMLR"),
            ("Artificial Intelligence, 2026", "AIJ"),
            ("IEEE Transactions on Multimedia, 2026", "TMM"),
            ("Proceedings of the 43rd International Conference on Machine Learning, "
             "PMLR 306:120490-120503 (2026)", "ICML"),
        ):
            with self.subTest(reference=reference):
                card = infer(reference=reference)
                self.assertEqual(card["name"], name)
                self.assertEqual(card["year"], 2026)
                self.assertEqual(card["status"], "published")
                self.assertEqual(card["evidence"], "arxiv-journal")
        self.assertEqual(infer(reference="NeurIPS2026")["status"], "accepted")
        self.assertEqual(infer(reference="To appear in JMLR (2026)")["status"], "accepted")
        self.assertIsNone(infer(comment="Workshop at ICML", reference="ICML 2026"))

    def test_validate_source_rank_and_year(self):
        card = infer("Accepted at ICML 2026")
        for invalid in (
            {"status": "published"}, {"name": "IJCAI"}, {"year": True}, {"year": "2026"},
            {"url": "https://arxiv.org/abs/2612.11111"}, {"rank": "CCF B"},
            {"rankUrl": "https://example.org/"}, {"evidence": "summary"},
            {"status": "published", "evidence": "publisher", "url": "https://doi.org.example.com/abc"},
            {"status": "published", "evidence": "dblp", "url": "https://dblp.org/rec/journals/corr/abs-123"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_venue({**card, **invalid}, paper_url=URL)
        for source, url in (
            ("publisher", "https://proceedings.mlr.press/v306/forhad26a.html"),
            ("dblp", "https://dblp.org/rec/conf/icml/Example26.html"),
        ):
            validate_venue(dict(card, status="published", evidence=source, url=url), paper_url=URL)
