#!/usr/bin/env python3
"""Interview a person about the research site they want and build its site.json.

The LLM asks one question at a time and keeps a draft of the configuration up
to date. A person may answer "I don't know", and the LLM then proposes a
default and explains it, or "explain it", and the LLM explains the question
before asking again. The interview never runs past ``MAX_STEPS`` answers: when
the limit is reached the LLM fills what is still open with defaults and the
person reviews the whole configuration before anything is created.

This module holds no web code; ``app.py`` serves it in a browser.
"""

from __future__ import annotations

import json
import re

import llm
import site_config

MAX_STEPS = 30
OPENING = (
    "What research area should this site follow? One or two sentences are enough, for example "
    "\"fairness in recommender systems\" or \"how people understand explanations given by AI "
    "agents\". If you are not sure yet, say \"I don't know\" and tell me what you are curious about."
)

SYSTEM_PROMPT = """\
You are setting up a public research-tracking site together with the person \
who will run it. The site scouts scholarly papers on one research area every \
day, classifies them into topics, and publishes a dashboard with a ranked gap \
analysis. Your job is to interview the person and fill in the site's \
configuration. Many people who use this are not experts in bibliometrics or \
software, so use plain words and concrete examples."""

HOW_TO_INTERVIEW = """\
<draft> is the configuration so far, <conversation> is what has been said, and \
<answer> is the person's latest reply. Update the draft with everything the \
reply settles, then write your next message.

How to run the interview:
- Ask one question at a time, about the most important thing still open. Keep \
each message short: a sentence or two of context, then the question.
- Write plain text. The page shows your message as typed, so do not use \
Markdown such as asterisks or headings; a short dashed list is fine.
- When the person says they do not know, do not press them. Propose a concrete \
default, say in a sentence why it is a reasonable choice, put it in the draft, \
and move to the next open point. They can change it at the review.
- When the person asks you to explain, explain the question in plain words \
with one example from their own research area, then ask it again.
- Propose rather than interrogate. Once you know the research area you can \
draft the topics, the search queries and the scope yourself and ask the person \
to correct them, which costs one step instead of five.
- You have {steps_left} of {max_steps} answers left. Spend them on what only \
the person can decide. When few are left, fill the rest with sensible defaults.
- Set complete to true as soon as every field below has a usable value and the \
person has had a chance to react to the topics. Your final message then sums \
up the site in three or four lines.{force}

"""

# What a finished configuration holds. Shared with ``site_from_brief.py``.
DRAFT_GUIDE = """\
What the draft needs:
- scope: the research area as a phrase that completes "a corpus on ...".
- name: a short site name, lowercase words joined by hyphens (it becomes the \
web address), for example "recsys-fairness".
- headline: a few words shown large at the top of the dashboard, ending with a \
full stop. tagline: one sentence under it.
- scope_in and scope_out: one sentence each saying which papers belong and \
which do not. The classifier uses them to set aside unrelated papers.
- topics: 5 to 9 topics that together cover the area and overlap little. Each \
has an id (lowercase letters and underscores), a label of two to four words, a \
definition of one or two sentences that tells a classifier what belongs there, \
and a few lowercase keywords.
- A second axis is optional. Some areas have a natural second way to sort \
papers (stages of a pipeline, levels of a stack, kinds of evidence). If the \
person wants one, give axis_name, axis_item (the word for one value, such as \
"Stage") and 2 to 6 axis_values with a label and a definition. If not, leave \
axis_name empty and axis_values an empty list.
- queries: 4 to 10 search queries for a scholarly index, a few words each.
- relevance_terms: 5 to 15 lowercase words or stems; a found paper must contain \
at least two of them to be kept.
- monthly_budget_usd: what the person is willing to spend on the LLM per \
month, as a number (0 if they want to run it only by hand). schedule: "daily", \
"weekly" or "manual". As a guide, classifying about 30 new papers and \
refreshing the gap analysis costs roughly one to two US dollars per run on a \
large model, so daily runs come to about 30 to 60 dollars a month and weekly \
runs to about 5 to 10.

Facts you can rely on when the person asks about data sources:
- The site reads open scholarly indexes at no cost: OpenAlex, arXiv and \
Semantic Scholar. They cover most published research in every field.
- Paid indexes such as Scopus and Web of Science cannot be used, because their \
terms do not allow showing their records on a public website. So the only \
running cost is the LLM.
- Every site made here is public and is listed in a shared knowledge net that \
links sites through the papers they have in common. The person accepted this \
before the interview started.
"""

INSTRUCTIONS = HOW_TO_INTERVIEW + DRAFT_GUIDE

_TEXT = {"type": "string"}
_TEXT_LIST = {"type": "array", "items": _TEXT}
DRAFT_FIELDS = {
    "scope": _TEXT, "name": _TEXT, "headline": _TEXT, "tagline": _TEXT,
    "scope_in": _TEXT, "scope_out": _TEXT,
    "topics": {
        "type": "array",
        "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "label", "definition", "keywords"],
            "properties": {"id": _TEXT, "label": _TEXT, "definition": _TEXT, "keywords": _TEXT_LIST},
        },
    },
    "axis_name": _TEXT, "axis_item": _TEXT,
    "axis_values": {
        "type": "array",
        "items": {
            "type": "object", "additionalProperties": False,
            "required": ["label", "definition"],
            "properties": {"label": _TEXT, "definition": _TEXT},
        },
    },
    "queries": _TEXT_LIST, "relevance_terms": _TEXT_LIST,
    "monthly_budget_usd": {"type": "number"},
    "schedule": {"type": "string", "enum": ["", "daily", "weekly", "manual"]},
}
DRAFT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": list(DRAFT_FIELDS), "properties": DRAFT_FIELDS,
}
TURN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["message", "draft", "complete"],
    "properties": {"message": _TEXT, "draft": DRAFT_SCHEMA, "complete": {"type": "boolean"}},
}
EMPTY_DRAFT = {
    "scope": "", "name": "", "headline": "", "tagline": "", "scope_in": "", "scope_out": "",
    "topics": [], "axis_name": "", "axis_item": "", "axis_values": [],
    "queries": [], "relevance_terms": [], "monthly_budget_usd": 0, "schedule": "",
}


