# EvaPaper

**AI Agent Governance Research Archive**

**Live dashboard:** https://lemon-sea-0de281603.4.azurestaticapps.net

> "Even if the world forgets, I'll remember for you." — EvaPaper

---

## Build your own research site

This repository is also an app. Anyone can use it to start a site like this one
for a different research area, and every site joins a shared **knowledge net**
that links sites through the papers they have in common.

**On the web:** https://lemon-sea-0de281603.4.azurestaticapps.net/build/

The web page runs the whole interview inside your browser with your own API key
and any OpenAI-compatible endpoint. It has no server and no account: the key is
sent only to the endpoint you type and is never stored. At the end it gives you
your `site.json` and links that walk through putting the site online from your
own fork.

**Online with a subscription.** A web page cannot use a Claude, Copilot or
Azure sign-in, but GitHub Actions can use one stored as a repository secret. On
the same page, pick the subscription, write a description of the site you want
(themes, papers you already know, what does not belong) and press "Send to
GitHub". That commits a request file, `requests/<name>.md`, to your copy of the
project. The workflow `.github/workflows/create-site.yml` then has the LLM turn
the description into the site, runs the first scout, classification and gap
analysis, and publishes the site at `/sites/<name>/`. There is no chat on this
route; papers the description cites with a link become the site's first
entries. A ChatGPT subscription cannot be used this way: Codex on GitHub needs
an OpenAI API key.

**On your computer**, for the interview as a chat on a Claude, ChatGPT or
Copilot *subscription*, or on Azure OpenAI / Foundry signed in with
`az login`. Download the project and double-click
`Start site builder` (`.bat` on Windows, `.command` on a Mac), or run:

```bash
git clone https://github.com/ginaecho/EvaPaper
cd EvaPaper
python app.py
```

`app.py` needs only Python 3.10 or later and opens the same page in your
browser, with the subscription and Azure options switched on and a button that
runs the first scout locally.

The Azure option takes the API endpoint of your Azure OpenAI or Foundry resource
(a Foundry project endpoint also works) and a deployment name, and gets a token
from `az account get-access-token`, so no key is stored anywhere. The signed-in
account needs the "Cognitive Services OpenAI User" role on the resource. In a
fork's workflow, Azure sign-in uses a federated credential through the
repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and
`AZURE_SUBSCRIPTION_ID`. The variable `EVAPAPER_LLM_PROVIDER` lets the workflow
run on a different LLM than the one used for the interview.

Either way there are four steps:

1. **Set up** — choose how to reach an LLM: a command-line tool you are logged
   in to (Claude Code, Codex or GitHub Copilot), or your own API key with any
   OpenAI-compatible endpoint. A key you type stays in memory and is never
   written to a file. You also accept that the site will be public.
2. **Interview** — the LLM asks about your research area and drafts the site as
   you go: name, topics, an optional second axis, search queries, schedule and
   budget. Answer "I don't know" and it proposes a default; answer "Explain it"
   and it explains the question. It never takes more than 30 answers, and
   "Use defaults for the rest" ends it at any point.
3. **Review** — the finished configuration is shown for editing before anything
   is created.
4. **Build** — the site folder is created under `sites/<name>/`, and one button
   runs the first scout and opens the dashboard.

**Publishing and joining the net.** One repository can hold many sites. Each
folder `sites/<name>/` is published at `/sites/<name>/`, next to a hub page
that links them. In your fork, add the secret for your LLM, enable workflows,
and set GitHub Pages to deploy from GitHub Actions. Committing
`sites/<name>/site.json` (or a request file) starts `create-site.yml`, which
runs the site for the first time; `.github/workflows/site-pages.yml` then
scouts, classifies, analyses and publishes every site on the schedule each one
chose. In this repository the same happens through `scout-publish.yml`, and the
sites are served from the main address. To be listed in the net, open a pull
request here that adds your site to `registry/sites.json` with the address of
its `site-index.json`. The hub page is built by `EvaPaper/scripts/build_hub.py`
and published at `/hub/` on the main site.

**What a site costs.** Paper data comes from open indexes (OpenAlex, arXiv,
Semantic Scholar) at no charge. Paid indexes such as Scopus are not used,
because their terms do not allow showing records on a public site. The only
running cost is the LLM, roughly one to two US dollars per run on a large model.

**How it is organised.** The engine in `EvaPaper/scripts/` is shared by every
site. What makes a site about one area is its `site.json`: scope, topics,
optional second axis, scout queries and LLM provider. The original site keeps
its files in `EvaPaper/` with `EvaPaper/site.json`; new sites live in
`sites/<name>/`. Any engine script runs for another site with the environment
variable `EVAPAPER_SITE=<name>`, and `scripts/run_pipeline.py --site <name>`
runs the whole chain. LLM calls go through `scripts/llm.py`, which checks every
reply against a schema whatever the backend.

