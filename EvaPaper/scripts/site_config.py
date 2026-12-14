#!/usr/bin/env python3
"""Load the configuration of the research site the engine is working on.

Everything that makes a site about one research area lives in ``site.json`` in
the site's folder: its name, scope, topics, optional second axis (for example
governance layers), scout queries and LLM provider. The engine scripts in this
folder are shared by every site.

The site is chosen with the ``EVAPAPER_SITE`` environment variable: a path, or
the name of a folder under ``sites/``. Without it the engine works on the
original site, whose files sit next to the engine.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_ROOT.parent
SITES_DIR = Path(os.environ.get("EVAPAPER_SITES_DIR") or REPO_ROOT / "sites").resolve()
ENV_VAR = "EVAPAPER_SITE"

# Colours given to topics in order when a site does not choose its own.
PALETTE = (
    "#e4572e", "#1d6f75", "#f3a712", "#963484", "#4267ac", "#5b8e3e", "#636363",
    "#b5446e", "#2a9d8f", "#8d6a9f", "#c2703d", "#3d5a80",
)
DEFAULT_FILES = {
    "report": "report.md",
    "scout_log": "memory/scout_log.md",
    "dashboard": "dashboard.html",
    "dashboard_data": "data/dashboard.json",
    "synthesis": None,
    "research_html": None,
}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def resolve_root(value: str | None = None) -> Path:
    value = value if value is not None else os.environ.get(ENV_VAR, "")
    if not value:
        return ENGINE_ROOT
    path = Path(value)
    if not path.is_absolute():
        named = SITES_DIR / value
        path = named if named.is_dir() else REPO_ROOT / value
    return path.resolve()


def validate(site: dict) -> None:
    """Raise ValueError when a site config cannot drive the engine."""
    def need(condition: bool, message: str) -> None:
        if not condition:
            raise ValueError(f"site.json: {message}")

    need(isinstance(site.get("slug"), str) and SLUG.fullmatch(site["slug"]) is not None,
         "slug must be lowercase letters, digits and hyphens")
    for key in ("name", "headline", "scope"):
        need(isinstance(site.get(key), str) and site[key].strip(), f"{key} is required")
    topics = site.get("topics")
    need(isinstance(topics, list) and 2 <= len(topics) <= 12, "between 2 and 12 topics are required")
    ids = [topic.get("id") for topic in topics]
    need(len(set(ids)) == len(ids), "topic ids must be unique")
    for topic in topics:
        need(isinstance(topic.get("id"), str) and re.fullmatch(r"[a-z][a-z0-9_]*", topic["id"]) is not None,
             f"topic id {topic.get('id')!r} must be lowercase letters, digits and underscores")
        need(topic["id"] not in ("unclassified", "out_of_scope"), f"topic id {topic['id']!r} is reserved")
        need(isinstance(topic.get("label"), str) and topic["label"].strip(), f"topic {topic['id']} needs a label")
        need(isinstance(topic.get("definition"), str) and topic["definition"].strip(),
             f"topic {topic['id']} needs a definition")
    axis = site.get("axis")
    if axis is not None:
        need(isinstance(axis.get("name"), str) and axis["name"].strip(), "axis.name is required")
        values = axis.get("values")
        need(isinstance(values, list) and 2 <= len(values) <= 8, "axis needs between 2 and 8 values")
        for value in values:
            need(isinstance(value.get("label"), str) and value["label"].strip(), "every axis value needs a label")
    queries = site.get("scout", {}).get("queries")
    need(isinstance(queries, list) and 1 <= len(queries) <= 20 and all(isinstance(q, str) and q.strip() for q in queries),
         "scout.queries needs between 1 and 20 search queries")


def normalise(site: dict) -> dict:
    """Fill optional fields so the engine can read every key without checks."""
    site = json.loads(json.dumps(site))
    site.setdefault("tagline", "")
    site.setdefault("browser_title", f"{site['name']} research signal".upper())
    site.setdefault("wiki_title", f"{site['name']} research overview")
    site.setdefault("wiki_intro", f"{site['name']} compiles research on {site['scope']} into maintained pages.")
    site.setdefault("scope_in", f"A paper is in scope when it is about {site['scope']}.")
    site.setdefault("scope_out", "A paper is out of scope when it has no specific bearing on that subject.")
    for index, topic in enumerate(site["topics"]):
        topic.setdefault("color", PALETTE[index % len(PALETTE)])
        topic.setdefault("keywords", [])
    site.setdefault("topic_overrides", {})
    site.setdefault("axis", None)
    if site["axis"]:
        site["axis"].setdefault("item", "Level")
        for value in site["axis"]["values"]:
            value.setdefault("title", value["label"])
            value.setdefault("tag", value["label"])
            value.setdefault("definition", "")
            value.setdefault("keywords", [])
    scout = site.setdefault("scout", {})
    scout.setdefault("relevance_terms", [])
    scout.setdefault("irrelevant_terms", [])
    scout.setdefault("required_terms", [])
    scout.setdefault("min_relevance_hits", 2 if scout["relevance_terms"] else 0)
    llm = site.setdefault("llm", {})
    llm.setdefault("provider", "claude-cli")
    llm.setdefault("model", "")
    site["files"] = {**DEFAULT_FILES, **site.get("files", {})}
    site.setdefault("publish", {})
    return site


def load_site(root: Path) -> dict:
    path = root / "site.json"
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found; create a site with `python app.py`")
    site = json.loads(path.read_text(encoding="utf-8"))
    validate(site)
    return normalise(site)


SITE_ROOT = resolve_root()
SITE = load_site(SITE_ROOT)
AXIS = SITE["axis"]
AXIS_SIZE = len(AXIS["values"]) if AXIS else 0
