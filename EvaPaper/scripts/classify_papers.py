#!/usr/bin/env python3
"""Assign each paper a primary topic and its place on the site's second axis with an LLM.

The dashboard used to classify papers with keyword counts. A paper that matched
no keyword fell into the first topic by default, which filled "Specification &
validation" with unrelated papers. This script asks Claude (through the Claude
Code CLI, on a Claude subscription) to read each paper's title and abstract and
assign a topic and layers, or to mark the paper as outside the corpus scope.

Results are cached in ``data/paper_classifications.json``, so each paper is
classified once. Run ``paper_metadata.py`` first so abstracts are available.

Usage:
    python scripts/classify_papers.py            # classify papers not cached yet
    python scripts/classify_papers.py --refresh  # classify every paper again
    python scripts/classify_papers.py --dry-run  # print the first prompt only
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import llm  # noqa: E402
from site_config import AXIS, AXIS_SIZE, SITE  # noqa: E402
from governance_dashboard import (  # noqa: E402
    OUT_OF_SCOPE, RESEARCH_TOPICS, TOPICS, collect_papers, load_classifications,
)
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

BATCH_SIZE = 40
THIN_SUMMARY = re.compile(r"\d{4}\. Score=[\d.]+, Citations=\d+\.?")

TOPIC_GUIDE = {topic["id"]: topic["definition"] for topic in SITE["topics"]}
LAYER_GUIDE = {index: value["definition"] or value["title"] for index, value in enumerate(AXIS["values"])} if AXIS else {}
AXIS_ITEM = AXIS["item"].lower() if AXIS else "level"
AXIS_PHRASE = AXIS.get("phrase", AXIS_ITEM) if AXIS else "level"

SYSTEM_PROMPT = f"""\
You classify research papers for a curated corpus on {SITE["scope"]}. You \
judge each paper only from the text you are given and you do not guess at \
content that is not there."""

INSTRUCTIONS = """\
Classify every paper in <papers>. The result drives a public dashboard, so a \
researcher filtering by topic should find the papers they expect.

For each paper decide three things.

1. in_scope: {scope_in} {scope_out} Papers \
reach this corpus by citation links, so some unrelated ones slip in. A paper \
marked "curated": true was chosen and written up by the corpus curator, so it \
is always in scope; its summary and curator_note describe why it matters here.

2. topic: the single topic that best matches the paper's main contribution. \
Choose by what the paper contributes, not by which words appear. The topics:
{topics}
For a paper that is out of scope, still give the closest topic; it is ignored.
An abstract occasionally belongs to a different paper because of a bad \
identifier; when it plainly does not match the title, ignore it and say so.

{axis_block}

Also give a rationale of one sentence naming what in the text decided the topic \
and layers. When a paper has only a title, classify from the title and say so in \
the rationale.

