"""ecfr-cartography-mcp — an MCP server that turns the eCFR into a citation graph.

Exposes six tools over stdio to any MCP client (Claude Desktop, Claude Code,
Cursor, etc). All tools return JSON strings so the calling model gets a
predictable, parseable shape even on error.
"""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from citations import (
    ReferenceGraph,
    build_reference_graph,
    extract_citations,
)

# ---------------------------------------------------------------------------
# HTTP client (shared across tools) and small in-process caches
# ---------------------------------------------------------------------------

USER_AGENT = (
    "ecfr-cartography-mcp/0.1 "
    "(+https://github.com/apraba05/ecfr-cartography-mcp; portfolio demo)"
)
BASE = "https://www.ecfr.gov"

_client = httpx.Client(
    headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/xml"},
    timeout=60.0,
    follow_redirects=True,
)

_titles_cache: dict[str, dict[str, Any]] = {}  # title -> title record
_part_xml_cache: dict[tuple[str, str, str], str] = {}  # (title, part, date) -> xml

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _err(message: str, **extra: Any) -> str:
    payload = {"error": message}
    payload.update(extra)
    return json.dumps(payload, indent=2)


def _ok(payload: Any) -> str:
    return json.dumps(payload, indent=2)


def _resolve_title(title: str | int) -> dict[str, Any]:
    """Look up the title record — cached across calls."""
    key = str(title)
    if key in _titles_cache:
        return _titles_cache[key]

    resp = _client.get(f"{BASE}/api/versioner/v1/titles.json")
    resp.raise_for_status()
    for record in resp.json().get("titles", []):
        _titles_cache[str(record["number"])] = record

    if key not in _titles_cache:
        raise ValueError(f"Unknown CFR title: {title}")
    return _titles_cache[key]


def _resolve_date(title: str | int, date: str | None) -> str:
    if date:
        return date
    record = _resolve_title(title)
    up = record.get("up_to_date_as_of") or record.get("latest_issue_date")
    if not up:
        raise ValueError(f"Title {title} has no known point-in-time date (reserved?)")
    return up


def _fetch_part_xml(title: str | int, part: str | int, date: str | None) -> str:
    resolved_date = _resolve_date(title, date)
    cache_key = (str(title), str(part), resolved_date)
    if cache_key in _part_xml_cache:
        return _part_xml_cache[cache_key]

    url = f"{BASE}/api/versioner/v1/full/{resolved_date}/title-{title}.xml"
    resp = _client.get(url, params={"part": str(part)})
    resp.raise_for_status()
    xml_text = resp.text
    _part_xml_cache[cache_key] = xml_text
    return xml_text


def _extract_section_text(div8: ET.Element) -> str:
    """Concatenate every descendant text node under a DIV8, minus the HEAD."""
    chunks: list[str] = []
    for elem in div8.iter():
        if elem.tag == "HEAD":
            continue
        if elem.text:
            chunks.append(elem.text)
        if elem.tail:
            chunks.append(elem.tail)
    joined = " ".join(c for c in chunks if c and c.strip())
    return re.sub(r"\s+", " ", joined).strip()


def _parse_sections(xml_text: str) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """Return (ordered_sections, section_text).

    ordered_sections is [(section_number, heading), ...] in document order.
    section_text is {section_number: full_paragraph_text}.
    """
    root = ET.fromstring(xml_text)
    ordered: list[tuple[str, str]] = []
    texts: dict[str, str] = {}
    for div8 in root.findall(".//DIV8"):
        if div8.attrib.get("TYPE") != "SECTION":
            continue
        section_id = div8.attrib.get("N")
        if not section_id:
            continue
        head = div8.find("HEAD")
        heading = (head.text or "").strip() if head is not None else ""
        heading = re.sub(r"\s+", " ", heading)
        ordered.append((section_id, heading))
        texts[section_id] = _extract_section_text(div8)
    return ordered, texts


def _titles_registry() -> dict[str, dict[str, Any]]:
    """Prime the titles cache once and return it."""
    if not _titles_cache:
        _resolve_title(1)  # any lookup fills the cache
    return _titles_cache


# ---------------------------------------------------------------------------
# MCP server
# ---------------------------------------------------------------------------

mcp = FastMCP("ecfr-cartography")


