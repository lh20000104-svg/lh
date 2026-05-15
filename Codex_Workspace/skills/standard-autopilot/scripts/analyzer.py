#!/usr/bin/env python3
"""
analyzer.py — 规范库深度分析引擎
================================
扫描 01_Archive/ + 02_AI_KB/，执行多维度深度分析：
  1. 文件存在性 — PDF 和 MD 覆盖检查
  2. PDF 质量体检 — 水印/拍照件/低DPI/页数异常/乱码/加密 (PyMuPDF)
  3. MD 内容质量 — 字符数/章节结构/公式覆盖/YAML 完整性
  4. 对齐状态 — 本地版本 vs 主目录版本
  5. 优先级评分 — 综合加权排序

输出: gap_report.json + 可选 Excel 报告
"""

import os, sys, json, csv, re, time
from pathlib import Path
from datetime import datetime
from collections import Counter, defaultdict
from dataclasses import dataclass, field, asdict
from typing import Optional

# ============================================================
# 路径初始化
# ============================================================
# 统一路径管理（替代手写 parents[]）
from utils import script_dir, add_skill_paths
SCRIPT = script_dir(__file__)
add_skill_paths(SCRIPT)

from config import (
    CN_STANDARDS_ARCHIVE, CN_STANDARDS_KB,
    BUILTIN_MASTER, AUTOPILOT_CACHE, AUTOPILOT_REPORTS,
    GAP_REPORT_PATH
)

# ============================================================
# 常量
# ============================================================
SAMPLE_PAGES = 4           # 质量体检采样页数
PHOTO_BORDER_THRESHOLD = 30  # 边缘暗区比例阈值
LOW_DPI_THRESHOLD = 150      # DPI 判定阈值
GARBAGE_THRESHOLD = 0.10     # 乱码率阈值
SUSPICIOUS_PAGE_RATIO = 0.30 # 疑似残缺页数比

# 强制性规范编号前缀 (GB 55xxx)
MANDATORY_PREFIXES = ('GB 55', 'GB55')

# 结构安全类规范分类
STRUCTURAL_SAFETY = {'地基基础', '主体结构'}

# 按分类的预期页数范围 {category: (min_pages, typical_pages)}
EXPECTED_PAGES = {
    '通用建筑规范': (20, 80),
    '地基基础':      (30, 150),
    '主体结构':      (60, 300),
    '建筑机电':      (30, 200),
    '施工安全':      (20, 100),
    '项目管理':      (15, 60),
    '绿色节能':      (20, 80),
}


# ============================================================
# 数据模型
# ============================================================

@dataclass
class MasterEntry:
    category: str
    standard_code: str
    standard_name: str
    year: int
    is_mandatory: bool = False
    remarks: str = ""

    @property
    def code_base(self) -> str:
        """提取不含年份的标准编号基 (如 GB50010)。"""
        code = re.sub(r'\s', '', self.standard_code)  # 去空格
        return re.sub(r'-\d{4}$', '', code)           # 去年份


@dataclass
class QualityResult:
    """PDF 质量体检结果。"""
    watermark_detected: bool = False
    is_photo_scan: bool = False
    effective_dpi: int = 0
    suspicious_pages: bool = False
    garbage_char_ratio: float = 0.0
    is_encrypted: bool = False
    tags: list = field(default_factory=list)       # 质量标签列表
    grade: str = "A"                                # A/B/C/D
    detail: str = ""                                 # 人类可读说明

    def assess(self):
        """根据检测结果计算质量等级。"""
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

        # 评级判定
        if "suspicious_pages" in tags or "encrypted" in tags:
            self.grade = "D"
        elif "photo_scan" in tags or "garbage_text" in tags:
            self.grade = "C"
        elif "watermark" in tags or "low_dpi" in tags:
            self.grade = "B"
        else:
            self.grade = "A"

        self.detail = f"评级 {self.grade}" + (f" ({', '.join(tags)})" if tags else " 优质")


