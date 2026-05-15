"""
文件判定器 - file-detector
快速预检 PDF 文件类型，估算处理时间，决定是否跳过。

工作流：
1. 快速扫描 PDF（PyMuPDF，仅读前 3 页 + 末页样本）
2. 判定类型：文字型 / 扫描型 / 损坏
3. 估算提取时间（页数 × OCR速率 + 公式数 × Qwen-VL速率）
4. 决定分流：
   - 文字型 → 进入 batch_process.py
   - 扫描型 + 估算时间 ≤ 20 分钟 → 进入 batch_process.py
   - 扫描型 + 估算时间 > 20 分钟 → 跳过：直接归档 + auditor 标记

author: WorkBuddy
"""

import os
import re
import sys
import json
import time
import argparse
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import Optional


# ============================================================
# 配置
# ============================================================

# 扫描型判定阈值
SCAN_TEXT_THRESHOLD = 50       # 前3页字符总数低于此值 → 疑似扫描件
SCAN_IMAGE_MIN_RATIO = 0.60   # 图片面积 / 页面面积 ≥ 60% → 扫描件

# 时间估算参数（分钟）
OCR_RATE_PER_PAGE = 0.20       # pytesseract OCR ≈ 0.2 分钟/页
FORMULA_RATE_PER_ITEM = 1.5    # Qwen-VL 公式识别 ≈ 1.5 分钟/个
FORMULA_DENSITY_PER_100P = 8  # 扫描型规范平均每100页含约 8 个公式（经验值）

# 跳过阈值（分钟）
SKIP_TIME_THRESHOLD_MIN = 20  # 估算时间 > 20 分钟 → 跳过

# 样本页数
SAMPLE_PAGES_FRONT = 3         # 前 N 页采样（文本量 + 图片覆盖率）
SAMPLE_PAGES_BACK = 1          # 末尾 N 页采样（判断是否全篇扫描）

# 输出目录
SKIP_TAG_DIR = "skip_tags"     # 跳过文件标记目录（存放 JSON 清单）


# ============================================================
# 数据模型
# ============================================================

@dataclass
class DetectionResult:
    filepath: str
    filename: str
    page_count: int

    # 判定结果
    file_type: str           # '矢量版' / '扫描件' / '损坏'
    detection_confidence: str # '高' / '中' / '低'

    # 采样数据
    sample_pages: int        # 实际采样页数
    sample_text_chars: int    # 采样页总字符数
    avg_text_per_page: float  # 平均每页字符数
    sample_image_ratio: float  # 采样页图片覆盖率（最大值）
    has_formulas: bool        # 是否检测到公式特征

    # 时间估算
    estimated_ocr_mins: float   # OCR 估算时间（分钟）
    estimated_formula_mins: float # 公式识别估算时间（分钟）
    estimated_total_mins: float   # 总估算时间（分钟）

    # 分流决策
    decision: str             # 'process' / 'skip'
    reason: str               # 决策原因

    # 🆕 深度检测（有默认值，必须在所有无默认值字段之后）
    deep_grade: str = ""     # 'text_rich'/'text_low'/'text_sparse'/'true_scan'
    deep_avg_chars: float = 0  # 平均每页字符数


# ============================================================
# PDF 检测核心
# ============================================================

