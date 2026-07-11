"""CLI: build the citation graph for one CFR part and render it as HTML.

Usage:
    python visualize.py <title> <part> [--out graph.html] [--date YYYY-MM-DD]

The output is a single self-contained HTML file. D3 is loaded from cdnjs;
open the file in any browser and you'll get a force-directed graph:

  - node size ~ in-degree
  - orphans (no in/out edges) in a distinct color
  - dangling-target ghosts (referenced but missing) rendered as red dashed
  - hover a node to see its section heading and metrics
"""
from __future__ import annotations

import argparse
import json
import string
import sys
from pathlib import Path

# Reuse the exact same graph-building code the MCP tools use so the
# visualization can't drift from what the LLM sees.
import server  # noqa: E402


_TEMPLATE = string.Template(r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>eCFR Cartography — Title $title, Part $part</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.8.5/d3.min.js"></script>
<style>
  html, body { margin: 0; padding: 0; background: #0e1116; color: #e6edf3;
               font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
  header { padding: 14px 20px; border-bottom: 1px solid #21262d; display: flex;
           gap: 24px; align-items: baseline; }
  h1 { font-size: 15px; font-weight: 600; margin: 0; letter-spacing: 0.02em; }
  header .meta { color: #8b949e; font-size: 12px; }
  header .legend { margin-left: auto; display: flex; gap: 14px; font-size: 12px; }
  header .legend span::before { content: ""; display: inline-block; width: 10px;
                                height: 10px; border-radius: 50%; margin-right: 6px;
                                vertical-align: middle; }
  header .legend .connected::before { background: #58a6ff; }
  header .legend .orphan::before { background: #f0883e; }
  header .legend .ghost::before { background: #f85149; border: 1px dashed #f85149;
                                  background: transparent; }
  svg { width: 100vw; height: calc(100vh - 52px); display: block; }
  .link { stroke: #30363d; stroke-opacity: 0.7; }
  .link.dangling { stroke: #f85149; stroke-dasharray: 4,4; stroke-opacity: 0.9; }
  .node { cursor: pointer; }
  .node text { fill: #e6edf3; font-size: 10px; pointer-events: none; }
  .tooltip { position: absolute; background: #161b22; color: #e6edf3;
             padding: 8px 10px; border: 1px solid #30363d; border-radius: 6px;
             font-size: 12px; pointer-events: none; opacity: 0; max-width: 320px; }
</style>
</head>
<body>
<header>
  <h1>eCFR Cartography</h1>
  <span class="meta">Title $title · Part $part · $date · $node_count sections · $edge_count edges</span>
  <div class="legend">
    <span class="connected">connected</span>
    <span class="orphan">orphan</span>
    <span class="ghost">dangling target</span>
  </div>
</header>
<div class="tooltip" id="tt"></div>
<svg></svg>
<script>
const DATA = $data;

const width = window.innerWidth;
const height = window.innerHeight - 52;

const nodeById = new Map(DATA.nodes.map(n => [n.id, n]));
const missing = new Set();
for (const e of DATA.edges) {
  if (!nodeById.has(e.target)) missing.add(e.target);
}
for (const id of missing) {
  const ghost = { id, heading: "(missing target — candidate stale reference)",
                  in_degree: 0, orphan: false, ghost: true };
  DATA.nodes.push(ghost);
  nodeById.set(id, ghost);
}

const svg = d3.select("svg");
const g = svg.append("g");
svg.call(d3.zoom().scaleExtent([0.2, 5]).on("zoom", ev => g.attr("transform", ev.transform)));

const link = g.append("g").selectAll("line")
  .data(DATA.edges).join("line")
  .attr("class", d => "link" + (missing.has(d.target) ? " dangling" : ""))
  .attr("stroke-width", 1);

const node = g.append("g").selectAll("g")
  .data(DATA.nodes).join("g").attr("class", "node")
  .call(d3.drag()
    .on("start", (ev, d) => { if (!ev.active) sim.alphaTarget(0.3).restart();
                              d.fx = d.x; d.fy = d.y; })
    .on("drag",  (ev, d) => { d.fx = ev.x; d.fy = ev.y; })
    .on("end",   (ev, d) => { if (!ev.active) sim.alphaTarget(0);
                              d.fx = null; d.fy = null; }));

node.append("circle")
  .attr("r", d => d.ghost ? 5 : 4 + Math.sqrt(d.in_degree) * 2.6)
  .attr("fill", d => d.ghost ? "transparent" : (d.orphan ? "#f0883e" : "#58a6ff"))
  .attr("stroke", d => d.ghost ? "#f85149" : "#0e1116")
  .attr("stroke-width", d => d.ghost ? 1.5 : 1.2)
  .attr("stroke-dasharray", d => d.ghost ? "3,2" : null);

node.append("text")
  .attr("dx", d => 7 + (d.ghost ? 0 : Math.sqrt(d.in_degree) * 2.6))
  .attr("dy", 3)
  .text(d => d.id);

const tt = d3.select("#tt");
node.on("mouseover", (ev, d) => {
  tt.html("<b>&sect; " + d.id + "</b><br>" +
          (d.heading || "").replace(/</g, "&lt;") +
          "<br><span style='color:#8b949e'>in-degree " + d.in_degree +
          (d.orphan ? " · orphan" : "") +
          (d.ghost ? " · candidate stale reference" : "") + "</span>")
    .style("opacity", 1);
}).on("mousemove", (ev) => {
  tt.style("left", (ev.pageX + 14) + "px").style("top", (ev.pageY + 10) + "px");
}).on("mouseout", () => tt.style("opacity", 0));

const sim = d3.forceSimulation(DATA.nodes)
  .force("link", d3.forceLink(DATA.edges).id(d => d.id).distance(55).strength(0.7))
  .force("charge", d3.forceManyBody().strength(-140))
  .force("center", d3.forceCenter(width / 2, height / 2))
  .force("collision", d3.forceCollide().radius(d => 10 + Math.sqrt(d.in_degree || 0) * 2.6));

sim.on("tick", () => {
  link.attr("x1", d => d.source.x).attr("y1", d => d.source.y)
      .attr("x2", d => d.target.x).attr("y2", d => d.target.y);
  node.attr("transform", d => `translate($${d.x},$${d.y})`);
});
</script>
</body>
</html>
""")


def _build_visual_data(title: str, part: str, date: str | None) -> tuple[dict, str]:
    if date:
        # Manually override the date resolution just for this one call.
        server._titles_cache.setdefault(str(title), {"number": int(title), "up_to_date_as_of": date})
    graph = server._build_graph(title, part)
    indeg = graph.in_degree()
    orphan_set = set(graph.orphans())
    nodes = [
        {
            "id": s,
            "heading": graph.headings.get(s, ""),
            "in_degree": indeg.get(s, 0),
            "orphan": s in orphan_set,
        }
        for s in graph.nodes
    ]
    edges = [{"source": a, "target": b} for a, b in graph.edges]
    effective_date = server._resolve_date(title, date)
    return {"nodes": nodes, "edges": edges}, effective_date


def render(title: str, part: str, out: Path, date: str | None) -> Path:
    data, resolved_date = _build_visual_data(title, part, date)
    html = _TEMPLATE.substitute(
        title=title,
        part=part,
        date=resolved_date,
        node_count=len(data["nodes"]),
        edge_count=len(data["edges"]),
        data=json.dumps(data),
    )
    out.write_text(html, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Render a CFR part as a citation graph.")
    ap.add_argument("title", help="CFR title number, e.g. 45")
    ap.add_argument("part", help="CFR part number, e.g. 170")
    ap.add_argument("--out", type=Path, default=Path("graph.html"),
                    help="Output HTML file (default: graph.html)")
    ap.add_argument("--date", default=None, help="Optional YYYY-MM-DD point in time")
    args = ap.parse_args(argv)

    path = render(args.title, args.part, args.out, args.date)
    print(f"Wrote {path.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
