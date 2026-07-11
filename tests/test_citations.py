"""Offline citation-extraction and graph-construction tests.

These tests are pure — they exercise the regex + graph logic without any
network calls or XML parsing. They must all pass before the integration
tests are meaningful.
"""
from __future__ import annotations

import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from citations import (  # noqa: E402
    Citation,
    build_reference_graph,
    extract_citations,
)


def _kinds(cits: list[Citation]) -> list[str]:
    return [c.kind for c in cits]


def _raws(cits: list[Citation]) -> list[str]:
    return [c.raw for c in cits]


def test_single_section_same_title() -> None:
    cits = extract_citations("As required by § 170.404.", current_title="45")
    assert len(cits) == 1
    c = cits[0]
    assert c.kind == "cfr_section"
    assert c.title == "45"
    assert c.part == "170"
    assert c.section == "170.404"
    assert c.raw == "§ 170.404"  # trailing period stripped


def test_multi_section_and_list() -> None:
    text = "See §§ 170.315 and 170.404 for details."
    cits = extract_citations(text, current_title="45")
    sections = sorted(c.section for c in cits if c.kind == "cfr_section")
    assert sections == ["170.315", "170.404"]


def test_multi_section_range_expands() -> None:
    text = "See §§ 170.401 through 170.404 for details."
    cits = extract_citations(text, current_title="45")
    sections = sorted(c.section for c in cits if c.kind == "cfr_section")
    assert sections == ["170.401", "170.402", "170.403", "170.404"]


def test_full_cfr_section() -> None:
    cits = extract_citations("As set forth at 45 CFR 164.512.", current_title="42")
    assert len(cits) == 1
    c = cits[0]
    assert c.kind == "cfr_section"
    assert c.title == "45"
    assert c.part == "164"
    assert c.section == "164.512"


def test_cfr_part_reference() -> None:
    cits = extract_citations("consult 42 CFR part 2 for confidentiality.", "45")
    assert len(cits) == 1
    c = cits[0]
    assert c.kind == "cfr_part"
    assert c.title == "42"
    assert c.part == "2"
    assert c.section is None


def test_local_part_of_this_title() -> None:
    cits = extract_citations("as governed by part 171 of this title.", "45")
    assert len(cits) == 1
    c = cits[0]
    assert c.kind == "cfr_part"
    assert c.title == "45"
    assert c.part == "171"


def test_usc_short_form() -> None:
    cits = extract_citations("Authority: 42 U.S.C. 300jj-11.", "45")
    kinds = _kinds(cits)
    assert "usc" in kinds
    usc = [c for c in cits if c.kind == "usc"][0]
    assert "300jj-11" in usc.raw
    assert "42" in usc.raw


def test_usc_multi_with_et_seq() -> None:
    cits = extract_citations("As authorized by 42 U.S.C. §§ 1301 et seq.", "45")
    usc = [c for c in cits if c.kind == "usc"]
    assert usc, "expected a USC citation"
    assert "1301" in usc[0].raw
    assert "et seq" in usc[0].raw


def test_trailing_punctuation_stripped() -> None:
    cits = extract_citations("see § 170.404, and also § 170.315.", "45")
    for c in cits:
        assert not c.raw.endswith(",")
        assert not c.raw.endswith(".")


def test_dedup_repeated_citation() -> None:
    text = "§ 170.404 applies. Again § 170.404 applies. And § 170.404."
    cits = extract_citations(text, "45")
    section_cits = [c for c in cits if c.kind == "cfr_section"]
    assert len(section_cits) == 1