def detect_pdf_type(filepath: str) -> DetectionResult:
    """
    检测单个 PDF 的类型，并估算处理时间。
    仅扫描前 3 页 + 末尾 1 页，速度极快。

    Returns:
        DetectionResult
    """
    filename = os.path.basename(filepath)

    try:
        try:
            import fitz
        except ImportError as exc:
            raise ImportError("请先安装 PyMuPDF: pip install pymupdf") from exc

        doc = fitz.open(filepath)
    except Exception as e:
        return _damaged_result(filepath, filename, reason=f"无法打开文件: {e}")

    page_count = len(doc)
    if page_count == 0:
        doc.close()
        return _damaged_result(filepath, filename, reason="PDF 页数为 0")

    doc.close()

    # ---------- 采样策略 ----------
    # 前 3 页：主要采样（封面/目录/正文开头，最能判断是否为扫描）
    # 末 1 页：辅助判断（有些扫描件前几页是文字型扫描，主体是图片）
    sample_indices = list(range(min(SAMPLE_PAGES_FRONT, page_count)))
    if page_count > SAMPLE_PAGES_FRONT:
        sample_indices.append(page_count - 1)
    sample_indices = sorted(set(sample_indices))

    # ---------- 数据收集 ----------
    sample_text_chars = 0
    max_image_ratio = 0.0
    has_formulas = False

    # 公式特征检测关键词（采样阶段快速判断，不调 API）
    FORMULA_KEYWORDS = [
        '∑', '∫', '√', '∞', '≤', '≥', '±', '×', '÷', '∂', '∇',
        'α', 'β', 'γ', 'δ', 'ω', 'Σ', 'Π', 'Δ', 'Ω',
        '公式', '系数', '计算', '设计值', '参数',
    ]

    try:
        doc = fitz.open(filepath)
        for idx in sample_indices:
            page = doc[idx]
            page_rect = page.rect
            page_area = page_rect.width * page_rect.height

            # 1. 提取文本
            text = page.get_text()
            text_len = len(text.strip())
            sample_text_chars += text_len

            # 2. 检测公式特征
            if any(kw in text for kw in FORMULA_KEYWORDS):
                has_formulas = True

            # 3. 计算图片覆盖率
            for img_info in page.get_images(full=True):
                try:
                    xref = img_info[0]
                    img_rects = page.get_image_rects(xref)
                    for img_rect in img_rects:
                        img_area = img_rect.width * img_rect.height
                        ratio = img_area / page_area if page_area > 0 else 0
                        if ratio > max_image_ratio:
                            max_image_ratio = ratio
                except Exception:
                    continue

        doc.close()
    except Exception as e:
        return _damaged_result(filepath, filename, reason=f"读取出错: {e}")

    # ---------- 类型判定 ----------
    avg_text_per_page = sample_text_chars / len(sample_indices) if sample_indices else 0

    if avg_text_per_page < SCAN_TEXT_THRESHOLD and max_image_ratio >= SCAN_IMAGE_MIN_RATIO:
        file_type = '扫描件'
        confidence = '高' if max_image_ratio >= 0.80 else '中'
    elif avg_text_per_page < 10:
        file_type = '扫描件'
        confidence = '高'
    elif avg_text_per_page >= SCAN_TEXT_THRESHOLD and max_image_ratio < SCAN_IMAGE_MIN_RATIO:
        file_type = '矢量版'
        confidence = '高'
    else:
        # 边界情况：文字少但图片也少 → 可能是加密/受保护 PDF
        file_type = '扫描件'
        confidence = '低'

    # ---------- 时间估算 ----------
    if file_type == '矢量版':
        # 矢量版直接用 pdfplumber 提取文字，不需要 OCR
        # 仅估算公式检测（公式识别通常在提取文字之后）
        estimated_ocr_mins = 0.1  # 极快，只是提取文字
        formula_count = 0 if not has_formulas else max(1, int(page_count / 100))
        estimated_formula_mins = formula_count * FORMULA_RATE_PER_ITEM
    else:
        # 扫描件需要 OCR
        estimated_ocr_mins = page_count * OCR_RATE_PER_PAGE
        # 估算公式数量：经验值 × 覆盖率修正
        base_formulas = int(page_count / 100 * FORMULA_DENSITY_PER_100P)
        # 覆盖率越高 → 公式越多
        coverage_factor = max_image_ratio if file_type == '扫描件' else 0.5
        formula_count = max(1, int(base_formulas * coverage_factor))
        estimated_formula_mins = formula_count * FORMULA_RATE_PER_ITEM

    estimated_total_mins = estimated_ocr_mins + estimated_formula_mins

    # ---------- 分流决策 ----------
    if file_type == '矢量版':
        decision = 'process'
        reason = f'矢量版，估算处理时间 {estimated_total_mins:.1f} 分钟，进入提取流程'
    elif estimated_total_mins <= SKIP_TIME_THRESHOLD_MIN:
        decision = 'process'
        reason = f'扫描件，估算 {estimated_total_mins:.1f} 分钟 ≤ {SKIP_TIME_THRESHOLD_MIN} 分钟阈值，进入提取流程'
    else:
        decision = 'skip'
        reason = (f'扫描件，估算 {estimated_total_mins:.1f} 分钟 > {SKIP_TIME_THRESHOLD_MIN} 分钟阈值，'
                  f'跳过提取，直接归档并标记')

    return DetectionResult(
        filepath=filepath,
        filename=filename,
        page_count=page_count,
        file_type=file_type,
        detection_confidence=confidence,
        sample_pages=len(sample_indices),
        sample_text_chars=sample_text_chars,
        avg_text_per_page=round(avg_text_per_page, 1),
        sample_image_ratio=round(max_image_ratio, 3),
        has_formulas=has_formulas,
        estimated_ocr_mins=round(estimated_ocr_mins, 1),
        estimated_formula_mins=round(estimated_formula_mins, 1),
        estimated_total_mins=round(estimated_total_mins, 1),
        decision=decision,
        reason=reason,
    )


