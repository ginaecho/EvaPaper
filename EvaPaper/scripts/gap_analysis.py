#!/usr/bin/env python3
"""Regenerate the gap and opportunity analysis with Claude after a scout run.

The dashboard marks ``data/research_opportunities.json`` as stale whenever the
corpus changes. This script asks Claude (through the Claude Code CLI, which
authenticates with a Claude subscription via ``CLAUDE_CODE_OAUTH_TOKEN``) to
review the current corpus and writes a new analysis whose snapshot matches it.

The model writes only the summary and the opportunities. Provenance fields
(date, model, counts, fingerprint) are filled in here from the corpus itself,
and the result must pass the schema validator and a grounding check before the
existing file is replaced.

Usage:
    python scripts/gap_analysis.py            # refresh only when stale
    python scripts/gap_analysis.py --force    # refresh even when current
    python scripts/gap_analysis.py --dry-run  # print the prompt, call nothing
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SCRIPT_DIR.parent / "skills" / "analyze-research-gaps" / "scripts"))

import llm  # noqa: E402
from site_config import AXIS, SITE  # noqa: E402
from governance_dashboard import OUT_OF_SCOPE, build_dashboard_data, collect_papers  # noqa: E402
from validate_opportunities import CONFIDENCE, GAP_TYPES, TOPICS, validate  # noqa: E402
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

MODEL_LABEL = f"{llm.model_label()}, automated corpus review"
DASHBOARD_SOURCE = SITE["files"]["dashboard_data"]
LAYER_RULE = (
    "related_layers uses these integers: "
    + ", ".join(f"{index} {value['label'].lower()}" for index, value in enumerate(AXIS["values"])) + "."
    if AXIS else "related_layers is always an empty list; this corpus has no second axis."
)
SCHOLARLY_HOSTS = ("arxiv.org", "doi.org")

SYSTEM_PROMPT = f"""\
You are a careful research analyst reviewing a curated corpus on \
{SITE["scope"]}. You identify research gaps and opportunities that \
the corpus evidence supports, and you state plainly what that evidence cannot \
establish. You reason only from the corpus you are given: titles, stored \
summaries, abstracts where one is attached, topic and layer assignments, and \
counts. You have not read the \
papers' full text, so you never claim that a solution is absent from the \
field, only that it is thin or missing in this corpus."""

INSTRUCTIONS = """\
Review the corpus in <corpus> and produce a ranked gap and opportunity analysis.

The analysis is published on a public dashboard for researchers deciding what \
to work on next. A useful opportunity is specific enough to start an \
experiment from, is tied to named corpus entries, and says what would make it \
wrong.

What to produce:
- A summary of two or three sentences describing the overall pattern.
- Between 3 and 6 opportunities, ranked from 1 by priority.

How to rank. The site is about {site_scope}, and a reader expects the first \
opportunity to be the one that matters most to that subject as a whole.
- Rank first by reach: how much of the subject the gap affects. A gap that \
touches several topics, or the claims most entries rely on, outranks a gap \
inside one method family, however well documented.
- Then by strength of evidence, and only then by how concrete the experiment is.
- A topic with many entries supplies more evidence simply because it is large. \
Do not rank a gap higher for that reason; <corpus> gives the topic counts so \
you can allow for it.
- The opportunities together should cover the subject: at most two may share \
the same first entry in related_topics.
- A narrow gap can still be listed. Rank it below the broader ones and say in \
scope_relevance that it is narrow.

For each opportunity:
- title is one plain sentence a researcher from a neighbouring field can read. \
Name what is missing; keep model names, benchmark names and metric names for \
the scope field, and say there in a few words what each one is.
- scope_relevance is one or two plain sentences saying how the gap bears on \
{site_scope}: which part of the subject it affects and whether it is broad or \
narrow. Do not use a method or benchmark name without saying what it is.
- gap_type is one of: corpus_gap (thin in this corpus), field_gap (the corpus \
suggests the field lacks it), evidence_gap (claims exist without measurement), \
translation_gap (research exists but is not carried into practice).
- priority_score is an integer from 0 to 100 and decreases with rank.
- evidence has at least two items. Each observation states a concrete corpus \
fact (a count, a named entry, a topic or layer pattern). Each source is either \
the exact string "{dashboard_source}" for counts and patterns, or \
the exact url of a corpus entry, copied character for character.
- coverage_check.matched_titles lists the corpus entries most relevant to the \
opportunity. Copy each title exactly as it appears in the corpus, because the \
titles are checked against it. coverage_check.interpretation says what those \
matches do and do not establish.
- research_questions has at least two falsifiable questions.
- scout_queries has at least two search queries that would find work on this \
opportunity in a scholarly index.
- related_topics uses only these values: {topics}.
- {layer_rule}
- uncertainty names what could make the conclusion wrong, including that most \
entries were reviewed from abstracts or stored summaries only.

<previous_analysis> holds the last review. Use it for continuity: keep an \
opportunity if the current corpus still supports it, revise it where new \
entries change the picture, and drop it if the corpus now covers it. Rank \
the kept ones again by the rule above; their previous order does not carry \
over. Entries \
discovered on or after {latest_scout_hint} are the newest and deserve the \
closest look.

Topic and layer assignments come from an automated classifier and can be wrong; \
entries it judged out of scope are omitted from <corpus>. Treat counts as \
descriptions of this index, not of the field. Keep each prose field concise.
"""


