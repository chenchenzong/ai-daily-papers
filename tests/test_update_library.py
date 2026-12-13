from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

from scripts.content_validation import validate_data_root
from scripts.update_library import (
    AIEnricher,
    ArxivClient,
    ArxivEntry,
    Topic,
    atomic_write_json,
    build_outputs,
    deduplicate_entries,
    load_config,
    merge_papers,
    normalize_arxiv_id,
    paper_from_entry,
    parse_args,
    rank_entries,
    update_repository,
)


ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "topics.json"


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def atom_feed(entries: list[dict[str, str]], total: int | None = None) -> bytes:
    total = len(entries) if total is None else total
    items = []
    for entry in entries:
        items.append(
            f"""
            <entry>
              <id>https://arxiv.org/abs/{entry['id']}</id>
              <updated>{entry.get('updated', '2026-12-12T08:00:00Z')}</updated>
              <published>{entry.get('published', '2026-12-11T08:00:00Z')}</published>
              <title>{entry.get('title', 'Active Learning Test')}</title>
              <summary>{entry.get('summary', 'An active learning method for a label budget.')}</summary>
              <author><name>Alice Example</name></author>
              <category term="cs.LG"/>
              <arxiv:primary_category term="cs.LG"/>
            </entry>
            """
        )
    return (
        f"""<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"
              xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"
              xmlns:arxiv="http://arxiv.org/schemas/atom">
          <opensearch:totalResults>{total}</opensearch:totalResults>
          {''.join(items)}
        </feed>"""
    ).encode()


def make_entry(
    identifier: str = "2612.12345v1",
    *,
    title: str = "A Strong Active Learning Query Strategy",
    summary: str = "We improve active learning under a strict label budget.",
    updated: str = "2026-12-12T08:00:00Z",
) -> ArxivEntry:
    base = normalize_arxiv_id(identifier)
    return ArxivEntry(
        raw_id=f"https://arxiv.org/abs/{identifier}",
        arxiv_id=base,
        version=int(identifier.rsplit("v", 1)[1]) if "v" in identifier else 1,
        title=title,
        summary=summary,
        authors=["Alice Example", "Bob Example"],
        published=datetime(2026, 12, 11, 8, tzinfo=timezone.utc),
        updated=datetime.fromisoformat(updated.replace("Z", "+00:00")),
        categories=["cs.LG"],
        primary_category="cs.LG",
        comment=None,
        paper_url=f"https://arxiv.org/abs/{base}",
        pdf_url=f"https://arxiv.org/pdf/{base}",
    )


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class RecordingClient:
    def __init__(self, entry: ArxivEntry | None = None):
        self.entry = entry
        self.calls: list[tuple[str, int, date, date]] = []

    def fetch_all(self, query, *, max_results, from_date, to_date):
        self.calls.append((query, max_results, from_date, to_date))
        return [self.entry] if self.entry is not None and len(self.calls) == 1 else []


