import shutil
import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from governance_dashboard import (
    DashboardPaper,
    HTML_TEMPLATE,
    _paper_id,
    build_association_graph,
    build_dashboard_data,
    build_knowledge_wiki,
)


class GraphControlTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to exercise dashboard JavaScript")
    def test_zoom_buttons_wheel_limits_and_reset(self):
        result = subprocess.run(
            ["node", "-e", r"""
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs");
const html=fs.readFileSync(0,"utf8"),start=html.indexOf("const graph=data.association_graph");
const script=html.slice(start,html.indexOf("</script>",start));
const elements=new Map();
const document={getElementById(id){
  if(!elements.has(id))elements.set(id,{
    innerHTML:"",value:"15%",style:{},events:{},
    classList:{add(){},remove(){}},
    addEventListener(name,handler){this.events[name]=handler;},
    getBoundingClientRect(){return {left:25,top:50,width:900,height:460};},
    getContext(){return new Proxy({},{get:()=>()=>{}});}
  });
  return elements.get(id);
}};
vm.runInNewContext(script+`
  const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,a+" != "+b);
  const click=id=>document.getElementById(id).events.click();
  const original=view.scale;
  close(original,.15);assert.equal(graphZoom.value,"15%");
  click("graph-zoom-in");assert.ok(view.scale>original);
  assert.equal(graphZoom.value,Math.round(view.scale*100)+"%");
  click("graph-zoom-out");close(view.scale,original);
  for(let i=0;i<100;i++)click("graph-zoom-out");
  close(view.scale,.05);assert.equal(graphZoom.value,"5%");
  for(let i=0;i<100;i++)click("graph-zoom-in");
  close(view.scale,3.5);assert.equal(graphZoom.value,"350%");
  view={x:120,y:-60,scale:.75};
  const center=world(475,280);
  click("graph-zoom-in");
  close(world(475,280).x,center.x);close(world(475,280).y,center.y);
  const pointer=world(175,225);
  let prevented=false;
  canvas.events.wheel({clientX:175,clientY:225,deltaY:-1,preventDefault(){prevented=true;}});
  assert.ok(prevented);
  close(world(175,225).x,pointer.x);close(world(175,225).y,pointer.y);
  click("graph-reset");
  close(view.scale,original);close(view.x,0);close(view.y,0);
  assert.equal(graphZoom.value,Math.round(original*100)+"%");
`,{
  assert,document,data:{association_graph:{nodes:[],edges:[],node_count:0,edge_count:0,method:"test"},topic_mix:[]},
  window:{devicePixelRatio:1,addEventListener(){}},requestAnimationFrame(){}
});
"""],
            input=HTML_TEMPLATE,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


class DashboardDataTests(unittest.TestCase):
    def test_analysis_older_than_latest_scout_is_explicitly_stale(self):
        papers = [DashboardPaper("arxiv:a", "New evidence", None, date(2026, 11, 27), "runtime", (1,))]
        analysis = {
            "generated_at": "2026-06-12",
            "corpus_snapshot": {"latest_scout": "2026-06-13", "graph_nodes": 52},
            "opportunities": [],
        }

        data = build_dashboard_data(papers, analysis)

        self.assertEqual(data["analysis_freshness"]["status"], "stale")
        self.assertEqual(data["analysis_freshness"]["latest_scout"], "2026-11-27")
        self.assertEqual(data["analysis_freshness"]["analyzed_latest_scout"], "2026-06-13")
        self.assertIn("OUTDATED ANALYSIS", data["analysis_freshness"]["message"])
        self.assertIn("regenerates the analysis with an LLM", data["analysis_freshness"]["message"])
        self.assertEqual(data["research_opportunities"]["generated_at"], "2026-06-12")

    def test_same_day_corpus_edits_invalidate_analysis_without_relabeling_it(self):
        papers = [DashboardPaper("arxiv:a", "Evidence", None, date(2026, 11, 27), "runtime", (1,), summary="Original summary")]
        fingerprint = build_dashboard_data(papers)["analysis_freshness"]["corpus_fingerprint"]
        analysis = {
            "generated_at": "2026-11-27",
            "corpus_snapshot": {"latest_scout": "2026-11-27", "graph_nodes": 1, "corpus_fingerprint": fingerprint},
            "opportunities": [],
        }

        current = build_dashboard_data(papers, analysis)
        changed = build_dashboard_data([replace(papers[0], summary="Corrected evidence")], analysis)

        self.assertEqual(current["analysis_freshness"]["status"], "current")
        self.assertEqual(changed["analysis_freshness"]["status"], "stale")
        self.assertEqual(changed["research_opportunities"], analysis)

    def test_missing_analysis_is_not_presented_as_current(self):
        data = build_dashboard_data([])

        self.assertEqual(data["analysis_freshness"]["status"], "missing")

    def test_out_of_scope_papers_are_not_published(self):
        papers = [
            DashboardPaper("arxiv:a", "Kept", None, date(2026, 6, 1), "runtime", (1,)),
            DashboardPaper("arxiv:b", "Unrelated", None, date(2026, 6, 2), "out_of_scope", ()),
        ]

        data = build_dashboard_data(papers)

        self.assertEqual((data["paper_count"], data["screened_out_count"]), (1, 1))
        self.assertEqual([paper["title"] for paper in data["papers"]], ["Kept"])
        self.assertNotIn("out_of_scope", [topic["id"] for topic in data["topic_mix"]])
        self.assertNotIn("out_of_scope", [row["topic"] for row in data["topic_layer_matrix"]])
        self.assertAlmostEqual(sum(topic["ratio"] for topic in data["topic_mix"]), 1.0)
        self.assertEqual([run["date"] for run in data["runs"]], ["2026-06-01"])
        self.assertNotIn("out_of_scope", data["runs"][0]["cumulative_topics"])
        self.assertEqual([node["title"] for node in data["association_graph"]["nodes"]], ["Kept"])
        self.assertIn("found 1 entry that the classifier judged outside", data["methodology"]["ratio"])
        self.assertNotIn("judged outside", build_dashboard_data(papers[:1])["methodology"]["ratio"])

    def test_screening_a_paper_out_does_not_make_the_gap_analysis_stale(self):
        papers = [
            DashboardPaper("arxiv:a", "Kept", None, date(2026, 6, 1), "runtime", (1,)),
            DashboardPaper("arxiv:b", "Unrelated", None, date(2026, 6, 2), "out_of_scope", ()),
        ]
        freshness = build_dashboard_data(papers)["analysis_freshness"]
        analysis = {
            "generated_at": "2026-06-02",
            "corpus_snapshot": {
                "latest_scout": freshness["latest_scout"], "graph_nodes": 2,
                "corpus_fingerprint": freshness["corpus_fingerprint"],
            },
            "opportunities": [],
        }

        self.assertEqual(build_dashboard_data(papers, analysis)["analysis_freshness"]["status"], "current")

    def test_topic_ratios_sum_to_one(self):
        papers = [
            DashboardPaper("arxiv:a", "A", None, date(2026, 5, 30), "specification", (0,)),
            DashboardPaper("arxiv:b", "B", None, date(2026, 6, 1), "runtime", (1,)),
            DashboardPaper("arxiv:c", "C", None, date(2026, 6, 1), "runtime", (1, 2)),
        ]

        data = build_dashboard_data(papers)

        self.assertEqual(data["paper_count"], 3)
        self.assertAlmostEqual(sum(item["ratio"] for item in data["topic_mix"]), 1.0)
        self.assertEqual(data["runs"][-1]["cumulative"], 3)
        self.assertEqual(data["layer_mix"][1]["count"], 2)
        self.assertEqual(data["layer_mix"][2]["count"], 1)

    def test_paper_id_normalizes_arxiv_urls_and_labels(self):
        self.assertEqual(_paper_id("arXiv:2605.03159"), "arxiv:2605.03159")
        self.assertEqual(
            _paper_id("https://arxiv.org/abs/2605.03159"),
            "arxiv:2605.03159",
        )

    def test_association_graph_keeps_labeled_neighbors(self):
        papers = [
            DashboardPaper(
                "arxiv:a", "A", None, date(2026, 5, 30), "runtime", (1,), ("audit", "policy")
            ),
            DashboardPaper(
                "arxiv:b", "B", None, date(2026, 6, 1), "runtime", (1, 2), ("audit", "trace")
            ),
            DashboardPaper(
                "arxiv:c", "C", None, date(2026, 6, 1), "identity", (3,), ("provenance",)
            ),
        ]

        graph = build_association_graph(papers)

        self.assertEqual(graph["node_count"], 3)
        self.assertEqual(graph["edge_count"], 1)
        self.assertIn("same topic", graph["edges"][0]["reason"])
        self.assertIn("audit", graph["edges"][0]["shared_terms"])

    def test_wiki_has_overview_topic_layer_and_paper_pages(self):
        papers = [
            DashboardPaper(
                "arxiv:a", "A", None, date(2026, 5, 30), "runtime", (1,), ("audit",)
            ),
            DashboardPaper(
                "arxiv:b", "B", None, date(2026, 6, 1), "runtime", (1, 2), ("trace",)
            ),
        ]
        graph = build_association_graph(papers)

        wiki = build_knowledge_wiki(papers, graph)

        self.assertEqual(wiki["page_count"], 14)
        page_ids = {page["id"] for page in wiki["pages"]}
        self.assertIn("overview", page_ids)
        self.assertIn("topic:runtime", page_ids)
        self.assertIn("layer:1", page_ids)
        self.assertIn("arxiv:a", page_ids)


if __name__ == "__main__":
    unittest.main()