def _output_schema() -> dict:
    text = {"type": "string"}
    text_list = {"type": "array", "items": text}
    opportunity = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "rank", "title", "gap_type", "priority_score", "confidence", "scope",
            "scope_relevance", "why_missing", "evidence", "llm_reasoning", "uncertainty",
            "coverage_check", "research_questions", "scout_queries",
            "related_topics", "related_layers",
        ],
        "properties": {
            "rank": {"type": "integer"},
            "title": text,
            "gap_type": {"type": "string", "enum": sorted(GAP_TYPES)},
            "priority_score": {"type": "integer"},
            "confidence": {"type": "string", "enum": sorted(CONFIDENCE)},
            "scope": text,
            "scope_relevance": text,
            "why_missing": text,
            "evidence": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["observation", "source"],
                    "properties": {"observation": text, "source": text},
                },
            },
            "llm_reasoning": text,
            "uncertainty": text,
            "coverage_check": {
                "type": "object",
                "additionalProperties": False,
                "required": ["query_terms", "matched_titles", "interpretation"],
                "properties": {
                    "query_terms": text_list,
                    "matched_titles": text_list,
                    "interpretation": text,
                },
            },
            "research_questions": text_list,
            "scout_queries": text_list,
            "related_topics": {"type": "array", "items": {"type": "string", "enum": sorted(TOPICS)}},
            "related_layers": {"type": "array", "items": {"type": "integer"}},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "opportunities"],
        "properties": {
            "summary": text,
            "opportunities": {"type": "array", "items": opportunity},
        },
    }


def load_abstracts(path: Path) -> dict[str, str]:
    """Abstracts fetched by ``paper_metadata.py``, keyed by paper id."""
    if not path.exists():
        return {}
    stored = json.loads(path.read_text(encoding="utf-8")).get("abstracts", {})
    return {paper_id: entry["text"] for paper_id, entry in stored.items() if entry.get("text")}


def corpus_payload(papers: list, data: dict, abstracts: dict[str, str] | None = None) -> dict:
    """The corpus view given to the model: every entry, nothing truncated."""
    abstracts = abstracts or {}
    return {
        "entry_count": len(papers),
        "latest_scout": data["analysis_freshness"]["latest_scout"],
        "topic_mix": data["topic_mix"],
        "layer_mix": data["layer_mix"],
        "scout_runs": [
            {key: run[key] for key in ("date", "new_papers", "cumulative", "leading_topic") if key in run}
            for run in data["runs"]
        ],
        "entries": [
            {
                "title": paper.title,
                "url": paper.url,
                "discovered": paper.discovered.isoformat(),
                "topic": paper.topic,
                "layers": list(paper.layers),
                "summary": paper.summary,
                "relevance": paper.relevance,
                **({"abstract": abstracts[paper.paper_id]} if paper.paper_id in abstracts else {}),
            }
            for paper in sorted(papers, key=lambda paper: (paper.discovered, paper.title), reverse=True)
            if paper.topic != OUT_OF_SCOPE
        ],
        "out_of_scope_entries_omitted": sum(1 for paper in papers if paper.topic == OUT_OF_SCOPE),
    }


def build_prompt(corpus: dict, previous: dict | None, feedback: str | None = None) -> str:
    previous_view = {
        key: (previous or {}).get(key) for key in ("generated_at", "summary", "opportunities")
    }
    parts = [
        f"<corpus>\n{json.dumps(corpus, ensure_ascii=False, indent=1)}\n</corpus>",
        f"<previous_analysis>\n{json.dumps(previous_view, ensure_ascii=False, indent=1)}\n</previous_analysis>",
        INSTRUCTIONS.format(
            topics=", ".join(sorted(TOPICS)), latest_scout_hint=corpus["latest_scout"], layer_rule=LAYER_RULE,
            dashboard_source=DASHBOARD_SOURCE, site_scope=SITE["scope"],
        ),
    ]
    if feedback:
        parts.append(
            "Your previous attempt was rejected by the publishing checks for this reason:\n"
            f"{feedback}\nProduce the full analysis again with that corrected."
        )
    return "\n\n".join(parts)


def call_llm(prompt: str) -> dict:
    """Ask the configured LLM for the analysis and return its structured output."""
    return llm.complete_json(prompt, _output_schema(), SYSTEM_PROMPT, label="gap-analysis")