class UpdateLibraryTests(unittest.TestCase):
    def test_cli_defaults_to_full_per_topic_search_limit(self):
        self.assertEqual(parse_args([]).max_results, 1000)

    def test_normalizes_modern_legacy_and_versioned_ids(self):
        self.assertEqual(normalize_arxiv_id("https://arxiv.org/abs/2401.12345v3"), "2401.12345")
        self.assertEqual(normalize_arxiv_id("https://arxiv.org/pdf/2401.12345v2.pdf"), "2401.12345")
        self.assertEqual(normalize_arxiv_id("arXiv:hep-th/9901001v2"), "hep-th/9901001")
        self.assertEqual(normalize_arxiv_id("arxiv-2612.12503"), "2612.12503")

    def test_deduplicates_versions_and_keeps_discovery_topics(self):
        old = make_entry("2612.12345v1", updated="2026-12-11T08:00:00Z")
        new = make_entry("2612.12345v3", updated="2026-12-12T08:00:00Z")
        old.discovered_in.add("active")
        new.discovered_in.add("uncertainty")
        result = deduplicate_entries([old, new])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].version, 3)
        self.assertEqual(result[0].discovered_in, {"active", "uncertainty"})

    def test_human_reviewed_editorial_content_survives_metadata_refresh(self):
        reviewed = {
            "id": "arxiv-2612.12345",
            "paperUrl": "https://arxiv.org/abs/2612.12345",
            "titleZh": "人工中文标题",
            "summary": "人工整理摘要",
            "relevance": "人工研究关联",
            "readingHint": "人工阅读建议",
            "tags": ["主动学习"],
            "priority": "focus",
            "publicationNote": "人工核验",
            "analysisStatus": "human-reviewed",
            "topic": "active",
            "readBasis": "fulltext",
        }
        refreshed = {
            **reviewed,
            "titleZh": "English title",
            "summary": "Raw abstract",
            "analysisStatus": "metadata-only",
            "topic": "foundation",
            "readBasis": "abstract",
            "updatedAt": "2026-12-13T00:00:00Z",
        }
        merged = merge_papers(reviewed, refreshed)
        self.assertEqual(merged["summary"], "人工整理摘要")
        self.assertEqual(merged["titleZh"], "人工中文标题")
        self.assertEqual(merged["analysisStatus"], "human-reviewed")
        self.assertEqual(merged["topic"], "active")
        self.assertEqual(merged["readBasis"], "fulltext")
        self.assertEqual(merged["updatedAt"], "2026-12-13T00:00:00Z")

    def test_atom_pagination_and_rate_limit(self):
        calls: list[int] = []

        def opener(request, timeout):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(request.full_url).query)
            start = int(query["start"][0])
            calls.append(start)
            identifier = "2612.10001v1" if start == 0 else "2612.10002v2"
            return Response(atom_feed([{"id": identifier}], total=2))

        clock = FakeClock()
        client = ArxivClient(
            page_size=1,
            request_delay=3.0,
            opener=opener,
            sleep=clock.sleep,
            monotonic=clock.monotonic,
        )
        result = client.fetch_all(
            'all:"active learning"',
            max_results=2,
            from_date=date(2026, 12, 1),
            to_date=date(2026, 12, 13),
        )
        self.assertEqual([entry.arxiv_id for entry in result], ["2612.10001", "2612.10002"])
        self.assertEqual(calls, [0, 1])
        self.assertEqual(clock.sleeps, [3.0])

    def test_retries_transient_http_error(self):
        attempts = 0

        def opener(request, timeout):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise urllib.error.HTTPError(request.full_url, 503, "busy", {}, None)
            return Response(atom_feed([]))

        client = ArxivClient(request_delay=0, max_retries=1, opener=opener, sleep=lambda _: None)
        self.assertEqual(
            client.fetch_all(
                "all:test",
                max_results=1,
                from_date=date(2026, 12, 1),
                to_date=date(2026, 12, 13),
            ),
            [],
        )
        self.assertEqual(attempts, 2)

    def test_scoring_keeps_research_and_excludes_finance_false_positive(self):
        config = load_config(CONFIG)
        good = make_entry()
        bad = make_entry(
            "2612.54321v1",
            title="Active Learning for Financial Risk and Stock Market Prediction",
        )
        good.discovered_in.add("active")
        bad.discovered_in.add("active")
        ranked = rank_entries([bad, good], config)
        self.assertEqual([item[0].arxiv_id for item in ranked], [good.arxiv_id])

    def test_no_secret_never_calls_ai(self):
        called = False

        def opener(*args, **kwargs):
            nonlocal called
            called = True
            raise AssertionError("must not be called")

        ai = AIEnricher(api_key="", opener=opener)
        topic = Topic("active", "主动学习", 'all:"active learning"', ("active learning",))
        paper = paper_from_entry(make_entry(), topic, 8.0, ai)
        self.assertFalse(called)
        self.assertEqual(paper["analysisStatus"], "metadata-only")
        self.assertEqual(paper["titleZh"], paper["title"])

    def test_malformed_ai_response_falls_back_per_paper(self):
        warnings: list[str] = []
        ai = AIEnricher(
            api_key="secret",
            account_id="a" * 32,
            opener=lambda *args, **kwargs: Response(b'{"choices":[{"message":{"content":"not json"}}]}'),
            warn=warnings.append,
        )
        topic = Topic("active", "主动学习", 'all:"active learning"', ("active learning",))
        paper = paper_from_entry(make_entry(), topic, 8.0, ai)
        self.assertEqual(paper["analysisStatus"], "metadata-only")
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("secret", warnings[0])

    def test_ai_enrichment_is_capped_to_highest_ranked_pending_papers(self):
        class FakeAI:
            enabled = True

            def __init__(self):
                self.calls: list[str] = []

            def enrich(self, entry, topic, score):
                self.calls.append(entry.arxiv_id)
                return {
                    "titleZh": "中文标题",
                    "summary": "中文摘要",
                    "relevance": "研究相关性",
                    "readingHint": "阅读建议",
                    "tags": ["主动学习"],
                    "priority": "focus",
                }

        config = replace(load_config(CONFIG), ai_max_papers_per_run=1)
        topic = config.topics[0]
        ranked = [
            (make_entry("2612.10001v1"), topic, 12.0),
            (make_entry("2612.10002v1"), topic, 11.0),
            (make_entry("2612.10003v1"), topic, 10.0),
        ]
        ai = FakeAI()
        with tempfile.TemporaryDirectory() as temporary:
            outputs = build_outputs(
                config=config,
                data_root=Path(temporary) / "data",
                edition_date=date(2026, 12, 13),
                generated_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
                ranked=ranked,
                ai=ai,
                from_date=date(2026, 9, 15),
            )
        self.assertEqual(ai.calls, ["2612.10001"])
        statuses = [paper["analysisStatus"] for paper in outputs["library"]["papers"]]
        self.assertEqual(statuses.count("ai-enriched"), 1)
        self.assertEqual(statuses.count("metadata-only"), 2)
        self.assertEqual(outputs["status"]["aiAttempted"], 1)
        self.assertEqual(outputs["status"]["aiEnriched"], 1)

    def test_atomic_writer_is_byte_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "nested" / "value.json"
            value = {"z": [3, 2, 1], "a": "值"}
            atomic_write_json(path, value)
            first = path.read_bytes()
            atomic_write_json(path, value)
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual(list(path.parent.glob("*.tmp")), [])

    def test_integration_writes_all_documents_and_validates(self):
        entry = make_entry()
        client = RecordingClient(entry)
        with tempfile.TemporaryDirectory() as temporary:
            data_root = Path(temporary) / "data"
            outputs = update_repository(
                config_path=CONFIG,
                data_root=data_root,
                edition_date=date(2026, 12, 13),
                backfill_days=90,
                max_results=10,
                now=datetime(2026, 12, 13, 1, 2, 3, tzinfo=timezone.utc),
                client=client,
                ai=AIEnricher(api_key=""),
            )
            for relative in (
                "library.json",
                "feed.json",
                "archive.json",
                "status.json",
                "editions/2026-12-13.json",
            ):
                self.assertTrue((data_root / relative).is_file(), relative)
            self.assertEqual(outputs["library"]["schemaVersion"], 1)
            self.assertEqual(outputs["library"]["papers"][0]["id"], "arxiv-2612.12345")
            self.assertEqual(outputs["status"]["mode"], "metadata-only")
            self.assertEqual(validate_data_root(data_root)["papers"], 1)
            expected_start = date(2026, 12, 13).fromordinal(date(2026, 12, 13).toordinal() - 89)
            self.assertTrue(all(call[2] == expected_start for call in client.calls))

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_root = Path(temporary) / "data"
            update_repository(
                config_path=CONFIG,
                data_root=data_root,
                edition_date=date(2026, 12, 13),
                backfill_days=7,
                max_results=5,
                dry_run=True,
                now=datetime(2026, 12, 13, tzinfo=timezone.utc),
                client=RecordingClient(),
                ai=AIEnricher(api_key=""),
            )
            self.assertFalse(data_root.exists())


if __name__ == "__main__":
    unittest.main()
