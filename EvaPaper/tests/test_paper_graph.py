import unittest
from unittest.mock import patch

from paper_graph import ArxivClient, discover_from_query


class PaperGraphTests(unittest.TestCase):
    def test_arxiv_query_syntax_keeps_phrase_and_bigrams(self):
        query = ArxivClient._query_syntax("agent governance skill markdown validation")

        self.assertIn('all:"agent governance skill markdown validation"', query)
        self.assertIn('all:"agent governance"', query)
        self.assertIn("all:agent AND all:governance AND all:skill", query)

    def test_discovery_uses_arxiv_when_openalex_is_unavailable(self):
        arxiv_paper = {
            "paperId": "arXiv:2606.31272v1",
            "title": "The Decomposition Is the Fingerprint: Per-Component Identity for Agent Skills",
            "year": 2026,
            "abstract": "Skill identity paper.",
            "citationCount": 0,
            "url": "http://arxiv.org/abs/2606.31272v1",
            "topics": ["cs.CR"],
        }

        with patch("paper_graph.OpenAlexClient.search_works", side_effect=RuntimeError("openalex down")):
            with patch("paper_graph.ArxivClient.search_papers", return_value=[arxiv_paper]):
                with patch("paper_graph.SemanticScholarClient.search_papers", side_effect=RuntimeError("s2 limited")):
                    result = discover_from_query("agent governance skill markdown validation", seed_limit=5)

        self.assertEqual(len(result["seeds"]), 1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["source"], "arxiv")
        self.assertIn("arxiv_live_search", result["candidates"][0]["matched_edges"])
        self.assertTrue(any("openalex search failed" in error for error in result["provider_errors"]))
        self.assertTrue(any("semantic scholar search failed" in error for error in result["provider_errors"]))


if __name__ == "__main__":
    unittest.main()


class RecentSearchTests(unittest.TestCase):
    def test_strict_arxiv_syntax_requires_every_word(self):
        from paper_graph import ArxivClient
        self.assertEqual(
            ArxivClient._strict_syntax("personalized LLM agents for user history"),
            "all:personalized AND all:llm AND all:agents AND all:user AND all:history",
        )

    def test_recent_search_keeps_only_the_window_and_merges_both_indexes(self):
        from datetime import date
        from paper_graph import discover_recent
        openalex_work = {
            "id": "https://openalex.org/W1", "display_name": "A New Paper", "publication_year": 2026,
            "cited_by_count": 0, "doi": "https://doi.org/10.48550/arxiv.2611.00001",
        }
        arxiv_new = {"paperId": "arXiv:2611.00001v1", "title": "A new paper", "year": 2026, "published": "2026-11-20",
                     "url": "http://arxiv.org/abs/2611.00001v1", "citationCount": 0}
        arxiv_other = {**arxiv_new, "paperId": "arXiv:2611.00002v1", "title": "Another new paper",
                       "url": "http://arxiv.org/abs/2611.00002v1"}
        arxiv_old = {**arxiv_new, "paperId": "arXiv:2601.00003v1", "title": "An old paper", "published": "2026-01-05"}
        with patch("paper_graph.OpenAlexClient.search_works", return_value=[openalex_work]) as search, \
                patch("paper_graph.ArxivClient.search_papers", return_value=[arxiv_new, arxiv_other, arxiv_old]) as arxiv:
            result = discover_recent("new paper", days=45, today=date(2026, 12, 7))
        self.assertEqual(search.call_args.kwargs["from_date"], "2026-10-23")
        self.assertTrue(arxiv.call_args.kwargs["strict"])
        self.assertEqual([c["title"] for c in result["candidates"]], ["A New Paper", "Another new paper"])
        self.assertEqual(result["candidates"][0]["matched_edges"], ["recent_search"])

    def test_recent_search_survives_an_index_that_is_down(self):
        from paper_graph import discover_recent
        with patch("paper_graph.OpenAlexClient.search_works", side_effect=RuntimeError("down")), \
                patch("paper_graph.ArxivClient.search_papers", return_value=[]):
            result = discover_recent("anything")
        self.assertEqual(result["candidates"], [])
        self.assertTrue(any("openalex recent search failed" in error for error in result["provider_errors"]))
