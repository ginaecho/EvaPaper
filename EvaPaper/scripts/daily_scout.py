#!/usr/bin/env python3
"""
Daily Paper Scout for EvaPaper.

Runs multiple research queries against OpenAlex (and optionally Semantic Scholar)
to discover new papers relevant to our research areas. Deduplicates against
previously seen papers, logs new findings, and optionally commits results.

Usage:
    python scripts/daily_scout.py
    python scripts/daily_scout.py --commit
    python scripts/daily_scout.py --commit --push
    python scripts/daily_scout.py --topics "custom topic 1" "custom topic 2"
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlparse

# Ensure scripts/ is on the path for sibling imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

from paper_graph import discover_from_query, discover_recent  # noqa: E402
from site_config import AXIS, SITE  # noqa: E402
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

# Default research topics to scout daily
DEFAULT_TOPICS = list(SITE["scout"]["queries"])

SCOUT_REPORT_DIR = DEFAULT_WORKSPACE.root / "data" / "daily_scouts"
SEEN_PAPERS_FILE = DEFAULT_WORKSPACE.root / "data" / "seen_papers.json"

# How many papers one run publishes, and how many of those places are kept for
# papers from the last few weeks. Without reserved places a new paper, which
# has no citations yet, never outranks the established ones.
DAILY_LIMIT = 30
FRESH_SLOTS = 10
FRESH_DAYS = 45


def _title_key(title: str) -> str:
    import re
    return " ".join(re.sub(r"\s*\(arXiv:[^)]+\)", "", title).lower().split())


def known_titles() -> set:
    """Titles already in the scout log, so a paper is not published twice when
    two indexes list it under different addresses."""
    import re
    log = DEFAULT_WORKSPACE.scout_log
    if not log.exists():
        return set()
    return {
        _title_key(title)
        for title in re.findall(r"^\d+\.\s+\*\*(.+?)\*\*", log.read_text(encoding="utf-8"), re.MULTILINE)
    }


def load_seen_papers() -> set:
    """Load previously seen paper IDs."""
    if SEEN_PAPERS_FILE.exists():
        data = json.loads(SEEN_PAPERS_FILE.read_text(encoding="utf-8"))
        return set(data.get("seen_ids", []))
    return set()


def save_seen_papers(seen: set):
    """Save seen paper IDs."""
    SEEN_PAPERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEEN_PAPERS_FILE.write_text(
        json.dumps({"seen_ids": sorted(seen), "last_updated": datetime.now().isoformat()}, indent=2),
        encoding="utf-8",
    )


def run_daily_scout(
    topics: list[str] | None = None,
    from_year: int = 2025,
    seed_limit: int = 5,
    neighbors_per_seed: int = 10,
    include_semantic_scholar: bool = True,
) -> dict:
    """Run discovery across all topics and return deduplicated new findings."""
    topics = topics or DEFAULT_TOPICS
    seen = load_seen_papers()
    all_candidates = []
    all_seeds = []
    errors = []
    fresh_by_topic = []
    known = known_titles()

    print(f"[scout] Daily Scout - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"[scout] Scouting {len(topics)} topics (from_year={from_year}, semantic_scholar={include_semantic_scholar})")
    print("-" * 60)

    for i, topic in enumerate(topics, 1):
        print(f"\n[{i}/{len(topics)}] >> {topic}")
        try:
            result = discover_from_query(
                query=topic,
                seed_limit=seed_limit,
                neighbors_per_seed=neighbors_per_seed,
                from_year=from_year,
                include_semantic_scholar=include_semantic_scholar,
            )
            seeds = result.get("seeds", [])
            candidates = result.get("candidates", [])
            all_seeds.extend(seeds)

            # Filter to new papers only
            new_for_topic = []
            for c in candidates:
                paper_id = c.get("openalex_id") or c.get("url") or c.get("title", "")
                if paper_id not in seen:
                    new_for_topic.append(c)
                    seen.add(paper_id)

            all_candidates.extend(new_for_topic)
            print(f"   Seeds: {len(seeds)} | Candidates: {len(candidates)} | New: {len(new_for_topic)}")

            for pe in result.get("provider_errors", []):
                errors.append(f"{topic}: {pe}")

        except Exception as e:
            err_msg = f"{topic}: {type(e).__name__}: {e}"
            errors.append(err_msg)
            print(f"   WARNING: {e}")

        # Newest papers on the topic, which the citation search above cannot reach.
        try:
            recent = discover_recent(topic, days=FRESH_DAYS)
            fresh = [
                c for c in recent.get("candidates", [])
                if (c.get("url") or c.get("title", "")) not in seen
                and _title_key(c.get("title", "")) not in known
                and _is_relevant_paper(c)
            ]
            fresh_by_topic.append(fresh)
            print(f"   Recent ({FRESH_DAYS} days): {len(recent.get('candidates', []))} | New and relevant: {len(fresh)}")
            for pe in recent.get("provider_errors", []):
                errors.append(f"{topic}: {pe}")
        except Exception as e:
            errors.append(f"{topic}: recent search {type(e).__name__}: {e}")
            print(f"   WARNING: recent search failed: {e}")

    # Deduplicate across topics by title similarity
    unique_candidates = _deduplicate_by_title(
        [c for c in all_candidates if _title_key(c.get("title", "")) not in known]
    )

    # Sort by score descending
    unique_candidates.sort(key=lambda x: x.get("score", 0), reverse=True)

    # Take the newest papers topic by topic in turn, so one topic cannot use
    # every reserved place, then fill the rest of the run by score.
    fresh_picks = []
    for position in range(max((len(fresh) for fresh in fresh_by_topic), default=0)):
        for fresh in fresh_by_topic:
            if position < len(fresh):
                fresh_picks.append(fresh[position])
    fresh_picks = _deduplicate_by_title(fresh_picks)[:FRESH_SLOTS]
    top_papers = _deduplicate_by_title([*fresh_picks, *unique_candidates])[:DAILY_LIMIT]

    report = {
        "date": datetime.now().isoformat(),
        "topics_searched": len(topics),
        "total_seeds": len(all_seeds),
        "total_candidates_raw": len(all_candidates),
        "total_candidates_unique": len(unique_candidates),
        "errors": errors,
        "fresh_papers": len(fresh_picks),
        "top_papers": top_papers,
    }

    return report


def _deduplicate_by_title(candidates: list[dict]) -> list[dict]:
    """Remove duplicates by normalized title."""
    seen_titles = set()
    unique = []
    for c in candidates:
        title_norm = c.get("title", "").lower().strip()
        if title_norm and title_norm not in seen_titles:
            seen_titles.add(title_norm)
            unique.append(c)
    return unique


def save_report(report: dict):
    """Save daily scout report to data/daily_scouts/."""
    SCOUT_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    report_file = SCOUT_REPORT_DIR / f"scout_{date_str}.json"
    report_file.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\n[save] Report saved: {report_file.relative_to(DEFAULT_WORKSPACE.root)}")

    # Also write a human-readable markdown summary
    md_file = SCOUT_REPORT_DIR / f"scout_{date_str}.md"
    lines = [
        f"# Daily Scout Report - {date_str}",
        "",
        f"- **Topics searched:** {report['topics_searched']}",
        f"- **Seeds found:** {report['total_seeds']}",
        f"- **New unique papers:** {report['total_candidates_unique']}",
        "",
    ]

    if report["errors"]:
        lines.append("## Errors")
        for err in report["errors"]:
            lines.append(f"- {err}")
        lines.append("")

    lines.append("## Top New Papers")
    lines.append("")
    lines.append("| # | Title | Year | Score | Citations | Source |")
    lines.append("|---|-------|------|-------|-----------|--------|")

    for i, paper in enumerate(report["top_papers"][:30], 1):
        title = paper.get("title", "Unknown")[:80]
        year = paper.get("year", "?")
        score = f"{paper.get('score', 0):.2f}"
        cites = paper.get("citation_count", 0)
        url = paper.get("url", "")
        via = paper.get("via", "")
        lines.append(f"| {i} | [{title}]({url}) | {year} | {score} | {cites} | {via} |")

    lines.append("")
    lines.append("---")
    lines.append(f"*Generated by EvaPaper Daily Scout at {datetime.now().strftime('%H:%M')}*")

    md_file.write_text("\n".join(lines), encoding="utf-8")
    print(f"[save] Markdown summary: {md_file.relative_to(DEFAULT_WORKSPACE.root)}")


# ---------------------------------------------------------------------------
# INTEGRATION: Update all deliverables when new papers are found
# ---------------------------------------------------------------------------

# Relevance filter: only papers matching these terms get integrated into reports
_RELEVANCE_TERMS = set(SITE["scout"]["relevance_terms"])

# Irrelevant domains to reject
_IRRELEVANT_TERMS = set(SITE["scout"]["irrelevant_terms"])
_MIN_RELEVANCE_HITS = SITE["scout"]["min_relevance_hits"]
# Terms that name the site's own subject. When a site lists any, a paper must
# contain at least one. The relevance terms alone are broad ("llm", "agent"),
# so without this any language-model paper a seed cites would pass.
_REQUIRED_TERMS = set(SITE["scout"]["required_terms"])


def _is_relevant_paper(paper: dict) -> bool:
    """Filter out papers that do not match the site's relevance terms."""
    url = urlparse(paper.get("url") or "")
    if url.scheme not in {"http", "https"} or not url.hostname:
        return False
    text = f"{paper.get('title', '')} {paper.get('abstract', '')}".lower()
    topics = " ".join(paper.get("topics", [])).lower()
    full_text = f"{text} {topics}"

    # Reject if clearly irrelevant domain
    if any(t in full_text for t in _IRRELEVANT_TERMS):
        return False

    if _REQUIRED_TERMS and not any(t in full_text for t in _REQUIRED_TERMS):
        return False

    # Accept if matches relevance terms
    relevance_hits = sum(1 for t in _RELEVANCE_TERMS if t in full_text)
    return relevance_hits >= _MIN_RELEVANCE_HITS


