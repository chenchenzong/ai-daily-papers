"""Offline, evidence-aware venue labels using the seventh CCF list (2026).

The rank describes a venue. An author's arXiv claim is not an independent
publication record. Preserve that distinction even when the author supplies a DOI.
"""

from __future__ import annotations

import re
import urllib.parse
from typing import Any, Mapping


RANK_URL = "https://www.ccf.org.cn/Academic_Evaluation/By_category/"

# Selected A venues relevant to this library. Consult the seventh edition PDF
# (pp. 32, 35, 38, 41, 44, 47, 51, 57–58, 67, 70), not the older category HTML.
# In this edition ICLR is A and IJCAI is B.
_CONFERENCES = {
    "AAAI": r"AAAI(?: Conference on Artificial Intelligence)?",
    "NeurIPS": r"NeurIPS|NIPS|(?:Conference on|Advances in) Neural Information Processing Systems",
    "ACL": r"ACL|Annual Meeting of the Association for Computational Linguistics",
    "CVPR": r"CVPR|(?:Conference on Computer Vision and Pattern Recognition|Computer Vision and Pattern Recognition Conference)",
    "ICCV": r"ICCV|International Conference on Computer Vision",
    "ICML": r"ICML|International Conference on Machine Learning",
    "ICLR": r"ICLR|International Conference on Learning Representations",
    "KDD": r"(?:SIG)?KDD|(?:ACM )?SIGKDD (?:International )?Conference on Knowledge Discovery and Data Mining",
    "SIGIR": r"SIGIR",
    "SIGMOD": r"SIGMOD",
    "ICDE": r"ICDE|International Conference on Data Engineering",
    "VLDB": r"VLDB(?! Journal)|International Conference on Very Large Data Bases",
    "ACM MM": r"ACM ?MM|ACM (?:International Conference on )?Multimedia(?! Asia| Systems| Retrieval)",
    "IEEE VIS": r"IEEE VIS|IEEE Visualization Conference",
    "IEEE VR": r"IEEE VR|IEEE Conference on Virtual Reality and 3D User Interfaces",
    "SIGGRAPH": r"SIGGRAPH(?! Asia| Symposium)",
    "WWW": r"WWW|The Web Conference|International World Wide Web Conference",
    "STOC": r"STOC|Symposium on (?:the )?Theory of Computing",
    "SODA": r"SODA|Symposium on Discrete Algorithms",
    "FOCS": r"FOCS|Symposium on Foundations of Computer Science",
}
_JOURNALS = {
    # Do not match "AI" or "Artificial Intelligence" inside an unrelated title.
    "AIJ": r"AIJ|^Artificial Intelligence(?=\s*[,(:\d])",
    "TPAMI": r"T?PAMI|Transactions on Pattern Analysis and Machine Intelligence",
    "IJCV": r"IJCV|International Journal of Computer Vision",
    "JMLR": r"JMLR|Journal of Machine Learning Research",
    "TKDE": r"TKDE|Transactions on Knowledge and Data Engineering",
    "TODS": r"TODS|Transactions on Database Systems",
    "TOIS": r"TOIS|Transactions on Information Systems",
    "VLDBJ": r"VLDBJ|VLDB Journal",
    "TIP": r"TIP|Transactions on Image Processing",
    "TMM": r"TMM|Transactions on Multimedia(?! Computing)",
    "TVCG": r"TVCG|Transactions on Visualization and Computer Graphics",
    "TOG": r"TOG|Transactions on Graphics",
    "TIT": r"TIT|Transactions on Information Theory",
    "SICOMP": r"SICOMP|SIAM Journal on Computing",
    "JACM": r"JACM|Journal of the ACM",
    "SCIS": r"Science China Information Sciences",
}

