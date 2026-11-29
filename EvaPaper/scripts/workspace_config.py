#!/usr/bin/env python3
"""
Shared workspace paths for the site the engine is working on.

The site folder and the names of its deliverables come from ``site.json``
(see ``site_config.py``); the layout of the ``data`` folder is the same for
every site.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from site_config import SITE, SITE_ROOT

ROOT = SITE_ROOT
DATA_DIR = ROOT / "data"
MEMORY_DIR = ROOT / "memory"
_FILES = SITE["files"]
_REPORT = ROOT / _FILES["report"]


@dataclass(frozen=True)
class WorkspaceConfig:
    root: Path = ROOT
    report_md: Path = _REPORT
    report_docx: Path = _REPORT.with_suffix(".docx")
    report_pptx: Path = _REPORT.with_suffix(".pptx")
    scout_log: Path = ROOT / _FILES["scout_log"]
    corpus_index: Path = DATA_DIR / "paper_corpus.json"
    dashboard_data: Path = ROOT / _FILES["dashboard_data"]
    dashboard_html: Path = ROOT / _FILES["dashboard"]
    research_opportunities: Path = DATA_DIR / "research_opportunities.json"
    publication_dates: Path = DATA_DIR / "publication_dates.json"
    paper_abstracts: Path = DATA_DIR / "paper_abstracts.json"
    paper_classifications: Path = DATA_DIR / "paper_classifications.json"
    site_index: Path = DATA_DIR / "site_index.json"
    team_dir: Path = DATA_DIR / "agent_team"
    run_costs: Path = DATA_DIR / "run_costs.json"


DEFAULT_WORKSPACE = WorkspaceConfig()
