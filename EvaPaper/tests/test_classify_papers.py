import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import classify_papers
import daily_scout
import governance_dashboard
from governance_dashboard import DashboardPaper, build_dashboard_data, classify_topic, collect_papers
from paper_corpus import PaperRecord
from workspace_config import DEFAULT_WORKSPACE

PAPERS = [
    DashboardPaper("arxiv:2601.00001", "Agent Sandbox", "https://arxiv.org/abs/2601.00001", date(2026, 1, 1), "unclassified", (), summary="2026. Score=7.10, Citations=12."),
    DashboardPaper("arxiv:2601.00002", "KV Cache Compression", "https://arxiv.org/abs/2601.00002", date(2026, 1, 2), "unclassified", ()),
    DashboardPaper("owasp:top-10", "OWASP Top 10", None, date(2026, 1, 3), "policy", (3,), summary="A risk taxonomy.", relevance="Layer 3 landscape."),
]


def result(paper_id, topic="runtime", layers=(1,), in_scope=True):
    return {"id": paper_id, "in_scope": in_scope, "topic": topic, "layers": list(layers), "rationale": "Because  of\nthe abstract."}


class ClassifierTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.workspace = replace(
            DEFAULT_WORKSPACE, root=root, paper_classifications=root / "classes.json", paper_abstracts=root / "abstracts.json",
        )
        self.workspace.paper_abstracts.write_text(json.dumps({"abstracts": {
            "arxiv:2601.00001": {"text": "We sandbox agent tool calls.", "source": "arxiv"},
        }}), encoding="utf-8")
        collect = patch.object(classify_papers, "collect_papers", return_value=PAPERS)
        collect.start()
        self.addCleanup(collect.stop)

    def stored(self):
        return json.loads(self.workspace.paper_classifications.read_text(encoding="utf-8"))["papers"]

    def test_prompt_shows_abstracts_and_hides_score_only_summaries(self):
        views = [classify_papers.paper_view(paper, {"arxiv:2601.00001": {"text": "We sandbox agent tool calls."}}) for paper in PAPERS]
        self.assertEqual(views[0], {"id": "arxiv:2601.00001", "title": "Agent Sandbox", "abstract": "We sandbox agent tool calls."})
        self.assertEqual(views[1], {"id": "arxiv:2601.00002", "title": "KV Cache Compression"})
        self.assertEqual((views[2]["summary"], views[2]["curator_note"]), ("A risk taxonomy.", "Layer 3 landscape."))
        self.assertEqual([view.get("curated", False) for view in views], [False, False, True])
        prompt = classify_papers.build_prompt(views)
        for topic in governance_dashboard.RESEARCH_TOPICS:
            self.assertIn(f"- {topic} (", prompt)

    def test_results_are_cached_and_papers_are_classified_once(self):
        output = {"papers": [
            result("arxiv:2601.00001", "runtime", (1, 1)),
            result("arxiv:2601.00002", "specification", (0,), in_scope=False),
            result("owasp:top-10", "policy", (3,)),
        ]}
        with patch.object(classify_papers, "call_llm", return_value=output) as call:
            first = classify_papers.classify(self.workspace, today="2026-02-01")
            second = classify_papers.classify(self.workspace, today="2026-02-02")
        self.assertEqual((first["classified"], second["pending"], call.call_count), (3, 0, 1))
        stored = self.stored()
        self.assertEqual((stored["arxiv:2601.00001"]["topic"], stored["arxiv:2601.00001"]["layers"]), ("runtime", [1]))
        self.assertEqual(stored["arxiv:2601.00001"]["rationale"], "Because of the abstract.")
        self.assertEqual((stored["arxiv:2601.00002"]["topic"], stored["arxiv:2601.00002"]["layers"]), ("out_of_scope", []))

    def test_a_curated_paper_stays_in_scope_whatever_the_model_says(self):
        output = {"papers": [result("owasp:top-10", "policy", (3,), in_scope=False), result("arxiv:2601.00002", in_scope=False)]}
        with patch.object(classify_papers, "call_llm", return_value=output):
            classify_papers.classify(self.workspace, today="2026-02-01")
        stored = self.stored()
        self.assertEqual((stored["owasp:top-10"]["topic"], stored["owasp:top-10"]["layers"]), ("policy", [3]))
        self.assertEqual(stored["arxiv:2601.00002"]["topic"], "out_of_scope")

    def test_malformed_or_unrequested_results_are_dropped_and_retried_later(self):
        output = {"papers": [
            result("arxiv:2601.00001"),
            result("arxiv:2601.00002", layers=(7,)),
            result("arxiv:9999.99999"),
            {**result("owasp:top-10"), "topic": "out_of_scope"},
        ]}
        with patch.object(classify_papers, "call_llm", return_value=output):
            summary = classify_papers.classify(self.workspace, today="2026-02-01")
        self.assertEqual(summary["classified"], 1)
        self.assertEqual(list(self.stored()), ["arxiv:2601.00001"])
        self.assertTrue(summary["errors"])

    def test_a_failed_call_keeps_earlier_batches_and_reports_the_error(self):
        calls = iter([{"papers": [result("arxiv:2601.00001")]}, RuntimeError("You've hit your weekly limit")])

        def fake(_prompt):
            value = next(calls)
            if isinstance(value, Exception):
                raise value
            return value

        with patch.object(classify_papers, "call_llm", side_effect=fake):
            summary = classify_papers.classify(self.workspace, batch_size=1, today="2026-02-01")
        self.assertEqual(summary["classified"], 1)
        self.assertIn("weekly limit", summary["errors"][0])
        self.assertEqual(list(self.stored()), ["arxiv:2601.00001"])


