"""Live-API smoke tests. Excluded by default via pytest markers.

Run with:  pytest -m integration -q
"""
from __future__ import annotations

import json
import sys
import pathlib

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def server_module():
    import server  # imported lazily so plain `pytest -q` doesn't touch the net
    return server


def test_titles_endpoint_reachable(server_module) -> None:
    record = server_module._resolve_title(45)
    assert record["number"] == 45
    assert record.get("up_to_date_as_of")


def test_fetch_and_parse_45_cfr_170(server_module) -> None:
    xml_text = server_module._fetch_part_xml(45, 170, None)
    ordered, texts = server_module._parse_sections(xml_text)
    assert ordered, "expected at least one section in 45 CFR 170"
    # The XML N attribute drops the § symbol; the parser should preserve it.
    assert all("." in n for n, _ in ordered)
    # Spot-check a well-known section from the 2020 ONC rule.
    section_ids = [n for n, _ in ordered]
    assert any(s.startswith("170.4") for s in section_ids), section_ids[:5]


def test_map_part_references_45_170_has_edges(server_module) -> None:
    raw = server_module.map_part_references(title="45", part="170")
    data = json.loads(raw)
    assert "error" not in data, data
    assert data["node_count"] > 10
    assert data["edge_count"] > 0, "expected intra-part edges in 45 CFR 170"
    assert data["top_referenced"], "expected at least one referenced section"


def test_search_returns_items(server_module) -> None:
    raw = server_module.search_regulations(query="electronic health records", per_page=3)
    data = json.loads(raw)
    assert "error" not in data
    assert data["count"] >= 1
    assert data["items"][0].get("title")


def test_section_history_shape(server_module) -> None:
    raw = server_module.get_section_history(title="45", part="170", section="170.404")
    data = json.loads(raw)
    assert "error" not in data
    assert data["version_count"] >= 1
    assert data["versions"][0].get("date")
