#!/usr/bin/env python3
"""Build the knowledge-net page that links every registered research site.

``registry/sites.json`` lists the sites. Each site publishes a small public
index of its topics and papers (``site-index.json``). This script reads those
indexes and draws the net: two sites are linked when they hold the same paper
(same arXiv id or DOI), and more weakly when their topics share vocabulary.

A site in this repository is read from its ``index`` path; a site hosted
elsewhere is fetched from its ``index_url``. A site whose index cannot be read
is listed without links instead of stopping the build.

Usage:
    python scripts/build_hub.py --output ../site/hub
"""

from __future__ import annotations

import argparse
import json
import math
import re
import urllib.request
from html import escape
from itertools import combinations
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REGISTRY = REPO_ROOT / "registry" / "sites.json"
STOPWORDS = {
    "and", "the", "of", "in", "for", "to", "a", "an", "on", "with", "by", "that", "their", "its", "how",
    "based", "systems", "system", "research", "methods", "method", "studies", "study", "other", "them",
    "papers", "paper", "models", "model", "using", "from", "into", "what", "which", "they", "well",
}
TERM_LINK_MINIMUM = 3


def load_index(entry: dict, base: Path, timeout: int = 20) -> dict | None:
    local = entry.get("index")
    if local and (base / local).is_file():
        return json.loads((base / local).read_text(encoding="utf-8"))
    url = entry.get("index_url", "")
    if url.startswith("https://"):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "EvaPaper-hub/1"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read(5_000_000).decode("utf-8"))
        except Exception as exc:  # one unreachable site must not break the net
            print(f"[hub] could not read {entry.get('slug')}: {type(exc).__name__}: {exc}")
    return None


def terms(index: dict) -> set[str]:
    text = " ".join([index.get("scope", ""), *[topic["label"] for topic in index.get("topics", [])]])
    return {word for word in re.findall(r"[a-z][a-z-]{3,}", text.lower()) if word not in STOPWORDS}


def build_net(registry: list[dict], base: Path) -> dict:
    sites = []
    for entry in registry:
        index = load_index(entry, base) or {}
        sites.append({
            "slug": entry["slug"],
            "name": index.get("name") or entry.get("name") or entry["slug"],
            "headline": index.get("headline", ""),
            "scope": index.get("scope", ""),
            "href": entry.get("url") or index.get("url") or entry.get("path", ""),
            "updated": index.get("updated", ""),
            "paper_count": index.get("paper_count", 0),
            "topics": [topic["label"] for topic in index.get("topics", [])],
            "available": bool(index),
            "_papers": {paper["key"]: paper for paper in index.get("papers", [])},
            "_terms": terms(index) if index else set(),
        })
    links = []
    for left, right in combinations(sites, 2):
        shared = sorted(set(left["_papers"]) & set(right["_papers"]))
        common = sorted(left["_terms"] & right["_terms"])
        if not shared and len(common) < TERM_LINK_MINIMUM:
            continue
        links.append({
            "source": left["slug"], "target": right["slug"],
            "shared_papers": len(shared),
            "papers": [
                {"title": left["_papers"][key]["title"], "url": left["_papers"][key].get("url")}
                for key in shared[:25]
            ],
            "shared_terms": common[:12],
        })
    unique = set().union(*[set(site["_papers"]) for site in sites]) if sites else set()
    for site in sites:
        del site["_papers"], site["_terms"]
    return {"sites": sites, "links": links, "paper_count": len(unique)}