def test_mixed_realistic_paragraph() -> None:
    """A single messy paragraph mixing every supported citation form."""
    text = (
        "For purposes of this section, § 170.315 applies, "
        "and §§ 170.401 through 170.403 govern APIs. "
        "Nothing in this section supersedes 45 CFR 164.512, "
        "42 CFR part 2, or part 171 of this title. "
        "See also 42 U.S.C. 300jj-11 and 42 U.S.C. §§ 1301 et seq."
    )
    cits = extract_citations(text, "45")

    kinds = _kinds(cits)
    assert kinds.count("cfr_section") >= 5  # 170.315 + 3 in the range + 164.512
    assert kinds.count("cfr_part") >= 2     # 42 CFR part 2, part 171 of this title
    assert kinds.count("usc") >= 2

    sections = {c.section for c in cits if c.kind == "cfr_section"}
    assert "170.315" in sections
    assert "170.401" in sections
    assert "170.403" in sections
    assert "164.512" in sections

    parts = {(c.title, c.part) for c in cits if c.kind == "cfr_part"}
    assert ("42", "2") in parts
    assert ("45", "171") in parts


# ---------------------------------------------------------------------------
# Graph tests
# ---------------------------------------------------------------------------

def test_graph_edges_and_self_exclusion() -> None:
    sections = {
        "170.100": "Purpose.",
        "170.315": "As governed by § 170.404 and § 170.401.",
        "170.401": "See also § 170.404. But not § 170.401.",  # self-ref must be dropped
        "170.404": "APIs. § 170.315 refers back here.",
    }
    g = build_reference_graph(sections, part="170", current_title="45")

    assert ("170.315", "170.404") in g.edges
    assert ("170.315", "170.401") in g.edges
    assert ("170.401", "170.404") in g.edges
    assert ("170.404", "170.315") in g.edges
    # self-reference must not appear
    assert ("170.401", "170.401") not in g.edges


def test_graph_orphans_and_indegree() -> None:
    sections = {
        "170.100": "Purpose only. No citations here.",
        "170.315": "See § 170.404.",
        "170.404": "Standalone.",
    }
    g = build_reference_graph(sections, part="170", current_title="45")

    assert g.in_degree()["170.404"] == 1
    assert g.in_degree()["170.315"] == 0
    assert "170.100" in g.orphans()
    # 170.315 has an outgoing edge, so not an orphan.
    assert "170.315" not in g.orphans()
    # 170.404 has an incoming edge, so not an orphan.
    assert "170.404" not in g.orphans()


def test_graph_dangling_edge() -> None:
    sections = {
        "170.100": "Purpose.",
        "170.315": "See § 170.999 for missing.",  # target does not exist
    }
    g = build_reference_graph(sections, part="170", current_title="45")
    dangling = g.dangling()
    assert ("170.315", "170.999") in dangling


def test_graph_external_cross_part() -> None:
    sections = {
        "170.100": "Coordinates with 45 CFR 164.512 and 42 CFR part 2.",
    }
    g = build_reference_graph(sections, part="170", current_title="45")
    ext = g.external.get("170.100", [])
    kinds = {e["kind"] for e in ext}
    assert "cfr_section" in kinds
    assert "cfr_part" in kinds
    # None of these should become intra-part edges.
    assert g.edges == []


def test_graph_top_referenced_ordering() -> None:
    sections = {
        "170.100": "See § 170.404 and § 170.315.",
        "170.200": "See § 170.404.",
        "170.315": "Standalone.",
        "170.404": "Standalone.",
    }
    g = build_reference_graph(sections, part="170", current_title="45")
    top = g.top_referenced(10)
    # 170.404 is the highest — two inbound edges.
    assert top[0] == ("170.404", 2)


def test_graph_natural_sort_nodes() -> None:
    sections = {
        "170.2000": "x",
        "170.100": "x",
        "170.100a": "x",
        "170.101": "x",
    }
    g = build_reference_graph(sections, part="170", current_title="45")
    assert g.nodes == ["170.100", "170.100a", "170.101", "170.2000"]


def test_graph_statutory_authorities() -> None:
    sections = {
        "170.100": "Authority: 42 U.S.C. 300jj-11 and 42 U.S.C. §§ 1301 et seq.",
    }
    g = build_reference_graph(sections, part="170", current_title="45")
    stat = g.statutory.get("170.100", [])
    assert len(stat) == 2
    assert any("300jj-11" in s for s in stat)
    assert any("1301" in s for s in stat)
