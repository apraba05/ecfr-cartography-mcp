"""Fast contract tests for the static product and graph experience."""

from __future__ import annotations

import json
import re
from pathlib import Path


WEB = Path(__file__).parents[1] / "web"


def test_static_runtime_assets_are_versioned_and_local() -> None:
    graph = (WEB / "graph.html").read_text(encoding="utf-8")

    assert 'src="./d3.min.js"' in graph
    assert "cdnjs.cloudflare.com" not in graph
    assert (WEB / "d3.min.js").stat().st_size > 200_000
    assert len(list((WEB / "fonts").glob("*.woff2"))) == 8


def test_demo_graph_matches_published_evidence_ledger() -> None:
    graph = (WEB / "graph.html").read_text(encoding="utf-8")
    match = re.search(r"const DATA = (\{.*?\});\s*\n", graph)

    assert match is not None
    data = json.loads(match.group(1))
    node_ids = {node["id"] for node in data["nodes"]}
    missing_targets = {edge["target"] for edge in data["edges"]} - node_ids

    assert len(data["nodes"]) == 51
    assert len(data["edges"]) == 63
    assert missing_targets == {"170.503"}
    assert {node["id"] for node in data["nodes"] if node["in_degree"] == 9} == {
        "170.299",
        "170.315",
    }


def test_key_interactions_and_accessibility_contracts_are_present() -> None:
    landing = (WEB / "index.html").read_text(encoding="utf-8")
    graph = (WEB / "graph.html").read_text(encoding="utf-8")

    assert 'aria-live="polite"' in landing
    assert 'title="Interactive citation graph of 45 CFR Part 170"' in landing
    assert 'id="section-search"' in graph
    assert "event.key === '/'" in graph
    assert "event.key === 'Escape'" in graph
    assert "prefers-reduced-motion" in landing
    assert "prefers-reduced-motion" in graph