class NoDefaultTests(unittest.TestCase):
    def record(self, title, text=""):
        return PaperRecord(ordinal=1, title=title, url=None, layer=None, fields={"abstract": text})

    def test_a_paper_matching_no_keyword_is_unclassified_not_specification(self):
        self.assertEqual(classify_topic(self.record("KV Cache Compression")), "unclassified")
        self.assertEqual(classify_topic(self.record("A schema for skills", "contract and schema")), "specification")

    def test_the_scout_leaves_the_layer_unassigned_when_nothing_matches(self):
        self.assertEqual(daily_scout._infer_layer({"title": "KV Cache Compression"}), daily_scout.UNASSIGNED_LAYER)
        self.assertEqual(daily_scout._infer_layer({"title": "A sandbox"}), "Layer 1 (Runtime-Level)")

    def test_the_scout_requires_a_subject_term_when_the_site_lists_any(self):
        paper = {"title": "An LLM agent benchmark", "url": "https://arxiv.org/abs/2601.00001"}
        on_subject = {**paper, "abstract": "We evaluate agents as recommenders."}
        with patch.object(daily_scout, "_RELEVANCE_TERMS", {"llm", "agent"}), \
                patch.object(daily_scout, "_IRRELEVANT_TERMS", set()), \
                patch.object(daily_scout, "_MIN_RELEVANCE_HITS", 2):
            with patch.object(daily_scout, "_REQUIRED_TERMS", set()):
                self.assertTrue(daily_scout._is_relevant_paper(paper))
            with patch.object(daily_scout, "_REQUIRED_TERMS", {"recommend"}):
                self.assertFalse(daily_scout._is_relevant_paper(paper))
                self.assertTrue(daily_scout._is_relevant_paper(on_subject))

    def test_fallback_topics_appear_only_when_a_paper_uses_them(self):
        clean = build_dashboard_data([PAPERS[2]])
        self.assertNotIn("unclassified", [topic["id"] for topic in clean["topic_mix"]])
        mixed = build_dashboard_data(PAPERS)
        self.assertEqual([topic["id"] for topic in mixed["topic_mix"]][-1], "unclassified")
        self.assertEqual([row["topic"] for row in mixed["topic_layer_matrix"]], [topic["id"] for topic in mixed["topic_mix"]])


class StoredClassificationTests(unittest.TestCase):
    def test_stored_classification_overrides_keywords_but_not_manual_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            report, log, classes = root / "report.md", root / "log.md", root / "classes.json"
            report.write_text("# Report\n", encoding="utf-8")
            log.write_text(
                "# Log\n\n## Run\n\n### New Papers (Found: 0707)\n"
                "1. **KV Cache Compression** (arXiv:2601.00002) — 2026. Score=7.45, Citations=279. "
                "URL: https://arxiv.org/abs/2601.00002 — **Layer 0 (Spec-Level)**\n"
                "2. **Skilldex** (arXiv:2601.00003) — 2026. Score=6.00, Citations=3. "
                "URL: https://arxiv.org/abs/2601.00003 — **Layer 0 (Spec-Level)**\n",
                encoding="utf-8",
            )
            before = {paper.title: paper for paper in collect_papers(report, log, classes)}
            self.assertEqual((before["KV Cache Compression"].topic, before["KV Cache Compression"].layers), ("unclassified", (0,)))
            classes.write_text(json.dumps({"papers": {
                before["KV Cache Compression"].paper_id: {"topic": "out_of_scope", "layers": []},
                before["Skilldex"].paper_id: {"topic": "runtime", "layers": [1]},
            }}), encoding="utf-8")
            after = {paper.title: paper for paper in collect_papers(report, log, classes)}
            self.assertEqual((after["KV Cache Compression"].topic, after["KV Cache Compression"].layers), ("out_of_scope", ()))
            self.assertEqual(after["Skilldex"].topic, "specification")


if __name__ == "__main__":
    unittest.main()