Return one result for every id in <papers>, using the ids exactly as given.
"""

OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["papers"],
    "properties": {
        "papers": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "in_scope", "topic", "layers", "rationale"],
                "properties": {
                    "id": {"type": "string"},
                    "in_scope": {"type": "boolean"},
                    "topic": {"type": "string", "enum": list(RESEARCH_TOPICS)},
                    "layers": {"type": "array", "items": {"type": "integer"}},
                    "rationale": {"type": "string"},
                },
            },
        }
    },
}


def is_curated(paper) -> bool:
    """True for entries a person wrote up in the report, as opposed to scout finds."""
    summary = paper.summary.strip()
    return bool(paper.relevance.strip() or (summary and not THIN_SUMMARY.fullmatch(summary)))


def paper_view(paper, abstracts: dict[str, dict]) -> dict:
    """The text Claude sees for one paper."""
    view = {"id": paper.paper_id, "title": paper.title}
    summary = paper.summary.strip()
    if summary and not THIN_SUMMARY.fullmatch(summary):
        view["summary"] = summary
    if paper.relevance.strip():
        view["curator_note"] = paper.relevance.strip()
    if is_curated(paper):
        view["curated"] = True
    abstract = abstracts.get(paper.paper_id, {}).get("text")
    if abstract:
        view["abstract"] = abstract
    return view


def build_prompt(views: list[dict]) -> str:
    topics = "\n".join(f"- {topic} ({TOPICS[topic]['label']}): {text}" for topic, text in TOPIC_GUIDE.items())
    if AXIS:
        layers = "\n".join(f"- {layer}: {text}" for layer, text in LAYER_GUIDE.items())
        axis_block = (
            f"3. layers: every {AXIS_PHRASE} the paper's contribution operates at, as numbers. Most "
            f"papers have one, some have two, and a paper may have none when no {AXIS_ITEM} fits. "
            f"The numbered values:\n{layers}"
        )
    else:
        axis_block = "3. layers: always an empty list; this corpus has no second axis."
    return (
        f"<papers>\n{json.dumps(views, ensure_ascii=False, indent=1)}\n</papers>\n\n"
        + INSTRUCTIONS.format(
            topics=topics, axis_block=axis_block, scope_in=SITE["scope_in"], scope_out=SITE["scope_out"],
        )
    )


def call_llm(prompt: str) -> dict:
    return llm.complete_json(prompt, OUTPUT_SCHEMA, SYSTEM_PROMPT, label="classify")


def accept(
    results: list[dict], requested: set[str], today: str, curated: frozenset[str] | set[str] = frozenset(),
) -> dict[str, dict]:
    """Keep well-formed results for requested papers; anything else is dropped.

    A curated paper stays in scope whatever the model says about it.
    """
    accepted: dict[str, dict] = {}
    for item in results:
        paper_id = item.get("id")
        layers = item.get("layers")
        if (
            paper_id not in requested
            or item.get("topic") not in RESEARCH_TOPICS
            or not isinstance(item.get("in_scope"), bool)
            or not isinstance(layers, list)
            or not all(isinstance(layer, int) and 0 <= layer < AXIS_SIZE for layer in layers)
        ):
            continue
        in_scope = item["in_scope"] or paper_id in curated
        accepted[paper_id] = {
            "topic": item["topic"] if in_scope else OUT_OF_SCOPE,
            "layers": sorted(set(layers)) if in_scope else [],
            "in_scope": in_scope,
            "rationale": " ".join(str(item.get("rationale", "")).split()),
            "model": llm.model_label(),
            "classified_at": today,
        }
    return accepted


def classify(
    workspace=DEFAULT_WORKSPACE,
    refresh: bool = False,
    dry_run: bool = False,
    batch_size: int = BATCH_SIZE,
    today: str | None = None,
) -> dict:
    """Classify papers missing from the cache. Returns a summary of the run."""
    path = workspace.paper_classifications
    stored = load_classifications(path)
    papers = collect_papers(workspace.report_md, workspace.scout_log, path)
    abstracts = {}
    if workspace.paper_abstracts.exists():
        abstracts = json.loads(workspace.paper_abstracts.read_text(encoding="utf-8")).get("abstracts", {})
    pending = [paper for paper in papers if refresh or paper.paper_id not in stored]
    today = today or datetime.now(timezone.utc).date().isoformat()
    print(f"[classify] {len(papers)} papers, {len(pending)} to classify")

    errors = []
    classified = 0
    for start in range(0, len(pending), batch_size):
        batch = pending[start:start + batch_size]
        prompt = build_prompt([paper_view(paper, abstracts) for paper in batch])
        if dry_run:
            print(prompt)
            return {"papers": len(papers), "pending": len(pending), "classified": 0, "errors": []}
        try:
            output = call_llm(prompt)
        except RuntimeError as exc:
            errors.append(str(exc))
            break  # an auth or usage-limit failure will repeat for every batch
        accepted = accept(
            output.get("papers", []), {paper.paper_id for paper in batch}, today,
            {paper.paper_id for paper in batch if is_curated(paper)},
        )
        missing = len(batch) - len(accepted)
        if missing:
            errors.append(f"{missing} papers in one batch came back missing or malformed; they stay unclassified")
        stored.update(accepted)
        classified += len(accepted)
        # Save after every batch so a later failure keeps the work already done.
        known = {paper.paper_id for paper in papers}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"updated": today, "papers": {k: v for k, v in sorted(stored.items()) if k in known}},
                indent=1, ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
    return {"papers": len(papers), "pending": len(pending), "classified": classified, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description="Assign paper topics and layers with Claude")
    parser.add_argument("--refresh", action="store_true", help="Classify every paper again")
    parser.add_argument("--dry-run", action="store_true", help="Print the first prompt without calling Claude")
    args = parser.parse_args()
    summary = classify(refresh=args.refresh, dry_run=args.dry_run)
    if not args.dry_run:
        print(f"[classify] classified {summary['classified']} of {summary['pending']} pending papers")
    for error in summary["errors"]:
        print(f"[classify] WARNING: {error}", file=sys.stderr)
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
