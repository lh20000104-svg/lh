#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Chunk splitting helpers for readable MinerU Markdown."""

from __future__ import annotations

import re
from dataclasses import dataclass


HEADING_RE = re.compile(r"^(#{1,3})\s*(?P<no>\d+(?:\.\d+)*)[\s、.．]*(?P<title>.+?)\s*$")
CLAUSE_RE = re.compile(r"^\s*(?P<clause>\d+(?:\.\d+){1,4})\s+")


@dataclass
class Chunk:
    chapter_no: str
    chapter_title: str
    body: str
    start_clause: str = ""
    end_clause: str = ""
    section_type: str = "body"


@dataclass
class DocumentSection:
    section_type: str
    title: str
    body: str


def strip_yaml_front_matter(markdown: str) -> str:
    if markdown.startswith("---\n"):
        end = markdown.find("\n---", 4)
        if end != -1:
            after = markdown.find("\n", end + 4)
            return markdown[after + 1 :] if after != -1 else ""
    return markdown


def split_markdown_into_chunks(markdown: str) -> list[Chunk]:
    body = strip_yaml_front_matter(markdown).strip()
    lines = body.splitlines()
    heading_positions = []
    for idx, line in enumerate(lines):
        match = HEADING_RE.match(line.strip().lstrip("\ufeff"))
        if match:
            heading_positions.append((idx, match.group("no"), match.group("title").strip()))

    if not heading_positions:
        start_clause, end_clause = _clause_range(body)
        return [Chunk("0", "全文", body, start_clause, end_clause)] if body else []

    chunks = []
    for pos, (start_idx, chapter_no, chapter_title) in enumerate(heading_positions):
        end_idx = heading_positions[pos + 1][0] if pos + 1 < len(heading_positions) else len(lines)
        chunk_body = "\n".join(lines[start_idx:end_idx]).strip()
        start_clause, end_clause = _clause_range(chunk_body)
        chunks.append(Chunk(chapter_no, chapter_title, chunk_body, start_clause, end_clause))
    return chunks


def split_markdown_by_sections(markdown: str) -> dict[str, list[Chunk]]:
    """Split Markdown into semantic sections before chapter chunking."""
    sections = identify_document_sections(markdown)
    grouped = {
        "foreword": [],
        "toc": [],
        "body": [],
        "appendix": [],
        "clause_explanation": [],
    }
    for section in sections:
        chunks = split_markdown_into_chunks(section.body)
        for chunk in chunks:
            chunk.section_type = section.section_type
            if chunk.chapter_no == "0":
                chunk.chapter_title = section.title
        grouped.setdefault(section.section_type, []).extend(chunks)
    return grouped


def identify_document_sections(markdown: str) -> list[DocumentSection]:
    body = strip_yaml_front_matter(markdown).strip()
    if not body:
        return []

    lines = body.splitlines()
    boundaries: list[tuple[int, str, str]] = []
    current_type = "body"
    body_started = False

    for idx, line in enumerate(lines):
        title = _heading_title(line)
        if title is None:
            continue
        is_markdown_heading = line.strip().lstrip("\ufeff").startswith("#")
        section_type = _section_type_for_title(title, body_started, is_markdown_heading)
        if section_type:
            current_type = section_type
            boundaries.append((idx, current_type, title))
            if current_type == "body":
                body_started = True
            continue
        if not body_started and is_markdown_heading and _is_first_numbered_chapter(title):
            current_type = "body"
            body_started = True
            boundaries.append((idx, current_type, title))

    if not boundaries:
        return [DocumentSection("body", "正文", body)]

    if boundaries[0][0] > 0:
        boundaries.insert((0), (0, "foreword", "前置内容"))

    sections: list[DocumentSection] = []
    for pos, (start_idx, section_type, title) in enumerate(boundaries):
        end_idx = boundaries[pos + 1][0] if pos + 1 < len(boundaries) else len(lines)
        section_body = "\n".join(lines[start_idx:end_idx]).strip()
        if section_body:
            sections.append(DocumentSection(section_type, title, section_body))
    return _merge_adjacent_sections(sections)


def detect_clause_gaps(chunks: list[Chunk]) -> list[dict[str, object]]:
    gaps = []
    for chunk in chunks:
        clauses = _clauses_in_text(chunk.body)
        for previous, current in zip(clauses, clauses[1:]):
            missing = _missing_between(previous, current)
            if missing:
                gaps.append(
                    {
                        "Chapter_No": chunk.chapter_no,
                        "Chapter_Title": chunk.chapter_title,
                        "Previous": previous,
                        "Next": current,
                        "Missing": missing,
                    }
                )
    return gaps


