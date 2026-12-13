"""Confirm an IEEE journal claim against the publisher's Crossref deposit."""

from __future__ import annotations

import html
import json
import re
import unicodedata
import urllib.request
from datetime import date
from http.client import HTTPException
from typing import Any, Callable, Mapping

if __package__:
    from .venues import RANK_URL
else:
    from venues import RANK_URL


_JOURNALS = {
    "TPAMI": "IEEE Transactions on Pattern Analysis and Machine Intelligence",
    "TKDE": "IEEE Transactions on Knowledge and Data Engineering",
    "TIP": "IEEE Transactions on Image Processing",
    "TMM": "IEEE Transactions on Multimedia",
    "TVCG": "IEEE Transactions on Visualization and Computer Graphics",
    "TIT": "IEEE Transactions on Information Theory",
}
_IEEE = re.compile(
    r"(?:https://doi\.org/)?(10\.1109/([A-Z]+)\.(?:19|20)\d{2}\.\d{1,12})",
    re.ASCII | re.IGNORECASE,
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _normalize(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", html.unescape(value)).casefold()
    return " ".join(re.sub("[‐‑–—]", "-", value).split())


def _candidate(entry: Any, venue: Mapping[str, Any] | None) -> str | None:
    raw = getattr(entry, "doi", None)
    match = _IEEE.fullmatch(raw.strip()) if isinstance(raw, str) else None
    if not match or not isinstance(venue, Mapping):
        return None
    name = match[2].upper()
    if (name not in _JOURNALS or venue.get("name") != name or venue.get("rank") != "CCF A"
            or venue.get("evidence") not in ("arxiv-journal", "arxiv-comment")
            or venue.get("status") not in ("accepted", "published")):
        return None
    authors = getattr(entry, "authors", None)
    if not (isinstance(authors, (list, tuple)) and authors and _normalize(authors[0])
            and _normalize(getattr(entry, "title", None))):
        return None
    return match[1]


def can_verify(entry: Any, venue: Mapping[str, Any] | None) -> bool:
    """Check eligibility without making any request."""
    return _candidate(entry, venue) is not None


def _publication_year(record: Mapping[str, Any]) -> int | None:
    for key in ("published-online", "published", "published-print"):
        if not record.get(key):
            continue
        parts = record[key]["date-parts"][0]
        if not isinstance(parts, list) or not 1 <= len(parts) <= 3:
            continue
        if all(type(i) is int for i in parts) and parts[0] >= 1900:
            year, month, day = (parts + [1, 1])[:3]
            if date(year, month, day) <= date.today():
                return year
    return None


def verify_publication(
    entry: Any, venue: Mapping[str, Any] | None, *, opener: Callable[..., Any] | None = None
) -> dict[str, Any] | None:
    """Return a new verified badge, leaving the source claim untouched on any mismatch."""
    doi = _candidate(entry, venue)
    if not doi or not venue:
        return None
    try:
        fetch = opener or urllib.request.build_opener(_NoRedirect()).open
        request = urllib.request.Request(
            f"https://api.crossref.org/works/{doi}",
            headers={"Accept": "application/json", "User-Agent": (
                "chenchen-research-daily/2.0 (https://github.com/chenchenzong/ai-daily-papers)"
            )},
        )
        with fetch(request, timeout=5) as response:
            raw = response.read(1_048_577)
        if len(raw) > 1_048_576:
            return None
        payload = json.loads(raw)
        record = payload["message"]
        name = venue["name"]
        if (payload["status"] != "ok" or record["type"] != "journal-article"
                or record["DOI"].casefold() != doi.casefold()
                or not isinstance(record["title"], list) or len(record["title"]) != 1
                or _normalize(record["title"][0]) != _normalize(entry.title)
                or record["container-title"] != [_JOURNALS[name]]):
            return None
        family = _normalize(record["author"][0]["family"])
        first_author = _normalize(entry.authors[0]).split(",", 1)[0].strip()
        if not family or not (first_author == family or first_author.endswith(" " + family)):
            return None
        year = _publication_year(record)
        if not year:
            return None
        return {
            "name": name, "rank": "CCF A", "rankUrl": RANK_URL, "year": year,
            "status": "published", "evidence": "publisher", "url": f"https://doi.org/{doi}",
        }
    except (OSError, HTTPException, AttributeError, LookupError, TypeError, ValueError,
            OverflowError, RecursionError):
        # Missing or malformed metadata must never stop the daily update.
        return None