@mcp.tool()
def search_regulations(query: str, per_page: int = 10) -> str:
    """Full-text search across the entire Code of Federal Regulations.

    Use this to discover which title/part/section governs a topic before
    calling `get_part_structure` or `map_part_references` on the results.

    Args:
        query: Free-text search string (e.g. "electronic health records API").
        per_page: Number of results to return (max 20 recommended).

    Returns:
        JSON with an `items` array. Each item includes hierarchy (title,
        part, section), the section heading, an HTML-tagged excerpt showing
        the search hit in context, and the effective date range. Use these
        (title, part) pairs as inputs to the other tools.
    """
    try:
        resp = _client.get(
            f"{BASE}/api/search/v1/results",
            params={"query": query, "per_page": min(max(per_page, 1), 20)},
        )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        return _err(f"eCFR search API failed: {exc}")

    items = []
    for row in payload.get("results", []):
        hier = row.get("hierarchy") or {}
        headings = row.get("headings") or {}
        items.append({
            "title": hier.get("title"),
            "part": hier.get("part"),
            "section": hier.get("section"),
            "heading": headings.get("section"),
            "part_heading": headings.get("part"),
            "starts_on": row.get("starts_on"),
            "ends_on": row.get("ends_on"),
            "excerpt": row.get("full_text_excerpt"),
            "score": row.get("score"),
        })

    return _ok({
        "query": query,
        "count": len(items),
        "items": items,
    })


@mcp.tool()
def get_section_text(
    title: str,
    part: str,
    section: str,
    date: str | None = None,
) -> str:
    """Fetch the full text of a single CFR section plus its outbound citations.

    Use this after a search result or after `map_part_references` when you
    want to read a specific section and see where it points.

    Args:
        title: CFR title number (e.g. "45").
        part: CFR part number (e.g. "170").
        section: Section identifier as "part.number" (e.g. "170.404").
        date: Optional YYYY-MM-DD point-in-time date. Defaults to the
            title's `up_to_date_as_of`.

    Returns:
        JSON with `heading`, `text`, `date`, and `references` — an array of
        every citation extracted from the section body, categorized into
        cfr_section / cfr_part / usc so the caller can traverse the graph.
    """
    try:
        xml_text = _fetch_part_xml(title, part, date)
    except httpx.HTTPError as exc:
        return _err(f"Failed to fetch part XML: {exc}")
    except ValueError as exc:
        return _err(str(exc))

    ordered, texts = _parse_sections(xml_text)
    if section not in texts:
        available = [n for n, _ in ordered]
        return _err(
            f"Section {section} not found in {title} CFR {part}.",
            title=title,
            part=part,
            requested=section,
            available_sections=available,
        )
    heading = dict(ordered)[section]
    body = texts[section]
    cits = [c.to_dict() for c in extract_citations(body, current_title=str(title))]

    return _ok({
        "title": title,
        "part": part,
        "section": section,
        "date": _resolve_date(title, date),
        "heading": heading,
        "text": body,
        "references": cits,
    })


@mcp.tool()
def get_part_structure(title: str, part: str) -> str:
    """List every section in a CFR part with its heading, in document order.

    Use this as a lightweight table of contents before drilling into
    specific sections.

    Args:
        title: CFR title number.
        part: CFR part number.

    Returns:
        JSON with `sections` — an ordered list of {section, heading} —
        and the effective date used to fetch the part.
    """
    try:
        xml_text = _fetch_part_xml(title, part, None)
    except httpx.HTTPError as exc:
        return _err(f"Failed to fetch part XML: {exc}")
    except ValueError as exc:
        return _err(str(exc))

    ordered, _ = _parse_sections(xml_text)
    return _ok({
        "title": title,
        "part": part,
        "date": _resolve_date(title, None),
        "count": len(ordered),
        "sections": [{"section": s, "heading": h} for s, h in ordered],
    })


def _build_graph(title: str, part: str) -> ReferenceGraph:
    xml_text = _fetch_part_xml(title, part, None)
    ordered, texts = _parse_sections(xml_text)
    headings = dict(ordered)
    return build_reference_graph(
        sections=texts,
        part=str(part),
        current_title=str(title),
        headings=headings,
    )