# Provisional keyword guess along the site's second axis (governance layers on
# the original site). Each axis value lists its own keywords in site.json.
_AXIS_VALUES = AXIS["values"] if AXIS else []
_AXIS_ITEM = AXIS["item"] if AXIS else "Level"
_AXIS_NAMES = [f"{_AXIS_ITEM} {index} ({value['tag']})" for index, value in enumerate(_AXIS_VALUES)]
UNASSIGNED_LAYER = f"{_AXIS_ITEM} unassigned"


def _infer_layer(paper: dict) -> str:
    """Provisional keyword guess at where a paper sits on the second axis.

    The dashboard replaces this with the LLM classification once
    ``classify_papers.py`` has seen the paper. A paper matching no keyword is
    left unassigned instead of defaulting to the first value.
    """
    text = f"{paper.get('title', '')} {paper.get('abstract', '')}".lower()
    hits = [sum(term in text for term in value["keywords"]) for value in _AXIS_VALUES]
    if not any(hits):
        return UNASSIGNED_LAYER
    return _AXIS_NAMES[hits.index(max(hits))]


def _layer_class(layer: str) -> str:
    import re
    match = re.match(rf"{re.escape(_AXIS_ITEM)} (\d)", layer)
    return f"layer{match.group(1)}" if match else "layer-unassigned"