@dataclass
class MdQuality:
    """MD 提取产物质量。"""
    exists: bool = False
    path: str = ""
    char_count: int = 0
    has_chapter_structure: bool = False
    has_formulas: bool = False
    yaml_complete: bool = False


@dataclass
class GapEntry:
    """单条规范分析结果。"""
    standard_code: str
    standard_name: str
    category: str
    master_year: int
    status: str = "unknown"        # missing|outdated|aligned|need_replace|no_pdf
    is_mandatory: bool = False
    # 本地 PDF
    local_pdf_exists: bool = False
    local_pdf_path: str = ""
    local_pdf_year: int = 0
    local_pdf_pages: int = 0
    local_pdf_size_mb: float = 0.0
    quality: "QualityResult" = field(default_factory=QualityResult)
    # 本地 MD
    md: "MdQuality" = field(default_factory=MdQuality)
    # 评分
    priority_score: int = 0


# ============================================================
# 主目录加载
# ============================================================

def load_master_list(path: str = None) -> list[MasterEntry]:
    """加载内置主目录 CSV。"""
    path = path or str(BUILTIN_MASTER)
    entries = []
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            code = row.get('规范编号', '').strip()
            year_match = re.search(r'(\d{4})$', code)
            year = int(year_match.group(1)) if year_match else 0
            entries.append(MasterEntry(
                category=row.get('领域', '').strip(),
                standard_code=code,
                standard_name=row.get('标准名称', '').strip(),
                year=year,
                is_mandatory=any(code.startswith(p) for p in MANDATORY_PREFIXES),
                remarks=row.get('备注', '').strip(),
            ))
    return entries


# ============================================================
# 文件扫描
# ============================================================

def _scan_pdf_files(base_dir: Path) -> dict[str, list[Path]]:
    """递归扫描目录下所有 PDF 文件，返回 {category: [path]}。"""
    result = defaultdict(list)
    if not base_dir.exists():
        return result
    for item in base_dir.iterdir():
        if item.is_dir():
            pdfs = sorted(item.rglob("*.pdf"))
            if pdfs:
                result[item.name] = pdfs
    return result


def _scan_md_files(base_dir: Path) -> dict[str, list[Path]]:
    """递归扫描目录下所有 MD 文件，返回 {category: [path]}。"""
    result = defaultdict(list)
    if not base_dir.exists():
        return result
    for item in base_dir.iterdir():
        if item.is_dir():
            mds = sorted(item.rglob("*.md"))
            if mds:
                result[item.name] = mds
    return result


def _extract_year_from_filename(filename: str) -> int:
    """从文件名中提取年份。"""
    m = re.search(r'(?:[_-]|^)(\d{4})(?:\..+)?$', filename)
    if m:
        return int(m.group(1))
    return 0


def _extract_code_from_filename(filename: str) -> str:
    """从文件名提取标准化编号（不含年份），用于匹配。"""
    # 移除扩展名
    stem = Path(filename).stem
    # 匹配 GB/T50010 或 GB50010 或 JGJ120 等
    patterns = [
        r'(GB\s*/?\s*T?\s*\d+[\d.]*)',
        r'(GB/T?\s*\d+[\d.]*)',
        r'(JGJ\s*/?\s*T?\s*\d+[\d.]*)',
        r'(CJJ\s*/?\s*T?\s*\d+[\d.]*)',
        r'(CECS\s*/?\s*T?\s*\d+[\d.]*)',
        r'(DL\s*/?\s*T?\s*\d+[\d.]*)',
        r'(DB\d{2}\s*/?\s*T?\s*\d+[\d.]*)',
    ]
    for pat in patterns:
        m = re.search(pat, stem, re.IGNORECASE)
        if m:
            code = re.sub(r'\s+', '', m.group(1)).upper()
            # 去掉年份后缀
            code = re.sub(r'-\d{4}$', '', code)
            return code
    return ""


# ============================================================
# PDF 质量体检 (PyMuPDF)
# ============================================================

