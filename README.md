# EvaPaper

**AI Agent Governance Research Archive**

**Live dashboard:** https://lemon-sea-0de281603.4.azurestaticapps.net

> "Even if the world forgets, I'll remember for you." — EvaPaper

---

## What This Is

A living research archive on **AI Agent Governance**, **Skill Markdown Validation**, and **Agent Behavior Evaluation**. Born from a single conversation and kept alive by a daily scout that runs on GitHub Actions.

## Three-Layer Governance Stack

The core framework distilled from 8+ research papers and industry implementations:

| Layer | Name | Focus |
|-------|------|-------|
| **Layer 0** | **Spec-Level Governance** | SKILL.md validation, schema soundness, contractual boundaries |
| **Layer 1** | **Runtime-Level Governance** | Execution sandboxing, intent verification, inter-agent authorization, audit logging |
| **Layer 2** | **Behavioral-Level Governance** | Safety benchmarks, task evaluation, reward hacking detection, enterprise trustworthiness |

## Contents

### 📄 Reports
All paths below are inside the `EvaPaper/` folder.

- `AI_Agent_Governance_Three_Layer_Stack_and_Papers.md` — Full report with all paper summaries
- `Agent_Governance_Three_Questions_Synthesis.md` — Synthesis organised around three governance questions
- `governance-dashboard.html` — The live dashboard (site default page)
- `ai-agent-governance-research.html` — Research presentation

### 📚 Papers Summarized
| Paper | arXiv | Focus |
|-------|-------|-------|
| **BeSafe-Bench** | 2603.25747 | Behavioral safety in real-world environments |
| **ST-WebAgentBench** | 2410.06703 | Safety + trustworthiness in enterprise web agents |
| **Layered Governance Architecture (LGA)** | 2603.07191 | Four-layer security framework |
| **Skilldex** | 2604.16911 | Skill package manager + registry |
| **GovernSpec / Contractual Skills** | 2605.22634 | Goal boundaries, permissions, evidence in skills |
| **OWASP Top 10 for Agentic Apps** | 2026 Edition | Risk taxonomy for autonomous agents |
| **Microsoft Agent Governance Toolkit** | 2025 | Enterprise governance framework |
| **Agent Evaluation Guide** | 2026 | Quality-focused evaluation frameworks |

### 🤖 Scout Log
- `memory/agent_governance_scout_log.md` — Daily search tracking, new findings go here
- `data/daily_scouts/` — Raw JSON and Markdown output of each scout run

## Daily Scout

GitHub Actions runs the paper scout **daily at 08:00 UTC**, archives the findings,
and publishes the existing dashboard to Azure Static Web Apps. GitHub may delay
scheduled runs. The workflow can also be started manually from **Actions > Scout
and publish**; turn off **Search for new papers before publishing** to redeploy
the archived findings without making discovery requests.

The dashboard is the site's default page, with its current layout and filters
unchanged. The research presentation remains available at
`/ai-agent-governance-research.html`. Only the two HTML deliverables and the two
Markdown reports are published; repository instructions, prompt logs, and other
workspace files are excluded.

Hosting uses the **Free** Static Web Apps plan in **West Europe**, in the existing
`rg-tzuc06` resource group. The workflow needs the GitHub Actions secret
`AZURE_STATIC_WEB_APPS_API_TOKEN`. Optional `OPENALEX_API_KEY` and
`SEMANTIC_SCHOLAR_API_KEY` secrets improve provider access. Provider errors are
recorded in `EvaPaper/data/daily_scouts/`; a complete discovery outage or a
generation failure stops publishing and leaves the existing live site intact.
Partial provider outages can still publish findings from the available sources.

**Gap analysis is a separate, manual LLM review**, stored in
`EvaPaper/data/research_opportunities.json`. Daily scouting refreshes the paper
inventory, graph, and wiki, but does not generate new gap-analysis conclusions.
The dashboard shows the review date and covered scout date, and marks the review
**OUTDATED** if the corpus changes. A content fingerprint detects same-day edits
as well as new papers. Refreshing the analysis requires reviewing the current
evidence and updating its snapshot; rebuilding HTML must not change its review
date. Automatic LLM access for this step is not configured.
For a new review, copy `analysis_freshness.corpus_fingerprint` from the rebuilt
`EvaPaper/data/governance_dashboard.json` into the review's
`corpus_snapshot.corpus_fingerprint` **only after reviewing that corpus**, and
record its scout date and counts. A fingerprint is provenance, not a substitute
for performing the analysis.