The Codex CLI, Copilot CLI and OpenAI-compatible backends are covered by unit
tests with a stubbed command or server; only the Claude Code backend has been
run against the real service. The workflows `create-site.yml` and
`site-pages.yml` have not yet run on GitHub.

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

GitHub Actions runs the paper scout **daily at 05:23 UTC**, with a backup run at
13:23 UTC that skips the scout if the day's has already happened. It archives the findings,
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

**Gap and opportunity analysis is regenerated by Claude after each scout.** The
workflow step "Classify papers and refresh gap analysis with Claude" runs
`EvaPaper/scripts/gap_analysis.py`, which sends the whole corpus (titles, stored
summaries, topic and layer assignments, and the abstracts saved by scout runs)
to Claude Opus 5.5 (`claude-opus-5-5`) through the Claude Code CLI and writes
`EvaPaper/data/research_opportunities.json`.

- **Authentication** uses a Claude subscription, not an API key. Run
  `claude setup-token` on your own machine and save the result as the GitHub
  Actions secret `CLAUDE_CODE_OAUTH_TOKEN`. The token lasts one year, and runs
  count against that subscription's usage limits. Without the secret the step
  is skipped with a warning.
- **When it runs:** on scheduled and manually started runs, and only when the
  dashboard would otherwise mark the analysis outdated. A content fingerprint of
  the corpus decides that, so a scout that adds nothing costs no model call.
- **What the model writes:** the summary and the ranked opportunities only. The
  date, model name, counts and corpus fingerprint are computed by the script.
- **How it ranks:** by how much of the site's subject a gap affects, then by
  strength of evidence, then by how concrete the experiment is. A topic is not
  ranked higher for having more papers, and at most two opportunities may share
  a primary topic. Each opportunity has a `scope_relevance` sentence saying how
  it relates to the site's subject and whether it is broad or narrow. The rank
  is the model's judgement of this corpus, not a measure of the field.
- **Checks before publishing:** the result must pass
  `skills/analyze-research-gaps/scripts/validate_opportunities.py`, every
  evidence source must be a corpus URL, and every matched title must be a corpus
  title. A rejected result is retried once with the reason.
- **On failure** (expired token, usage limit, rejected output) the previous
  analysis is kept, the dashboard shows it as **OUTDATED**, and the rest of the
  site still publishes. The step shows as failed in the Actions run.

**Topics and layers are assigned by Claude, per paper.**
`EvaPaper/scripts/classify_papers.py` sends each new paper's title and abstract
to Claude Opus 5.5 (same subscription token as the gap analysis) and stores the
result in `EvaPaper/data/paper_classifications.json`: one primary topic, the
governance layers the paper operates at, whether it is in scope, and a
one-sentence reason. Each paper is classified once; `--refresh` redoes all.

- A paper Claude judges outside the site's scope is stored as `out_of_scope`
  in `paper_classifications.json`, so it is not classified again, and is left
  out of the dashboard, its counts and the gap analysis. The dashboard's method
  note says how many were set aside.
- Such papers arrive because the scout follows citation links and keeps any
  paper with two of the site's `scout.relevance_terms`, which are broad
  ("llm", "agent"). A site can list `scout.required_terms` in `site.json`: a
  paper must then also contain at least one of them, which stops most
  unrelated papers before they reach the reports.
- A paper Claude has not seen yet falls back to keyword matching. If no keyword
  matches it is **Unclassified**; nothing defaults to a topic or to Layer 0.
- Titles listed in `TOPIC_OVERRIDES` in `governance_dashboard.py` keep their
  hand-set topic.
- The scout still writes a provisional keyword layer into the Markdown reports
  and the research presentation when it adds a paper; only the dashboard uses
  the Claude assignment.

**Publication dates and abstracts** are fetched by
`EvaPaper/scripts/paper_metadata.py` before classification and cached in
`EvaPaper/data/publication_dates.json` and `EvaPaper/data/paper_abstracts.json`,
so each paper is looked up once. arXiv preprints use the arXiv API (first
submission date); other DOIs use OpenAlex. Entries with neither (standards,
products, repositories) show a dash for the date. The paper inventory on
the dashboard can be filtered and ranked by topic, layer, found date and
published date, and selecting a topic in the distribution panel lists its papers.
Hovering over a topic tag shows why the paper was assigned to it. The "Topics by
governance layer" matrix counts papers per topic and layer; selecting a cell
lists those papers in the inventory. The governance layer bars, the growth
chart legend and lines, and the trending topics link to the inventory the same way.

No person reviews the analysis before it is published, and the model reads no
full text; the dashboard states both. To refresh by hand, from `EvaPaper/`:

```bash
python scripts/gap_analysis.py --force
```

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
