#!/usr/bin/env python3
"""Fetch and cache the publication date of every paper in the dashboard corpus.

Dates come from the source that knows them: the arXiv API for arXiv preprints
(first submission date) and OpenAlex for other DOIs (publication date). Results
are cached in ``data/publication_dates.json`` so each paper is looked up once,
and the dashboard build reads only that cache.

Entries without an arXiv id or a DOI (standards, products, repositories) have
no publication date and are shown as unknown.

Usage:
    python scripts/publication_dates.py            # look up papers not cached yet
    python scripts/publication_dates.py --refresh  # look up every paper again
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
from paper_graph import ARXIV_BASE, OpenAlexClient, _chunked, _http_json, _http_text  # noqa: E402
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

ARXIV_ID = r"(\d{4}\.\d{4,5})"
ARXIV_URL = re.compile(rf"arxiv\.org/(?:abs|pdf)/{ARXIV_ID}", re.IGNORECASE)
ARXIV_DOI = re.compile(rf"doi\.org/10\.48550/arxiv\.{ARXIV_ID}", re.IGNORECASE)
ARXIV_PAPER_ID = re.compile(rf"^arxiv:{ARXIV_ID}$", re.IGNORECASE)
DOI_URL = re.compile(r"doi\.org/(10\.\d{4,9}/\S+)", re.IGNORECASE)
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


def fetch_arxiv_dates(arxiv_ids: list[str]) -> dict[str, str]:
    """First-submission dates from the arXiv API, keyed by arXiv id without version."""
    dates: dict[str, str] = {}
    for index, batch in enumerate(_chunked(arxiv_ids, ARXIV_BATCH)):
        if index:
            time.sleep(ARXIV_PAUSE_SECONDS)
        query = urllib.parse.urlencode({"id_list": ",".join(batch), "max_results": str(len(batch))})
        root = ET.fromstring(_http_text(f"{ARXIV_BASE}?{query}", retries=3, backoff=2.0))
        for entry in root.findall("atom:entry", ATOM):
            identifier = re.search(ARXIV_ID, entry.findtext("atom:id", "", ATOM))
            published = entry.findtext("atom:published", "", ATOM)[:10]
            if identifier and re.fullmatch(r"\d{4}-\d{2}-\d{2}", published):
                dates[identifier.group(1)] = published
    return dates


def fetch_openalex_dates(dois: list[str], client: OpenAlexClient | None = None) -> dict[str, str]:
    """Publication dates from OpenAlex, keyed by lowercase DOI."""
    client = client or OpenAlexClient()
    dates: dict[str, str] = {}
    for batch in _chunked(dois, OPENALEX_BATCH):
        url = client._build_url(
            "/works",
            {"filter": "doi:" + "|".join(batch), "select": "doi,publication_date", "per-page": str(len(batch))},
        )
        for work in _http_json(url, retries=3, backoff=2.0).get("results", []):
            doi = (work.get("doi") or "").lower().removeprefix("https://doi.org/")
            if doi and work.get("publication_date"):
                dates[doi] = work["publication_date"]
        time.sleep(0.2)
    return dates


def load_cache(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("dates", {})


def update_cache(workspace=DEFAULT_WORKSPACE, refresh: bool = False) -> dict:
    """Look up missing dates and rewrite the cache. Returns a summary of the run."""
    path = workspace.publication_dates
    cache = load_cache(path)
    papers = collect_papers(workspace.report_md, workspace.scout_log)

    wanted: dict[str, dict[str, list[str]]] = {"arxiv": {}, "doi": {}}
    without_identifier = 0
    for paper in papers:
        key = lookup_key(paper.paper_id, paper.url)
        if key is None:
            without_identifier += 1
        elif refresh or paper.paper_id not in cache:
            wanted[key[0]].setdefault(key[1], []).append(paper.paper_id)

    errors = []
    found = 0
    for source, label, fetch in (
        ("arxiv", "arxiv", fetch_arxiv_dates),
        ("doi", "openalex", fetch_openalex_dates),
    ):
        if not wanted[source]:
            continue
        try:
            dates = fetch(sorted(wanted[source]))
        except Exception as exc:  # a provider outage must not stop publishing
            errors.append(f"{label} lookup failed: {type(exc).__name__}: {exc}")
            continue
        for identifier, published in dates.items():
            for paper_id in wanted[source].get(identifier, []):
                cache[paper_id] = {"date": published, "source": label}
                found += 1

    known_ids = {paper.paper_id for paper in papers}
    cache = {paper_id: entry for paper_id, entry in sorted(cache.items()) if paper_id in known_ids}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"updated": datetime.now(timezone.utc).date().isoformat(), "dates": cache}, indent=1) + "\n",
        encoding="utf-8",
    )
    requested = sum(len(ids) for group in wanted.values() for ids in group.values())
    return {
        "papers": len(papers),
        "dated": len(cache),
        "requested": requested,
        "found": found,
        "without_identifier": without_identifier,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and cache paper publication dates")
    parser.add_argument("--refresh", action="store_true", help="Look up every paper again")
    args = parser.parse_args()
    summary = update_cache(refresh=args.refresh)
    print(
        f"[publication-dates] {summary['dated']} of {summary['papers']} papers dated "
        f"({summary['found']} of {summary['requested']} new lookups found; "
        f"{summary['without_identifier']} have no arXiv id or DOI)"
    )
    for error in summary["errors"]:
        print(f"::warning::{error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