Implementation: `.github/workflows/scout-publish.yml`. Pushes to `master` that
change the research workspace also rebuild and publish, without running a scout.
GitHub automatically disables scheduled workflows in public repositories after
60 days without repository activity; if disabled, re-enable the workflow in Actions.

Local checks (from the repository root, no third-party packages required):

```powershell
python -m unittest discover -s EvaPaper\tests
python EvaPaper\scripts\daily_scout.py
python EvaPaper\scripts\build_site.py
```

The site builder writes to an empty `site` directory and refuses to overwrite a
nonempty directory. Deploy only that directory, never the repository root.

### How the scout finds papers

No LLM is involved. The scout is plain Python (standard library only) that calls
public scholarly metadata APIs and ranks the results with fixed rules:

1. **Seeds** — for each of 9 fixed topic queries (`DEFAULT_TOPICS` in
   `scripts/daily_scout.py`), the top 5 [OpenAlex](https://openalex.org) search
   hits from last year onward.
2. **Expansion** — up to 10 each of every seed's references, related works and
   citing papers from OpenAlex, plus up to 10
   [Semantic Scholar](https://www.semanticscholar.org) recommendations per seed
   when `SEMANTIC_SCHOLAR_API_KEY` is set.
3. **Fallback** — the arXiv API and a Semantic Scholar keyword search are used
   only when OpenAlex returns no seeds for a topic. arXiv preprints otherwise
   arrive through OpenAlex's own index.
4. **Ranking** — a heuristic score (`compute_score` in `scripts/paper_graph.py`):
   log of the citation count, plus a bonus per link to a seed, plus a recency
   bonus. The top 30 papers not already in `data/seen_papers.json` are kept.
5. **Filtering and integration** — papers with at least two relevance keywords
   and no excluded-domain keyword are written into the reports and dashboard.

The scout reads titles, abstracts, citation counts and links only. It does not
use web search engines or journal subscriptions and never reads full text.
OpenAlex has required a (free) API key since February 2026, so treat
`OPENALEX_API_KEY` as required in practice.

### Runtime

The scheduled pipeline runs entirely on GitHub Actions and Azure Static Web
Apps. It does not use OpenClaw. The repository started as an OpenClaw agent
workspace, and files from that period remain (`AGENTS.md`, `SOUL.md`,
`IDENTITY.md`, `HEARTBEAT.md`, `TOOLS.md`, `USER.md`, `.openclaw/`,
`EvaPaper/skills/`, `EvaPaper/memory_consolidation/`); the pipeline does not
read them.

## Scripts

Paths in this and the following sections are relative to `EvaPaper/`.

- `scripts/daily_scout.py` — the scheduled scout: discovery, ranking, filtering and integration into the reports
- `scripts/governance_dashboard.py` — regenerates the dashboard data and HTML
- `scripts/build_site.py` — assembles the `site` directory that is deployed
- `scripts/deep_research_pass.py` — optional rule-based enrichment of top papers (`daily_scout.py --deep`); not run by the workflow and not LLM-backed
- `scripts/workspace_config.py` — repo-relative shared paths and workspace config
- `scripts/paper_graph.py` — graph-backed paper discovery using OpenAlex, with optional Semantic Scholar recommendations
- `scripts/scout.py --discover "..."` — generic scout entrypoint with configurable paths
- `scripts/paper_corpus.py` — builds a structured local corpus index from the markdown report
- `scripts/question_map.py` — maps a user question to the papers in the local corpus with supporting evidence snippets
- `scripts/agent_team.py` — generic multi-agent orchestration entrypoint for scouting, corpus maintenance, and synthesis

## Graph-Backed Discovery

The repo did not have a paper graph layer before. It now has a small discovery path built around public scholarly graphs:

- `OpenAlex` as the default graph backend:
  - open data
  - works, references, citing works, and algorithmic related works
  - no SDK dependency required in this repo
- `Semantic Scholar` as an optional second signal:
  - recommendations API
  - enable by setting `SEMANTIC_SCHOLAR_API_KEY`

Example:

```bash
python3 scripts/scout.py --discover "agent governance skill markdown validation" --from-year 2024
```

Or directly:

```bash
python3 scripts/paper_graph.py "agent governance skill markdown validation" --from-year 2024
```

The scout is now repo-relative and not tied to OpenClaw/Kimi-specific paths. Optional writeback is explicit:

```bash
python3 scripts/scout.py --discover "agent governance skill markdown validation" --from-year 2024
python3 scripts/scout.py --commit
python3 scripts/scout.py --commit --push
```

## Question-to-Paper Mapping

The second half of the workflow is local cross-checking after collection:

```bash
python3 scripts/paper_corpus.py
python3 scripts/question_map.py "which papers propose runtime enforcement rather than only evaluation?"
python3 scripts/question_map.py "which papers are about static checking of agent interactions?" --mode static
python3 scripts/question_map.py --sota --mode static --top-k 10
python3 scripts/question_map.py --sota --mode all --top-k 10
```

This works over the collected markdown corpus and returns:

- ranked papers
- whether the match is `direct`, `partial`, or `background`
- supporting snippets from the exact fields that matched

Focus modes:

- `--mode static`:
  spec validation, contractual skills, static interaction checking, pre-execution governance
- `--mode runtime`:
  runtime enforcement, sandboxing, protocol/tool execution controls
- `--mode behavioral`:
  benchmarks, trustworthiness, post-build evaluation
- `--mode all`:
  whole governance state of the art

## Agent Team Mode

The workflow can now run as a generic agent team rather than a single platform-specific agent shell:

```bash
python3 scripts/agent_team.py --query "agent governance skill markdown validation" --mode static
python3 scripts/agent_team.py --query "agent governance skill markdown validation" --question "which papers are about static checking of agent interactions?" --mode static
```

Built-in team roles:

- `scout`
- `librarian`
- `static_analyst`
- `runtime_analyst`
- `behavioral_analyst`
- `synthesizer`

Latest orchestration output:

- `data/agent_team/last_team_run.json`

## Easiest Workflow

The easiest way to run this repo now is through the root `Makefile`.

Common commands:

```bash
make help
make index
make sota-static
make sota-all
make ask-static QUESTION="which papers are about static checking of agent interactions?"
make team-static QUERY="agent governance skill markdown validation"
make workflow-static QUERY="agent governance skill markdown validation" QUESTION="which papers are about static checking of agent interactions?"
```

Useful variables:

- `QUERY`
- `QUESTION`
- `MODE`
- `TOP_K`
- `INPUT_TOKENS`
- `OUTPUT_TOKENS`
- `COST_USD`
- `COST_NOTE`

Examples:

```bash
make scout QUERY="agent governance skill markdown validation"
make ask MODE=runtime QUESTION="which papers propose runtime enforcement?"
make team MODE=all QUERY="agent governance skill markdown validation" QUESTION="which papers are about static checking of agent interactions?"
make workflow-all QUERY="agent governance skill markdown validation" QUESTION="which papers are about static checking of agent interactions?"
make workflow-static QUERY="agent governance skill markdown validation" QUESTION="which papers are about static checking of agent interactions?" INPUT_TOKENS=12000 OUTPUT_TOKENS=2300 COST_USD=0.184
```

Automatic cost source:

- `data/run_costs.json`

Default format:

```json
{
  "input_tokens": 0,
  "output_tokens": 0,
  "cost_usd": 0.0,
  "cost_note": "Default local workflow accounting. Update this file or pass CLI overrides when you have real API/model usage numbers."
}
```

Every `make team...` and `make workflow...` run now appends a run entry to:

- `AI_Agent_Governance_Three_Layer_Stack_and_Papers.md`

The entry includes:

- mode
- query
- question
- graph coverage
- input tokens
- output tokens
- total tokens
- estimated USD cost
- cost note

Default behavior:

- if `data/run_costs.json` exists, values are read from it automatically
- CLI values override the file if both are provided
- if neither is provided:
  - tokens = `0`
  - cost = `0`
  - note says the run used default local accounting

---

*Last updated: 2026-11-27*  
*Maintained by: ginaecho. Scouting and publishing are automated with GitHub Actions.*