def _site_file(key: str):
    """Path of an optional deliverable named in site.json, or None."""
    name = SITE["files"].get(key)
    return DEFAULT_WORKSPACE.root / name if name else None


def _extract_arxiv_id(paper: dict) -> str:
    """Try to extract arXiv ID from paper data. Only returns valid arXiv IDs."""
    import re
    for field in ("url", "openalex_id", "paper_id"):
        val = str(paper.get(field, ""))
        # Only match arXiv IDs in arXiv URLs or explicit arXiv references
        # Valid arXiv IDs: YYMM.NNNNN where YY >= 07 (arXiv started numbering this way in 2007)
        parsed = urlparse(val)
        if parsed.scheme in {"http", "https"} and parsed.hostname in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
            m = re.search(r"/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$", parsed.path)
            if m:
                return m.group(1)
    return ""


def _unique_heading(heading: str, content: str) -> str:
    base = heading
    run = 2
    while heading in content:
        heading = f"{base} (run {run})"
        run += 1
    return heading


def integrate_into_scout_log(papers: list[dict]):
    """Append new papers to the scout log markdown."""
    scout_log = DEFAULT_WORKSPACE.scout_log
    if not scout_log.exists():
        scout_log.parent.mkdir(parents=True, exist_ok=True)
        scout_log.write_text("# Agent Governance Scout Log\n\n", encoding="utf-8")

    date_str = datetime.now().strftime("%Y-%m-%d")
    date_token = datetime.now().strftime("%Y%m%d")

    section_lines = [
        "",
        f"## {date_str} Daily Scout Run",
        f"Status: **NEW FINDINGS FOUND** ({len(papers)} papers)",
        "",
        f"### New Papers (Found: {date_token})",
    ]

    for i, paper in enumerate(papers, 1):
        title = paper.get("title", "Unknown")
        arxiv_id = _extract_arxiv_id(paper)
        year = paper.get("year", "n.d.")
        layer = _infer_layer(paper)
        url = paper.get("url", "")
        score = paper.get("score", 0)
        cites = paper.get("citation_count", 0)

        # Format must match paper_corpus.py parser: N. **Title** (arXiv:ID) — body URL: ... — **Layer**
        arxiv_part = f" (arXiv:{arxiv_id})" if arxiv_id else ""
        section_lines.append(
            f"{i}. **{title}**{arxiv_part} — "
            f"{year}. Score={score:.2f}, Citations={cites}. "
            f"URL: {url} — **{layer}**"
        )

    section_lines.append("")

    content = scout_log.read_text(encoding="utf-8")
    import re
    first_run = re.search(r"^## ", content, re.MULTILINE)
    pos = first_run.start() if first_run else len(content)
    content = content[:pos] + "\n".join(section_lines) + "\n" + content[pos:]
    scout_log.write_text(content, encoding="utf-8")
    print(f"[integrate] Scout log updated with {len(papers)} papers")


