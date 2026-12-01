#!/usr/bin/env python3
"""Fetch and cache the publication date and abstract of every paper in the corpus.

Both come from the source that knows them: the arXiv API for arXiv preprints
(first submission date and abstract) and OpenAlex for other DOIs. Results are
cached in ``data/publication_dates.json`` and ``data/paper_abstracts.json`` so
each paper is looked up once. The dashboard reads the dates; the Claude
classifier and the gap analysis read the abstracts.

Entries without an arXiv id or a DOI (standards, products, repositories) have
no publication date. Their abstract falls back to one saved by a scout run, if
there is one.

Usage:
    python scripts/paper_metadata.py            # look up papers not cached yet
    python scripts/paper_metadata.py --refresh  # look up every paper again
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from governance_dashboard import collect_papers  # noqa: E402
from paper_graph import (  # noqa: E402
    ARXIV_BASE, OpenAlexClient, _chunked, _http_json, _http_text, reconstruct_abstract,
)
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

ARXIV_ID = r"(\d{4}\.\d{4,5})"
ARXIV_URL = re.compile(rf"arxiv\.org/(?:abs|pdf)/{ARXIV_ID}", re.IGNORECASE)
ARXIV_DOI = re.compile(rf"doi\.org/10\.48550/arxiv\.{ARXIV_ID}", re.IGNORECASE)
ARXIV_PAPER_ID = re.compile(rf"^arxiv:{ARXIV_ID}$", re.IGNORECASE)
DOI_URL = re.compile(r"(?:doi\.org/|/doi/(?:abs/|full/|pdf/)?)(10\.\d{4,9}/[^\s?#]+)", re.IGNORECASE)
ATOM = {"atom": "http://www.w3.org/2005/Atom"}
ARXIV_BATCH = 50
OPENALEX_BATCH = 40
ARXIV_PAUSE_SECONDS = 3.0


def lookup_key(paper_id: str, url: str | None) -> tuple[str, str] | None:
    """Return ('arxiv', id) or ('doi', doi) for a paper, or None if it has neither."""
    url = url or ""
    for pattern in (ARXIV_URL, ARXIV_DOI):
        match = pattern.search(url)
        if match:
            return "arxiv", match.group(1)
    match = ARXIV_PAPER_ID.match(paper_id)
    if match:
        return "arxiv", match.group(1)
    match = DOI_URL.search(url)
    if match:
        return "doi", urllib.parse.unquote(match.group(1)).rstrip(".,)").lower()
    return None


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def fetch_arxiv(arxiv_ids: list[str]) -> dict[str, dict]:
    """Submission date and abstract from the arXiv API, keyed by arXiv id without version."""
    found: dict[str, dict] = {}
    for index, batch in enumerate(_chunked(arxiv_ids, ARXIV_BATCH)):
        if index:
            time.sleep(ARXIV_PAUSE_SECONDS)
        query = urllib.parse.urlencode({"id_list": ",".join(batch), "max_results": str(len(batch))})
        root = ET.fromstring(_http_text(f"{ARXIV_BASE}?{query}", retries=3, backoff=2.0))
        for entry in root.findall("atom:entry", ATOM):
            identifier = re.search(ARXIV_ID, entry.findtext("atom:id", "", ATOM))
            published = entry.findtext("atom:published", "", ATOM)[:10]
            if identifier and re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
                found[identifier.group(1)] = {
                    "date": published,
                    "abstract": _clean(entry.findtext("atom:summary", "", ATOM)),
                }
    return found


def fetch_openalex(dois: list[str], client: OpenAlexClient | None = None) -> dict[str, dict]:
    """Publication date and abstract from OpenAlex, keyed by lowercase DOI."""
    client = client or OpenAlexClient()
    found: dict[str, dict] = {}
    for batch in _chunked(dois, OPENALEX_BATCH):
        url = client._build_url(
            "/works",
            {
                "filter": "doi:" + "|".join(batch),
                "select": "doi,publication_date,abstract_inverted_index",
                "per-page": str(len(batch)),
            },
        )
        for work in _http_json(url, retries=3, backoff=2.0).get("results", []):
            doi = (work.get("doi") or "").lower().removeprefix("https://doi.org/")
            if doi:
                found[doi] = {
                    "date": work.get("publication_date"),
                    "abstract": _clean(reconstruct_abstract(work.get("abstract_inverted_index"))),
                }
        time.sleep(0.2)
    return found


def scout_abstracts(scout_dir: Path) -> dict[str, str]:
    """Abstracts saved by scout runs, keyed by entry url."""
    abstracts: dict[str, str] = {}
    for report in sorted(scout_dir.glob("scout_*.json")):
        try:
            top_papers = json.loads(report.read_text(encoding="utf-8")).get("top_papers", [])
        except (OSError, json.JSONDecodeError):
            continue
        for paper in top_papers:
            if paper.get("url") and paper.get("abstract"):
                abstracts[paper["url"]] = _clean(paper["abstract"])
    return abstracts


def _load(path: Path, key: str) -> dict[str, dict]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get(key, {})


def load_cache(path: Path) -> dict[str, dict]:
    return _load(path, "dates")


def update_cache(workspace=DEFAULT_WORKSPACE, refresh: bool = False) -> dict:
    """Look up missing dates and abstracts and rewrite both caches. Returns a summary."""
    dates = _load(workspace.publication_dates, "dates")
    abstracts = _load(workspace.paper_abstracts, "abstracts")
    papers = collect_papers(workspace.report_md, workspace.scout_log)

    wanted: dict[str, dict[str, list[str]]] = {"arxiv": {}, "doi": {}}
    without_identifier = 0
    for paper in papers:
        key = lookup_key(paper.paper_id, paper.url)
        if key is None:
            without_identifier += 1
        elif refresh or paper.paper_id not in dates or paper.paper_id not in abstracts:
            wanted[key[0]].setdefault(key[1], []).append(paper.paper_id)

    errors = []
    found = 0
    for source, label, fetch in (("arxiv", "arxiv", fetch_arxiv), ("doi", "openalex", fetch_openalex)):
        if not wanted[source]:
            continue
        try:
            records = fetch(sorted(wanted[source]))
        except Exception as exc:  # a provider outage must not stop publishing
            errors.append(f"{label} lookup failed: {type(exc).__name__}: {exc}")
            continue
        for identifier, record in records.items():
            for paper_id in wanted[source].get(identifier, []):
                found += 1
                if record.get("date"):
                    dates[paper_id] = {"date": record["date"], "source": label}
                # An empty text records that the source was asked and had no abstract.
                abstracts[paper_id] = {"text": record.get("abstract") or "", "source": label}

    from_scouts = scout_abstracts(workspace.root / "data" / "daily_scouts")
    for paper in papers:
        if not abstracts.get(paper.paper_id, {}).get("text") and paper.url in from_scouts:
            abstracts[paper.paper_id] = {"text": from_scouts[paper.url], "source": "scout"}

    known_ids = {paper.paper_id for paper in papers}
    updated = datetime.now(timezone.utc).date().isoformat()
    for path, key, cache in (
        (workspace.publication_dates, "dates", dates),
        (workspace.paper_abstracts, "abstracts", abstracts),
    ):
        kept = {paper_id: entry for paper_id, entry in sorted(cache.items()) if paper_id in known_ids}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"updated": updated, key: kept}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
        )
        cache.clear()
        cache.update(kept)
    return {
        "papers": len(papers),
        "dated": len(dates),
        "with_abstract": sum(1 for entry in abstracts.values() if entry.get("text")),
        "requested": sum(len(ids) for group in wanted.values() for ids in group.values()),
        "found": found,
        "without_identifier": without_identifier,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and cache paper publication dates and abstracts")
    parser.add_argument("--refresh", action="store_true", help="Look up every paper again")
    args = parser.parse_args()
    summary = update_cache(refresh=args.refresh)
    print(
        f"[paper-metadata] {summary['papers']} papers: {summary['dated']} dated, "
        f"{summary['with_abstract']} with an abstract ({summary['found']} of {summary['requested']} "
        f"new lookups found; {summary['without_identifier']} have no arXiv id or DOI)"
    )
    for error in summary["errors"]:
        print(f"::warning::{error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