def _pdf_quality_check(pdf_path: Path) -> QualityResult:
    """
    用 PyMuPDF 采样分析 PDF 质量：
    - 水印检测
    - 拍照扫描件检测
    - DPI 检测
    - 页数检查（外部调用传入预期范围）
    - 文字乱码率
    - 加密检测
    """
    q = QualityResult()

    try:
        import fitz
    except ImportError:
        q.detail = "PyMuPDF 未安装，无法进行质量体检"
        return q

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as e:
        q.tags = ["corrupted"]
        q.grade = "D"
        q.detail = f"无法打开: {e}"
        return q

    # 加密检测
    q.is_encrypted = doc.is_encrypted
    if q.is_encrypted:
        q.tags = ["encrypted"]
        q.grade = "D"
        q.detail = "PDF 已加密"
        doc.close()
        return q

    total_pages = doc.page_count
    sample_indices = [0, min(1, total_pages - 1), min(2, total_pages - 1),
                      total_pages - 1] if total_pages > 0 else []
    # 去重
    sample_indices = sorted(set(sample_indices))

    # ---- 水印检测：检查跨页重复的短文本块 ----
    watermark_candidates = []
    text_blocks_by_page = []

    for idx in sample_indices:
        if idx >= total_pages:
            continue
        page = doc.load_page(idx)
        blocks = page.get_text("blocks")  # (x0,y0,x1,y1,text,block_no,block_type)
        text_blocks = [(round(b[0], 0), round(b[1], 0), b[4].strip()) for b in blocks if b[4].strip()]
        text_blocks_by_page.append(text_blocks)

        for x, y, text in text_blocks:
            if 10 < len(text) < 200:  # 水印通常是短文本
                watermark_candidates.append((x, y, text))

    # 检查是否有文本块在 ≥3/4 采样页中以相同位置相同内容出现
    if len(sample_indices) >= 2:
        pos_counter = Counter(watermark_candidates)
        watermark_threshold = max(2, len(sample_indices) * 3 // 4)
        for (x, y, text), count in pos_counter.items():
            if count >= watermark_threshold:
                q.watermark_detected = True
                break

    # ---- 拍照扫描件检测 ----
    photo_score = 0

    # 检测1: 边缘暗区 (黑色边框/不均匀边缘，拍照件常见)
    has_dark_border = False
    for idx in sample_indices[:3]:
        if idx >= total_pages:
            continue
        pix = doc.load_page(idx).get_pixmap(dpi=100)
        samples = pix.samples
        if not samples:
            continue
        # 检查最边缘 5 像素区域的亮度
        edge_width = 5
        width, height = pix.width, pix.height
        dark_pixels = 0
        total_edge = 0
        for row in range(edge_width):
            for col in range(width):
                pixel_offset = (row * width + col) * pix.n
                if pix.n >= 3:
                    r, g, b = samples[pixel_offset], samples[pixel_offset + 1], samples[pixel_offset + 2]
                    brightness = (r + g + b) / 3
                    if brightness < 50:  # 接近黑色
                        dark_pixels += 1
                total_edge += 1
        if total_edge > 0 and dark_pixels / total_edge > PHOTO_BORDER_THRESHOLD / 100:
            has_dark_border = True
            break

    if has_dark_border:
        photo_score += 1

    # 检测2: 背景不均匀 (拍照常有阴影/亮度不均)
    bg_uneven = False
    for idx in sample_indices[:2]:
        if idx >= total_pages:
            continue
        pix = doc.load_page(idx).get_pixmap(dpi=72)
        samples = pix.samples
        if not samples or pix.n < 3:
            continue
        # 采样 10x10 网格，检测亮度标准差
        step_x, step_y = pix.width // 10, pix.height // 10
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
            stddev = variance ** 0.5
            if stddev > 30 and mean_b > 200:  # 亮底但波动大 → 拍照
                bg_uneven = True
                break

    if bg_uneven:
        photo_score += 1

    # 检测3: 文本提取率很低但图片占比很高
    if total_pages > 0 and text_blocks_by_page:
        avg_text_blocks = sum(len(tb) for tb in text_blocks_by_page) / len(text_blocks_by_page)
        if avg_text_blocks < 3:  # 几乎没有文字块 → 扫描件
            photo_score += 1

    q.is_photo_scan = photo_score >= 2

    # ---- DPI 检测 ----
    if total_pages > 0:
        page = doc.load_page(0)
        pix = page.get_pixmap(dpi=72)
        # 从页面尺寸(mm)和pixmap尺寸反推实际DPI
        rect = page.rect
        page_w_mm, page_h_mm = rect.width, rect.height
        if page_w_mm > 0:
            dpi = (pix.width / page_w_mm) * 25.4  # mm → inch
            q.effective_dpi = int(dpi)

    # ---- 文字乱码率 ----
    all_text = ""
    for idx in sample_indices[:3]:
        if idx >= total_pages:
            continue
        page = doc.load_page(idx)
        all_text += page.get_text()

    if all_text:
        total_chars = len(all_text)
        # 统计非中英文/数字/标点的字符比例
        garbage = sum(1 for c in all_text if not (
            '\u4e00' <= c <= '\u9fff' or  # 中文
            '\u0020' <= c <= '\u007e' or  # ASCII printable
            '\u3000' <= c <= '\u303f' or  # CJK punctuation
            '\uff00' <= c <= '\uffef' or  # Fullwidth forms
            c in '\n\r\t'
        ))
        q.garbage_char_ratio = garbage / total_chars if total_chars > 0 else 0.0

    doc.close()

    # ---- 综合评级 ----
    q.assess()
    return q


# ============================================================
# MD 质量分析
# ============================================================

def _md_quality_check(md_path: Path) -> MdQuality:
    """分析 MD 提取产物质量。"""
    mq = MdQuality(exists=True, path=str(md_path))

    try:
        content = md_path.read_text(encoding='utf-8', errors='ignore')
        mq.char_count = len(content)

        # 章节结构：有 ## 或 # 标题
        mq.has_chapter_structure = bool(re.search(r'^#{1,3}\s', content, re.MULTILINE))

        # 公式覆盖：LaTeX 公式
        mq.has_formulas = bool(re.search(r'\$\$|\\frac|\\sum|\\int|公式', content))

        # YAML header 完整性
        has_spec = 'spec_code' in content[:500] or 'GB' in content[:500].upper()
        has_processed = 'processed' in content[:500]
        mq.yaml_complete = has_spec and has_processed

    except Exception:
        pass

    return mq


# ============================================================
# 主分析流程
# ============================================================

def analyze(archive_dir: str = None, kb_dir: str = None,
            master_path: str = None) -> dict:
    """
    执行深度分析，返回 gap_report 字典。

    Args:
        archive_dir: 归档 PDF 目录 (default CN_STANDARDS_ARCHIVE)
        kb_dir: 知识库 MD 目录 (default CN_STANDARDS_KB)
        master_path: 主目录 CSV 路径 (default BUILTIN_MASTER)
    """
    archive_dir = Path(archive_dir) if archive_dir else CN_STANDARDS_ARCHIVE
    kb_dir = Path(kb_dir) if kb_dir else CN_STANDARDS_KB

    print(f"📊 阶段1: 深度分析开始")
    print(f"  归档库: {archive_dir}")
    print(f"  知识库: {kb_dir}")

    # 加载主目录
    master_list = load_master_list(master_path)
    print(f"  主目录: {len(master_list)} 条规范")

    # 扫描本地文件
    pdf_by_cat = _scan_pdf_files(archive_dir)
    md_by_cat = _scan_pdf_files(kb_dir)  # 先扫描，后面再按 MD 过滤
    md_files = _scan_md_files(kb_dir)

    total_pdfs = sum(len(v) for v in pdf_by_cat.values())
    total_mds = sum(len(v) for v in md_files.values())
    print(f"  本地 PDF: {total_pdfs} 个  |  本地 MD: {total_mds} 个")

    # 构建 PDF 索引 {code_base: [(path, year, pages, size_mb)]}
    pdf_index = defaultdict(list)
    for cat, paths in pdf_by_cat.items():
        for p in paths:
            code = _extract_code_from_filename(p.name)
            year = _extract_year_from_filename(p.name)
            size_mb = p.stat().st_size / 1048576 if p.exists() else 0
            if code:
                pdf_index[code].append((p, year, size_mb))

    # 构建 MD 索引
    md_index = {}
    for cat, paths in md_files.items():
        for p in paths:
            code = _extract_code_from_filename(p.name)
            if code:
                md_index[code] = p

    # 对每条主目录规范进行深度分析
    entries = []
    for master in master_list:
        entry = GapEntry(
            standard_code=master.standard_code,
            standard_name=master.standard_name,
            category=master.category,
            master_year=master.year,
            is_mandatory=master.is_mandatory,
        )
        code_base = master.code_base

        # --- PDF 匹配 ---
        pdf_matches = pdf_index.get(code_base, [])
        if pdf_matches:
            # 取年份最新的
            best_pdf = max(pdf_matches, key=lambda x: x[1])
            pdf_path, pdf_year, pdf_size = best_pdf

            entry.local_pdf_exists = True
            entry.local_pdf_path = str(pdf_path)
            entry.local_pdf_year = pdf_year
            entry.local_pdf_size_mb = pdf_size

            # 页数
            try:
                import fitz
                doc = fitz.open(str(pdf_path))
                entry.local_pdf_pages = doc.page_count
                doc.close()
            except Exception:
                entry.local_pdf_pages = 0

            # 质量体检
            print(f"  🔬 {master.standard_code} ({master.standard_name[:20]}...)")
            entry.quality = _pdf_quality_check(pdf_path)

            # 页数异常检测
            if master.category in EXPECTED_PAGES:
                _, typical = EXPECTED_PAGES[master.category]
                if entry.local_pdf_pages > 0 and entry.local_pdf_pages < typical * SUSPICIOUS_PAGE_RATIO:
                    entry.quality.suspicious_pages = True
                    entry.quality.assess()

            # 质量驱动的状态覆盖
            if entry.quality.grade in ('C', 'D'):
                entry.status = "need_replace"
            elif entry.quality.grade == 'B':
                # B 级可用但不够理想
                if entry.local_pdf_year < master.year:
                    entry.status = "outdated"
                else:
                    entry.status = "aligned_b_grade"
            else:
                # A 级
                if entry.local_pdf_year > 0 and entry.local_pdf_year < master.year:
                    entry.status = "outdated"
                else:
                    entry.status = "aligned"
        else:
            entry.status = "missing"

        # --- MD 匹配 ---
        md_path = md_index.get(code_base)
        if md_path:
            entry.md = _md_quality_check(md_path)
        elif entry.status != "missing":
            # 有 PDF 但无 MD
            pass  # md.exists 默认为 False

        # --- 优先级评分 ---
        score = 0
        if entry.is_mandatory:
            score += 30
        if entry.category in STRUCTURAL_SAFETY:
            score += 20
        if entry.status == "missing":
            score += 50
        if entry.quality.grade in ('C', 'D'):
            score += 25
        if entry.local_pdf_year > 0 and entry.local_pdf_year < entry.master_year - 4:
            score += 15
        if entry.local_pdf_exists and not entry.md.exists:
            score += 10
        if entry.quality.grade == 'B':
            score += 5

        entry.priority_score = score
        entries.append(entry)

    # 按优先级排序
    entries.sort(key=lambda e: e.priority_score, reverse=True)

    # 统计摘要
    a_count = sum(1 for e in entries if e.quality.grade == 'A' and e.status not in ('missing', 'need_replace', 'outdated'))
    b_count = sum(1 for e in entries if e.quality.grade == 'B' and e.status not in ('missing', 'need_replace'))
    c_d_count = sum(1 for e in entries if e.quality.grade in ('C', 'D') or e.status == 'need_replace')
    missing_count = sum(1 for e in entries if e.status == 'missing')
    outdated_count = sum(1 for e in entries if e.status == 'outdated')

    # 构建输出
    report = {
        "timestamp": datetime.now().isoformat(),
        "total_standards": len(entries),
        "summary": {
            "complete_a_grade": a_count,
            "complete_b_grade": b_count,
            "need_replace": c_d_count,
            "missing": missing_count,
            "outdated": outdated_count,
        },
        "entries": [_entry_to_dict(e) for e in entries],
    }

    print(f"\n✅ 分析完成:")
    print(f"   优质完整: {a_count} | 可用(带瑕疵): {b_count}")
    print(f"   需替换:   {c_d_count} | 完全缺失: {missing_count} | 版本落后: {outdated_count}")
    return report


def _entry_to_dict(entry: GapEntry) -> dict:
    """将 GapEntry 转为可 JSON 序列化的字典。"""
    q = entry.quality
    m = entry.md
    return {
        "standard_code": entry.standard_code,
        "standard_name": entry.standard_name,
        "category": entry.category,
        "master_year": entry.master_year,
        "status": entry.status,
        "is_mandatory": entry.is_mandatory,
        "priority_score": entry.priority_score,
        "local_pdf": {
            "exists": entry.local_pdf_exists,
            "path": entry.local_pdf_path,
            "year": entry.local_pdf_year,
            "pages": entry.local_pdf_pages,
            "size_mb": round(entry.local_pdf_size_mb, 2),
            "quality_grade": q.grade,
            "quality_tags": q.tags,
            "quality_detail": {
                "watermark_detected": q.watermark_detected,
                "is_photo_scan": q.is_photo_scan,
                "effective_dpi": q.effective_dpi,
                "garbage_char_ratio": round(q.garbage_char_ratio, 4),
            },
            "quality_note": q.detail,
        },
        "local_md": {
            "exists": m.exists,
            "path": m.path,
            "char_count": m.char_count,
            "has_chapter_structure": m.has_chapter_structure,
            "has_formulas": m.has_formulas,
            "yaml_complete": m.yaml_complete,
        },
    }


def export_excel(report: dict, output_path: str = None) -> str:
    """导出 Excel 报告（含质量评级列）。"""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        print("⚠️ openpyxl 未安装，跳过 Excel 导出")
        return ""

    if not output_path:
        AUTOPILOT_REPORTS.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = str(AUTOPILOT_REPORTS / f"规范库深度分析报告_{ts}.xlsx")

    wb = openpyxl.Workbook()

    # ---- 摘要页 ----
    ws = wb.active
    ws.title = "摘要"
    ws['A1'] = '规范库深度分析报告'
    ws['A1'].font = Font(bold=True, size=14)
    ws['A2'] = f'生成时间: {report["timestamp"]}'
    ws['A3'] = f'规范总数: {report["total_standards"]}'

    s = report['summary']
    rows = [
        ("优质完整 (A级)", s['complete_a_grade']),
        ("可用 (B级)", s['complete_b_grade']),
        ("需替换 (C/D级)", s['need_replace']),
        ("完全缺失", s['missing']),
        ("版本落后", s['outdated']),
    ]
    for i, (label, count) in enumerate(rows, 5):
        ws.cell(row=i, column=1, value=label).font = Font(bold=True)
        ws.cell(row=i, column=2, value=count)

    # ---- 详细分析页 ----
    ws2 = wb.create_sheet("详细分析")
    headers = [
        "优先级分", "状态", "规范编号", "标准名称", "领域", "主目录年份",
        "PDF存在", "本地年份", "页数", "大小MB", "质量等级", "质量标签",
        "MD存在", "MD字符数", "MD章节", "MD公式", "MD YAML"
    ]
    for col, h in enumerate(headers, 1):
        cell = ws2.cell(row=1, column=col, value=h)
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        cell.font = Font(bold=True, color="FFFFFF")

    # 颜色映射
    status_colors = {
        "missing": "FFF2CC", "outdated": "FCE4D6", "aligned": "E2EFDA",
        "aligned_b_grade": "D9E2F3", "need_replace": "F4CCCC",
    }
    grade_colors = {"A": "C6EFCE", "B": "FFEB9C", "C": "F4CCCC", "D": "FF9999"}

    for row_idx, entry in enumerate(report['entries'], 2):
        pdf = entry['local_pdf']
        md = entry['local_md']

        ws2.cell(row=row_idx, column=1, value=entry['priority_score'])
        ws2.cell(row=row_idx, column=2, value=entry['status'])
        ws2.cell(row=row_idx, column=3, value=entry['standard_code'])
        ws2.cell(row=row_idx, column=4, value=entry['standard_name'])
        ws2.cell(row=row_idx, column=5, value=entry['category'])
        ws2.cell(row=row_idx, column=6, value=entry['master_year'])
        ws2.cell(row=row_idx, column=7, value="是" if pdf['exists'] else "否")
        ws2.cell(row=row_idx, column=8, value=pdf['year'] or '')
        ws2.cell(row=row_idx, column=9, value=pdf['pages'] or '')
        ws2.cell(row=row_idx, column=10, value=pdf['size_mb'])
        ws2.cell(row=row_idx, column=11, value=pdf['quality_grade'])
        ws2.cell(row=row_idx, column=12, value=", ".join(pdf['quality_tags']) if pdf['quality_tags'] else "无")
        ws2.cell(row=row_idx, column=13, value="是" if md['exists'] else "否")
        ws2.cell(row=row_idx, column=14, value=md['char_count'] or '')
        ws2.cell(row=row_idx, column=15, value="是" if md['has_chapter_structure'] else "否")
        ws2.cell(row=row_idx, column=16, value="是" if md['has_formulas'] else "否")
        ws2.cell(row=row_idx, column=17, value="是" if md['yaml_complete'] else "否")

        # 颜色标注
        status_color = status_colors.get(entry['status'], 'FFFFFF')
        grade_color = grade_colors.get(pdf['quality_grade'], 'FFFFFF')
        ws2.cell(row=row_idx, column=2).fill = PatternFill(start_color=status_color, end_color=status_color, fill_type="solid")
        ws2.cell(row=row_idx, column=11).fill = PatternFill(start_color=grade_color, end_color=grade_color, fill_type="solid")

    # 列宽自适应
    col_widths = [10, 16, 18, 35, 14, 12, 8, 10, 8, 8, 10, 25, 8, 12, 8, 8, 10]
    for i, w in enumerate(col_widths, 1):
        ws2.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    wb.save(output_path)
    print(f"📊 Excel 报告: {output_path}")
    return output_path


# ============================================================
# CLI 入口
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description='规范库深度分析引擎')
    parser.add_argument('--archive-dir', default=None, help='归档 PDF 目录')
    parser.add_argument('--kb-dir', default=None, help='知识库 MD 目录')
    parser.add_argument('--master', default=None, help='主目录 CSV')
    parser.add_argument('--output', default=None, help='gap_report.json 输出路径')
    parser.add_argument('--excel', default=None, help='Excel 报告输出路径')
    parser.add_argument('--only-print', action='store_true', help='仅打印摘要，不保存文件')
    args = parser.parse_args()

    report = analyze(args.archive_dir, args.kb_dir, args.master)

    if not args.only_print:
        output = args.output or str(GAP_REPORT_PATH)
        AUTOPILOT_CACHE.mkdir(parents=True, exist_ok=True)
        Path(output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"📁 分析报告: {output}")

        export_excel(report, args.excel)


if __name__ == '__main__':
    main()
