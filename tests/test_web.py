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


def test_every_graph_node_can_open_its_official_ecfr_reference() -> None:
    graph = (WEB / "graph.html").read_text(encoding="utf-8")

    assert "const OFFICIAL_PART_URL = 'https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-D/part-170'" in graph
    assert "`${OFFICIAL_PART_URL}/section-${encodeURIComponent(datum.id)}`" in graph
    assert "https://www.ecfr.gov/on/2020-05-01/title-45/subtitle-A/subchapter-D/part-170/section-170.503" in graph
    assert ".attr('role', 'button')" in graph
    assert ".on('dblclick', (event, datum)" in graph
    assert "openOfficialReference(datum);" in graph
    assert 'id="official-link"' in graph


def test_primary_node_click_isolates_without_opening_a_new_page() -> None:
    graph = (WEB / "graph.html").read_text(encoding="utf-8")
    click_handler = re.search(
        r"\.on\('click', \(event, datum\) => \{(.*?)\}\)\s*\.on\('dblclick'",
        graph,
        re.DOTALL,
    )

    assert click_handler is not None
    assert "selectNode(datum.id);" in click_handler.group(1)
    assert "openOfficialReference" not in click_handler.group(1)