def continuity_result(chunks: list[Chunk]) -> dict[str, object]:
    gaps = detect_clause_gaps(chunks)
    return {
        "Status": "OK" if not gaps else "NOT OK",
        "Gap_Count": len(gaps),
        "Gaps": gaps,
    }


def safe_chunk_filename(chapter_no: str, chapter_title: str) -> str:
    raw = f"{chapter_no}_{chapter_title}".strip("_")
    raw = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", raw)
    raw = re.sub(r"\s+", "_", raw).strip("._ ")
    if not raw:
        raw = "chunk"
    return raw[:90] + ".md"


def _clause_range(text: str) -> tuple[str, str]:
    clauses = _clauses_in_text(text)
    if not clauses:
        return "", ""
    return clauses[0], clauses[-1]


def _clauses_in_text(text: str) -> list[str]:
    clauses = []
    seen = set()
    for line in text.splitlines():
        match = CLAUSE_RE.match(line)
        if not match:
            continue
        clause = match.group("clause")
        if clause not in seen:
            seen.add(clause)
            clauses.append(clause)
    return clauses


def _missing_between(previous: str, current: str) -> list[str]:
    prev_parts = previous.split(".")
    curr_parts = current.split(".")
    if len(prev_parts) != len(curr_parts):
        return []
    if prev_parts[:-1] != curr_parts[:-1]:
        return []
    try:
        prev_last = int(prev_parts[-1])
        curr_last = int(curr_parts[-1])
    except ValueError:
        return []
    if curr_last <= prev_last + 1:
        return []
    prefix = ".".join(prev_parts[:-1])
    return [f"{prefix}.{n}" for n in range(prev_last + 1, curr_last)]


def _heading_title(line: str) -> str | None:
    stripped = line.strip().lstrip("\ufeff")
    if not stripped:
        return None
    if stripped.startswith("#"):
        return stripped.lstrip("#").strip()
    if len(stripped) <= 30 and re.match(r"^(前言|目录|条文说明|附录|本规程用词说明|引用标准名录)", stripped):
        return stripped
    return None


def _section_type_for_title(title: str, body_started: bool, is_markdown_heading: bool = True) -> str | None:
    normalized = _normalize_title(title)
    normalized_en = re.sub(r"[\s#:_-]+", "", title).lower()
    if "clauseexplanation" in normalized_en or "explanationofprovisions" in normalized_en:
        return "clause_explanation" if body_started else "toc"
    if normalized_en.startswith("appendix") or normalized_en.startswith("annex"):
        return "appendix" if body_started else "toc"
    if normalized_en in {"toc", "tableofcontents", "contents"}:
        return "toc"
    if normalized_en.startswith("foreword") or normalized_en.startswith("preface"):
        return "foreword"
    if "条文说明" in normalized:
        return "clause_explanation" if body_started else "toc"
    if "本规范用词说明" in normalized or "引用标准名录" in normalized:
        return "appendix" if body_started else "toc"
    if normalized.startswith("附录"):
        return "appendix" if body_started else "toc"
    if normalized.startswith("目录"):
        return "toc"
    if normalized.startswith("前言"):
        return "foreword"
    if "条文说明" in normalized:
        return "clause_explanation" if body_started else "toc"
    if "本规范用词说明" in normalized or "引用标准名录" in normalized:
        return "appendix" if body_started else "toc"
    if normalized.startswith("附录"):
        return "appendix" if body_started else "toc"
    if normalized.startswith("目录"):
        return "toc"
    if normalized.startswith("前言"):
        return "foreword"
    if "条文说明" in normalized:
        return "clause_explanation"
    if "本规程用词说明" in normalized or "引用标准名录" in normalized:
        return "appendix"
    if normalized.startswith("附录"):
        return "appendix"
    if normalized.startswith("目录"):
        return "toc"
    if normalized.startswith("前言"):
        return "foreword"
    if is_markdown_heading and _is_first_numbered_chapter(title):
        return "body" if not body_started else None
    return None


def _normalize_title(title: str) -> str:
    return re.sub(r"[\s#、.．:：-]+", "", title)


def _is_numbered_chapter(title: str) -> bool:
    return re.match(r"^\d+(?:\.\d+)*[\s、.．]", title.strip()) is not None


def _is_first_numbered_chapter(title: str) -> bool:
    stripped = title.strip()
    return stripped == "1" or stripped.startswith(("1 ", "1.", "1．", "1　"))


def _merge_adjacent_sections(sections: list[DocumentSection]) -> list[DocumentSection]:
    merged: list[DocumentSection] = []
    for section in sections:
        if merged and merged[-1].section_type == section.section_type and section.section_type in {"body", "foreword", "toc"}:
            merged[-1].body = merged[-1].body.rstrip() + "\n\n" + section.body
        else:
            merged.append(section)
    return merged
