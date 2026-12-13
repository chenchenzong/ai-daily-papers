#!/usr/bin/env python3
"""Fetch arXiv metadata and atomically update the static research library."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo


ATOM = "http://www.w3.org/2005/Atom"
ARXIV = "http://arxiv.org/schemas/atom"
OPENSEARCH = "http://a9.com/-/spec/opensearch/1.1/"
DEFAULT_API_URL = "https://export.arxiv.org/api/query"
DEFAULT_USER_AGENT = "chenchen-research-daily/2.0 (https://github.com/chenchenzong/ai-daily-papers)"
TOPIC_IDS = ("active", "openworld", "noise", "federated", "foundation", "uncertainty")
EDITORIAL_FIELDS = (
    "titleZh",
    "summary",
    "relevance",
    "readingHint",
    "tags",
    "priority",
    "publicationNote",
    "analysisStatus",
)


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def normalize_arxiv_id(value: str) -> str:
    """Return an arXiv identifier without URL wrappers or a version suffix."""
    raw = urllib.parse.unquote(str(value).strip())
    raw = raw.split("?", 1)[0].split("#", 1)[0]
    raw = re.sub(r"^https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/", "", raw, flags=re.I)
    raw = re.sub(r"^(?:arxiv:|arxiv-)", "", raw, flags=re.I)
    raw = re.sub(r"\.pdf$", "", raw, flags=re.I).strip("/")
    raw = re.sub(r"v\d+$", "", raw, flags=re.I)
    if re.fullmatch(r"\d{4}\.\d{4,5}", raw):
        return raw
    if re.fullmatch(r"[a-z][a-z0-9.+-]*/\d{7}", raw, flags=re.I):
        return raw.lower()
    raise ValueError(f"Not an arXiv identifier: {value!r}")


def arxiv_version(value: str) -> int:
    match = re.search(r"v(\d+)(?:\.pdf)?(?:[?#].*)?$", str(value), flags=re.I)
    return int(match.group(1)) if match else 1


def paper_id(arxiv_id: str) -> str:
    return "arxiv-" + normalize_arxiv_id(arxiv_id).replace("/", "-")


def canonical_paper_key(paper: Mapping[str, Any]) -> str:
    for value in (paper.get("paperUrl"), paper.get("id")):
        if not value:
            continue
        try:
            return "arxiv:" + normalize_arxiv_id(str(value))
        except ValueError:
            pass
    return "id:" + str(paper.get("id", "")).strip().lower()


@dataclass(frozen=True)
class Topic:
    id: str
    label: str
    query: str
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class PipelineConfig:
    topics: tuple[Topic, ...]
    exclude_keywords: tuple[str, ...]
    min_score: float
    edition_max_papers: int
    edition_lookback_days: int
    ai_max_papers_per_run: int
    edition_min_score_by_topic: Mapping[str, float]


@dataclass
class ArxivEntry:
    raw_id: str
    arxiv_id: str
    version: int
    title: str
    summary: str
    authors: list[str]
    published: datetime
    updated: datetime
    categories: list[str]
    primary_category: str | None
    comment: str | None
    paper_url: str
    pdf_url: str | None
    discovered_in: set[str] = field(default_factory=set)


def load_config(path: Path) -> PipelineConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("schemaVersion") != 1:
        raise ValueError("Unsupported topics config schemaVersion")
    topics: list[Topic] = []
    for item in raw.get("topics", []):
        topic_id = str(item.get("id", ""))
        label = _clean_text(item.get("label"))
        query = _clean_text(item.get("query"))
        keywords = tuple(_clean_text(x).lower() for x in item.get("keywords", []) if _clean_text(x))
        if topic_id not in TOPIC_IDS or not label or not query or not keywords:
            raise ValueError(f"Invalid topic config: {topic_id or '<missing>'}")
        topics.append(Topic(topic_id, label, query, keywords))
    if tuple(topic.id for topic in topics) != TOPIC_IDS:
        raise ValueError(f"topics must appear exactly in this order: {', '.join(TOPIC_IDS)}")
    min_score = float(raw.get("minScore", 4.0))
    edition_max = int(raw.get("editionMaxPapers", 12))
    edition_lookback_days = int(raw.get("editionLookbackDays", 8))
    ai_max = int(raw.get("aiMaxPapersPerRun", 8))
    edition_thresholds_raw = raw.get("editionMinScoreByTopic", {})
    if not isinstance(edition_thresholds_raw, dict):
        raise ValueError("editionMinScoreByTopic must be an object")
    edition_thresholds = {
        topic_id: float(edition_thresholds_raw.get(topic_id, min_score))
        for topic_id in TOPIC_IDS
    }
    if (
        min_score < 0
        or not 1 <= edition_max <= 30
        or not 1 <= edition_lookback_days <= 90
        or not 0 <= ai_max <= 50
    ):
        raise ValueError("Invalid scoring or edition limit")
    excluded = tuple(_clean_text(x).lower() for x in raw.get("excludeKeywords", []) if _clean_text(x))
    return PipelineConfig(
        tuple(topics),
        excluded,
        min_score,
        edition_max,
        edition_lookback_days,
        ai_max,
        edition_thresholds,
    )


def parse_atom_feed(payload: bytes) -> tuple[list[ArxivEntry], int | None]:
    root = ET.fromstring(payload)
    total_node = root.find(f"{{{OPENSEARCH}}}totalResults")
    total = int(total_node.text) if total_node is not None and (total_node.text or "").isdigit() else None
    entries: list[ArxivEntry] = []
    for node in root.findall(f"{{{ATOM}}}entry"):
        raw_id = _clean_text(node.findtext(f"{{{ATOM}}}id"))
        try:
            normalized = normalize_arxiv_id(raw_id)
        except ValueError:
            continue
        title = _clean_text(node.findtext(f"{{{ATOM}}}title"))
        summary = _clean_text(node.findtext(f"{{{ATOM}}}summary"))
        published_text = _clean_text(node.findtext(f"{{{ATOM}}}published"))
        updated_text = _clean_text(node.findtext(f"{{{ATOM}}}updated"))
        if not title or not summary or not published_text or not updated_text:
            continue
        authors = [
            _clean_text(author.findtext(f"{{{ATOM}}}name"))
            for author in node.findall(f"{{{ATOM}}}author")
        ]
        authors = [author for author in authors if author]
        categories = [
            str(category.attrib.get("term", "")).strip()
            for category in node.findall(f"{{{ATOM}}}category")
            if str(category.attrib.get("term", "")).strip()
        ]
        primary = node.find(f"{{{ARXIV}}}primary_category")
        primary_category = str(primary.attrib.get("term")) if primary is not None else None
        paper_url = f"https://arxiv.org/abs/{normalized}"
        pdf_url: str | None = f"https://arxiv.org/pdf/{normalized}"
        for link in node.findall(f"{{{ATOM}}}link"):
            href = str(link.attrib.get("href", ""))
            if link.attrib.get("rel") == "alternate" and href.startswith("https://"):
                paper_url = re.sub(r"v\d+$", "", href)
            if link.attrib.get("title") == "pdf" and href.startswith("https://"):
                pdf_url = re.sub(r"v\d+(?=$|\.pdf$)", "", href)
        entries.append(
            ArxivEntry(
                raw_id=raw_id,
                arxiv_id=normalized,
                version=arxiv_version(raw_id),
                title=title,
                summary=summary,
                authors=authors,
                published=_parse_datetime(published_text),
                updated=_parse_datetime(updated_text),
                categories=categories,
                primary_category=primary_category,
                comment=_clean_text(node.findtext(f"{{{ARXIV}}}comment")) or None,
                paper_url=paper_url,
                pdf_url=pdf_url,
            )
        )
    return entries, total


class ArxivClient:
    """Small arXiv Atom client with polite pagination, retries, and throttling."""

    def __init__(
        self,
        endpoint: str = DEFAULT_API_URL,
        *,
        page_size: int = 50,
        request_delay: float = 3.1,
        max_retries: int = 3,
        timeout: float = 30.0,
        opener: Callable[..., Any] = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.endpoint = endpoint
        self.page_size = max(1, min(int(page_size), 100))
        self.request_delay = max(0.0, float(request_delay))
        self.max_retries = max(0, int(max_retries))
        self.timeout = timeout
        self.opener = opener
        self.sleep = sleep
        self.monotonic = monotonic
        self.user_agent = user_agent
        self._last_request: float | None = None

    def _wait(self) -> None:
        now = self.monotonic()
        if self._last_request is not None:
            remaining = self.request_delay - (now - self._last_request)
            if remaining > 0:
                self.sleep(remaining)
        self._last_request = self.monotonic()

    def _get(self, url: str) -> bytes:
        for attempt in range(self.max_retries + 1):
            self._wait()
            request = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/atom+xml",
                    "User-Agent": self.user_agent,
                },
            )
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    return response.read()
            except urllib.error.HTTPError as error:
                retryable = error.code == 429 or 500 <= error.code < 600
                if not retryable or attempt >= self.max_retries:
                    raise
                retry_after = error.headers.get("Retry-After") if error.headers else None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 2**attempt
                self.sleep(max(delay, self.request_delay))
            except (urllib.error.URLError, TimeoutError):
                if attempt >= self.max_retries:
                    raise
                self.sleep(max(float(2**attempt), self.request_delay))
        raise RuntimeError("unreachable")

    def fetch_all(
        self,
        query: str,
        *,
        max_results: int,
        from_date: date,
        to_date: date,
    ) -> list[ArxivEntry]:
        if max_results <= 0:
            return []
        submitted = (
            f"submittedDate:[{from_date.strftime('%Y%m%d')}0000"
            f" TO {to_date.strftime('%Y%m%d')}2359]"
        )
        search_query = f"({query}) AND {submitted}"
        start = 0
        results: list[ArxivEntry] = []
        total: int | None = None
        while len(results) < max_results and (total is None or start < total):
            size = min(self.page_size, max_results - len(results))
            params = urllib.parse.urlencode(
                {
                    "search_query": search_query,
                    "start": start,
                    "max_results": size,
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                }
            )
            page, page_total = parse_atom_feed(self._get(f"{self.endpoint}?{params}"))
            if page_total is not None:
                total = page_total
            if not page:
                break
            for entry in page:
                if from_date <= entry.published.date() <= to_date:
                    results.append(entry)
                    if len(results) >= max_results:
                        break
            start += len(page)
        return results


def deduplicate_entries(entries: Iterable[ArxivEntry]) -> list[ArxivEntry]:
    selected: dict[str, ArxivEntry] = {}
    for entry in entries:
        current = selected.get(entry.arxiv_id)
        if current is None:
            selected[entry.arxiv_id] = entry
            continue
        current.discovered_in.update(entry.discovered_in)
        if (entry.version, entry.updated, entry.raw_id) > (
            current.version,
            current.updated,
            current.raw_id,
        ):
            entry.discovered_in.update(current.discovered_in)
            selected[entry.arxiv_id] = entry
    return sorted(selected.values(), key=lambda item: (-item.updated.timestamp(), item.arxiv_id))


def score_entry(entry: ArxivEntry, topic: Topic, excluded: Sequence[str]) -> float:
    title = entry.title.lower()
    body = entry.summary.lower()
    if not any(category.startswith("cs.") or category == "stat.ML" for category in entry.categories):
        return -100.0
    score = 1.0 if topic.id in entry.discovered_in else 0.0
    for keyword in topic.keywords:
        if keyword in title:
            score += 3.0
        if keyword in body:
            score += 1.0
    for keyword in excluded:
        if keyword in title:
            score -= 10.0
        elif keyword in body:
            score -= 5.0
    if entry.primary_category in {"cs.LG", "cs.AI", "cs.CV", "stat.ML"}:
        score += 0.5
    return round(score, 2)


def rank_entries(
    entries: Iterable[ArxivEntry], config: PipelineConfig
) -> list[tuple[ArxivEntry, Topic, float]]:
    ranked: list[tuple[ArxivEntry, Topic, float]] = []
    for entry in entries:
        scores = [(score_entry(entry, topic, config.exclude_keywords), topic) for topic in config.topics]
        score, topic = max(scores, key=lambda pair: (pair[0], -TOPIC_IDS.index(pair[1].id)))
        if score >= config.min_score:
            ranked.append((entry, topic, score))
    return sorted(
        ranked,
        key=lambda item: (-item[2], -item[0].published.timestamp(), item[0].arxiv_id),
    )


class AIEnricher:
    """Optional OpenAI-compatible chat-completions enrichment."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        opener: Callable[..., Any] = urllib.request.urlopen,
        timeout: float = 60.0,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("AI_API_KEY")
        self.base_url = (
            base_url if base_url is not None else os.environ.get("AI_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model = model if model is not None else os.environ.get("AI_MODEL", "gpt-4o-mini")
        self.opener = opener
        self.timeout = timeout
        self.warn = warn or (lambda message: print(message, file=sys.stderr))

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def enrich(self, entry: ArxivEntry, topic: Topic, score: float) -> dict[str, Any] | None:
        if not self.enabled:
            return None
        endpoint = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else self.base_url + "/chat/completions"
        )
        prompt = {
            "researchTopic": {"id": topic.id, "label": topic.label},
            "relevanceScore": score,
            "title": entry.title,
            "abstract": entry.summary,
            "authors": entry.authors,
            "published": entry.published.date().isoformat(),
            "categories": entry.categories,
        }
        body = json.dumps(
            {
                "model": self.model,
                "temperature": 0.2,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "你是严谨的机器学习论文编辑。只根据给定的 arXiv 元数据输出 JSON，"
                            "不得编造实验、代码或录用信息。字段必须为 titleZh、summary、"
                            "relevance、readingHint、tags、priority；priority 只能是 focus 或 explore，"
                            "tags 为不超过 5 个的中文字符串数组。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(prompt, ensure_ascii=False, sort_keys=True),
                    },
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": DEFAULT_USER_AGENT,
            },
        )
        try:
            with self.opener(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            content = payload["choices"][0]["message"]["content"].strip()
            fence = chr(96) * 3
            if content.startswith(fence):
                content = content[len(fence) :]
                if content.lower().startswith("json"):
                    content = content[4:]
                if content.rstrip().endswith(fence):
                    content = content.rstrip()[: -len(fence)]
            result = json.loads(content.strip())
            return self._validate(result)
        except Exception as error:
            self.warn(f"AI enrichment failed for {entry.arxiv_id}: {type(error).__name__}")
            return None

    @staticmethod
    def _validate(value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("AI response must be an object")
        result: dict[str, Any] = {}
        for key in ("titleZh", "summary", "relevance", "readingHint"):
            text = _clean_text(value.get(key))
            if not text:
                raise ValueError(f"Missing AI field: {key}")
            result[key] = text[:2000]
        tags = value.get("tags")
        if not isinstance(tags, list):
            raise ValueError("AI tags must be an array")
        result["tags"] = [_clean_text(tag)[:80] for tag in tags if _clean_text(tag)][:5]
        if not result["tags"]:
            raise ValueError("AI tags cannot be empty")
        priority = value.get("priority")
        if priority not in {"focus", "explore"}:
            raise ValueError("Invalid AI priority")
        result["priority"] = priority
        return result


def _matched_tags(entry: ArxivEntry, topic: Topic) -> list[str]:
    text = f"{entry.title} {entry.summary}".lower()
    matches = [keyword for keyword in topic.keywords if keyword in text]
    return (matches or [topic.label])[:5]


def paper_from_entry(
    entry: ArxivEntry,
    topic: Topic,
    score: float,
    ai: AIEnricher,
    *,
    allow_ai: bool = True,
) -> dict[str, Any]:
    tags = _matched_tags(entry, topic)
    paper: dict[str, Any] = {
        "id": paper_id(entry.arxiv_id),
        "title": entry.title,
        "titleZh": entry.title,
        "authors": entry.authors[:8] or ["Unknown"],
        "hasMoreAuthors": len(entry.authors) > 8,
        "date": entry.published.date().isoformat(),
        "dateType": "arXiv 首次提交",
        "paperUrl": f"https://arxiv.org/abs/{entry.arxiv_id}",
        "pdfUrl": f"https://arxiv.org/pdf/{entry.arxiv_id}",
        "codeUrl": None,
        "topic": topic.id,
        "tags": tags,
        "priority": "focus" if score >= 9 else "explore",
        "readBasis": "abstract",
        "summary": entry.summary[:2000],
        "relevance": (
            f"匹配“{topic.label}”研究方向，相关性分数 {score:.1f}。"
            "当前为元数据模式，请结合原文核验方法与结论。"
        ),
        "readingHint": "先核对问题设定、监督成本、对比基线和消融实验；当前判断仅基于 arXiv 摘要。",
        "publicationNote": "arXiv 预印本；录用与代码信息未在元数据模式下独立核验",
        "sources": [f"https://arxiv.org/abs/{entry.arxiv_id}"],
        "analysisStatus": "metadata-only",
        "score": score,
        "updatedAt": _utc_iso(entry.updated),
        "abstract": entry.summary,
    }
    enriched = ai.enrich(entry, topic, score) if allow_ai else None
    if enriched:
        paper.update(enriched)
        paper["analysisStatus"] = "ai-enriched"
    return paper


def _paper_sort(papers: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted((dict(paper) for paper in papers), key=lambda paper: str(paper.get("id", "")))
    return sorted(ordered, key=lambda paper: str(paper.get("date", "")), reverse=True)


def merge_papers(old: Mapping[str, Any], new: Mapping[str, Any]) -> dict[str, Any]:
    merged = {**old, **new}
    preserve_editorial = old.get("analysisStatus") == "human-reviewed" or (
        old.get("analysisStatus") == "ai-enriched"
        and new.get("analysisStatus") != "ai-enriched"
    )
    if preserve_editorial:
        for key in EDITORIAL_FIELDS:
            if key in old:
                merged[key] = old[key]
    return merged


def deduplicate_papers(papers: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    selected: dict[str, dict[str, Any]] = {}
    for paper in papers:
        key = canonical_paper_key(paper)
        current = selected.get(key)
        if current is None:
            selected[key] = dict(paper)
            continue
        current_updated = str(current.get("updatedAt", ""))
        paper_updated = str(paper.get("updatedAt", ""))
        if paper_updated >= current_updated:
            selected[key] = merge_papers(current, paper)
        else:
            selected[key] = merge_papers(paper, current)
    return _paper_sort(selected.values())


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, separators=(",", ": "))
        + "\n"
    ).encode("utf-8")
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _load_existing_library(data_root: Path) -> list[dict[str, Any]]:
    library = load_json(data_root / "library.json", {})
    papers = library.get("papers", []) if isinstance(library, dict) else []
    collected: list[dict[str, Any]] = list(papers)
    for edition_path in sorted((data_root / "editions").glob("*.json")):
        edition = load_json(edition_path, {})
        if isinstance(edition, dict) and isinstance(edition.get("papers"), list):
            collected.extend(edition["papers"])
    return deduplicate_papers(collected)


def _updated_after(paper: Mapping[str, Any], previous: Mapping[str, Any] | None) -> bool:
    if previous is None:
        return True
    if not previous.get("updatedAt"):
        return False
    return str(paper.get("updatedAt", "")) > str(previous.get("updatedAt", ""))


def _edition_copy(edition: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "date": edition["date"],
        "generatedAt": edition["generatedAt"],
        "headline": edition["headline"],
        "summary": edition["summary"],
        "searchWindow": edition["searchWindow"],
        "papers": edition["papers"],
    }


def _archive_from_editions(editions: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "date": edition_date,
            "headline": str(editions[edition_date].get("headline", "")),
            "paper_count": len(editions[edition_date].get("papers", [])),
        }
        for edition_date in sorted(editions, reverse=True)
    ]


def build_outputs(
    *,
    config: PipelineConfig,
    data_root: Path,
    edition_date: date,
    generated_at: datetime,
    ranked: Sequence[tuple[ArxivEntry, Topic, float]],
    ai: AIEnricher,
    from_date: date,
) -> dict[str, Any]:
    generated_iso = _utc_iso(generated_at)
    edition_floor = edition_date - timedelta(days=config.edition_lookback_days - 1)
    existing_library = _load_existing_library(data_root)
    old_by_key = {canonical_paper_key(paper): paper for paper in existing_library}
    candidate_papers: list[dict[str, Any]] = []
    ai_attempted = 0
    ai_enriched = 0
    for entry, topic, score in ranked:
        old = old_by_key.get("arxiv:" + entry.arxiv_id)
        old_status = old.get("analysisStatus") if old else None
        old_updated = str(old.get("updatedAt", "")) if old else ""
        pending = (
            old is None
            or old_status not in {"ai-enriched", "human-reviewed"}
            or _utc_iso(entry.updated) > old_updated
        )
        edition_worthy = (
            entry.published.date() >= edition_floor
            and score
            >= config.edition_min_score_by_topic.get(topic.id, config.min_score)
        )
        allow_ai = (
            ai.enabled
            and pending
            and edition_worthy
            and ai_attempted < config.ai_max_papers_per_run
        )
        paper = paper_from_entry(entry, topic, score, ai, allow_ai=allow_ai)
        if allow_ai:
            ai_attempted += 1
            if paper.get("analysisStatus") == "ai-enriched":
                ai_enriched += 1
        candidate_papers.append(paper)
    candidate_papers = deduplicate_papers(candidate_papers)
    merged_library: dict[str, dict[str, Any]] = dict(old_by_key)
    for candidate in candidate_papers:
        key = canonical_paper_key(candidate)
        merged_library[key] = (
            merge_papers(merged_library[key], candidate) if key in merged_library else candidate
        )
    library_papers = _paper_sort(merged_library.values())

    edition_path = data_root / "editions" / f"{edition_date.isoformat()}.json"
    previous_edition = load_json(edition_path, {})
    previous_papers = (
        previous_edition.get("papers", [])
        if isinstance(previous_edition, dict) and isinstance(previous_edition.get("papers"), list)
        else []
    )
    rebuilding_current_edition = previous_edition.get("date") == edition_date.isoformat()
    previous_papers = [
        paper
        for paper in previous_papers
        if paper.get("analysisStatus") == "human-reviewed"
        or (
            date.fromisoformat(str(paper.get("date"))) >= edition_floor
            and float(paper.get("score", 0.0))
            >= config.edition_min_score_by_topic.get(
                str(paper.get("topic")), config.min_score
            )
        )
    ]
    additions = [
        paper
        for paper in candidate_papers
        if (
            rebuilding_current_edition
            or _updated_after(paper, old_by_key.get(canonical_paper_key(paper)))
        )
        and date.fromisoformat(str(paper.get("date"))) >= edition_floor
        and float(paper.get("score", 0.0))
        >= config.edition_min_score_by_topic.get(str(paper.get("topic")), config.min_score)
    ]
    additions.sort(
        key=lambda paper: (
            float(paper.get("score", 0.0)),
            str(paper.get("date", "")),
            str(paper.get("id", "")),
        ),
        reverse=True,
    )
    additions = additions[: config.edition_max_papers]
    edition_papers = deduplicate_papers([*previous_papers, *additions])
    edition_papers.sort(
        key=lambda paper: (
            float(paper.get("score", 0.0)),
            str(paper.get("date", "")),
            str(paper.get("id", "")),
        ),
        reverse=True,
    )
    if len(edition_papers) > config.edition_max_papers:
        edition_papers = edition_papers[: config.edition_max_papers]

    labels: list[str] = []
    topics_by_id = {topic.id: topic.label for topic in config.topics}
    for paper in edition_papers:
        label = topics_by_id.get(str(paper.get("topic")), str(paper.get("topic", "")))
        if label and label not in labels:
            labels.append(label)
    if edition_papers:
        headline = "今日关注：" + "、".join(labels[:3])
        summary = (
            f"本期收录 {len(edition_papers)} 篇与研究画像高度相关的论文。"
            "自动摘要与推荐仅作检索辅助，请以论文原文为准。"
        )
    else:
        headline = "今日未发现新增的高相关论文"
        summary = "本次检索正常完成，但没有达到相关性阈值且未在历史库中出现的新论文。"
    edition = {
        "date": edition_date.isoformat(),
        "generatedAt": generated_iso,
        "headline": headline,
        "summary": summary,
        "searchWindow": (
            f"arXiv Atom API：{from_date.isoformat()} 至 {edition_date.isoformat()}；"
            "按版本归一化去重并应用研究画像相关性筛选。"
        ),
        "papers": edition_papers,
    }

    editions: dict[str, dict[str, Any]] = {}
    for path in sorted((data_root / "editions").glob("*.json")):
        value = load_json(path, {})
        if isinstance(value, dict) and isinstance(value.get("date"), str):
            editions[value["date"]] = value
    editions[edition["date"]] = edition
    archive = _archive_from_editions(editions)
    latest_date = max(editions)
    latest_edition = _edition_copy(editions[latest_date])
    feed = {
        "edition": latest_edition,
        "archive": archive,
        "schedule": {"enabled": True, "timezone": "Asia/Shanghai", "hour": 8},
        "persisted": True,
    }
    library = {
        "schemaVersion": 1,
        "generatedAt": generated_iso,
        "papers": library_papers,
    }
    if not ai.enabled:
        mode = "metadata-only"
    elif ai_enriched < ai_attempted:
        mode = "degraded"
    else:
        mode = "ai-enriched"
    status = {
        "schemaVersion": 1,
        "generatedAt": generated_iso,
        "status": "ok",
        "mode": mode,
        "editionDate": edition_date.isoformat(),
        "fetched": len({entry.arxiv_id for entry, _, _ in ranked}),
        "selected": len(additions),
        "librarySize": len(library_papers),
        "aiAttempted": ai_attempted,
        "aiEnriched": ai_enriched,
        "error": None,
    }
    return {
        "library": library,
        "edition": edition,
        "archive": archive,
        "feed": feed,
        "status": status,
    }


def update_repository(
    *,
    config_path: Path,
    data_root: Path,
    edition_date: date,
    backfill_days: int,
    max_results: int,
    dry_run: bool = False,
    now: datetime | None = None,
    client: ArxivClient | None = None,
    ai: AIEnricher | None = None,
) -> dict[str, Any]:
    if not 1 <= backfill_days <= 3650:
        raise ValueError("backfill_days must be between 1 and 3650")
    if not 1 <= max_results <= 1000:
        raise ValueError("max_results must be between 1 and 1000")
    config = load_config(config_path)
    now = now or datetime.now(timezone.utc)
    client = client or ArxivClient()
    ai = ai or AIEnricher()
    from_date = edition_date - timedelta(days=backfill_days - 1)
    collected: list[ArxivEntry] = []
    for topic in config.topics:
        for entry in client.fetch_all(
            topic.query,
            max_results=max_results,
            from_date=from_date,
            to_date=edition_date,
        ):
            entry.discovered_in.add(topic.id)
            collected.append(entry)
    ranked = rank_entries(deduplicate_entries(collected), config)
    outputs = build_outputs(
        config=config,
        data_root=data_root,
        edition_date=edition_date,
        generated_at=now,
        ranked=ranked,
        ai=ai,
        from_date=from_date,
    )
    if not dry_run:
        atomic_write_json(data_root / "library.json", outputs["library"])
        atomic_write_json(
            data_root / "editions" / f"{edition_date.isoformat()}.json",
            outputs["edition"],
        )
        atomic_write_json(data_root / "archive.json", outputs["archive"])
        atomic_write_json(data_root / "feed.json", outputs["feed"])
        atomic_write_json(data_root / "status.json", outputs["status"])
    return outputs


def write_failure_status(data_root: Path, error: Exception, now: datetime | None = None) -> None:
    current = load_json(data_root / "status.json", {})
    status = {
        "schemaVersion": 1,
        "generatedAt": _utc_iso(now or datetime.now(timezone.utc)),
        "status": "error",
        "mode": current.get("mode", "metadata-only") if isinstance(current, dict) else "metadata-only",
        "editionDate": current.get("editionDate") if isinstance(current, dict) else None,
        "fetched": 0,
        "selected": 0,
        "librarySize": current.get("librarySize", 0) if isinstance(current, dict) else 0,
        "error": f"{type(error).__name__}: {_clean_text(str(error))[:300]}",
    }
    atomic_write_json(data_root / "status.json", status)


def _default_paths() -> tuple[Path, Path]:
    root = Path(__file__).resolve().parent.parent
    return root / "config" / "topics.json", root / "public" / "data"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    default_config, default_data = _default_paths()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=default_config)
    parser.add_argument("--data-root", type=Path, default=default_data)
    parser.add_argument("--date", help="Edition date in Asia/Shanghai (YYYY-MM-DD)")
    parser.add_argument(
        "--backfill-days",
        type=int,
        default=7,
        help="Lookback window; pass 90 for a 90-day backfill",
    )
    parser.add_argument("--max-results", type=int, default=1000, help="Maximum fetched per topic")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and validate without writing")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        local_today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        edition_date = date.fromisoformat(args.date) if args.date else local_today
        outputs = update_repository(
            config_path=args.config,
            data_root=args.data_root,
            edition_date=edition_date,
            backfill_days=args.backfill_days,
            max_results=args.max_results,
            dry_run=args.dry_run,
        )
        print(
            json.dumps(
                {
                    "status": "dry-run" if args.dry_run else "updated",
                    "editionDate": edition_date.isoformat(),
                    "selected": outputs["status"]["selected"],
                    "librarySize": outputs["status"]["librarySize"],
                    "mode": outputs["status"]["mode"],
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0
    except Exception as error:
        if not args.dry_run:
            try:
                write_failure_status(args.data_root, error)
            except Exception:
                pass
        print(f"update failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