def integrate_into_main_report(papers: list[dict]):
    """Append new papers to AI_Agent_Governance_Three_Layer_Stack_and_Papers.md."""
    import re as _re
    report_md = DEFAULT_WORKSPACE.report_md
    if not report_md.exists():
        raise FileNotFoundError(report_md)

    now = datetime.now()
    date_str = now.strftime("%B %d, %Y")  # e.g. "July 7, 2026"
    content = report_md.read_text(encoding="utf-8")

    # Build the new scout section
    heading = _unique_heading(f"### {date_str} scout addendum: {len(papers)} newly surfaced papers", content)
    section_lines = [
        "",
        heading,
        "",
    ]

    for i, paper in enumerate(papers, 1):
        title = paper.get("title", "Unknown")
        arxiv_id = _extract_arxiv_id(paper)
        year = paper.get("year", "n.d.")
        layer = _infer_layer(paper)
        url = paper.get("url", "")
        cites = paper.get("citation_count", 0)

        # Build paper entry with proper hyperlink
        if arxiv_id:
            ref = f" ([arXiv:{arxiv_id}](https://arxiv.org/abs/{arxiv_id}))"
        elif url:
            ref = f" — [DOI]({url})" if "doi.org" in url else f" — [Link]({url})"
        else:
            ref = ""

        section_lines.append(f"{i}. **{title}** ({year}){ref}")
        section_lines.append(f"   - {cites} citations | {layer}")
        section_lines.append("")

    # Add a TOC entry at the top (find "#### Scout History" and insert after it)
    anchor = _re.sub(r"[^a-z0-9\s-]", "", heading.lstrip("# ").lower())
    anchor = _re.sub(r"\s+", "-", anchor.strip())
    toc_entry = f"- [**{date_str}** — {len(papers)} newly surfaced papers](#{anchor})"

    # Insert TOC entry after "#### Scout History (newest first)" line
    toc_marker = "#### Scout History (newest first)"
    toc_idx = content.find(toc_marker)
    if toc_idx > 0:
        # Find the blank line after the heading
        insert_pos = content.index("\n", toc_idx) + 1
        # Skip blank line
        if content[insert_pos] == "\n":
            insert_pos += 1
        content = content[:insert_pos] + toc_entry + "\n" + content[insert_pos:]

    # Insert the section after the TOC block (before the first ### scout heading)
    first_scout = _re.search(r"\n### .*(scout addendum|findings update)", content)
    if first_scout:
        pos = first_scout.start()
        content = content[:pos] + "\n".join(section_lines) + content[pos:]
    else:
        # Fallback: append at end
        content = content.rstrip() + "\n" + "\n".join(section_lines) + "\n"

    report_md.write_text(content, encoding="utf-8")
    print(f"[integrate] Main report MD updated")


