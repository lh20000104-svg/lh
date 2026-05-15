#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Post-process one MinerU output folder into a KB package."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
from typing import Any

import shutil

from chunk_splitter import (
    continuity_result,
    safe_chunk_filename,
    split_markdown_by_sections,
)
from doc_formatter import (
    generate_chunk_yaml_header,
    generate_package_metadata_yaml,
    generate_yaml_header,
)


def generate_readable_md(
    package_dir: str | Path,
    metadata: dict[str, Any] | None = None,
    full_md_name: str = "full.md",
    readable_md_name: str = "readable.md",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Create readable.md from MinerU full.md without modifying full.md."""
    package_path = Path(package_dir)
    full_md_path = package_path / full_md_name
    readable_path = package_path / readable_md_name
    if not full_md_path.exists():
        raise FileNotFoundError(f"Missing MinerU source Markdown: {full_md_path}")

    metadata = dict(metadata or {})
    full_content = full_md_path.read_text(encoding="utf-8")
    header = _readable_yaml(metadata, full_content)
    readable_content = header + "\n\n" + full_content

    result = {
        "status": "dry_run" if dry_run else "generated",
        "path": str(readable_path),
        "source": str(full_md_path),
        "char_count": len(full_content),
        "markdown_image_refs": _count_markdown_images(full_content),
        "would_write": [str(readable_path)],
    }
    if not dry_run:
        readable_path.write_text(readable_content, encoding="utf-8")
    return result


def generate_chunks(
    package_dir: str | Path,
    metadata: dict[str, Any] | None = None,
    source_md_name: str = "readable.md",
    chunk_dir_name: str = "chunks",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Split readable.md or full.md into chapter chunks with chunk YAML."""
    package_path = Path(package_dir)
    source_path = package_path / source_md_name
    if not source_path.exists():
        source_path = package_path / "full.md"
    if not source_path.exists():
        raise FileNotFoundError(f"Missing chunk source Markdown in {package_path}")

    metadata = dict(metadata or {})
    source_content = source_path.read_text(encoding="utf-8")
    section_chunks = split_markdown_by_sections(source_content)
    chunk_dir = package_path / chunk_dir_name
    chunk_results = []

    if not dry_run and chunk_dir.exists():
        resolved_chunk_dir = chunk_dir.resolve()
        resolved_package = package_path.resolve()
        if resolved_package in resolved_chunk_dir.parents:
            shutil.rmtree(chunk_dir)

    section_dirs = {
        "body": "body",
        "appendix": "appendix",
        "clause_explanation": "explanation",
    }
    section_weights = {
        "body": "primary",
        "appendix": "secondary",
        "clause_explanation": "reference",
        "foreword": "reference",
        "toc": "reference",
    }

    for section_type, chunks in section_chunks.items():
        if section_type not in section_dirs:
            continue
        section_dir = chunk_dir / section_dirs[section_type]
        for index, chunk in enumerate(chunks, start=1):
            filename = _section_chunk_filename(index, chunk.chapter_title, chunk.section_type)
            path = section_dir / filename
            if any(item["path"] == str(path) for item in chunk_results):
                raise RuntimeError(f"Duplicate chunk output path: {path}")
            chunk_metadata = dict(metadata)
            chunk_metadata.update(
                {
                    "Index_Level": "chunk",
                    "Section_Type": section_type,
                    "Index_Weight": section_weights.get(section_type, "reference"),
                    "Chapter_No": chunk.chapter_no,
                    "Chapter_Title": chunk.chapter_title,
                    "Start_Clause": chunk.start_clause,
                    "End_Clause": chunk.end_clause,
                }
            )
            content = generate_chunk_yaml_header(**chunk_metadata) + "\n\n" + chunk.body + "\n"
            chunk_results.append(
                {
                    "index": index,
                    "path": str(path),
                    "Section_Type": section_type,
                    "Index_Weight": section_weights.get(section_type, "reference"),
                    "Chapter_No": chunk.chapter_no,
                    "Chapter_Title": chunk.chapter_title,
                    "Start_Clause": chunk.start_clause,
                    "End_Clause": chunk.end_clause,
                }
            )
            if not dry_run:
                section_dir.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

    body_continuity = continuity_result(section_chunks.get("body", []))
    explanation_continuity = continuity_result(section_chunks.get("clause_explanation", []))
    appendix_continuity = continuity_result(section_chunks.get("appendix", []))
    index_status, review_status, allow_body_test_index = _index_decision(
        body_count=len(section_chunks.get("body", [])),
        body_continuity=body_continuity,
        explanation_continuity=explanation_continuity,
    )

    counts = {section: len(chunks) for section, chunks in section_chunks.items()}
    counts.setdefault("body", 0)
    counts.setdefault("appendix", 0)
    counts.setdefault("clause_explanation", 0)

    return {
        "status": "dry_run" if dry_run else "generated",
        "source": str(source_path),
        "chunk_dir": str(chunk_dir),
        "chunks": chunk_results,
        "chunk_count": len(chunk_results),
        "counts": counts,
        "body_continuity": body_continuity,
        "explanation_continuity": explanation_continuity,
        "appendix_continuity": appendix_continuity,
        "body_gaps": body_continuity["Gaps"],
        "explanation_gaps": explanation_continuity["Gaps"],
        "appendix_gaps": appendix_continuity["Gaps"],
        "clause_gaps": body_continuity["Gaps"],
        "index_status": index_status,
        "review_status": review_status,
        "allow_body_test_index": allow_body_test_index,
        "would_write": [item["path"] for item in chunk_results],
    }

def _section_chunk_filename(index: int, chapter_title: str, section_type: str) -> str:
    title = chapter_title.strip()
    if section_type == "clause_explanation" and "条文说明" not in title:
        title = f"{title}_条文说明"
    raw = f"{index:03d}_{title}"
    return safe_chunk_filename("", raw)

def postprocess_mineru_package(
    package_dir: str | Path,
    metadata: dict[str, Any] | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Generate metadata.yaml, readable.md, chunks, and extraction_report.md."""
    package_path = Path(package_dir)
    full_md_path = package_path / "full.md"
    if not full_md_path.exists():
        raise FileNotFoundError(f"Missing MinerU full.md: {full_md_path}")

    metadata = _package_metadata(package_path, dict(metadata or {}))
    metadata_path = package_path / "metadata.yaml"
    report_path = package_path / "extraction_report.md"

    chunks_result = generate_chunks(
        package_path,
        metadata=metadata,
        source_md_name="full.md",
        dry_run=dry_run,
    )
    metadata["Body_Continuity"] = chunks_result["body_continuity"]["Status"]
    metadata["Explanation_Continuity"] = chunks_result["explanation_continuity"]["Status"]
    metadata["Appendix_Continuity"] = chunks_result["appendix_continuity"]["Status"]
    metadata["Body_Gaps"] = len(chunks_result.get("body_gaps", []))
    metadata["Explanation_Gaps"] = len(chunks_result.get("explanation_gaps", []))
    metadata["Appendix_Gaps"] = len(chunks_result.get("appendix_gaps", []))
    metadata["Index_Status"] = chunks_result["index_status"]
    metadata["Review_Status"] = chunks_result["review_status"]
    metadata["Chunk_Status"] = "generated" if chunks_result["chunk_count"] else "empty"
    package_yaml = generate_package_metadata_yaml(**metadata)
    readable_result = generate_readable_md(package_path, metadata=metadata, dry_run=dry_run)
    report_content = _extraction_report(metadata, readable_result, chunks_result)

    would_write = [str(metadata_path), str(report_path)]
    would_write.extend(readable_result.get("would_write", []))
    would_write.extend(chunks_result.get("would_write", []))

    if not dry_run:
        metadata_path.write_text(package_yaml, encoding="utf-8")
        report_path.write_text(report_content, encoding="utf-8")

    return {
        "status": "dry_run" if dry_run else "generated",
        "dry_run": dry_run,
        "package_dir": str(package_path),
        "metadata_path": str(metadata_path),
        "readable": readable_result,
        "chunks": chunks_result,
        "report_path": str(report_path),
        "would_write": would_write,
        "metadata_yaml": package_yaml if dry_run else None,
        "extraction_report": report_content if dry_run else None,
    }


def _readable_yaml(metadata: dict[str, Any], content: str) -> str:
    gb50300_result = {
        "division_code": metadata.get("GB50300_Code", "99_General"),
        "division_zh": metadata.get("Division", "未分类"),
        "sub_division": metadata.get("Sub_Division", ""),
        "confidence": metadata.get("Confidence", "unknown"),
    }
    return generate_yaml_header(
        _doc_type_en(metadata.get("Type", "")),
        metadata.get("Type", ""),
        metadata.get("Source", ""),
        gb50300_result,
        country_code=_country_code(metadata.get("Standard_System", "")),
        language=metadata.get("Language", "zh-CN"),
        char_count=len(content),
        Doc_ID=metadata.get("Doc_ID", ""),
        Title=metadata.get("Title", ""),
        Source_Path=metadata.get("Source_Path", ""),
        Extractor=metadata.get("Extractor", "MinerU"),
        Extractor_Model=metadata.get("Extractor_Model", ""),
        PDF_Type=metadata.get("PDF_Type", ""),
        Index_Level="readable",
        Index_Status=metadata.get("Index_Status", "pending"),
        Standard_No=metadata.get("Standard_No", ""),
        Standard_Name=metadata.get("Standard_Name", metadata.get("Title", "")),
        Issue_Date=metadata.get("Issue_Date", ""),
        Implementation_Date=metadata.get("Implementation_Date", ""),
        Status="readable_generated",
        Discipline=metadata.get("Discipline", ""),
    )


def _package_metadata(package_path: Path, metadata: dict[str, Any]) -> dict[str, Any]:
    content = (package_path / "full.md").read_text(encoding="utf-8")
    metadata.setdefault("Doc_ID", package_path.name)
    metadata.setdefault("Title", package_path.name)
    metadata.setdefault("Output_Path", str(package_path))
    metadata.setdefault("Source", metadata.get("Source_Path", ""))
    metadata.setdefault("Extractor", "MinerU")
    metadata.setdefault("Extraction_Date", datetime.now().strftime("%Y-%m-%d"))
    metadata.setdefault("Char_Count", len(content))
    metadata.setdefault("Markdown_Image_Refs", _count_markdown_images(content))
    metadata.setdefault("Image_Count", _count_images(package_path / "images"))
    metadata.setdefault("Table_Count", _count_markdown_tables(content))
    metadata.setdefault("Formula_Count", _count_formulas(content))
    metadata.setdefault("Clause_Ref_Count", _count_clauses(content))
    metadata.setdefault("Main_MD", "full.md")
    metadata.setdefault("Readable_MD", "readable.md")
    metadata.setdefault("Image_Dir", "images")
    metadata.setdefault("Chunk_Dir", "chunks")
    metadata.setdefault("Status", "extracted")
    metadata.setdefault("Chunk_Status", "pending")
    metadata.setdefault("Review_Status", "pending")
    metadata.setdefault("Index_Status", "pending")
    return metadata


def _extraction_report(
    metadata: dict[str, Any], readable_result: dict[str, Any], chunks_result: dict[str, Any]
) -> str:
    body_continuity = chunks_result.get("body_continuity", {})
    explanation_continuity = chunks_result.get("explanation_continuity", {})
    counts = chunks_result.get("counts", {})
    lines = [
        f"# Extraction Report - {metadata.get('Doc_ID', '')}",
        "",
        f"- Status: {chunks_result.get('status')}",
        f"- Readable_MD: {Path(readable_result.get('path', '')).name}",
        f"- Body_Chunks: {counts.get('body', 0)}",
        f"- Explanation_Chunks: {counts.get('clause_explanation', 0)}",
        f"- Appendix_Chunks: {counts.get('appendix', 0)}",
        f"- Body_Continuity: {body_continuity.get('Status', 'UNKNOWN')}",
        f"- Explanation_Continuity: {explanation_continuity.get('Status', 'UNKNOWN')}",
        f"- Review_Status: {chunks_result.get('review_status', '')}",
        f"- Index_Status: {chunks_result.get('index_status', '')}",
        f"- Allow_Body_Test_Index: {str(chunks_result.get('allow_body_test_index', False)).lower()}",
    ]
    for title, gaps in [
        ("Body Gaps", chunks_result.get("body_gaps", [])),
        ("Explanation Gaps", chunks_result.get("explanation_gaps", [])),
    ]:
        lines.append("")
        lines.append(f"## {title}")
        if not gaps:
            lines.append("- None")
            continue
        for gap in gaps:
            missing = ", ".join(gap.get("Missing", []))
            lines.append(
                f"- {gap.get('Chapter_No', '')} {gap.get('Chapter_Title', '')}: "
                f"{gap.get('Previous', '')} -> {gap.get('Next', '')}; missing {missing}"
            )
    return "\n".join(lines) + "\n"


def _index_decision(
    body_count: int,
    body_continuity: dict[str, Any],
    explanation_continuity: dict[str, Any],
) -> tuple[str, str, bool]:
    if body_count == 0:
        return "blocked_by_extraction_error", "pending_manual_review", False
    if body_continuity.get("Status") != "OK":
        return "blocked_by_body_continuity_gap", "pending_manual_review", False
    if explanation_continuity.get("Status") != "OK":
        return "ready_for_test_index_body_only", "pending_explanation_review", True
    return "ready_for_test_index", "passed", True


def _count_markdown_images(content: str) -> int:
    return len(re.findall(r"!\[[^\]]*\]\([^)]+\)", content))


def _count_images(image_dir: Path) -> int:
    if not image_dir.exists() or not image_dir.is_dir():
        return 0
    image_exts = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    return sum(1 for path in image_dir.iterdir() if path.suffix.lower() in image_exts)


def _count_markdown_tables(content: str) -> int:
    return len(re.findall(r"^\s*\|.+\|\s*$", content, flags=re.MULTILINE))


def _count_formulas(content: str) -> int:
    return len(re.findall(r"\$\$.*?\$\$|\$[^$\n]+\$|\\\(|\\\[", content, flags=re.DOTALL))


def _count_clauses(content: str) -> int:
    return len(re.findall(r"^\s*\d+(?:\.\d+){1,4}\s+", content, flags=re.MULTILINE))


def _doc_type_en(doc_type: str) -> str:
    if doc_type in {"技术规范", "Technical_Standards"}:
        return "Technical_Standards"
    if doc_type in {"公司管理规定", "Company_Regulations"}:
        return "Company_Regulations"
    return str(doc_type or "Technical_Standards")


def _country_code(standard_system: str) -> str:
    mapping = {
        "中国规范": "CN_Standards",
        "印尼规范": "ID_Standards",
        "美国规范": "US_Standards",
        "欧洲规范": "EU_Standards",
    }
    return mapping.get(standard_system, "")
