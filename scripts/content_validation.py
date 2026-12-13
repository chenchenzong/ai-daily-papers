"""Schema and cross-file validation for generated research-library JSON."""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

try:
    from scripts.update_library import TOPIC_IDS, canonical_paper_key
    from scripts.venues import validate_venue
except ModuleNotFoundError:
    from update_library import TOPIC_IDS, canonical_paper_key
    from venues import validate_venue


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PRIORITIES = {"focus", "explore", "background"}
READ_BASES = {"abstract", "fulltext"}
ANALYSIS_STATUSES = {"metadata-only", "ai-enriched", "human-reviewed"}
REQUIRED_PAPER_STRINGS = (
    "id",
    "title",
    "titleZh",
    "date",
    "dateType",
    "paperUrl",
    "summary",
    "relevance",
    "readingHint",
    "publicationNote",
)


class ValidationError(ValueError):
    pass


def _fail(path: str, message: str) -> None:
    raise ValidationError(f"{path}: {message}")


def _object(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        _fail(path, "expected object")
    return value


def _array(value: Any, path: str) -> list[Any]:
    if not isinstance(value, list):
        _fail(path, "expected array")
    return value


def _string(value: Any, path: str, *, maximum: int = 4000) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(path, "expected non-empty string")
    if len(value) > maximum:
        _fail(path, f"exceeds {maximum} characters")
    return value


def _date(value: Any, path: str) -> date:
    text = _string(value, path, maximum=10)
    if not DATE_RE.fullmatch(text):
        _fail(path, "expected YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(text)
    except ValueError as error:
        _fail(path, str(error))
    if parsed.isoformat() != text:
        _fail(path, "non-canonical date")
    return parsed


def _timestamp(value: Any, path: str) -> datetime:
    text = _string(value, path, maximum=60)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        _fail(path, str(error))
    if parsed.tzinfo is None:
        _fail(path, "timestamp must include a timezone")
    return parsed


def _url(value: Any, path: str, *, nullable: bool = False) -> None:
    if nullable and value is None:
        return
    text = _string(value, path, maximum=2000)
    parsed = urllib.parse.urlparse(text)
    if parsed.scheme != "https" or not parsed.netloc:
        _fail(path, "expected an HTTPS URL")


def _unique_normalized(papers: Sequence[Mapping[str, Any]], path: str) -> None:
    seen: dict[str, int] = {}
    for index, paper in enumerate(papers):
        key = canonical_paper_key(paper)
        if not key or key == "id:":
            _fail(f"{path}[{index}]", "cannot determine canonical ID")
        if key in seen:
            _fail(
                f"{path}[{index}].id",
                f"duplicates normalized ID at index {seen[key]}",
            )
        seen[key] = index


def validate_paper(value: Any, path: str, *, edition_date: date | None = None) -> Mapping[str, Any]:
    paper = _object(value, path)
    for field in REQUIRED_PAPER_STRINGS:
        _string(paper.get(field), f"{path}.{field}")
    paper_date = _date(paper["date"], f"{path}.date")
    if edition_date is not None and paper_date > edition_date:
        _fail(f"{path}.date", "paper date is after edition date")
    authors = _array(paper.get("authors"), f"{path}.authors")
    if not authors or len(authors) > 100:
        _fail(f"{path}.authors", "expected 1 to 100 authors")
    for index, author in enumerate(authors):
        _string(author, f"{path}.authors[{index}]", maximum=200)
    if "hasMoreAuthors" in paper and not isinstance(paper["hasMoreAuthors"], bool):
        _fail(f"{path}.hasMoreAuthors", "expected boolean")
    if paper.get("topic") not in TOPIC_IDS:
        _fail(f"{path}.topic", "unknown topic")
    tags = _array(paper.get("tags"), f"{path}.tags")
    if not tags or len(tags) > 8:
        _fail(f"{path}.tags", "expected 1 to 8 tags")
    for index, tag in enumerate(tags):
        _string(tag, f"{path}.tags[{index}]", maximum=80)
    if paper.get("priority") not in PRIORITIES:
        _fail(f"{path}.priority", "invalid priority")
    if paper.get("readBasis") not in READ_BASES:
        _fail(f"{path}.readBasis", "invalid readBasis")
    _url(paper.get("paperUrl"), f"{path}.paperUrl")
    if "venue" in paper:
        try:
            validate_venue(_object(paper["venue"], f"{path}.venue"), paper_url=paper["paperUrl"])
        except (ValueError, TypeError) as error:
            _fail(f"{path}.venue", str(error))
    _url(paper.get("pdfUrl"), f"{path}.pdfUrl", nullable=True)
    _url(paper.get("codeUrl"), f"{path}.codeUrl", nullable=True)
    sources = _array(paper.get("sources"), f"{path}.sources")
    if not sources:
        _fail(f"{path}.sources", "at least one source is required")
    for index, source in enumerate(sources):
        _url(source, f"{path}.sources[{index}]")
    if "analysisStatus" in paper and paper["analysisStatus"] not in ANALYSIS_STATUSES:
        _fail(f"{path}.analysisStatus", "invalid analysis status")
    if "analysisModel" in paper or "analysisUpdatedAt" in paper:
        if paper.get("analysisStatus") != "ai-enriched":
            _fail(path, "only AI cards can carry AI attribution")
        if "analysisModel" in paper:
            _string(paper["analysisModel"], f"{path}.analysisModel", maximum=100)
        if "analysisUpdatedAt" in paper:
            analyzed = _timestamp(paper["analysisUpdatedAt"], f"{path}.analysisUpdatedAt")
            if analyzed > _timestamp(paper.get("updatedAt"), f"{path}.updatedAt"):
                _fail(f"{path}.analysisUpdatedAt", "analysis refers to a later paper revision")
    if "score" in paper and (
        isinstance(paper["score"], bool) or not isinstance(paper["score"], (int, float))
    ):
        _fail(f"{path}.score", "expected number")
    if "updatedAt" in paper:
        _timestamp(paper["updatedAt"], f"{path}.updatedAt")
    if "abstract" in paper:
        _string(paper["abstract"], f"{path}.abstract", maximum=10000)
    return paper


def validate_edition(value: Any, path: str = "edition") -> Mapping[str, Any]:
    edition = _object(value, path)
    edition_date = _date(edition.get("date"), f"{path}.date")
    _timestamp(edition.get("generatedAt"), f"{path}.generatedAt")
    _string(edition.get("headline"), f"{path}.headline", maximum=180)
    _string(edition.get("summary"), f"{path}.summary", maximum=2000)
    _string(edition.get("searchWindow"), f"{path}.searchWindow", maximum=500)
    if "selection" in edition:
        selection = _object(edition["selection"], f"{path}.selection")
        for field, minimum in (("windowDays", 1), ("candidates", 0), ("limit", 1)):
            count = selection.get(field)
            if type(count) is not int or count < minimum:
                _fail(f"{path}.selection.{field}", "invalid count")
    values = _array(edition.get("papers"), f"{path}.papers")
    if len(values) > 30:
        _fail(f"{path}.papers", "at most 30 papers are allowed")
    papers = [
        validate_paper(paper, f"{path}.papers[{index}]", edition_date=edition_date)
        for index, paper in enumerate(values)
    ]
    _unique_normalized(papers, f"{path}.papers")
    return edition


def validate_library(value: Any, path: str = "library") -> Mapping[str, Any]:
    library = _object(value, path)
    if library.get("schemaVersion") != 1:
        _fail(f"{path}.schemaVersion", "expected 1")
    generated_at = _timestamp(library.get("generatedAt"), f"{path}.generatedAt")
    generated_date = generated_at.astimezone(ZoneInfo("Asia/Shanghai")).date()
    values = _array(library.get("papers"), f"{path}.papers")
    papers = [
        validate_paper(
            paper,
            f"{path}.papers[{index}]",
            edition_date=generated_date,
        )
        for index, paper in enumerate(values)
    ]
    _unique_normalized(papers, f"{path}.papers")
    return library


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _fail(str(path), "missing required file")
    except json.JSONDecodeError as error:
        _fail(str(path), f"invalid JSON: {error}")


def validate_data_root(data_root: Path) -> dict[str, int]:
    library = validate_library(_load(data_root / "library.json"))
    archive = _array(_load(data_root / "archive.json"), "archive")
    feed = _object(_load(data_root / "feed.json"), "feed")
    status = _object(_load(data_root / "status.json"), "status")
    edition_paths = sorted((data_root / "editions").glob("*.json"))
    if not edition_paths:
        _fail("editions", "at least one edition is required")
    editions: dict[str, Mapping[str, Any]] = {}
    for edition_path in edition_paths:
        edition = validate_edition(_load(edition_path), f"editions/{edition_path.name}")
        if edition_path.stem != edition["date"]:
            _fail(str(edition_path), "filename does not match edition date")
        editions[edition["date"]] = edition

    seen_dates: set[str] = set()
    previous = "9999-99-99"
    for index, item in enumerate(archive):
        record = _object(item, f"archive[{index}]")
        archive_date = _date(record.get("date"), f"archive[{index}].date").isoformat()
        if archive_date in seen_dates:
            _fail(f"archive[{index}].date", "duplicate date")
        if archive_date > previous:
            _fail("archive", "must be sorted newest first")
        previous = archive_date
        seen_dates.add(archive_date)
        edition = editions.get(archive_date)
        if edition is None:
            _fail(f"archive[{index}].date", "missing matching edition")
        if record.get("headline") != edition.get("headline"):
            _fail(f"archive[{index}].headline", "does not match edition")
        if record.get("paper_count") != len(edition.get("papers", [])):
            _fail(f"archive[{index}].paper_count", "does not match edition")
    if seen_dates != set(editions):
        _fail("archive", "edition dates and archive dates differ")

    feed_edition = validate_edition(feed.get("edition"), "feed.edition")
    if feed_edition != editions[max(editions)]:
        _fail("feed.edition", "must equal the latest edition")
    if feed.get("archive") != archive:
        _fail("feed.archive", "must equal archive.json")
    schedule = _object(feed.get("schedule"), "feed.schedule")
    if not isinstance(schedule.get("enabled"), bool):
        _fail("feed.schedule.enabled", "expected boolean")
    if schedule.get("timezone") != "Asia/Shanghai":
        _fail("feed.schedule.timezone", "expected Asia/Shanghai")
    if not isinstance(schedule.get("hour"), int) or not 0 <= schedule["hour"] <= 23:
        _fail("feed.schedule.hour", "expected 0 to 23")
    if not isinstance(feed.get("persisted"), bool):
        _fail("feed.persisted", "expected boolean")

    if status.get("schemaVersion") != 1:
        _fail("status.schemaVersion", "expected 1")
    _timestamp(status.get("generatedAt"), "status.generatedAt")
    if status.get("status") not in {"ok", "error"}:
        _fail("status.status", "expected ok or error")
    if status.get("mode") not in {"metadata-only", "ai-enriched", "degraded"}:
        _fail("status.mode", "invalid mode")
    if status.get("status") == "ok" and status.get("librarySize") != len(library["papers"]):
        _fail("status.librarySize", "does not match library")
    if status.get("editionDate") is not None:
        _date(status["editionDate"], "status.editionDate")

    library_keys = {canonical_paper_key(paper) for paper in library["papers"]}
    for edition_date, edition in editions.items():
        for index, paper in enumerate(edition["papers"]):
            if canonical_paper_key(paper) not in library_keys:
                _fail(
                    f"editions/{edition_date}.papers[{index}]",
                    "paper is missing from library",
                )
    return {
        "papers": len(library["papers"]),
        "editions": len(editions),
        "archiveEntries": len(archive),
    }