def check_grounding(output: dict, papers: list) -> None:
    """Reject citations and titles that are not in the corpus."""
    urls = {paper.url for paper in papers if paper.url}
    titles = {paper.title.strip().lower() for paper in papers}
    problems = []
    for item in output.get("opportunities", []):
        rank = item.get("rank")
        for evidence in item.get("evidence", []):
            source = evidence.get("source")
            if source != DASHBOARD_SOURCE and source not in urls:
                problems.append(f"opportunity {rank}: evidence source {source!r} is not a corpus url")
        for title in item.get("coverage_check", {}).get("matched_titles", []):
            if title.strip().lower() not in titles:
                problems.append(f"opportunity {rank}: matched title {title!r} is not a corpus title")
    scores = [entry.get("priority_score", 0) for entry in output.get("opportunities", [])]
    if scores != sorted(scores, reverse=True):
        problems.append("priority_score must not increase with rank")
    if problems:
        raise ValueError("; ".join(dict.fromkeys(problems)))


def assemble(
    output: dict, papers: list, data: dict, source_record_count: int, today: str, abstract_count: int = 0,
) -> dict:
    """Combine the model's analysis with provenance computed from the corpus."""
    freshness = data["analysis_freshness"]
    scholarly = sum(1 for paper in papers if paper.url and any(host in paper.url for host in SCHOLARLY_HOSTS))
    in_scope = sum(1 for paper in papers if paper.topic != OUT_OF_SCOPE)
    return {
        "generated_at": today,
        "analysis_model": MODEL_LABEL,
        "corpus_snapshot": {
            "source_record_count": source_record_count,
            "academic_paper_count": scholarly,
            "scope_note": (
                f"Automated review of the {in_scope} in-scope entries among {len(papers)} deduplicated "
                f"dashboard entries through the {freshness['latest_scout']} scout ({len(papers) - in_scope} that "
                "the classifier judged out of scope were left out), using their titles, stored summaries, and topic and "
                f"layer assignments, plus abstracts for {abstract_count} entries. {scholarly} entries link to arXiv or a DOI; the rest are standards, "
                "products, and other sources. Topic and layer assignments come from an automated classifier and can be "
                "wrong. No full text was read and no person reviewed this analysis before "
                "publication, so it describes this corpus, not the absence of work in the field."
            ),
            "scout_run_count": data["scout_run_count"],
            "latest_scout": freshness["latest_scout"],
            "graph_nodes": len(papers),
            "graph_edges": len(data["association_graph"]["edges"]),
            "corpus_fingerprint": freshness["corpus_fingerprint"],
        },
        "summary": output["summary"],
        "opportunities": output["opportunities"],
    }


def refresh(
    workspace=DEFAULT_WORKSPACE,
    force: bool = False,
    dry_run: bool = False,
    attempts: int = 2,
    today: str | None = None,
) -> str:
    """Refresh the analysis if needed. Returns 'current', 'dry-run' or 'refreshed'."""
    path = workspace.research_opportunities
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    papers = collect_papers(workspace.report_md, workspace.scout_log)
    data = build_dashboard_data(papers, previous)
    freshness = data["analysis_freshness"]
    print(f"[gap-analysis] status before run: {freshness['status']} ({len(papers)} entries)")
    if freshness["status"] == "current" and not force:
        return "current"

    abstracts = load_abstracts(workspace.paper_abstracts)
    corpus = corpus_payload(papers, data, abstracts)
    abstract_count = sum(1 for entry in corpus["entries"] if "abstract" in entry)
    if dry_run:
        print(build_prompt(corpus, previous))
        return "dry-run"

    source_record_count = len(papers)
    if workspace.corpus_index.exists():
        index = json.loads(workspace.corpus_index.read_text(encoding="utf-8"))
        source_record_count = index.get("paper_count", source_record_count)
    today = today or datetime.now(timezone.utc).date().isoformat()

    feedback = None
    for attempt in range(1, attempts + 1):
        output = call_llm(build_prompt(corpus, previous, feedback))
        try:
            payload = assemble(output, papers, data, source_record_count, today, abstract_count)
            validate(payload)
            check_grounding(output, papers)
        except (ValueError, KeyError, TypeError) as exc:
            feedback = f"{type(exc).__name__}: {exc}"
            print(f"[gap-analysis] attempt {attempt} rejected: {feedback}")
            continue
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[gap-analysis] wrote {len(payload['opportunities'])} opportunities to {path}")
        return "refreshed"
    raise RuntimeError(f"analysis rejected after {attempts} attempts: {feedback}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the gap and opportunity analysis with Claude")
    parser.add_argument("--force", action="store_true", help="Refresh even when the analysis is current")
    parser.add_argument("--dry-run", action="store_true", help="Print the prompt without calling Claude")
    args = parser.parse_args()
    try:
        refresh(force=args.force, dry_run=args.dry_run)
    except RuntimeError as exc:
        print(f"[gap-analysis] FAILED: {exc}; the existing analysis is unchanged", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
