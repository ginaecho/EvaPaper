#!/usr/bin/env python3
"""Assign each paper a primary topic and its governance layers with Claude.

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

from claude_cli import MODEL, run_claude  # noqa: E402
from governance_dashboard import (  # noqa: E402
    OUT_OF_SCOPE, RESEARCH_TOPICS, TOPICS, collect_papers, load_classifications,
)
from workspace_config import DEFAULT_WORKSPACE  # noqa: E402

BATCH_SIZE = 40
THIN_SUMMARY = re.compile(r"\d{4}\. Score=[\d.]+, Citations=\d+\.?")

TOPIC_GUIDE = {
    "specification": (
        "How agent behaviour, skills and tools are specified and checked before execution: skill or "
        "tool specifications and schemas, contracts, static analysis, validation of skill files, and "
        "how skills are authored, represented, learned or evolved as artifacts."
    ),
    "supply_chain": (
        "Security of skills, tools and plugins as third-party components: malicious or poisoned "
        "skills and tools, MCP and marketplace risks, dependency and supply-chain attacks, and the "
        "defences that vet such components."
    ),
    "identity": (
        "Who an agent is and who is accountable for it: agent identity, authentication, delegation "
        "chains, provenance, attestation, and attribution of actions or failures to an agent."
    ),
    "coordination": (
        "Several agents or components working together: multi-agent coordination and protocols, "
        "orchestration, composition of skills or agents, and risks that arise only in combination."
    ),
    "evaluation": (
        "Measuring what agents do: benchmarks, evaluation methods and metrics, red teaming, judges, "
        "and audits of the benchmarks themselves. Use this when the main contribution is a way to "
        "test or score agents."
    ),
    "runtime": (
        "Controlling an agent while it runs: sandboxing, guardrails, policy enforcement, "
        "authorization of actions, monitoring, intervention and audit logging."
    ),
    "policy": (
        "Governance frameworks and the wider landscape: taxonomies, surveys, standards and "
        "regulation (for example OWASP or NIST), organisational governance, and position papers."
    ),
}

LAYER_GUIDE = {
    0: "Spec-level governance: what is fixed before execution, such as skill and tool specifications, "
       "schemas, contracts, and static validation.",
    1: "Runtime-level governance: what constrains or observes an agent during execution, such as "
       "sandboxing, guardrails, authorization, monitoring and audit logs.",
    2: "Behavioral-level governance: what is learned by observing behaviour, such as safety "
       "benchmarks, task evaluation, red teaming and trustworthiness measurement.",
    3: "Ecosystem-level governance: what sits above a single system, such as standards, regulation, "
       "enterprise policy and risk management, registries and marketplaces, and societal impact.",
}

SYSTEM_PROMPT = """\
You classify research papers for a curated corpus on the governance and \
evaluation of AI agents (LLM-based agents, their skills and tools, and \
multi-agent systems). You judge each paper only from the text you are given and \
you do not guess at content that is not there."""

INSTRUCTIONS = """\
Classify every paper in <papers>. The result drives a public dashboard, so a \
researcher filtering by topic or layer should find the papers they expect.

For each paper decide three things.

1. in_scope: true when the paper is about governing, securing, specifying, \
coordinating or evaluating AI agents, or is foundational agent work that the \
governance literature builds on directly (for example a widely used agent \
benchmark or agent architecture). Set it to false when the paper is general \
LLM, machine learning or systems research with no specific bearing on agents, \
such as model compression, inference efficiency, or a new base model. Papers \
reach this corpus by citation links, so some unrelated ones slip in. A paper \
marked "curated": true was chosen and written up by the corpus curator, so it \
is always in scope; its summary and curator_note describe why it matters here.

2. topic: the single topic that best matches the paper's main contribution. \
Choose by what the paper contributes, not by which words appear. The topics:
{topics}
For a paper that is out of scope, still give the closest topic; it is ignored.
An abstract occasionally belongs to a different paper because of a bad \
identifier; when it plainly does not match the title, ignore it and say so.

3. layers: every governance layer the paper's contribution operates at. Most \
papers have one, some have two, and a paper may have none when no layer fits. \
The layers:
{layers}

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
    layers = "\n".join(f"- {layer}: {text}" for layer, text in LAYER_GUIDE.items())
    return (
        f"<papers>\n{json.dumps(views, ensure_ascii=False, indent=1)}\n</papers>\n\n"
        + INSTRUCTIONS.format(topics=topics, layers=layers)
    )


def call_claude(prompt: str) -> dict:
    return run_claude(prompt, OUTPUT_SCHEMA, SYSTEM_PROMPT, label="classify")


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
            or not all(isinstance(layer, int) and 0 <= layer <= 3 for layer in layers)
        ):
            continue
        in_scope = item["in_scope"] or paper_id in curated
        accepted[paper_id] = {
            "topic": item["topic"] if in_scope else OUT_OF_SCOPE,
            "layers": sorted(set(layers)) if in_scope else [],
            "in_scope": in_scope,
            "rationale": " ".join(str(item.get("rationale", "")).split()),
            "model": MODEL,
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
            output = call_claude(prompt)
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
