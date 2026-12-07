import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import daily_scout
from build_site import PUBLIC_FILES, build_site
from governance_dashboard import write_dashboard
from paper_corpus import build_index
from workspace_config import DEFAULT_WORKSPACE


class ScoutPublishingTests(unittest.TestCase):
    def test_same_day_reruns_get_distinct_toc_targets(self):
        heading = "## November 27, 2026 Scout Update"
        content = f"{heading}\n\n{heading} (run 2)\n"
        self.assertEqual(daily_scout._unique_heading(heading, content), f"{heading} (run 3)")

    def test_only_real_arxiv_urls_supply_arxiv_ids(self):
        self.assertEqual(daily_scout._extract_arxiv_id({"url": "https://arxiv.org/abs/2605.12345v2"}), "2605.12345")
        for url in ("https://doi.org/10.1145/3711896.3736570", "https://arxiv.org.evil.test/abs/2605.12345"):
            self.assertEqual(daily_scout._extract_arxiv_id({"url": url}), "")

    def test_relevance_requires_a_clickable_web_url(self):
        paper = {"title": "LLM agent evaluation benchmark"}
        for url in ("", "javascript:alert(1)", "https://"):
            self.assertFalse(daily_scout._is_relevant_paper({**paper, "url": url}))
        self.assertTrue(daily_scout._is_relevant_paper({**paper, "url": "https://doi.org/10.1/test"}))

    def test_all_deliverables_include_all_relevant_papers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = replace(DEFAULT_WORKSPACE, root=root, report_md=root / "report.md", scout_log=root / "scout.md")
            workspace.report_md.write_text("# Report\n\n#### Scout History (newest first)\n\n- [Old](#old)\n\n### July 7, 2026 scout addendum\n\nOld\n", encoding="utf-8")
            synthesis = root / "Agent_Governance_Three_Questions_Synthesis.md"
            synthesis.write_text("# Questions\n\n#### Table of Contents\n\n- [Old](#old)\n\n## July 7, 2026 Scout Update\nOld\n", encoding="utf-8")
            html = root / "ai-agent-governance-research.html"
            html.write_text('<html><body><section id="papers"><div class="papers-scroll"></div></section></body></html>', encoding="utf-8")
            papers = [{"title": f"LLM agent evaluation {i} & results", "url": f"https://example.org/{i}?a=1&b=2", "year": 2026} for i in range(25)]

            def dashboard(report, log):
                return write_dashboard(report, log, root / "dashboard.json", root / "dashboard.html", root / "missing.json")

            with patch.object(daily_scout, "DEFAULT_WORKSPACE", workspace), patch("governance_dashboard.write_dashboard", side_effect=dashboard), patch("paper_corpus.build_index", side_effect=lambda: build_index(workspace.report_md, root / "corpus.json", workspace.scout_log)):
                daily_scout.integrate_all(papers + [{"title": "Cancer imaging", "url": "https://example.org/rejected"}])

            for path in (workspace.report_md, synthesis, workspace.scout_log):
                text = path.read_text(encoding="utf-8")
                self.assertIn(papers[-1]["title"], text)
                self.assertNotIn("Cancer imaging", text)
            text = synthesis.read_text(encoding="utf-8")
            self.assertLess(text.index("Scout Update: 25 papers"), text.index("- [Old]"))
            self.assertLess(text.index("New papers"), text.index("## July 7"))
            cards = html.read_text(encoding="utf-8")
            self.assertEqual(cards.count('class="paper-card '), 25)
            self.assertIn("&amp; results", cards)
            self.assertIn("?a=1&amp;b=2", cards)
            self.assertLess(cards.index('class="papers-scroll"'), cards.index('class="paper-card '))
            self.assertIn(papers[-1]["title"], (root / "dashboard.html").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((root / "corpus.json").read_text())["paper_count"], 25)

    def test_discovery_does_not_checkpoint_unpublished_candidates(self):
        papers = [{"title": f"Paper {i}", "url": f"https://example.org/{i}"} for i in range(35)]
        with patch.object(daily_scout, "load_seen_papers", return_value=set()), patch.object(daily_scout, "save_seen_papers") as save, patch.object(daily_scout, "discover_from_query", return_value={"seeds": [], "candidates": papers}), patch.object(daily_scout, "discover_recent", return_value={"candidates": []}):
            report = daily_scout.run_daily_scout(topics=["test"])
        save.assert_not_called()
        self.assertEqual(len(report["top_papers"]), 30)

    def test_new_papers_get_reserved_places_ahead_of_higher_scoring_ones(self):
        established = [{"title": f"Cited {i}", "url": f"https://example.org/c{i}", "score": 9.0} for i in range(40)]
        recent = [
            {"title": f"Recent {i}", "url": f"https://example.org/r{i}", "score": 1.0, "abstract": "x"}
            for i in range(15)
        ] + [{"title": "Cited 0", "url": "https://arxiv.org/abs/2601.00001", "score": 1.0}]
        with patch.object(daily_scout, "load_seen_papers", return_value={"https://example.org/r0"}), \
                patch.object(daily_scout, "known_titles", return_value={"recent 1"}), \
                patch.object(daily_scout, "_is_relevant_paper", return_value=True), \
                patch.object(daily_scout, "discover_from_query", return_value={"seeds": [], "candidates": established}), \
                patch.object(daily_scout, "discover_recent", return_value={"candidates": recent}):
            report = daily_scout.run_daily_scout(topics=["test"])
        titles = [paper["title"] for paper in report["top_papers"]]
        self.assertEqual(len(titles), daily_scout.DAILY_LIMIT)
        self.assertEqual(len(set(titles)), len(titles))
        self.assertEqual(titles[:daily_scout.FRESH_SLOTS], [f"Recent {i}" for i in range(2, 12)])
        self.assertEqual(report["fresh_papers"], daily_scout.FRESH_SLOTS)
        self.assertNotIn("Recent 0", titles)   # seen on an earlier day
        self.assertNotIn("Recent 1", titles)   # already in the scout log

    def test_failed_integration_does_not_advance_seen_state(self):
        report = {"errors": [], "total_seeds": 1, "top_papers": [{"title": "New"}]}
        with patch.object(sys, "argv", ["daily_scout"]), patch.object(daily_scout, "run_daily_scout", return_value=report), patch.object(daily_scout, "save_report"), patch.object(daily_scout, "integrate_all", side_effect=RuntimeError("generation failed")), patch.object(daily_scout, "save_seen_papers") as save:
            with self.assertRaisesRegex(RuntimeError, "generation failed"):
                daily_scout.main()
        save.assert_not_called()

    def test_provider_outage_fails_instead_of_publishing_success(self):
        report = {"errors": ["provider unavailable"], "total_seeds": 0, "top_papers": []}
        with patch.object(sys, "argv", ["daily_scout"]), patch.object(daily_scout, "run_daily_scout", return_value=report), patch.object(daily_scout, "save_report"), patch.object(daily_scout, "save_seen_papers") as save:
            with self.assertRaisesRegex(RuntimeError, "All discovery providers failed"):
                daily_scout.main()
        save.assert_not_called()

    def test_dashboard_generation_errors_propagate(self):
        with patch("governance_dashboard.write_dashboard", side_effect=RuntimeError("invalid corpus")):
            with self.assertRaisesRegex(RuntimeError, "invalid corpus"):
                daily_scout.regenerate_dashboard()


class SiteBuildTests(unittest.TestCase):
    def test_only_public_files_are_staged_and_dashboard_is_the_landing_page(self):
        with tempfile.TemporaryDirectory() as temp:
            source, output = Path(temp) / "source", Path(temp) / "site"
            source.mkdir()
            for name in PUBLIC_FILES:
                (source / name).write_text(name, encoding="utf-8")
            (source / "private.txt").write_text("Do not publish", encoding="utf-8")
            build_site(source, output)
            self.assertEqual({p.name for p in output.iterdir()}, {*PUBLIC_FILES, "index.html", "staticwebapp.config.json"})
            self.assertEqual((output / "index.html").read_bytes(), (source / "governance-dashboard.html").read_bytes())
            with self.assertRaises(FileExistsError):
                build_site(source, output)

    def test_missing_deliverable_stops_site_build(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(FileNotFoundError):
                build_site(Path(temp), Path(temp) / "site")


if __name__ == "__main__":
    unittest.main()