def integrate_into_three_questions(papers: list[dict]):
    """Append new papers to Agent_Governance_Three_Questions_Synthesis.md."""
    three_q = _site_file("synthesis")
    if not three_q.exists():
        raise FileNotFoundError(three_q)

    now = datetime.now()
    date_str = now.strftime("%B %d, %Y")
    content = three_q.read_text(encoding="utf-8")

    # Group papers by layer
    by_layer = {**{name: [] for name in _AXIS_NAMES}, UNASSIGNED_LAYER: []}
    for paper in papers:
        layer = _infer_layer(paper)
        by_layer[layer].append(paper)

    heading = _unique_heading(f"## {date_str} Scout Update", content)
    section_lines = [
        "",
        "---",
        "",
        heading,
        "",
        f"New papers discovered: **{len(papers)}** across governance layers.",
        "",
    ]

    for layer, layer_papers in by_layer.items():
        if not layer_papers:
            continue
        section_lines.append(f"### {layer} ({len(layer_papers)} papers)")
        section_lines.append("")
        for p in layer_papers:
            title = p.get("title", "Unknown")
            arxiv_id = _extract_arxiv_id(p)
            year = p.get("year", "n.d.")
            url = p.get("url", "")
            if arxiv_id:
                ref = f" — [arXiv:{arxiv_id}](https://arxiv.org/abs/{arxiv_id})"
            elif url:
                label = "DOI" if "doi.org" in url else "Link"
                ref = f" — [{label}]({url})"
            else:
                ref = ""
            section_lines.append(f"- **{title}** ({year}){ref}")
        section_lines.append("")

    # Add TOC entry if TOC exists
    import re as _re
    anchor = _re.sub(r"[^a-z0-9\s-]", "", heading.lstrip("# ").lower())
    anchor = _re.sub(r"\s+", "-", anchor.strip())
    toc_marker = "#### Table of Contents"
    toc_idx = content.find(toc_marker)
    if toc_idx < 0:
        raise ValueError("Three Questions Synthesis is missing its Table of Contents")
    toc_start = content.index("\n", toc_idx) + 1
    while content[toc_start:toc_start + 1] == "\n":
        toc_start += 1
    toc_entry = f"- [**{date_str}** — Scout Update: {len(papers)} papers](#{anchor})\n"
    content = content[:toc_start] + toc_entry + content[toc_start:]

    section_lines.append(
        "*These papers were auto-discovered by the daily scout and classified by keyword-based layer inference. "
        "Manual review recommended for governance question mapping.*"
    )
    section_lines.append("")

    first_section = _re.search(r"^## ", content, _re.MULTILINE)
    if not first_section:
        raise ValueError("Three Questions Synthesis has no section after its Table of Contents")
    pos = first_section.start()
    content = content[:pos] + "\n".join(section_lines) + "\n" + content[pos:]
    three_q.write_text(content, encoding="utf-8")
    print(f"[integrate] Three Questions Synthesis MD updated")