def _graph_svg(net: dict) -> str:
    sites, size, radius = net["sites"], 520, 190
    if not sites:
        return ""
    centre = size / 2
    position = {}
    for index, site in enumerate(sites):
        angle = 2 * math.pi * index / len(sites) - math.pi / 2
        spread = radius if len(sites) > 1 else 0
        position[site["slug"]] = (centre + spread * math.cos(angle), centre + spread * math.sin(angle))
    largest = max((site["paper_count"] for site in sites), default=1) or 1
    parts = [f'<svg viewBox="0 0 {size} {size}" role="img" aria-label="Sites and the links between them">']
    for link in net["links"]:
        (x1, y1), (x2, y2) = position[link["source"]], position[link["target"]]
        if link["shared_papers"]:
            width = min(2 + link["shared_papers"] / 2, 12)
            parts.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="#e4572e" stroke-width="{width:.1f}"><title>{link["shared_papers"]} shared papers</title></line>')
        else:
            parts.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="#706c63" stroke-width="1.5" stroke-dasharray="5 5"><title>Related topics</title></line>')
    for site in sites:
        x, y = position[site["slug"]]
        node = 14 + 26 * math.sqrt(site["paper_count"] / largest)
        label = escape(site["name"])
        anchor = "middle"
        parts.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{node:.0f}" fill="#17201f"><title>{label}: {site["paper_count"]} papers</title></circle>')
        parts.append(f'<text x="{x:.0f}" y="{y + node + 16:.0f}" text-anchor="{anchor}">{label}</text>')
    parts.append("</svg>")
    return "".join(parts)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RESEARCH KNOWLEDGE NET</title>
