#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
md-ingester — 扫描 00_Inbox 中已有的 MD 文件，读 YAML 头部分类入库到 02_AI_KB。

适用场景：ChatGPT 手动提取后的 MD 文件一键归档。

目标路径规则：
    02_AI_KB/{Type}/[{Standard_System}/]{GB50300_Code}/{filename}.md
"""

import os
import sys
import re
import shutil
import argparse
from pathlib import Path
from datetime import datetime

# ============================================================
# 路径配置（独立，不依赖其他技能）
# ============================================================
WORKSPACE_ROOT = Path("C:/AI_Workspace")
INBOX_DIR = WORKSPACE_ROOT / "00_Inbox"
AI_KB_ROOT = WORKSPACE_ROOT / "02_Domains" / "Civil_Engineering" / "01_CE_Knowledge_Base" / "02_AI_KB"
PROCESSED_DIR = INBOX_DIR / "_processed"

# ============================================================
# YAML 解析（轻量级，避免依赖 PyYAML）
# ============================================================
def parse_yaml_header(filepath: Path) -> dict:
    """解析 MD 文件的 YAML front matter（--- 包围的块）。

    只读取 key: value 格式的行，不做完整 YAML 解析。
    """
    if not filepath.exists():
        return {}

    meta = {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            first = f.readline()
            if not first.strip().startswith("---"):
                return {}  # 无 YAML 头部
            for line in f:
                line = line.strip()
                if line.startswith("---"):
                    break
                if ":" in line:
                    key, _, val = line.partition(":")
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    meta[key] = val
    except Exception:
        return {}

    return meta


# ============================================================
# 路径生成
# ============================================================
def build_target_path(meta: dict, filename: str) -> Path | None:
    """根据 YAML 元数据生成目标路径。

    返回目标文件的完整 Path，如果元数据不完整则返回 None。
    """
    doc_type = meta.get("Type", "")
    gb_code = meta.get("GB50300_Code", "99_General")
    std_system = meta.get("Standard_System", "")

    if not doc_type:
        return None

    # Type 到文件夹名的映射
    type_map = {
        "技术规范": "Technical_Standards",
        "施工方案": "Construction_Method",
        "施工组织设计": "Construction_Organization",
        "公司管理规定": "Company_Regulations",
        "计算书": "Calculation_Sheets",
        "质量策划": "Quality_Management",
        "联审纪要": "Review_Records",
    }
    type_folder = type_map.get(doc_type, doc_type.replace(" ", "_"))

    if doc_type == "技术规范" and std_system:
        # 规范里一区二区目录（CN_Standards / ID_Standards 等）
        system_map = {
            "中国规范": "CN_Standards",
            "印尼规范": "ID_Standards",
            "美国规范": "US_Standards",
            "欧洲规范": "EU_Standards",
        }
        system_folder = system_map.get(std_system, std_system.replace(" ", "_"))
        return AI_KB_ROOT / type_folder / system_folder / gb_code / filename

    return AI_KB_ROOT / type_folder / gb_code / filename


# ============================================================
# 去重检测
# ============================================================
def find_existing_by_filename(target_dir: Path, filename: str) -> list[Path]:
    """在目标目录中按文件名查找已存在的文件。"""
    if not target_dir.exists():
        return []
    return [p for p in target_dir.rglob(filename) if p.is_file()]


def find_existing_by_source(target_dir: Path, source: str) -> list[Path]:
    """在目标目录中按 Source 字段查找已存在的文件。"""
    if not target_dir.exists() or not source:
        return []
    results = []
    for md in target_dir.rglob("*.md"):
        try:
            with open(md, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip().startswith("---") and "Source" not in locals():
                        continue
                    if "Source:" in line:
                        if source in line:
                            results.append(md)
                        break
                    if len(results) > 0 and line.strip().startswith("---"):
                        break
        except Exception:
            continue
    return results


# ============================================================
# 主流程
# ============================================================
def ingest_md_files(inbox_dir: Path = None, dry_run: bool = False) -> dict:
    """扫描 Inbox 中的 MD 文件，按 YAML 分类入库。

    Returns:
        dict: {ingested, skipped, errors, results}
    """
    if inbox_dir is None:
        inbox_dir = INBOX_DIR

    md_files = sorted(inbox_dir.glob("*.md"))

    if not md_files:
        print("📭 Inbox 中没有 MD 文件")
        return {"ingested": 0, "skipped": 0, "errors": 0, "results": []}

    results = []
    ingested = 0
    skipped = 0
    errors = 0

    for i, md_file in enumerate(md_files):
        filename = md_file.name
        print(f"\n[{i+1}/{len(md_files)}] {filename}")

        # 1. 解析 YAML
        meta = parse_yaml_header(md_file)
        if not meta:
            print("  ⏭️ 跳过：无 YAML 头部")
            skipped += 1
            results.append({"filename": filename, "status": "skipped",
                           "reason": "no_yaml_header"})
            continue

        doc_type = meta.get("Type", "未知")
        gb_code = meta.get("GB50300_Code", "99_General")
        std_system = meta.get("Standard_System", "")
        source = meta.get("Source", "")

        # 2. 生成目标路径
        target = build_target_path(meta, filename)
        if target is None:
            print("  ⏭️ 跳过：YAML 缺少 Type 字段")
            skipped += 1
            results.append({"filename": filename, "status": "skipped",
                           "reason": "missing_type"})
            continue

        # 3. 去重检测
        existing_name = find_existing_by_filename(target.parent, filename)
        if existing_name:
            print(f"  ⏭️ 跳过：目标已存在同名文件 → {existing_name[0]}")
            skipped += 1
            results.append({"filename": filename, "status": "skipped",
                           "reason": "duplicate_filename",
                           "existing": str(existing_name[0])})
            continue

        if source:
            existing_src = find_existing_by_source(target.parent, source)
            if existing_src:
                print(f"  ⏭️ 跳过：目标已存在同源文件 → {existing_src[0]}")
                skipped += 1
                results.append({"filename": filename, "status": "skipped",
                               "reason": "duplicate_source",
                               "existing": str(existing_src[0])})
                continue

        # 4. 执行入库
        if dry_run:
            print(f"  🔍 [DRY-RUN] → {target}")
            results.append({"filename": filename, "status": "dry_run",
                           "target": str(target),
                           "type": doc_type,
                           "gb_code": gb_code})
            ingested += 1
        else:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(md_file), str(target))
                print(f"  ✅ → {target}")
                print(f"     {doc_type} | {gb_code} | {std_system or '—'}")
                results.append({"filename": filename, "status": "ingested",
                               "target": str(target),
                               "type": doc_type,
                               "gb_code": gb_code})
                ingested += 1
            except Exception as e:
                print(f"  ❌ 失败：{e}")
                errors += 1
                results.append({"filename": filename, "status": "error",
                               "reason": str(e)})

    # 汇总
    print(f"\n{'='*50}")
    print(f"  MD 入库完成")
    print(f"  ✅ 入库: {ingested}")
    print(f"  ⏭️ 跳过: {skipped}")
    print(f"  ❌ 失败: {errors}")
    print(f"  📄 总计: {len(md_files)}")
    if dry_run:
        print(f"  🔍 [DRY-RUN 模式] 未实际移动文件")

    return {"ingested": ingested, "skipped": skipped, "errors": errors,
            "results": results}


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="扫描 Inbox 中的 Markdown 文件并按 YAML 元数据入库")
    parser.add_argument("--dry-run", action="store_true", help="仅预览入库计划，不实际移动文件")
    parser.add_argument("--inbox", type=Path, help="覆盖默认 Inbox 目录")
    args = parser.parse_args()

    dry_run = args.dry_run
    if dry_run:
        print("🔍 [DRY-RUN] 仅预览入库计划，不实际移动文件\n")

    ingest_md_files(inbox_dir=args.inbox, dry_run=dry_run)
