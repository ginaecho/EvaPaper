import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import claude_cli
import gap_analysis
from governance_dashboard import DashboardPaper, build_dashboard_data
from workspace_config import DEFAULT_WORKSPACE

PAPERS = [
    DashboardPaper(f"arxiv:2601.0000{i}", title, f"https://arxiv.org/abs/2601.0000{i}", date(2026, 1, i), topic, (layer,), summary=title)
    for i, (title, topic, layer) in enumerate([
        ("Alpha Skill Validation", "specification", 0),
        ("Beta Runtime Sandbox", "runtime", 1),
        ("Gamma Agent Benchmark", "evaluation", 2),
    ], 1)
]


def opportunity(rank, score, title, url):
    return {
        "rank": rank, "title": f"Opportunity {rank}", "gap_type": "corpus_gap",
        "priority_score": score, "confidence": "medium", "scope": "s", "why_missing": "w",
        "evidence": [
            {"observation": "count", "source": gap_analysis.DASHBOARD_SOURCE},
            {"observation": "entry", "source": url},
        ],
        "llm_reasoning": "r", "uncertainty": "u",
        "coverage_check": {"query_terms": ["q"], "matched_titles": [title], "interpretation": "i"},
        "research_questions": ["a?", "b?"], "scout_queries": ["x", "y"],
        "related_topics": ["evaluation"], "related_layers": [2],
    }


class GapAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root / "data" / "daily_scouts").mkdir(parents=True)
        self.workspace = replace(
            DEFAULT_WORKSPACE, root=root, report_md=root / "report.md", scout_log=root / "log.md",
            research_opportunities=root / "data" / "opportunities.json", corpus_index=root / "data" / "corpus.json",
        )
        self.papers = PAPERS
        collect = patch.object(gap_analysis, "collect_papers", return_value=PAPERS)
        collect.start()
        self.addCleanup(collect.stop)
        paper = self.papers[0]
        self.output = {
            "summary": "Summary.",
            "opportunities": [opportunity(i, 90 - i, paper.title, paper.url) for i in (1, 2, 3)],
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_refresh_writes_an_analysis_the_dashboard_accepts_as_current(self):
        with patch.object(gap_analysis, "call_llm", return_value=self.output) as call:
            self.assertEqual(gap_analysis.refresh(self.workspace, today="2099-01-01"), "refreshed")
            self.assertEqual(gap_analysis.refresh(self.workspace, today="2099-01-01"), "current")
        self.assertEqual(call.call_count, 1)
        saved = json.loads(self.workspace.research_opportunities.read_text(encoding="utf-8"))
        self.assertEqual(saved["analysis_model"], gap_analysis.MODEL_LABEL)
        self.assertEqual(saved["corpus_snapshot"]["graph_nodes"], len(self.papers))
        data = build_dashboard_data(self.papers, saved)
        self.assertEqual(data["analysis_freshness"]["status"], "current")

    def test_ungrounded_citations_are_retried_then_rejected_without_overwriting(self):
        self.workspace.research_opportunities.write_text('{"keep": true}', encoding="utf-8")
        bad = json.loads(json.dumps(self.output))
        bad["opportunities"][0]["evidence"][1]["source"] = "https://example.org/invented"
        bad["opportunities"][1]["coverage_check"]["matched_titles"] = ["A Paper That Does Not Exist"]
        prompts = []
        with patch.object(gap_analysis, "call_llm", side_effect=lambda prompt: prompts.append(prompt) or bad):
            with self.assertRaisesRegex(RuntimeError, "rejected after 2 attempts"):
                gap_analysis.refresh(self.workspace, today="2099-01-01")
        self.assertEqual(len(prompts), 2)
        self.assertIn("not a corpus url", prompts[1])
        self.assertIn("not a corpus title", prompts[1])
        self.assertEqual(self.workspace.research_opportunities.read_text(encoding="utf-8"), '{"keep": true}')

    def test_schema_violations_are_rejected(self):
        bad = json.loads(json.dumps(self.output))
        bad["opportunities"] = bad["opportunities"][:2]
        with patch.object(gap_analysis, "call_llm", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "3-6 entries"):
                gap_analysis.refresh(self.workspace, attempts=1, today="2099-01-01")
        self.assertFalse(self.workspace.research_opportunities.exists())

    def test_prompt_carries_every_entry_and_saved_abstracts(self):
        paper = self.papers[0]
        store = self.workspace.root / "abstracts.json"
        store.write_text(json.dumps({"abstracts": {
            paper.paper_id: {"text": "An abstract here.", "source": "arxiv"},
            self.papers[1].paper_id: {"text": "", "source": "openalex"},
        }}), encoding="utf-8")
        data = build_dashboard_data(self.papers, None)
        corpus = gap_analysis.corpus_payload(self.papers, data, gap_analysis.load_abstracts(store))
        self.assertEqual(len(corpus["entries"]), len(self.papers))
        self.assertEqual([e["abstract"] for e in corpus["entries"] if "abstract" in e], ["An abstract here."])
        prompt = gap_analysis.build_prompt(corpus, None)
        for item in self.papers:
            self.assertIn(item.title, prompt)

    def test_prompt_ranks_by_reach_and_asks_how_each_gap_relates_to_the_site(self):
        corpus = gap_analysis.corpus_payload(self.papers, build_dashboard_data(self.papers, None))
        prompt = gap_analysis.build_prompt(corpus, None)
        self.assertIn("Rank first by reach", prompt)
        self.assertIn(f"The site is about {gap_analysis.SITE['scope']}", prompt)
        self.assertIn("scope_relevance", gap_analysis._output_schema()["properties"]["opportunities"]["items"]["required"])

    def test_out_of_scope_papers_are_left_out_of_the_corpus_sent_to_claude(self):
        papers = [*self.papers, replace(self.papers[0], paper_id="x:off", title="KV Cache Compression", topic="out_of_scope", layers=())]
        corpus = gap_analysis.corpus_payload(papers, build_dashboard_data(papers, None))
        self.assertEqual(corpus["out_of_scope_entries_omitted"], 1)
        self.assertNotIn("KV Cache Compression", [entry["title"] for entry in corpus["entries"]])

    def test_cli_failures_raise_with_the_reported_reason(self):
        class Done:
            returncode = 1
            stdout = json.dumps({"is_error": True, "subtype": "error", "result": "You've hit your weekly limit"})
            stderr = ""

        with patch.object(claude_cli.subprocess, "run", return_value=Done()):
            with self.assertRaisesRegex(RuntimeError, "weekly limit"):
                gap_analysis.call_llm("prompt")
        with patch.object(claude_cli.subprocess, "run", side_effect=FileNotFoundError()):
            with self.assertRaisesRegex(RuntimeError, "not installed"):
                gap_analysis.call_llm("prompt")


if __name__ == "__main__":
    unittest.main()
