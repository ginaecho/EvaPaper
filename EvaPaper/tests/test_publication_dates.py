import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import publication_dates
from governance_dashboard import HTML_TEMPLATE, DashboardPaper, build_dashboard_data
from workspace_config import DEFAULT_WORKSPACE

PAPERS = [
    DashboardPaper("arxiv:2601.00001", "Alpha", "https://arxiv.org/abs/2601.00001v2", date(2026, 1, 1), "specification", (0,)),
    DashboardPaper("doi-org:beta", "Beta", "https://doi.org/10.48550/arXiv.2601.00002", date(2026, 1, 2), "runtime", (1,)),
    DashboardPaper("doi-org:gamma", "Gamma", "https://doi.org/10.1109/ACCESS.2025.123", date(2026, 1, 3), "evaluation", (2,)),
    DashboardPaper("github:delta", "Delta", "https://github.com/example/delta", date(2026, 1, 4), "policy", ()),
]


class LookupKeyTests(unittest.TestCase):
    def test_arxiv_ids_come_from_arxiv_urls_arxiv_dois_and_paper_ids(self):
        key = publication_dates.lookup_key
        self.assertEqual(key("x", "https://arxiv.org/abs/2601.00001v2"), ("arxiv", "2601.00001"))
        self.assertEqual(key("x", "https://doi.org/10.48550/arXiv.2601.00002"), ("arxiv", "2601.00002"))
        self.assertEqual(key("arxiv:2402.09418", None), ("arxiv", "2402.09418"))

    def test_other_dois_are_lowercased_and_non_scholarly_urls_have_no_key(self):
        key = publication_dates.lookup_key
        self.assertEqual(key("x", "https://doi.org/10.1109/ACCESS.2025.123"), ("doi", "10.1109/access.2025.123"))
        self.assertEqual(key("x", "https://doi.org/10.1145/3711896.3736570"), ("doi", "10.1145/3711896.3736570"))
        self.assertIsNone(key("github:delta", "https://github.com/example/delta"))
        self.assertIsNone(key("owasp:top-10", None))


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.workspace = replace(DEFAULT_WORKSPACE, root=root, publication_dates=root / "dates.json")
        collect = patch.object(publication_dates, "collect_papers", return_value=PAPERS)
        collect.start()
        self.addCleanup(collect.stop)

    def run_update(self, arxiv, openalex, **kwargs):
        with patch.object(publication_dates, "fetch_arxiv_dates", side_effect=arxiv) as a, \
                patch.object(publication_dates, "fetch_openalex_dates", side_effect=openalex) as o:
            summary = publication_dates.update_cache(self.workspace, **kwargs)
        return summary, a, o

    def test_dates_are_cached_and_only_missing_papers_are_looked_up_again(self):
        summary, arxiv, openalex = self.run_update(
            lambda ids: {"2601.00001": "2026-01-05", "2601.00002": "2026-01-06"}, lambda dois: {},
        )
        arxiv.assert_called_once_with(["2601.00001", "2601.00002"])
        openalex.assert_called_once_with(["10.1109/access.2025.123"])
        self.assertEqual((summary["dated"], summary["without_identifier"]), (2, 1))
        summary, arxiv, openalex = self.run_update(
            lambda ids: {}, lambda dois: {"10.1109/access.2025.123": "2025-02-01"},
        )
        arxiv.assert_not_called()
        dates = json.loads(self.workspace.publication_dates.read_text(encoding="utf-8"))["dates"]
        self.assertEqual(dates["doi-org:beta"], {"date": "2026-01-06", "source": "arxiv"})
        self.assertEqual(dates["doi-org:gamma"], {"date": "2025-02-01", "source": "openalex"})
        self.assertNotIn("github:delta", dates)

    def test_provider_outage_keeps_existing_dates_and_reports_the_error(self):
        self.run_update(lambda ids: {"2601.00001": "2026-01-05"}, lambda dois: {})

        def outage(_):
            raise OSError("service unavailable")

        summary, _, _ = self.run_update(outage, outage, refresh=True)
        self.assertEqual(len(summary["errors"]), 2)
        dates = json.loads(self.workspace.publication_dates.read_text(encoding="utf-8"))["dates"]
        self.assertEqual(dates["arxiv:2601.00001"]["date"], "2026-01-05")

    def test_arxiv_feed_is_parsed_to_first_submission_dates(self):
        feed = (
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2601.00001v3</id>'
            "<published>2026-01-05T10:00:00Z</published></entry></feed>"
        )
        with patch.object(publication_dates, "_http_text", return_value=feed):
            self.assertEqual(publication_dates.fetch_arxiv_dates(["2601.00001"]), {"2601.00001": "2026-01-05"})


class DashboardTests(unittest.TestCase):
    def test_published_dates_reach_the_inventory_without_changing_the_corpus_fingerprint(self):
        dates = {"arxiv:2601.00001": {"date": "2026-01-05", "source": "arxiv"}}
        plain, dated = build_dashboard_data(PAPERS), build_dashboard_data(PAPERS, None, dates)
        by_id = {paper["id"]: paper for paper in dated["papers"]}
        self.assertEqual(by_id["arxiv:2601.00001"]["published"], "2026-01-05")
        self.assertIsNone(by_id["github:delta"]["published"])
        self.assertEqual(
            plain["analysis_freshness"]["corpus_fingerprint"], dated["analysis_freshness"]["corpus_fingerprint"],
        )

    def test_topic_layer_matrix_counts_each_layer_of_a_multi_layer_paper(self):
        papers = [*PAPERS, DashboardPaper("x:multi", "Multi", None, date(2026, 1, 5), "runtime", (1, 3))]
        data = build_dashboard_data(papers)
        rows = {row["topic"]: row for row in data["topic_layer_matrix"]}
        self.assertEqual([row["topic"] for row in data["topic_layer_matrix"]], [t["id"] for t in data["topic_mix"]])
        self.assertEqual((rows["runtime"]["papers"], rows["runtime"]["layers"]), (2, [0, 2, 0, 1]))
        self.assertEqual((rows["policy"]["layers"], rows["policy"]["no_layer"]), ([0, 0, 0, 0], 1))
        self.assertEqual(sum(row["papers"] for row in rows.values()), len(papers))
        self.assertIn('id="matrix"', HTML_TEMPLATE)

    def test_summary_panels_link_to_the_inventory(self):
        for marker in ('class="layer" data-layer=', 'class="trend-hit" data-topic=', 'class="signal" data-topic='):
            self.assertIn(marker, HTML_TEMPLATE)
        self.assertIn('["legend","trend","signals"].forEach', HTML_TEMPLATE)

    def test_inventory_has_filters_ranking_and_a_single_heading(self):
        self.assertNotIn("Evidence ledger", HTML_TEMPLATE)
        for control in ("inv-topic", "inv-layer", "inv-found", "inv-published", "inv-sort"):
            self.assertIn(f'id="{control}"', HTML_TEMPLATE)
        self.assertIn('data-sort="published"', HTML_TEMPLATE)


if __name__ == "__main__":
    unittest.main()