def detect_pdf_deep(filepath: str, sample_pages: int = 10) -> DetectionResult:
    """
    深度检测：对指定页数采样，精确区分真扫描件与嵌入文字层。
    
    与 detect_pdf_type（快速模式，4页采样）互补：
    - 快速模式用于批量初筛
    - 深度模式用于精准判决（特别是被快速模式误判为扫描件的文件）
    
    分类：
    - text_rich: 均≥200字/页 → 正常文字
    - text_low:  50-199字/页 → 低质量文字（可提取）
    - text_sparse: 5-49字/页 → 稀疏文字（可提取或OCR）
    - true_scan: <5字/页 → 真扫描件（必须OCR）
    """
    import pdfplumber
    result = detect_pdf_type(filepath)
    
    try:
        with pdfplumber.open(filepath) as pdf:
            pages = min(len(pdf.pages), sample_pages)
            chars = 0
            pages_with_text = 0
            for page in pdf.pages[:pages]:
                t = page.extract_text()
                if t and t.strip():
                    chars += len(t.strip())
                    pages_with_text += 1
            
            avg = chars / pages if pages > 0 else 0
            
            if avg < 5:
                result.deep_grade = 'true_scan'
            elif avg < 50:
                result.deep_grade = 'text_sparse'
            elif avg < 200:
                result.deep_grade = 'text_low'
            else:
                result.deep_grade = 'text_rich'
            
            result.deep_avg_chars = round(avg, 1)
            # 深度检测可能修正快速模式的结果
            if result.deep_grade == 'true_scan':
                result.file_type = '扫描件'
                result.detection_confidence = '高'
            elif result.deep_grade in ('text_rich', 'text_low'):
                result.file_type = '矢量版'
                result.detection_confidence = '高（深度修正）'
    except Exception as e:
        result.deep_grade = 'error'
        result.deep_avg_chars = -1
    
    return result


def _damaged_result(filepath: str, filename: str, reason: str) -> DetectionResult:
    return DetectionResult(
        filepath=filepath,
        filename=filename,
        page_count=0,
        file_type='损坏',
        detection_confidence='高',
        sample_pages=0,
        sample_text_chars=0,
        avg_text_per_page=0.0,
        sample_image_ratio=0.0,
        has_formulas=False,
        estimated_ocr_mins=0.0,
        estimated_formula_mins=0.0,
        estimated_total_mins=0.0,
        decision='skip',
        reason=f'损坏: {reason}',
    )


# ============================================================
# 批量扫描
# ============================================================