def integrate_into_research_html(papers: list[dict]):
    """Add new paper entries to ai-agent-governance-research.html."""
    import re
    html_path = _site_file("research_html")
    if not html_path.exists():
        raise FileNotFoundError(html_path)

    content = html_path.read_text(encoding="utf-8")

    # Build paper card entries to inject into the HTML
    date_str = datetime.now().strftime("%Y-%m-%d")
    new_entries = []
    for paper in papers:
        title = escape(paper.get("title", "Unknown"))
        arxiv_id = _extract_arxiv_id(paper)
        year = escape(str(paper.get("year", "n.d.")))
        layer = _infer_layer(paper)
        url = escape(paper.get("url", ""), quote=True)
        cites = paper.get("citation_count", 0)
        layer_class = _layer_class(layer)

        # Determine best link: arXiv > DOI > other URL
        if arxiv_id:
            link_html = f'          <a href="https://arxiv.org/abs/{arxiv_id}" target="_blank" rel="noopener">arXiv:{arxiv_id}</a>\n'
        elif url:
            # Extract a readable label from the URL
            if "doi.org" in url:
                link_label = "DOI"
            else:
                link_label = "Paper"
            link_html = f'          <a href="{url}" target="_blank" rel="noopener">{link_label}</a>\n'
        else:
            link_html = ''

        entry = (
            f'        <!-- Scout {date_str} -->\n'
            f'        <div class="paper-card {layer_class}" data-year="{year}" data-layer="{layer_class}">\n'
            f'          <h3>{title}</h3>\n'
            f'          <div class="paper-meta">\n'
            f'            <span class="year">{year}</span>\n'
            f'            <span class="layer-badge">{layer}</span>\n'
            f'            <span class="citations">{cites} citations</span>\n'
            f'          </div>\n'
            f'{link_html}'
            f'        </div>\n'
        )
        new_entries.append(entry)

    if not new_entries:
        return

    insertion_block = "\n".join(new_entries)

    gallery = re.search(r'<div\b[^>]*class="papers-scroll"[^>]*>', content)
    if not gallery:
        raise ValueError("Research HTML is missing its papers-scroll gallery")
    pos = gallery.end()
    content = content[:pos] + "\n" + insertion_block + content[pos:]
    html_path.write_text(content, encoding="utf-8")
    print(f"[integrate] Research HTML updated with {len(new_entries)} paper cards")


def regenerate_dashboard():
    """Regenerate governance-dashboard.html from the updated report and scout log."""
    from governance_dashboard import write_dashboard
    data = write_dashboard(DEFAULT_WORKSPACE.report_md, DEFAULT_WORKSPACE.scout_log)
    print(
        f"[integrate] Dashboard regenerated: {data['paper_count']} papers, "
        f"{data['scout_run_count']} scout runs"
    )


def rebuild_corpus_index():
    """Rebuild the paper corpus index so question_map picks up new papers."""
    from paper_corpus import build_index
    records = build_index()
    print(f"[integrate] Corpus index rebuilt: {len(records)} papers indexed")


def integrate_all(papers: list[dict]):
    """
    Full integration pipeline: update ALL deliverables when new papers are found.

    Filters papers for relevance first — only AI agent governance/evaluation
    papers get integrated into reports. Irrelevant papers (medical, biology, etc.)
    are kept in the daily scout JSON but NOT pushed to curated deliverables.

    Updates:
      1. Scout log (memory/agent_governance_scout_log.md)
      2. Main report (AI_Agent_Governance_Three_Layer_Stack_and_Papers.md)
      3. Three Questions Synthesis (Agent_Governance_Three_Questions_Synthesis.md)
      4. Research HTML (ai-agent-governance-research.html)
      5. Governance Dashboard HTML (governance-dashboard.html) - regenerated
      6. Paper corpus index (data/paper_corpus.json) - rebuilt
    """
    if not papers:
        print("[integrate] No new papers to integrate.")
        return

    # FILTER: Only integrate relevant papers into curated reports
    relevant = [p for p in papers if _is_relevant_paper(p)]
    rejected = len(papers) - len(relevant)

    print(f"\n{'='*60}")
    print(f"INTEGRATING PAPERS INTO ALL DELIVERABLES")
    print(f"{'='*60}")
    print(f"  Total candidates: {len(papers)}")
    print(f"  Relevant (passing filter): {len(relevant)}")
    print(f"  Rejected (irrelevant domain): {rejected}")

    if not relevant:
        print("[integrate] No relevant papers passed the filter. Skipping integration.")
        return

    extras = [path for path in (_site_file("synthesis"), _site_file("research_html")) if path]
    for path in (DEFAULT_WORKSPACE.report_md, *extras):
        if not path.is_file():
            raise FileNotFoundError(path)

    integrate_into_scout_log(relevant)
    integrate_into_main_report(relevant)
    if _site_file("synthesis"):
        integrate_into_three_questions(relevant)
    if _site_file("research_html"):
        integrate_into_research_html(relevant)
    regenerate_dashboard()
    rebuild_corpus_index()

    print(f"\n[integrate] All deliverables updated with {len(relevant)} relevant papers.")