<style>
  :root {{ --ink:#17201f; --paper:#f3efe4; --panel:#fffdf6; --line:#c9c1b1; --muted:#706c63; --accent:#e4572e; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; color:var(--ink); background:var(--paper); font-family:"Avenir Next","Gill Sans",sans-serif; line-height:1.45; }}
  main {{ max-width:1180px; margin:0 auto; padding:28px 16px 60px; }}
  header {{ border-top:8px solid var(--ink); padding-top:18px; margin-bottom:22px; }}
  .kicker,.eyebrow {{ text-transform:uppercase; letter-spacing:.15em; font-size:11px; font-weight:800; }}
  h1 {{ font:700 clamp(36px,7vw,72px)/.95 Georgia,serif; letter-spacing:-.04em; margin:6px 0 10px; }}
  h2 {{ font:700 24px Georgia,serif; margin:4px 0 14px; }}
  h3 {{ font:700 19px Georgia,serif; margin:0 0 4px; }}
  .subtitle,.muted {{ color:var(--muted); }}
  .metrics {{ display:grid; grid-template-columns:repeat(3,1fr); gap:1px; background:var(--line); border:1px solid var(--line); margin-bottom:18px; }}
  .metric {{ background:var(--panel); padding:16px; }}
  .metric b {{ display:block; font:700 34px Georgia,serif; }}
  .grid {{ display:grid; grid-template-columns:1fr 1.1fr; gap:18px; align-items:start; }}
  .panel {{ background:var(--panel); border:1px solid var(--line); padding:20px; margin-bottom:18px; min-width:0; }}
  svg {{ width:100%; height:auto; }}
  svg text {{ font-size:13px; font-weight:700; fill:var(--ink); }}
  .site {{ border-top:1px solid var(--line); padding:14px 0; }}
  .site:first-of-type {{ border-top:0; padding-top:0; }}
  .site a {{ color:var(--ink); }}
  .tags span {{ display:inline-block; border:1px solid var(--line); padding:2px 7px; margin:4px 4px 0 0; font-size:11px; }}
  .link {{ border-top:1px solid var(--line); padding:12px 0; }}
  .link ul {{ margin:6px 0 0; padding-left:18px; font-size:14px; }}
  .legend {{ font-size:12px; color:var(--muted); margin-top:8px; }}
  .legend i {{ display:inline-block; width:26px; margin-right:6px; vertical-align:middle; }}
  code {{ background:#ece6d8; padding:1px 4px; }}
  a.start {{ display:inline-block; background:var(--ink); color:#fffdf6; padding:10px 16px; font-weight:800; text-decoration:none; }}
  @media (max-width:860px) {{ .grid,.metrics {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body>
<main>
  <header>
    <div class="kicker">Research knowledge net</div>
    <h1>Sites that grow together.</h1>
    <p class="subtitle">Each site follows one research area, built and kept up by the person who cares about it. They are linked here through the papers they have in common.</p>
  </header>
  <section class="metrics">
    <div class="metric"><span class="eyebrow">Sites</span><b>{site_count}</b></div>
    <div class="metric"><span class="eyebrow">Distinct papers</span><b>{paper_count}</b></div>
    <div class="metric"><span class="eyebrow">Links between sites</span><b>{link_count}</b></div>
  </section>
  <section class="grid">
    <div>
      <article class="panel"><div class="eyebrow">Map</div><h2>How the sites connect</h2>{graph}
        <p class="legend"><i style="border-top:4px solid #e4572e"></i>shared papers &nbsp; <i style="border-top:2px dashed #706c63"></i>related topics only</p></article>
      <article class="panel"><div class="eyebrow">Connections</div><h2>What links them</h2>{links}</article>
    </div>
    <div>
      <article class="panel"><div class="eyebrow">Directory</div><h2>Sites in the net</h2>{sites}</article>
      <article class="panel"><div class="eyebrow">Join</div><h2>Add your research area</h2>
        <p>Describe your topic, or answer a short interview with an AI, and you get a site for it, built on your own LLM access: an API key, or a Claude, Copilot or Azure sign-in through GitHub.</p>
        <p><a class="start" href="../build/">Start a research site</a></p>
        <p class="muted">Publish it from your own copy of the project, then open a pull request that adds your site to <code>registry/sites.json</code>.</p>
        <p class="muted">Every site in the net is public. Paper data comes from open scholarly indexes.</p></article>
    </div>
  </section>
</main>
</body>
</html>
"""


def render(net: dict) -> str:
    names = {site["slug"]: site["name"] for site in net["sites"]}
    site_blocks = []
    for site in net["sites"]:
        title = escape(site["name"])
        if site["href"]:
            title = f'<a href="{escape(site["href"], quote=True)}">{title}</a>'
        detail = (
            f'{site["paper_count"]} papers · updated {escape(site["updated"])}' if site["available"]
            else "Its index could not be read when this page was built."
        )
        tags = "".join(f"<span>{escape(topic)}</span>" for topic in site["topics"])
        site_blocks.append(
            f'<div class="site"><h3>{title}</h3><div>{escape(site["headline"])}</div>'
            f'<div class="muted">{detail}</div><div class="tags">{tags}</div></div>'
        )
    link_blocks = []
    for link in sorted(net["links"], key=lambda item: -item["shared_papers"]):
        heading = f'{escape(names[link["source"]])} ↔ {escape(names[link["target"]])}'
        if link["shared_papers"]:
            items = "".join(
                f'<li><a href="{escape(paper["url"], quote=True)}">{escape(paper["title"])}</a></li>' if paper.get("url")
                else f'<li>{escape(paper["title"])}</li>'
                for paper in link["papers"]
            )
            more = link["shared_papers"] - len(link["papers"])
            tail = f'<div class="muted">and {more} more</div>' if more > 0 else ""
            body = f'<div class="muted">{link["shared_papers"]} shared papers</div><ul>{items}</ul>{tail}'
        else:
            body = f'<div class="muted">No shared papers yet. Related topics: {escape(", ".join(link["shared_terms"]))}</div>'
        link_blocks.append(f'<div class="link"><h3>{heading}</h3>{body}</div>')
    return PAGE.format(
        site_count=len(net["sites"]), paper_count=net["paper_count"], link_count=len(net["links"]),
        graph=_graph_svg(net),
        links="".join(link_blocks) or '<p class="muted">No links yet. They appear when two sites hold the same paper.</p>',
        sites="".join(site_blocks) or '<p class="muted">No sites are registered yet.</p>',
    )


def build(registry_path: Path, output: Path) -> dict:
    registry = json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.is_file() else []
    net = build_net(registry, registry_path.parent.parent)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(render(net), encoding="utf-8")
    (output / "net.json").write_text(json.dumps(net, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return net


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the knowledge-net page")
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "site" / "hub")
    args = parser.parse_args()
    net = build(args.registry, args.output)
    print(f"[hub] {len(net['sites'])} sites, {len(net['links'])} links, {net['paper_count']} distinct papers -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