def scan_directory(target_dir: str, output_dir: str = None,
                   extensions: list = None, recursive: bool = False) -> dict:
    """
    扫描目录中的所有 PDF，返回检测结果。
    支持递归扫描子目录。
    """
    if extensions is None:
        extensions = ['.pdf']

    target_path = Path(target_dir)
    if recursive:
        pdf_files = [f for f in target_path.rglob("*")
                     if f.is_file() and f.suffix.lower() in extensions]
    else:
        pdf_files = [f for f in target_path.iterdir()
                     if f.is_file() and f.suffix.lower() in extensions]

    results = []
    skip_list = []      # 需要跳过的文件
    process_list = []   # 需要处理的文件

    print(f"\n{'='*60}")
    print(f"  文件判定器 - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")
    print(f"  目标目录: {target_dir}")
    print(f"  PDF 文件数: {len(pdf_files)}")
    print(f"  跳过阈值: {SKIP_TIME_THRESHOLD_MIN} 分钟")
    print()

    for i, pdf_file in enumerate(pdf_files, 1):
        print(f"[{i}/{len(pdf_files)}] 扫描 {pdf_file.name}...", end=" ", flush=True)
        result = detect_pdf_type(str(pdf_file))
        results.append(result)

        status_icon = "🔄" if result.decision == 'process' else "⏭️ "
        print(f"{status_icon} {result.file_type} | {result.estimated_total_mins}min | {result.reason[:40]}")

        if result.decision == 'skip':
            skip_list.append(result)
        else:
            process_list.append(result)

    # 统计
    vector_count = sum(1 for r in results if r.file_type == '矢量版')
    scan_count = sum(1 for r in results if r.file_type == '扫描件')
    damaged_count = sum(1 for r in results if r.file_type == '损坏')
    skip_count = len(skip_list)

    print(f"\n{'='*60}")
    print(f"  扫描完成")
    print(f"{'='*60}")
    print(f"  矢量版: {vector_count} → 进入提取")
    print(f"  扫描件（可处理）: {scan_count - skip_count} → 进入提取")
    print(f"  扫描件（跳过）: {skip_count} → 直接归档 + 标记")
    print(f"  损坏文件: {damaged_count} → 需人工处理")
    print(f"  总计: {len(pdf_files)}")

    # 生成跳过文件清单（供 auditor 标记使用）
    if skip_list:
        skip_report = {
            "timestamp": datetime.now().isoformat(),
            "target_dir": target_dir,
            "skip_threshold_min": SKIP_TIME_THRESHOLD_MIN,
            "total_files": len(pdf_files),
            "skipped_count": len(skip_list),
            "skipped_files": [
                {
                    "filename": r.filename,
                    "filepath": r.filepath,
                    "page_count": r.page_count,
                    "file_type": r.file_type,
                    "estimated_total_mins": r.estimated_total_mins,
                    "reason": r.reason,
                }
                for r in skip_list
            ],
        }

        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
            tag_file = os.path.join(output_dir, f"skip_tags_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
            with open(tag_file, 'w', encoding='utf-8') as f:
                json.dump(skip_report, f, ensure_ascii=False, indent=2)
            print(f"\n  📋 跳过文件清单: {tag_file}")

    # 生成详细报告
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        report_file = os.path.join(output_dir, f"file_detection_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        report = {
            "timestamp": datetime.now().isoformat(),
            "target_dir": target_dir,
            "summary": {
                "total": len(pdf_files),
                "vector": vector_count,
                "scan_process": scan_count - skip_count,
                "scan_skip": skip_count,
                "damaged": damaged_count,
            },
            "results": [asdict(r) for r in results],
        }
        with open(report_file, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"  📋 详细报告: {report_file}")

    return {
        "results": results,
        "skip_list": skip_list,
        "process_list": process_list,
        "summary": {
            "total": len(pdf_files),
            "vector": vector_count,
            "scan_process": scan_count - skip_count,
            "scan_skip": skip_count,
            "damaged": damaged_count,
        }
    }


# ============================================================
# CLI 入口
# ============================================================

def main():
    global SKIP_TIME_THRESHOLD_MIN
    parser = argparse.ArgumentParser(description="PDF 文件类型判定与处理分流")
    parser.add_argument("target", nargs="?", help="目标目录或文件路径")
    parser.add_argument("-o", "--output", default=None, help="报告输出目录")
    parser.add_argument("--threshold", type=float, default=SKIP_TIME_THRESHOLD_MIN,
                        help=f"跳过阈值（分钟），默认 {SKIP_TIME_THRESHOLD_MIN}")
    parser.add_argument("--dry-run", action="store_true",
                        help="仅扫描，不生成报告")
    parser.add_argument("--recursive", action="store_true",
                        help="递归扫描子目录中的所有 PDF")
    parser.add_argument("--pre-ingest", action="store_true",
                        help="入库前质检模式：清理废止/重复/报批稿，选优，标记超大文件")
    parser.add_argument("--pre-ingest-dry-run", action="store_true",
                        help="质检预览模式（不实际删除文件）")
    parser.add_argument("--deep", action="store_true",
                        help="深度检测模式：10页采样精确区分真扫描件与嵌入文字层")

    args = parser.parse_args()

    if args.threshold:
        SKIP_TIME_THRESHOLD_MIN = args.threshold

    if not args.target:
        print("用法: python file_detector.py <目录> [-o 输出目录] [--pre-ingest]")
        return

    target = Path(args.target)

    if args.pre_ingest or args.pre_ingest_dry_run:
        # 入库前质检模式
        auto_clean = not args.pre_ingest_dry_run
        result = pre_ingest_check(str(target), auto_clean=auto_clean)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if target.is_file():
        # 单文件检测
        result = detect_pdf_type(str(target))
        print(f"\n{'='*60}")
        print(f"  文件: {result.filename}")
        print(f"  类型: {result.file_type} ({result.detection_confidence}置信度)")
        print(f"  页数: {result.page_count}")
        print(f"  采样页数: {result.sample_pages}，采样字符: {result.sample_text_chars}，"
              f"平均 {result.avg_text_per_page} 字符/页")
        print(f"  图片覆盖率: {result.sample_image_ratio:.1%}")
        print(f"  估算处理时间: {result.estimated_total_mins:.1f} 分钟")
        print(f"  决策: {result.decision.upper()}")
        print(f"  原因: {result.reason}")
        print(f"{'='*60}")

        if not args.dry_run:
            print(json.dumps(asdict(result), ensure_ascii=False, indent=2))

    elif target.is_dir():
        # 深度检测模式
        if args.deep:
            import pdfplumber
            print(f"\n{'='*60}")
            print(f"  深度检测 - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
            print(f"{'='*60}")
            pdf_files = sorted([f for f in target.glob('*.pdf') if f.is_file() and '_converted' not in str(f)])
            grades = {'text_rich': 0, 'text_low': 0, 'text_sparse': 0, 'true_scan': 0}
            for f in pdf_files:
                r = detect_pdf_deep(str(f))
                icon = {'text_rich': '✅', 'text_low': '🟢', 'text_sparse': '🟡', 'true_scan': '🔴'}.get(r.deep_grade, '❓')
                grades[r.deep_grade] = grades.get(r.deep_grade, 0) + 1
                print(f'{icon} {r.filename[:55]:55s} | avg {r.deep_avg_chars:6.0f} ch/p | {r.deep_grade}')
            print(f"\n  ✅ text_rich(≥200): {grades['text_rich']} | 🟢 text_low(50-199): {grades['text_low']}")
            print(f"  🟡 text_sparse(5-49): {grades.get('text_sparse', 0)} | 🔴 true_scan(<5): {grades.get('true_scan', 0)}")
            return
        # 目录批量扫描
        scan_directory(str(target), args.output, recursive=args.recursive)

    else:
        print(f"目标不存在: {args.target}")


# ============================================================
# 入库前质检
# ============================================================

# 废弃/非正式文档标记关键词
OBSOLETE_MARKERS = ['废止', '作废', '废除', '过期', '失效']
NON_OFFICIAL_MARKERS = ['报批稿', '征求意见稿', '修订介绍', '讨论稿', '送审稿',
                        '初稿', '草稿', '过程稿']
VERSION_NEW_SUFFIX = re.compile(r'[（(]\s*(\d{4})\s*年?版?\s*[）)]')

def pre_ingest_check(inbox_dir: str, auto_clean: bool = True,
                     max_size_mb: int = 50) -> dict:
    """
    入库前质检：扫描 Inbox，清理不合格文件，去重选优。
    
    规则：
    1. 删除空文件（< 1KB）
    2. 标记/删除含废止关键词的文件
    3. 标记/删除报批稿等非正式文本
    4. 同名重复取优：矢量版优先，同类中取大文件
    5. 新版替旧版：检测到更新版本号则删除旧版
    6. 标记超大文件（可能为扫描件）

    Args:
        inbox_dir: Inbox 目录路径
        auto_clean: True 则自动删除问题文件，False 仅报告
        max_size_mb: 超过此大小的文件标记为警戒

    Returns:
        dict: {deleted, flagged, kept, details}
    """
    inbox = Path(inbox_dir)
    if not inbox.exists():
        return {'error': f'目录不存在: {inbox_dir}'}

    deleted = []
    flagged = []
    kept = []
    
    # 扫描所有 PDF
    all_files = set()
    for pattern in ['*.pdf', '*.PDF', '*.Pdf']:
        for f in inbox.glob(pattern):
            if '_converted' not in str(f) and f.is_file():
                all_files.add(f.name)  # Use name string as dedup key
    # Convert back to Path objects
    all_files = sorted([inbox / n for n in all_files], key=lambda f: f.name.lower())

    print(f"\n{'='*60}")
    print(f"  入库前质检")
    print(f"{'='*60}")
    print(f"  Inbox: {inbox_dir}")
    print(f"  PDF 数: {len(all_files)}")
    print()

    # ---- 规则1: 空文件 ----
    for f in list(all_files):
        if f.stat().st_size < 1024:
            reason = f'空文件({f.stat().st_size}B)'
            if auto_clean:
                f.unlink()
                print(f'  🗑 {reason}: {f.name[:60]}')
            else:
                print(f'  ⚠️ {reason}: {f.name[:60]}')
            deleted.append({'file': f.name, 'reason': reason})
            all_files.remove(f)

    # ---- 规则2: 废止文件 ----
    for f in list(all_files):
        for marker in OBSOLETE_MARKERS:
            if marker in f.name:
                reason = f'含废止标记"{marker}"'
                if auto_clean:
                    f.unlink()
                    print(f'  🗑 {reason}: {f.name[:60]}')
                else:
                    print(f'  🚫 {reason}: {f.name[:60]}')
                deleted.append({'file': f.name, 'reason': reason})
                all_files.remove(f)
                break

    # ---- 规则3: 非正式文件 ----
    for f in list(all_files):
        for marker in NON_OFFICIAL_MARKERS:
            if marker in f.name:
                reason = f'非正式文件({marker})'
                if auto_clean:
                    f.unlink()
                    print(f'  🗑 {reason}: {f.name[:60]}')
                else:
                    print(f'  📝 {reason}: {f.name[:60]}')
                deleted.append({'file': f.name, 'reason': reason})
                all_files.remove(f)
                break

    # ---- 规则4: 同名重复 + 版本替代 ----
    # 按规范编号分组
    from collections import defaultdict
    code_groups = defaultdict(list)
    
    for f in all_files:
        # 提取规范编号(如 GB50084-2017)
        m = re.search(r'(GB|JGJ|CJJ|CECS|DB\d{2})[/\s-]?T?[\s-]*(\d{4,6})',
                      f.name, re.IGNORECASE)
        if m:
            code_base = f'{m.group(1).upper()}{m.group(2)}'
        else:
            # 退化为文件名分组
            code_base = re.sub(r'[._\s]\d{4}\.pdf$', '', f.name.lower())

    # 同一编号下的去重
    for base, files in code_groups.items():
        if len(files) <= 1:
            continue

        # 对每组检测版本号
        versions = []
        for f in files:
            m = VERSION_NEW_SUFFIX.search(f.name)
            ver_year = int(m.group(1)) if m else 0
            # 文件名中提取年份
            yr_match = re.search(r'(\d{4})\.pdf$', f.name)
            file_year = int(yr_match.group(1)) if yr_match else 0
            versions.append((max(ver_year, file_year), f))

        # 保留最新版
        versions.sort(key=lambda x: -x[0])
        latest_year, keep = versions[0]

        for yr, f in versions[1:]:
            if abs(yr - latest_year) >= 10:
                # 年份差距大 → 可能是独立的不同规范（如2002版和2020版）
                continue

            if yr < latest_year:
                reason = f'旧版({yr})被新版({latest_year})替代'
                if auto_clean and f.exists():
                    f.unlink()
                    print(f'  🗑 {reason}: {f.name[:60]}')
                else:
                    print(f'  🆕 {reason}: {f.name[:60]}')
                deleted.append({'file': f.name, 'reason': reason})

    # ---- 规则5: 同名重复（无版本号差异）取优 ----
    for f in list(all_files):
        if not f.exists():
            continue

    from collections import defaultdict
    name_groups = defaultdict(list)
    for f in all_files:
        if not f.exists():
            continue
        # 去掉空格和年份规范化
        base = re.sub(r'[\s_]', '', f.name.lower())
        base = re.sub(r'\d{4}\.pdf$', '', base)
        name_groups[base].append(f)

    for base, files in name_groups.items():
        if len(files) <= 1:
            continue

        # 检测类型 + 大小，选最优
        ranked = []
        for f in files:
            if not f.exists():
                continue
            try:
                result = detect_pdf_type(str(f))
                score = (0 if result.file_type == '矢量版' else 1,
                         -f.stat().st_size)  # 矢量优先，同类型取大文件
                ranked.append((score, f, result.file_type))
            except Exception:
                ranked.append(((1, -f.stat().st_size), f, '未知'))

        ranked.sort()
        best_type = ranked[0][2]
        best_file = ranked[0][1]

        for _, f, ftype in ranked[1:]:
            reason = f'重复文件(保留{best_type}版)'
            if auto_clean and f.exists():
                f.unlink()
                print(f'  🗑 {reason}: {f.name[:60]}')
            deleted.append({'file': f.name, 'reason': reason})

    # ---- 规则6: 文件类型检测（用自身核心能力） ----
    type_stats = {'矢量版': 0, '扫描件': 0, '损坏': 0}
    for f in all_files:
        if not f.exists():
            continue
        try:
            result = detect_pdf_type(str(f))
            ftype = result.file_type
            type_stats[ftype] = type_stats.get(ftype, 0) + 1
            
            if ftype == '扫描件':
                size_mb = f.stat().st_size / 1024 / 1024
                print(f'  ⚠️ 扫描件({size_mb:.0f}MB): {f.name[:60]}')
                flagged.append({
                    'file': f.name, 'reason': f'扫描件({size_mb:.0f}MB)',
                    'type': ftype, 'size_mb': round(size_mb, 1)
                })
            elif ftype == '损坏':
                print(f'  ❌ 损坏: {f.name[:60]}')
                if auto_clean:
                    f.unlink()
                deleted.append({'file': f.name, 'reason': '文件损坏'})
        except Exception as e:
            type_stats['未知'] = type_stats.get('未知', 0) + 1

    print(f"\n  文件类型: 矢量版{type_stats.get('矢量版',0)} | "
          f"扫描件{type_stats.get('扫描件',0)} | 损坏{type_stats.get('损坏',0)}")

    # ---- 最终统计 ----
    # 用 name 去重
    remaining = {}
    for pattern in ['*.pdf', '*.PDF', '*.Pdf']:
        for f in inbox.glob(pattern):
            if '_converted' not in str(f) and f.exists():
                remaining[f.name] = f
    remaining = sorted(remaining.values(), key=lambda f: f.name.lower())

    print(f"\n{'='*60}")
    print(f"  质检完成")
    print(f"{'='*60}")
    print(f"  删除:     {len(deleted)} 个")
    print(f"  标记:     {len(flagged)} 个")
    print(f"  保留入库: {len(remaining)} 个")
    print()

    return {
        'deleted': deleted,
        'flagged': flagged,
        'kept_count': len(remaining),
        'kept_files': [f.name for f in sorted(remaining)],
    }


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    main()