def main():
    parser = argparse.ArgumentParser(description="EvaPaper Daily Paper Scout")
    parser.add_argument("--topics", nargs="+", help="Override default topics")
    parser.add_argument("--from-year", type=int, default=2025, help="Minimum publication year")
    parser.add_argument("--seed-limit", type=int, default=5, help="Seeds per topic")
    parser.add_argument("--neighbors-per-seed", type=int, default=10, help="Neighbors per seed")
    parser.add_argument("--no-s2", action="store_true", help="Disable Semantic Scholar (enabled by default)")
    parser.add_argument("--deep", action="store_true", help="Run deep research pass on top papers (Scout-inspired)")
    parser.add_argument("--deep-top-k", type=int, default=15, help="How many papers to deep-research")
    parser.add_argument("--commit", action="store_true", help="Git commit results")
    parser.add_argument("--push", action="store_true", help="Git push after commit")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args()

    report = run_daily_scout(
        topics=args.topics,
        from_year=args.from_year,
        seed_limit=args.seed_limit,
        neighbors_per_seed=args.neighbors_per_seed,
        include_semantic_scholar=not args.no_s2,
    )

    save_report(report)

    if report["errors"] and not (report["total_seeds"] or report["top_papers"]):
        raise RuntimeError("All discovery providers failed; see the daily scout report")

    # If new papers found, integrate into ALL deliverables (MDs + HTMLs + dashboard)
    if report["top_papers"]:
        integrate_all(report["top_papers"])

    seen = load_seen_papers()
    seen.update(p.get("openalex_id") or p.get("url") or p["title"] for p in report["top_papers"])
    save_seen_papers(seen)

    # Optional: Deep research pass (Scout-inspired multi-agent pattern)
    if args.deep and report["top_papers"]:
        try:
            from deep_research_pass import run_deep_research
            top_papers = report["top_papers"][:args.deep_top_k]
            run_deep_research(top_papers, topic="daily scout deep dive")
        except Exception as e:
            print(f"[deep-research] WARNING: Deep research pass failed: {e}")

    # Print summary
    print("\n" + "=" * 60)
    print("DAILY SCOUT SUMMARY")
    print("=" * 60)
    print(f"Topics: {report['topics_searched']}")
    print(f"Seeds: {report['total_seeds']}")
    print(f"New unique papers: {report['total_candidates_unique']}")

    if report["top_papers"]:
        print(f"\nTop 5 new papers:")
        for i, paper in enumerate(report["top_papers"][:5], 1):
            title = paper.get("title", "Unknown")
            year = paper.get("year", "?")
            score = paper.get("score", 0)
            print(f"   {i}. {title} ({year}) [score={score:.2f}]")
            if paper.get("url"):
                print(f"      {paper['url']}")

    if report["errors"]:
        print(f"\nWARNING: {len(report['errors'])} error(s) during scouting")

    if args.json:
        print("\n" + json.dumps(report, indent=2))

    if args.commit:
        import subprocess, os
        os.chdir(DEFAULT_WORKSPACE.root)
        # Stage ALL deliverables that may have been updated
        files_to_add = [
            "data/daily_scouts/", "data/seen_papers.json", "data/paper_corpus.json",
            *[name for name in SITE["files"].values() if name],
        ]
        for f in files_to_add:
            p = DEFAULT_WORKSPACE.root / f
            if p.exists() or p.is_dir():
                subprocess.run(["git", "add", f], capture_output=True, cwd=str(DEFAULT_WORKSPACE.root))

        date_str = datetime.now().strftime("%Y-%m-%d")
        n_papers = report['total_candidates_unique']
        result = subprocess.run(
            ["git", "commit", "-m",
             f"feat: daily scout {date_str} - {n_papers} new papers integrated\n\n"
             f"Updated: scout log, main report MD, three questions MD,\n"
             f"research HTML, governance dashboard HTML, corpus index."],
            capture_output=True, text=True, cwd=str(DEFAULT_WORKSPACE.root),
        )
        if "nothing to commit" not in (result.stdout + result.stderr):
            print("Committed all updated deliverables")
            if args.push:
                subprocess.run(["git", "push"], capture_output=True, cwd=str(DEFAULT_WORKSPACE.root))
                print("Pushed to remote")
        else:
            print("Nothing new to commit")

    return 0


if __name__ == "__main__":
    sys.exit(main())
