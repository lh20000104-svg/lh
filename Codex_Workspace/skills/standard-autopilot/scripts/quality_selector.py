#!/usr/bin/env python3
"""
quality_selector.py — 新旧 PDF 质量比对器
=========================================
功能：
  1. 对 Inbox 中新下载的 PDF 与 Archive 中已有 PDF 做质量比对
  2. 复用 analyzer.py 的 PyMuPDF 质量体检逻辑
  3. 综合打分：页数 + DPI + 清洁度（无水印/非拍照件/无乱码）
  4. 返回决策：replace（替换）/ keep（保留旧版）/ both（并存）

调用方式:
  from quality_selector import compare_and_decide
  decision = compare_and_decide(new_pdf_path, standard_info)

决策规则:
  - D级不可用 → 无条件被替换
  - 同等级别比细项分数，差距 >10% 则替换
  - 差距 ≤10% → 两者并存
"""

import os, sys, json, re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field

# ============================================================
# 路径初始化
# ============================================================
# 统一路径管理
from utils import script_dir, add_skill_paths
SCRIPT = script_dir(__file__)
add_skill_paths(SCRIPT)

from config import (
    CN_STANDARDS_ARCHIVE, CN_STANDARDS_KB,
    AI_KB_DIR, ARCHIVE_DIR,
)

# ============================================================
# 常量
# ============================================================
SAMPLE_PAGES = 4
LOW_DPI_THRESHOLD = 150
GARBAGE_THRESHOLD = 0.10
PHOTO_BORDER_THRESHOLD = 30

# 按分类的预期页数
EXPECTED_PAGES = {
    '通用建筑规范': 200,
    '地基基础': 150,
    '主体结构': 300,
    '建筑机电': 200,
    '施工安全': 100,
    '项目管理': 60,
    '绿色节能': 80,
    'default': 200,
}


# ============================================================
# 数据模型
# ============================================================

@dataclass
class QualityResult:
    """PDF 质量体检结果。"""
    watermark_detected: bool = False
    is_photo_scan: bool = False
    effective_dpi: int = 0
    suspicious_pages: bool = False
    garbage_char_ratio: float = 0.0
    is_encrypted: bool = False
    tags: list = field(default_factory=list)
    grade: str = "A"
    detail: str = ""

    def assess(self):
        tags = []
        if self.watermark_detected:
            tags.append("watermark")
        if self.is_photo_scan:
            tags.append("photo_scan")
        if self.effective_dpi > 0 and self.effective_dpi < LOW_DPI_THRESHOLD:
            tags.append("low_dpi")
        if self.suspicious_pages:
            tags.append("suspicious_pages")
        if self.garbage_char_ratio > GARBAGE_THRESHOLD:
            tags.append("garbage_text")
        if self.is_encrypted:
            tags.append("encrypted")
        self.tags = tags
        if "suspicious_pages" in tags or "encrypted" in tags:
            self.grade = "D"
        elif "photo_scan" in tags or "garbage_text" in tags:
            self.grade = "C"
        elif "watermark" in tags or "low_dpi" in tags:
            self.grade = "B"
        else:
            self.grade = "A"
        self.detail = f"评级 {self.grade}" + (f" ({','.join(tags)})" if tags else " 优质")


# ============================================================
# PDF 质量体检 (PyMuPDF，与 analyzer.py 逻辑一致)
# ============================================================