FORCE_TEXT = (
    "\n- This is the last turn. Do not ask anything more. Fill every field that is still "
    "open with your best default, set complete to true, and sum up the site."
)


def spec() -> dict:
    """Everything the web page needs to run the same interview inside a browser."""
    import new_site
    return {
        "max_steps": MAX_STEPS,
        "opening": OPENING,
        "system_prompt": SYSTEM_PROMPT,
        "instructions": INSTRUCTIONS,
        "force_text": FORCE_TEXT,
        "turn_schema": TURN_SCHEMA,
        "empty_draft": EMPTY_DRAFT,
        "terms": new_site.CONSENT_TEXT,
        "hub_url": new_site.HUB_URL,
        "repo": "ginaecho/EvaPaper",
    }


def new_session(chosen: dict) -> dict:
    """Start an interview. ``chosen`` is the LLM provider, model and endpoint to use."""
    return {
        "chosen": chosen,
        "step": 0,
        "draft": json.loads(json.dumps(EMPTY_DRAFT)),
        "transcript": [{"role": "assistant", "text": OPENING}],
        "complete": False,
    }


def build_prompt(session: dict, answer: str, force: bool) -> str:
    steps_left = max(MAX_STEPS - session["step"], 0)
    conversation = "\n".join(f"{turn['role']}: {turn['text']}" for turn in session["transcript"])
    forced = FORCE_TEXT if force else ""
    return (
        f"<draft>\n{json.dumps(session['draft'], ensure_ascii=False, indent=1)}\n</draft>\n\n"
        f"<conversation>\n{conversation}\n</conversation>\n\n"
        f"<answer>\n{answer}\n</answer>\n\n"
        + INSTRUCTIONS.format(steps_left=steps_left, max_steps=MAX_STEPS, force=forced)
    )


def ask_llm(prompt: str, chosen: dict) -> dict:
    return llm.complete_json(prompt, TURN_SCHEMA, SYSTEM_PROMPT, label="interview", chosen=chosen)


def answer(session: dict, text: str, finish: bool = False) -> dict:
    """Record one answer, ask the LLM for the next turn, and return the session.

    ``finish`` ends the interview now with defaults for whatever is open. The
    same happens by itself when the step limit is reached.
    """
    if session["complete"]:
        return session
    text = text.strip() or "(no answer)"
    session["step"] += 1
    force = finish or session["step"] >= MAX_STEPS
    turn = ask_llm(build_prompt(session, text, force), session["chosen"])
    session["transcript"].append({"role": "person", "text": text})
    session["transcript"].append({"role": "assistant", "text": turn["message"]})
    session["draft"] = turn["draft"]
    session["complete"] = bool(turn["complete"]) or force
    return session


def _slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")[:48]


def _identifier(text: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if not base or not base[0].isalpha():
        base = f"topic_{base}".strip("_")
    candidate, number = base, 2
    while candidate in taken or candidate in ("unclassified", "out_of_scope"):
        candidate, number = f"{base}_{number}", number + 1
    taken.add(candidate)
    return candidate


def to_site_config(draft: dict, chosen: dict) -> dict:
    """Turn a finished draft into a ``site.json`` and check that the engine accepts it."""
    taken: set[str] = set()
    topics = [
        {
            "id": _identifier(topic.get("id") or topic.get("label", ""), taken),
            "label": topic.get("label", "").strip(),
            "definition": topic.get("definition", "").strip(),
            "keywords": [word.strip().lower() for word in topic.get("keywords", []) if word.strip()],
        }
        for topic in draft.get("topics", [])
    ]
    axis = None
    values = [value for value in draft.get("axis_values", []) if value.get("label", "").strip()]
    if draft.get("axis_name", "").strip() and len(values) >= 2:
        axis = {
            "name": draft["axis_name"].strip(),
            "item": (draft.get("axis_item") or "Level").strip().capitalize(),
            "values": [
                {"label": value["label"].strip(), "definition": value.get("definition", "").strip()}
                for value in values
            ],
        }
    scope = draft.get("scope", "").strip().rstrip(".")
    name = _slug(draft.get("name", "")) or _slug(scope)
    config = {
        "schema": 1,
        "slug": name,
        "name": name,
        "headline": draft.get("headline", "").strip() or f"{scope.capitalize()}.",
        "tagline": draft.get("tagline", "").strip(),
        "scope": scope,
        "topics": topics,
        "axis": axis,
        "scout": {
            "queries": [query.strip() for query in draft.get("queries", []) if query.strip()],
            "relevance_terms": sorted({term.strip().lower() for term in draft.get("relevance_terms", []) if term.strip()}),
        },
        "llm": {key: value for key, value in chosen.items() if value},
        "budget": {
            "monthly_usd": draft.get("monthly_budget_usd", 0),
            "schedule": draft.get("schedule") or "manual",
        },
    }
    for key in ("scope_in", "scope_out"):
        if draft.get(key, "").strip():
            config[key] = draft[key].strip()
    site_config.validate(config)
    return config
