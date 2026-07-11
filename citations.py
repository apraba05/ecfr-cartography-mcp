"""Pure citation extraction and reference-graph construction for CFR text.

This module is intentionally zero-dependency and side-effect free so the
regex behaviour can be verified offline. No HTTP, no XML, no I/O.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable


# ---------------------------------------------------------------------------
# Citation dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Citation:
    """A single citation extracted from regulatory text.

    kind:
        cfr_section  — a specific § within a CFR part (e.g. "§ 170.404",
                       "45 CFR 164.512"). `section` is the "part.number" form.
        cfr_part     — a whole CFR part (e.g. "42 CFR part 2",
                       "part 171 of this title"). `section` is None.
        usc          — a United States Code citation (e.g. "42 U.S.C. 300jj-11").
                       `title` / `part` / `section` are None; the raw text
                       carries the identifier.
    """

    kind: str
    title: str | None
    part: str | None
    section: str | None
    raw: str

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "title": self.title,
            "part": self.part,
            "section": self.section,
            "raw": self.raw,
        }


# ---------------------------------------------------------------------------
# Regexes
# ---------------------------------------------------------------------------

# "42 U.S.C. 300jj-11", "5 USC 552", "42 U.S.C. §§ 1301 et seq."
_USC = re.compile(
    r"\b(\d+)\s+U\.?\s*S\.?\s*C\.?\s*(?:§+\s*)?"
    r"(\d+[\w\-]*(?:\s*et\s+seq\.?)?)",
    re.IGNORECASE,
)

# "45 CFR 164.512"
_CFR_SECTION_FULL = re.compile(
    r"\b(\d{1,2})\s+CFR\s+(\d+)\.([\w\-]+)",
)

# "42 CFR part 2", "1 CFR parts 51"
_CFR_PART = re.compile(
    r"\b(\d{1,2})\s+CFR\s+parts?\s+(\d+)",
    re.IGNORECASE,
)

# "§§ 170.401 through 170.404", "§§ 170.315 and 170.404, and 170.405"
_MULTI_CLAUSE = re.compile(
    r"§§\s*"
    r"(\d+\.[\w\-]+"
    r"(?:\s*(?:,|and|through|to)\s*(?:\d+\.)?[\w\-]+)+)"
)

# Single "§ 170.404"
_SECTION_SINGLE = re.compile(r"§\s*(\d+)\.([\w\-]+)")

# "part 171 of this title/chapter/subchapter/subpart/part"
_PART_LOCAL = re.compile(
    r"\bpart\s+(\d+)\s+of\s+this\s+(?:title|chapter|subchapter|subpart|part)",
    re.IGNORECASE,
)

_TRAIL_PUNCT = re.compile(r"[.,;:)\]}]+$")
_TOKEN = re.compile(r"(\d+)\.([\w\-]+)")


def _strip_punct(s: str) -> str:
    return _TRAIL_PUNCT.sub("", s).strip()


def _expand_multi_clause(clause: str) -> list[tuple[str, str]]:
    """Return (part, section_suffix) pairs from a "§§ ..." clause.

    Handles "170.401 through 170.404" (range expansion) and
    "170.315 and 170.404" / "170.315, 170.404" (list).
    """
    tokens: list[tuple[str, str]] = list(_TOKEN.findall(clause))
    if re.search(r"\b(?:through|to)\b", clause, re.IGNORECASE):
        # Only expand when it's a clean 2-token numeric range in the same part.
        if len(tokens) == 2 and tokens[0][0] == tokens[1][0]:
            part = tokens[0][0]
            a, b = tokens[0][1], tokens[1][1]
            if a.isdigit() and b.isdigit():
                start, end = int(a), int(b)
                if 0 < end - start <= 200:
                    return [(part, str(i)) for i in range(start, end + 1)]
    return tokens


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def extract_citations(text: str, current_title: str) -> list[Citation]:
    """Extract citations from *text* preserving first-occurrence order.

    `current_title` is the CFR title number of the containing document — used
    to resolve bare "§ N.M" and "part N of this title" references, which
    implicitly refer to the current title.
    """
    if not text:
        return []

    citations: list[Citation] = []
    seen: set[Citation] = set()

    def add(c: Citation) -> None:
        if c not in seen:
            seen.add(c)
            citations.append(c)

    # We mask matched spans so lower-priority patterns don't double-count them.
    buf = list(text)

    def mask(span: tuple[int, int]) -> None:
        for i in range(*span):
            buf[i] = " "

    # 1. USC first — "42 U.S.C. 1301" would otherwise confuse "42 CFR ..." shape.
    for m in _USC.finditer(text):
        add(Citation("usc", None, None, None, _strip_punct(m.group())))
        mask(m.span())

    current = "".join(buf)

    # 2. Full CFR section: "45 CFR 164.512"
    for m in _CFR_SECTION_FULL.finditer(current):
        title, part, suffix = m.group(1), m.group(2), m.group(3)
        add(Citation(
            kind="cfr_section",
            title=title,
            part=part,
            section=f"{part}.{suffix}",
            raw=_strip_punct(m.group()),
        ))
        mask(m.span())
    current = "".join(buf)

    # 3. Full CFR part: "42 CFR part 2"
    for m in _CFR_PART.finditer(current):
        title, part = m.group(1), m.group(2)
        add(Citation(
            kind="cfr_part",
            title=title,
            part=part,
            section=None,
            raw=_strip_punct(m.group()),
        ))
        mask(m.span())
    current = "".join(buf)

    # 4. Multi-section clause: "§§ 170.315 and 170.404"
    for m in _MULTI_CLAUSE.finditer(current):
        for part, suffix in _expand_multi_clause(m.group(1)):
            section = f"{part}.{suffix}"
            add(Citation(
                kind="cfr_section",
                title=current_title,
                part=part,
                section=section,
                raw=f"§ {section}",
            ))
        mask(m.span())
    current = "".join(buf)

    # 5. Single "§ 170.404"
    for m in _SECTION_SINGLE.finditer(current):
        part, suffix = m.group(1), m.group(2)
        add(Citation(
            kind="cfr_section",
            title=current_title,
            part=part,
            section=f"{part}.{suffix}",
            raw=_strip_punct(m.group()),
        ))
        mask(m.span())
    current = "".join(buf)

    # 6. Local part: "part 171 of this title"
    for m in _PART_LOCAL.finditer(current):
        part = m.group(1)
        add(Citation(
            kind="cfr_part",
            title=current_title,
            part=part,
            section=None,
            raw=_strip_punct(m.group()),
        ))

    return citations


# ---------------------------------------------------------------------------
# Reference graph
# ---------------------------------------------------------------------------

@dataclass
class ReferenceGraph:
    """Directed citation graph for the sections of a single CFR part.

    Nodes are section identifiers such as "170.404" (part.number). Edges are
    within-part references. Cross-part CFR references live on `external`, and
    U.S.C. citations live on `statutory`.
    """

    title: str
    part: str
    nodes: list[str] = field(default_factory=list)
    headings: dict[str, str] = field(default_factory=dict)
    edges: list[tuple[str, str]] = field(default_factory=list)
    external: dict[str, list[dict]] = field(default_factory=dict)
    statutory: dict[str, list[str]] = field(default_factory=dict)

    def in_degree(self) -> dict[str, int]:
        node_set = set(self.nodes)
        counts = {n: 0 for n in self.nodes}
        for _src, dst in self.edges:
            if dst in node_set:
                counts[dst] += 1
        return counts

    def out_degree(self) -> dict[str, int]:
        node_set = set(self.nodes)
        counts = {n: 0 for n in self.nodes}
        for src, dst in self.edges:
            if src in node_set and dst in node_set:
                counts[src] += 1
        return counts

    def orphans(self) -> list[str]:
        """Sections with no incoming and no outgoing intra-part edges."""
        indeg = self.in_degree()
        outdeg = self.out_degree()
        return [n for n in self.nodes if indeg[n] == 0 and outdeg[n] == 0]

    def dangling(self) -> list[tuple[str, str]]:
        """Edges whose target isn't a known section in this part.

        These are the "stale-reference candidates" — a section's text cites
        another section in the same part that we couldn't find. Often benign
        (reserved sections, cross-title typos), so treat as candidates only.
        """
        node_set = set(self.nodes)
        return [(s, d) for s, d in self.edges if d not in node_set]

    def top_referenced(self, n: int = 10) -> list[tuple[str, int]]:
        indeg = self.in_degree()
        ordered = sorted(indeg.items(), key=lambda kv: (-kv[1], _natural_key(kv[0])))
        return [(sec, deg) for sec, deg in ordered if deg > 0][:n]


def _natural_key(section: str) -> list:
    """Numeric-aware sort key: 170.100 < 170.100a < 170.101 < 170.2000."""
    parts = section.split(".")
    key: list = []
    for p in parts:
        for tok in re.findall(r"(\d+|\D+)", p):
            key.append((0, int(tok)) if tok.isdigit() else (1, tok))
    return key


def build_reference_graph(
    sections: dict[str, str],
    part: str,
    current_title: str,
    headings: dict[str, str] | None = None,
) -> ReferenceGraph:
    """Build a ReferenceGraph from {section_id: paragraph_text} for one part.

    - Self-references (section citing itself) are excluded.
    - Same-part refs become edges (even if target section is absent -> dangling).
    - Other-part / other-title CFR refs collect on `external`.
    - U.S.C. refs collect on `statutory`.
    """
    graph = ReferenceGraph(
        title=str(current_title),
        part=str(part),
        nodes=sorted(sections.keys(), key=_natural_key),
        headings=dict(headings or {}),
    )
    node_set = set(graph.nodes)

    for section_id, text in sections.items():
        cits = extract_citations(text, current_title)
        for c in cits:
            if c.kind == "usc":
                graph.statutory.setdefault(section_id, []).append(c.raw)
                continue

            if c.kind == "cfr_part":
                # Same-part self-part reference isn't interesting.
                if str(c.title) == str(current_title) and c.part == part:
                    continue
                graph.external.setdefault(section_id, []).append(c.to_dict())
                continue

            # cfr_section
            same_title = str(c.title) == str(current_title)
            same_part = c.part == part
            if same_title and same_part:
                target = c.section
                if target == section_id:
                    continue  # self-reference
                if target is None:
                    continue
                graph.edges.append((section_id, target))
            else:
                graph.external.setdefault(section_id, []).append(c.to_dict())

    # Deduplicate edges while preserving order.
    seen: set[tuple[str, str]] = set()
    dedup: list[tuple[str, str]] = []
    for e in graph.edges:
        if e not in seen:
            seen.add(e)
            dedup.append(e)
    graph.edges = dedup

    return graph
