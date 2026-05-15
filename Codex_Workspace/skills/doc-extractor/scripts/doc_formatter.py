#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Formatting helpers for doc-extractor and MinerU post-processing."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any


PACKAGE_METADATA_FIELDS = [
    "Doc_ID",
    "Type",
    "Title",
    "Source",
    "Source_Path",
    "Output_Path",
    "Standard_No",
    "Standard_System",
    "Standard_Type",
    "Language",
    "Division",
    "Sub_Division",
    "GB50300_Code",
    "Discipline",
    "Confidence",
    "Extractor",
    "Extractor_Model",
    "SDK_Version",
    "Extraction_Date",
    "PDF_Type",
    "Page_Count",
    "Char_Count",
    "Image_Count",
    "Markdown_Image_Refs",
    "Table_Count",
    "Formula_Count",
    "Clause_Ref_Count",
    "Main_MD",
    "Readable_MD",
    "Image_Dir",
    "Chunk_Dir",
    "Status",
    "Chunk_Status",
    "Review_Status",
    "Index_Status",
    "Quality",
    "Notes",
]


READABLE_EXTRA_FIELDS = [
    "Doc_ID",
    "Title",
    "Source_Path",
    "Extractor",
    "Extractor_Model",
    "PDF_Type",
    "Index_Level",
    "Index_Status",
    "Standard_No",
    "Standard_Name",
    "Issue_Date",
    "Implementation_Date",
    "Status",
]


CHUNK_YAML_FIELDS = [
    "Doc_ID",
    "Type",
    "Title",
    "Source",
    "Language",
    "Extraction_Date",
    "Standard_No",
    "Standard_System",
    "Standard_Type",
    "Division",
    "Sub_Division",
    "GB50300_Code",
    "Discipline",
    "Extractor",
    "Extractor_Model",
    "Index_Level",
    "Section_Type",
    "Index_Weight",
    "Chapter_No",
    "Chapter_Title",
    "Start_Clause",
    "End_Clause",
    "Index_Status",
    "Confidence",
]


def _yaml_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        if not value:
            return "[]"
        lines = [""]
        for item in value:
            lines.append(f"  - {_yaml_value(item)}")
        return "\n".join(lines)
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    if "\n" in text:
        return '"' + text.replace('"', '\\"').replace("\n", "\\n") + '"'
    return text


def _ordered_yaml_lines(fields: list[str], values: dict[str, Any]) -> list[str]:
    lines = []
    seen = set()
    for field in fields:
        seen.add(field)
        lines.append(f"{field}: {_yaml_value(values.get(field, ''))}")
    for field, value in values.items():
        if field not in seen:
            lines.append(f"{field}: {_yaml_value(value)}")
    return lines


def detect_standard_type(filename: str) -> str:
    upper = filename.upper()
    if re.search(r"\bGB\s*/\s*T\b", upper):
        return "国标(推荐)"
    if re.search(r"\bGB[-\s]?\d", upper):
        return "国标"
    if re.search(r"\bJGJ\s*/\s*T\b", upper):
        return "建工行标(推荐)"
    if re.search(r"\bJGJ[-\s]?\d", upper):
        return "建工行标"
    if re.search(r"\bCJJ[-\s]?\d", upper):
        return "城镇建设"
    if re.search(r"\bDBJ?[-\s/]?\d|DG[J]?[-\s/]?\d", upper):
        return "地方标准"
    if re.search(r"\bYB[-\s/]?\d", upper):
        return "冶金行标"
    if re.search(r"\bTCECS\b", upper):
        return "协会标准"
    if re.search(r"\bASTM\b", upper):
        return "国际标准"
    if re.search(r"\bEN[-\s]?\d|EUROCODE", upper):
        return "欧洲标准"
    if re.search(r"\bSNI[-\s]?\d", upper):
        return "印尼标准"
    return "其他"


def _discipline_from_gb50300(division_code: str) -> str:
    discipline_map = {
        "01_Foundation": "岩土/基础",
        "02_Structure": "结构",
        "03_Architecture": "建筑",
        "04_Roofing": "建筑",
        "05_Electrical": "机电/电气",
        "05_MEP": "机电",
        "06_HVAC": "机电/暖通",
        "07_Plumbing": "机电/给排水",
        "08_Intelligent": "智能化",
        "09_Elevator": "特种设备",
        "09_Safety": "安全",
        "10_Energy": "节能",
        "11_Scaffolding": "脚手架/模板支架",
        "12_Machinery": "施工机械",
        "99_General": "通用",
    }
    return discipline_map.get(division_code, "通用")