_VENUES = {
    name: re.compile(r"(?<![\w@])(?:" + aliases + r")(?=\b|(?:19|20)\d{2}\b)", re.I)
    for name, aliases in {**_CONFERENCES, **_JOURNALS}.items()
}
_EXCLUDE = re.compile(
    r"\b(?:workshops?|workshop[- ]?paper|work[- ]?in[- ]?progress|findings|demos?|demonstrations?|"
    r"short(?:er)?(?:[- ]papers?|[- ]track|[- ]communications?)?|technical[- ]briefs?|summar(?:y|ies)|"
    r"extended[- ]abstracts?|poster[- ]abstracts?|companion|tutorials?|doctoral (?:symposium|consortium)|"
    r"non[- ]archival|position[- ]papers?|datasets? (?:and|&) benchmarks?|evaluations? (?:and|&) datasets?|"
    r"ED track|E&D|special track|industry track|student abstracts?|competition track|shared task|"
    r"AISI|AI for Social Impact|emerging topics? track|bridge program|doctoral consortium|"
    r"withdrawn|retracted|rejected|submitted|submission|under (?:peer )?review|under consideration|"
    r"pending|conditionally|provisionally|not (?:yet )?accepted|if accepted|to be submitted|ARR)\b|"
    r"\w\s*@\s*\w|在审|投稿|已撤|未录用|研讨会|短文",
    re.I,
)
_DECISION = re.compile(
    r"\b(?:accept(?:ed)?|to appear|to be published|published|in press|forthcoming)\b",
    re.I,
)
_CITATION = re.compile(r"\b(?:proceedings|proc\.|pp\.|vol\.|pages?)\s|\d+:\d+[-–]\d+", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_ARXIV = re.compile(r"https://(?:www\.)?arxiv\.org/abs/(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?")
_PUBLISHERS = {
    "doi.org", "ieeexplore.ieee.org", "dl.acm.org", "proceedings.mlr.press", "jmlr.org",
    "www.jmlr.org", "link.springer.com", "www.sciencedirect.com", "ojs.aaai.org",
    "proceedings.neurips.cc", "papers.nips.cc", "papers.neurips.cc",
    "aclanthology.org", "openaccess.thecvf.com", "openreview.net", "www.vldb.org",
}
_DBLP_KEYS = {
    "NeurIPS": "nips", "ACM MM": "mm", "IEEE VIS": "visualization", "IEEE VR": "vr",
    "AIJ": "ai", "TPAMI": "pami", "VLDBJ": "vldb", "SICOMP": "siamcomp", "SCIS": "chinaf",
}


def _evidence_text(text: str | None) -> str:
    # A project URL containing e.g. "NeurIPS" is not a venue declaration.
    return " ".join(re.sub(r"(?:https?://|www\.)\S+", "", text or "", flags=re.I).split())


def _match(text: str) -> tuple[str, re.Match[str]] | None:
    if not text or _EXCLUDE.search(text):
        return None
    matches = [(name, match) for name, pattern in _VENUES.items() if (match := pattern.search(text))]
    if len(matches) != 1:
        return None
    name, match = matches[0]
    # Long names are commonly prefixes of other meetings, such as ICMLT.
    if name in _CONFERENCES and re.match(
        r" (?:Technologies|and Applications|and Pattern Analysis|Applications|Systems|Asia|in Bioinformatics)\b",
        text[match.end():], re.I,
    ):
        return None
    return name, match


def _decision_near(text: str, match: re.Match[str]) -> bool:
    for decision in _DECISION.finditer(text):
        if decision.end() <= match.start():
            gap = text[decision.end():match.start()]
            if len(gap) <= 95 and re.fullmatch(
                r"(?:[\s:()\-,/]|(?:at|in|as|to|for|by|of|on|the|a|an|and|publication|presentation|"
                r"main|conference|technical|track|full|long|regular|oral|paper|proceedings|IEEE|CVF|ACM|"
                r"\d+(?:st|nd|rd|th)?|[a-z]+-(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth))\b)*",
                gap, re.I,
            ):
                return True
        if decision.start() >= match.end() and re.fullmatch(
            r"[\s,():\-'’]*(?:(?:19|20)?\d{2})?[\s,():\-'’]*(?:main track|paper)?[\s,():\-'’]*",
            text[match.end():decision.start()], re.I,
        ):
            return True
    return False


def _year(text: str, match: re.Match[str], name: str, doi: str | None) -> int | None:
    nearby = re.match(r"[\s,'’(\-–]*(\d{4}|\d{2})\b(?! (?:pages?|figures?|tables?)\b)", text[match.end():], re.I)
    if nearby and (len(nearby[1]) == 4 or name in _CONFERENCES):
        year = int(nearby[1])
        if 1900 <= year <= 2099:
            return year
        if year < 100 and re.match(r"[\s]*['’\-–]", text[match.end():]):
            return year + (2000 if year < 80 else 1900)
    years = set(_YEAR.findall(text))
    if len(years) == 1:
        return int(years.pop())
    if not years and name in _CONFERENCES:
        abbreviated = re.search(rf"\b{re.escape(name)}[-’'](\d{{2}})\b", text, re.I)
        if abbreviated:
            year = int(abbreviated[1])
            return year + (2000 if year < 80 else 1900)
    # A venue-specific IEEE DOI can supply a missing year, never a publication claim.
    ieee = re.fullmatch(r"(?:https://doi\.org/)?10\.1109/([A-Z]+)\.((?:19|20)\d{2})\.\d+", doi or "", re.I)
    if not years and ieee and ieee[1].upper() == name:
        return int(ieee[2])
    return None


def infer_venue(
    *, comment: str | None, journal_ref: str | None, doi: str | None, paper_url: str
) -> dict[str, Any] | None:
    """Classify only direct arXiv fields. Never pass a title, abstract or generated text."""
    if not _ARXIV.fullmatch(paper_url):
        return None
    reference, note = _evidence_text(journal_ref), _evidence_text(comment)
    if _EXCLUDE.search(note) or _EXCLUDE.search(reference):
        return None
    if re.search(r"(?:findings[-.]|acl-short|acl-demo|CVPRW|ICCVW|ICDEW)", doi or "", re.I):
        return None
    for text, source in ((reference, "arxiv-journal"), (note, "arxiv-comment")):
        venue = _match(text)
        if not venue:
            continue
        name, match = venue
        year = _year(text, match, name, doi)
        if source == "arxiv-comment" and not _decision_near(text, match):
            continue
        if source == "arxiv-journal" and not year and not _decision_near(text, match):
            continue
        # Bare "NeurIPS 2026" in journal-ref and in-press citations are claims of
        # acceptance only. Even a full bibliographic citation remains author-supplied.
        bibliographic = name in _JOURNALS or bool(_CITATION.search(text))
        published = source == "arxiv-journal" and year and bibliographic and not _DECISION.search(text)
        result = {
            "name": name,
            "rank": "CCF A",
            "status": "published" if published else "accepted",
            "evidence": source,
            "url": paper_url,
            "rankUrl": RANK_URL,
        }
        if year:
            result["year"] = year
        return result
    return None


def validate_venue(venue: Mapping[str, Any], *, paper_url: str | None = None) -> None:
    """Validate a generated badge or an editorially checked, independent source."""
    if not isinstance(venue, dict) or not isinstance(venue.get("name"), str) or venue["name"] not in _VENUES:
        raise ValueError("unknown CCF venue")
    if venue.get("rank") != "CCF A" or venue.get("rankUrl") != RANK_URL:
        raise ValueError("invalid CCF edition or rank")
    if "year" in venue and (type(venue["year"]) is not int or not 1900 <= venue["year"] <= 2099):
        raise ValueError("invalid venue year")
    status, source, url = venue.get("status"), venue.get("evidence"), venue.get("url")
    if status not in ("accepted", "published") or not isinstance(url, str):
        raise ValueError("invalid venue status or evidence URL")
    if source in ("arxiv-comment", "arxiv-journal"):
        if not _ARXIV.fullmatch(url) or (paper_url is not None and url != paper_url):
            raise ValueError("arXiv evidence must point to the same paper")
        if status == "published" and (source != "arxiv-journal" or not venue.get("year")):
            raise ValueError("publication claim needs a dated journal reference")
        return
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.path.strip("/") or status != "published":
        raise ValueError("independent publication evidence must link to a publication record")
    if source == "dblp" and parsed.netloc == "dblp.org":
        name = venue["name"]
        category = "conf" if name in _CONFERENCES else "journals"
        key = _DBLP_KEYS.get(name, name.lower())
        if re.fullmatch(rf"/rec/{category}/{key}/[\w.-]+", parsed.path):
            return
    if source == "publisher" and parsed.netloc in _PUBLISHERS:
        if parsed.netloc == "doi.org" and not re.fullmatch(r"/10\.\d{4,9}/\S+", parsed.path):
            raise ValueError("invalid publication DOI")
        return
    raise ValueError("unsupported venue evidence")