def pdf_quality_check(pdf_path: Path) -> QualityResult:
    """PyMuPDF 采样分析 PDF 质量。"""
    q = QualityResult()
    try:
        import fitz
    except ImportError:
        q.detail = "PyMuPDF 未安装"
        return q

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as e:
        q.tags = ["corrupted"]
        q.grade = "D"
        q.detail = f"无法打开: {e}"
        return q

    q.is_encrypted = doc.is_encrypted
    if q.is_encrypted:
        q.tags = ["encrypted"]
        q.grade = "D"
        q.detail = "PDF 已加密"
        doc.close()
        return q

    total_pages = doc.page_count
    sample_indices = sorted(set(
        [0, min(1, total_pages - 1), min(2, total_pages - 1), total_pages - 1]
    )) if total_pages > 0 else []

    # 水印检测
    watermark_candidates = []
    for idx in sample_indices:
        if idx >= total_pages:
            continue
        page = doc.load_page(idx)
        blocks = page.get_text("blocks")
        for b in blocks:
            text = (b[4] or '').strip()
            if 10 < len(text) < 200:
                x, y = round(b[0], 0), round(b[1], 0)
                watermark_candidates.append((x, y, text))

    if len(sample_indices) >= 2:
        from collections import Counter
        pos_counter = Counter(watermark_candidates)
        threshold = max(2, len(sample_indices) * 3 // 4)
        for (x, y, text), count in pos_counter.items():
            if count >= threshold:
                q.watermark_detected = True
                break

    # 拍照扫描件检测
    photo_score = 0
    has_dark_border = False
    for idx in sample_indices[:3]:
        if idx >= total_pages:
            continue
        try:
            pix = doc.load_page(idx).get_pixmap(dpi=100)
            samples = pix.samples
            if not samples:
                continue
            w, h = pix.width, pix.height
            edge_w = 5
            dark, total = 0, 0
            for row in range(edge_w):
                for col in range(w):
                    off = (row * w + col) * pix.n
                    if off + 2 < len(samples):
                        bri = (samples[off] + samples[off + 1] + samples[off + 2]) / 3
                        if bri < 50:
                            dark += 1
                    total += 1
            if total > 0 and dark / total > PHOTO_BORDER_THRESHOLD / 100:
                has_dark_border = True
                break
        except Exception:
            pass

    if has_dark_border:
        photo_score += 1

    # 背景不均匀
    bg_uneven = False
    for idx in sample_indices[:2]:
        if idx >= total_pages:
            continue
        try:
            pix = doc.load_page(idx).get_pixmap(dpi=72)
            samples = pix.samples
            if not samples or pix.n < 3:
                continue
            step_x, step_y = max(pix.width // 10, 1), max(pix.height // 10, 1)
            brightnesses = []
            for gy in range(0, pix.height, step_y):
                for gx in range(0, pix.width, step_x):
                    off = (gy * pix.width + gx) * pix.n
                    if off + 2 < len(samples):
                        r, g, b = samples[off], samples[off + 1], samples[off + 2]
                        brightnesses.append((r + g + b) / 3)
            if len(brightnesses) >= 20:
                mean_b = sum(brightnesses) / len(brightnesses)
                variance = sum((b - mean_b) ** 2 for b in brightnesses) / len(brightnesses)
                if variance ** 0.5 > 30 and mean_b > 200:
                    bg_uneven = True
                    break
        except Exception:
            pass

    if bg_uneven:
        photo_score += 1

    # 文字提取率检查
    if total_pages > 0:
        try:
            text_blocks_count = 0
            for idx in sample_indices[:3]:
                if idx < total_pages:
                    blocks = doc.load_page(idx).get_text("blocks")
                    text_blocks_count += sum(1 for b in blocks if (b[4] or '').strip())
            avg_blocks = text_blocks_count / len([i for i in sample_indices[:3] if i < total_pages])
            if avg_blocks < 3:
                photo_score += 1
        except Exception:
            pass

    q.is_photo_scan = photo_score >= 2

    # DPI
    if total_pages > 0:
        try:
            page = doc.load_page(0)
            pix = page.get_pixmap(dpi=72)
            rect = page.rect
            if rect.width > 0:
                q.effective_dpi = int((pix.width / rect.width) * 25.4)
        except Exception:
            pass

    # 乱码率
    all_text = ""
    for idx in sample_indices[:3]:
        if idx >= total_pages:
            continue
        try:
            all_text += page.get_text()
        except Exception:
            pass

    if all_text:
        total_chars = len(all_text)
        garbage = sum(1 for c in all_text if not (
            '\u4e00' <= c <= '\u9fff' or '\u0020' <= c <= '\u007e' or
            '\u3000' <= c <= '\u303f' or '\uff00' <= c <= '\uffef' or
            c in '\n\r\t'
        ))
        q.garbage_char_ratio = garbage / total_chars if total_chars > 0 else 0.0

    doc.close()
    q.assess()
    return q


# ============================================================
# 质量打分
# ============================================================

def quality_score(q: QualityResult, expected_pages: int, actual_pages: int) -> float:
    """
    综合质量评分 (0~1)。

    权重:
      页数完整度 0.30
      DPI 0.25
      清洁度 0.45 (无水印/非拍照/无乱码)
    """
    score = 0.0

    # 页数
    if expected_pages > 0 and actual_pages > 0:
        score += 0.30 * min(actual_pages / expected_pages, 1.5)
    else:
        score += 0.15

    # DPI
    dpi = q.effective_dpi
    if dpi > 0:
        score += 0.25 * min(dpi / 300, 1.0)
    else:
        score += 0.10

    # 清洁度
    clean = 1.0
    if q.watermark_detected:
        clean -= 0.15
    if q.is_photo_scan:
        clean -= 0.40
    if q.garbage_char_ratio > 0.05:
        clean -= 0.20
    if q.suspicious_pages:
        clean -= 0.25
    score += 0.45 * max(clean, 0)

    return round(score, 3)


# ============================================================
# 核心决策函数
# ============================================================

def compare_and_decide(new_pdf: Path, info: dict = None,
                       archive_dir: Path = None) -> dict:
    """
    比对新旧 PDF，返回决策。

    Args:
        new_pdf: Inbox 中新下载的 PDF
        info: 标准化信息 {standard_code, expected_pages, category}
        archive_dir: Archive 目录 (默认 CN_STANDARDS_ARCHIVE)

    Returns:
        {
            "decision": "replace"|"keep"|"both"|"new_only",
            "new_quality": QualityResult,
            "old_quality": QualityResult|None,
            "new_score": float,
            "old_score": float|None,
            "old_pdf_path": str|None,
            "reason": str,
        }
    """
    info = info or {}
    archive_dir = archive_dir or CN_STANDARDS_ARCHIVE
    expected_pages = info.get('expected_pages', EXPECTED_PAGES.get(
        info.get('category', 'default'), 200))

    # 1. 对新文件做质量体检
    new_q = pdf_quality_check(new_pdf)
    new_pages = 0
    try:
        import fitz
        d = fitz.open(str(new_pdf))
        new_pages = d.page_count
        d.close()
    except Exception:
        pass

    new_score = quality_score(new_q, expected_pages, new_pages)

    # 2. 在 Archive 中找已有文件
    old_pdfs = []
    if archive_dir.exists():
        # 先按文件名找
        old_pdfs = list(archive_dir.rglob(new_pdf.name))
        # 找不到则按标准编号找
        if not old_pdfs:
            code = info.get('standard_code', '')
            if code:
                code_base = re.sub(r'\s', '', code)
                code_base = re.sub(r'-\d{4}$', '', code_base).upper()
                for p in archive_dir.rglob("*.pdf"):
                    stem = p.stem.upper()
                    # 简单匹配
                    if code_base in stem:
                        old_pdfs.append(p)
                        break

    # 3. 无旧文件 → 直接替换
    if not old_pdfs:
        return {
            "decision": "new_only",
            "new_quality": new_q,
            "old_quality": None,
            "new_score": new_score,
            "old_score": None,
            "old_pdf_path": None,
            "reason": "Archive 中无对应文件",
        }

    # 4. 对旧文件做质量体检
    old_pdf = old_pdfs[0]
    old_q = pdf_quality_check(old_pdf)
    old_pages = 0
    try:
        import fitz
        d = fitz.open(str(old_pdf))
        old_pages = d.page_count
        d.close()
    except Exception:
        pass

    old_score = quality_score(old_q, expected_pages, old_pages)

    # 5. 决策
    reason = ""
    decision = "both"

    # D 级无条件替换
    if old_q.grade in ('C', 'D') and new_q.grade in ('A', 'B'):
        decision = "replace"
        reason = f"旧版 {old_q.grade}级({','.join(old_q.tags)}) → 新版 {new_q.grade}级, 自动替换"
    elif new_q.grade in ('C', 'D') and old_q.grade in ('A', 'B'):
        decision = "keep"
        reason = f"新版 {new_q.grade}级({','.join(new_q.tags)}) 不如旧版 {old_q.grade}级, 保留旧版"
    elif new_score > old_score * 1.1:
        decision = "replace"
        reason = f"新版 {new_score:.3f} > 旧版 {old_score:.3f}, 替换"
    elif old_score > new_score * 1.1:
        decision = "keep"
        reason = f"旧版 {old_score:.3f} > 新版 {new_score:.3f}, 保留旧版"
    else:
        decision = "both"
        reason = f"质量相近 (新{new_score:.3f} vs 旧{old_score:.3f}), 并存"

    return {
        "decision": decision,
        "new_quality": new_q,
        "old_quality": old_q,
        "new_score": new_score,
        "old_score": old_score,
        "old_pdf_path": str(old_pdf),
        "new_pages": new_pages,
        "old_pages": old_pages,
        "reason": reason,
    }


# ============================================================
# CLI 测试
# ============================================================

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='PDF 质量比对器')
    parser.add_argument('new_pdf', help='新 PDF 路径')
    parser.add_argument('--standard-code', default='', help='标准编号')
    parser.add_argument('--category', default='default', help='分类')
    parser.add_argument('--expected-pages', type=int, default=200, help='预期页数')
    args = parser.parse_args()

    info = {
        'standard_code': args.standard_code,
        'category': args.category,
        'expected_pages': args.expected_pages,
    }

    result = compare_and_decide(Path(args.new_pdf), info)
    print(f"决策: {result['decision']}")
    print(f"原因: {result['reason']}")
    print(f"新版: {result['new_score']:.3f} (等级 {result['new_quality'].grade})")
    if result['old_score']:
        print(f"旧版: {result['old_score']:.3f} (等级 {result['old_quality'].grade})")