def generate_package_metadata_yaml(**metadata: Any) -> str:
    """Generate package-level metadata.yaml content for one MinerU output folder."""
    values = dict(metadata)
    values.setdefault("Extraction_Date", datetime.now().strftime("%Y-%m-%d"))
    values.setdefault("Main_MD", "full.md")
    values.setdefault("Readable_MD", "readable.md")
    values.setdefault("Image_Dir", "images")
    values.setdefault("Chunk_Dir", "chunks")
    values.setdefault("Status", "extracted")
    values.setdefault("Chunk_Status", "pending")
    values.setdefault("Review_Status", "pending")
    values.setdefault("Index_Status", "pending")
    return "\n".join(_ordered_yaml_lines(PACKAGE_METADATA_FIELDS, values)) + "\n"


def generate_yaml_header(
    doc_type,
    doc_type_zh,
    filename,
    gb50300_result,
    country_code="",
    language="zh-CN",
    ocr_warning=False,
    char_count=0,
    risk_level="",
    risk_basis="",
    project_name="",
    building_type="",
    **extra_fields: Any,
):
    """Generate YAML front matter for readable Markdown, preserving old fields."""
    timestamp = extra_fields.get("Extraction_Date") or datetime.now().strftime("%Y-%m-%d")
    division_code = gb50300_result.get("division_code", "99_General")
    discipline = _discipline_from_gb50300(division_code)

    yaml_lines = [
        "---",
        f"Type: {_yaml_value(doc_type_zh)}",
        f"Source: {_yaml_value(filename)}",
    ]

    for field in READABLE_EXTRA_FIELDS:
        if field in extra_fields and extra_fields[field] not in (None, ""):
            yaml_lines.append(f"{field}: {_yaml_value(extra_fields[field])}")

    if project_name:
        yaml_lines.append(f"Project: {_yaml_value(project_name)}")
    if building_type and building_type != "其他建筑":
        yaml_lines.append(f"Building_Type: {_yaml_value(building_type)}")

    yaml_lines.extend(
        [
            f"Language: {_yaml_value(language)}",
            f"Extraction_Date: {_yaml_value(timestamp)}",
            f"Char_Count: {_yaml_value(char_count)}",
        ]
    )

    if ocr_warning:
        yaml_lines.append("OCR_Warning: true")

    if doc_type == "Technical_Standards":
        yaml_lines.append("Strictness: 一般条文")
        country_map = {
            "CN_Standards": "中国规范",
            "ID_Standards": "印尼规范",
            "US_Standards": "美国规范",
            "EU_Standards": "欧洲规范",
        }
        yaml_lines.append(f"Standard_System: {country_map.get(country_code, '未知')}")
        yaml_lines.append(f"Standard_Type: {detect_standard_type(filename)}")
    elif doc_type == "Company_Regulations":
        yaml_lines.append("Standard_System: 公司管理规定")

    if doc_type == "Construction_Method" and risk_level:
        yaml_lines.append(f"Risk_Level: {_yaml_value(risk_level)}")
        if risk_basis:
            yaml_lines.append(f"Risk_Basis: {_yaml_value(risk_basis)}")

    yaml_lines.extend(
        [
            f"Division: {_yaml_value(gb50300_result.get('division_zh', '未分类'))}",
            f"Sub_Division: {_yaml_value(gb50300_result.get('sub_division') or '未提供')}",
            f"GB50300_Code: {_yaml_value(division_code)}",
            f"Discipline: {_yaml_value(extra_fields.get('Discipline') or discipline)}",
            f"Confidence: {_yaml_value(gb50300_result.get('confidence', 'unknown'))}",
            "---",
        ]
    )
    return "\n".join(yaml_lines)


def generate_chunk_yaml_header(**metadata: Any) -> str:
    """Generate YAML front matter for chunks/*.md."""
    values = dict(metadata)
    values.setdefault("Extraction_Date", datetime.now().strftime("%Y-%m-%d"))
    values.setdefault("Index_Level", "chunk")
    values.setdefault("Index_Status", "pending")
    lines = ["---"]
    lines.extend(_ordered_yaml_lines(CHUNK_YAML_FIELDS, values))
    lines.append("---")
    return "\n".join(lines)