@mcp.tool()
def map_part_references(title: str, part: str) -> str:
    """Build the intra-part citation graph — the flagship tool.

    Analyzes every section in the part, extracts every citation, and returns
    the full directed graph plus summary metrics. Use this to answer
    questions like "which sections are hubs?", "which are dead ends?", or
    "what external parts does this part depend on?".

    Args:
        title: CFR title number.
        part: CFR part number.

    Returns:
        JSON containing:
          - `nodes`: sections (numeric-aware sorted)
          - `edges`: [{from, to}] intra-part references
          - `node_count`, `edge_count`
          - `top_referenced`: top 10 sections by in-degree
          - `orphans`: sections with no in- or out-edges
          - `external_refs`: per-section CFR references pointing outside
            this part
          - `statutory_refs`: per-section U.S.C. authorities
    """
    try:
        graph = _build_graph(title, part)
    except httpx.HTTPError as exc:
        return _err(f"Failed to fetch part XML: {exc}")
    except ValueError as exc:
        return _err(str(exc))

    top = [{"section": s, "in_degree": d} for s, d in graph.top_referenced(10)]
    return _ok({
        "title": graph.title,
        "part": graph.part,
        "node_count": len(graph.nodes),
        "edge_count": len(graph.edges),
        "nodes": [{"section": s, "heading": graph.headings.get(s, "")} for s in graph.nodes],
        "edges": [{"from": s, "to": d} for s, d in graph.edges],
        "top_referenced": top,
        "orphans": graph.orphans(),
        "external_refs": graph.external,
        "statutory_refs": graph.statutory,
    })


@mcp.tool()
def find_stale_references(title: str, part: str) -> str:
    """Find same-part citations that point at section numbers we can't find.

    Flags candidates where a section's text references e.g. "§ 170.999" but
    no section 170.999 exists in the fetched part. These are OFTEN benign
    (reserved sections, cross-title cites that our regex misread, ambiguous
    paragraph references) so treat the output as **candidates for human
    review**, not conclusions.

    Args:
        title: CFR title number.
        part: CFR part number.

    Returns:
        JSON with `candidates`: [{from_section, missing_target}] and a
        `warning` string explaining the caveats.
    """
    try:
        graph = _build_graph(title, part)
    except httpx.HTTPError as exc:
        return _err(f"Failed to fetch part XML: {exc}")
    except ValueError as exc:
        return _err(str(exc))

    candidates = [
        {"from_section": s, "missing_target": d, "from_heading": graph.headings.get(s, "")}
        for s, d in graph.dangling()
    ]
    return _ok({
        "title": graph.title,
        "part": graph.part,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "warning": (
            "These are candidate stale references produced by a regex-based "
            "scan. Some will be reserved sections, cross-title cites, or "
            "paragraph-level references our extractor misread. Verify each "
            "one against the source before acting."
        ),
    })


@mcp.tool()
def get_section_history(title: str, part: str, section: str) -> str:
    """List every amendment version recorded for one section.

    Use this to answer point-in-time questions: "what did this section look
    like before the 2020 rulemaking?" The returned dates can be fed back to
    `get_section_text` via its `date` parameter.

    Args:
        title: CFR title number.
        part: CFR part number.
        section: Section identifier (e.g. "170.404").

    Returns:
        JSON with `versions` — an ordered list of {date, amendment_date,
        issue_date, substantive, removed, name} records straight from the
        eCFR versioner API.
    """
    try:
        resp = _client.get(
            f"{BASE}/api/versioner/v1/versions/title-{title}.json",
            params={"part": str(part), "section": str(section)},
        )
        resp.raise_for_status()
        payload = resp.json()
    except httpx.HTTPError as exc:
        return _err(f"Failed to fetch versions: {exc}")

    versions = [
        {
            "date": v.get("date"),
            "amendment_date": v.get("amendment_date"),
            "issue_date": v.get("issue_date"),
            "substantive": v.get("substantive"),
            "removed": v.get("removed"),
            "name": v.get("name"),
        }
        for v in payload.get("content_versions", [])
    ]
    return _ok({
        "title": title,
        "part": part,
        "section": section,
        "version_count": len(versions),
        "versions": versions,
    })


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    mcp.run()


if __name__ == "__main__":
    # `python server.py --list` prints the registered tool names and exits
    # so you can smoke-test the server without an MCP client.
    if "--list" in sys.argv:
        tools = getattr(mcp, "_tool_manager", None)
        if tools is not None and hasattr(tools, "list_tools"):
            for t in tools.list_tools():
                print(t.name)
        else:  # fall back to the coroutine API used by newer FastMCP builds
            import asyncio

            async def _list() -> None:
                for t in await mcp.list_tools():
                    print(t.name)

            asyncio.run(_list())
        sys.exit(0)
    main()
