"""
pdf_formula_extractor.py
=======================
工程规范 PDF 公式区域提取模块
核心策略："定位 + 精准狙击" ——
  Step 1: PyMuPDF 扫描文字层，定位公式 BBox
  Step 2: 根据 BBox 精准截取局部高清图片
  Step 3: VLM 将图片转为 LaTeX

【BBox 定位算法核心逻辑】
===========================
PyMuPDF 提取的每个文字片段（span）包含：
  - text   : 字符内容
  - bbox   : (x0, y0, x1, y1) 边界框
  - size   : 字号

工程规范 PDF 公式区域有三大可识别特征：
  ① 字号异常小（7.0~12.0pt），而正文 10.5pt
  ② 大量单字符分行（如 N / F / G / k 各占一行）
  ③ 公式编号锚点：如 (5.1.1-1)、（5.2.5-1）

定位算法流程：
  1. 扫描全页 span，收集所有小字号（≤12.0pt）的片段
  2. 识别公式编号锚点（以 ( 或 （ 开头的公式编号）
  3. 将相邻的 span 按 y 轴聚类成"公式行"
  4. 将相邻的公式行按 x 坐标关系合并成"公式块"
  5. 扩展 BBox 边距（margin），截图输出
"""

import re
import fitz  # pymupdf
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass, field
import math

# 加载共享路径配置
_SHARED_DIR = Path(__file__).resolve().parents[2] / "_shared"
import sys
sys.path.insert(0, str(_SHARED_DIR))
from config import TEMP_DIR
FORMULA_IMAGES_DIR = TEMP_DIR / "Formula_Images"


# ============================================================
# 数据结构
# ============================================================

@dataclass
class SpanInfo:
    """文字片段"""
    text: str
    bbox: Tuple[float, float, float, float]  # x0, y0, x1, y1
    fontsize: float
    page_num: int


@dataclass
class FormulaLine:
    """一列公式行（同一 y 轴上的若干 span）"""
    spans: List[SpanInfo]
    bbox: Tuple[float, float, float, float]  # 合并后的行 BBox


@dataclass
class FormulaBlock:
    """一个完整的公式区域（含变量+编号）"""
    lines: List[FormulaLine]
    bbox: Tuple[float, float, float, float]  # 合并后的块 BBox
    equation_numbers: List[str] = field(default_factory=list)  # 公式编号如 (5.1.1-1)


# ============================================================
# 核心定位算法
# ============================================================

class FormulaRegionLocator:
    """
    公式区域定位器
    输入：PDF page 对象
    输出：FormulaBlock 列表，每个包含精确 BBox
    """

    # 字号阈值（正文 10.5pt，"式中"参数说明 9-10pt，放宽以纳入参数区）
    FORMULA_FONT_UPPER = 14.0

    # 正文最小字号（用于检测"大量小字号"的异常聚集）
    NORMAL_BODY_FONT = 10.5

    # 下标正常字号（公式下标常为 7.0pt）
    SUBSCRIPT_FONT = 7.0

    # y 轴聚类容差：同一行的 span 之间 y 中心距不超过此值
    SAME_LINE_Y_TOLERANCE = 5.0

    # x 轴连接容差：相邻两行之间 x 重叠超过此值则视为同一公式
    X_OVERLAP_TOLERANCE = 0.5

    # 合并间距：公式行与"式中"参数说明之间的最大 y 间距（放宽到覆盖解释区）
    BLOCK_MERGE_Y_GAP = 40.0

    # BBox 扩展边距（px，截图时向四周扩展）
    BBOX_MARGIN = 15

    def __init__(self, page: 'fitz.Page'):
        self.page = page
        self.page_rect = page.rect
        self.all_spans: List[SpanInfo] = []
        self._extract_all_spans()

    # ----------------------------------------------------------
    # Step 1: 提取全页所有 span
    # ----------------------------------------------------------

    def _extract_all_spans(self):
        """从 page 提取所有文字 span"""
        blocks = self.page.get_text('dict')['blocks']
        page_num = self.page.number + 1

        for block in blocks:
            if block.get('type') != 0:  # 只处理文字块
                continue
            for line in block.get('lines', []):
                for span in line.get('spans', []):
                    text = span['text'].strip()
                    if not text:
                        continue
                    self.all_spans.append(SpanInfo(
                        text=text,
                        bbox=tuple(span['bbox']),
                        fontsize=span['size'],
                        page_num=page_num
                    ))

    # ----------------------------------------------------------
    # Step 2: 识别公式编号锚点
    # ----------------------------------------------------------

    @staticmethod
    def _is_formula_number(text: str) -> Optional[str]:
        """
        判断是否为公式编号
        匹配模式：
          (5.1.1-1)   （5.2.5-1）   [5.3.3-2]   (5.1.1-1a)  等
        返回：公式编号字符串 或 None
        """
        patterns = [
            r'^\([0-9]+\.[0-9]+(?:\.[0-9]+)?-[0-9]+[a-z]?\)$',  # (5.1.1-1) 或 (5.1.1-1a)
            r'^（[0-9]+\.[0-9]+(?:\.[0-9]+)?-[0-9]+[a-z]?）$',  # （5.2.5-1）
            r'^\[[0-9]+\.[0-9]+(?:\.[0-9]+)?-[0-9]+[a-z]?\]$',   # [5.3.3-2]
            r'^第[一二三四五六七八九十]+条$',                  # 第X条
        ]
        for p in patterns:
            if re.match(p, text):
                return text
        # 也接受形如 (5.1.1-1) 的裸模式（无前后缀）
        if re.match(r'^\([0-9]+\.[0-9]+\-[0-9]+[a-z]?\)$', text):
            return text
        if re.match(r'^（[0-9]+\.[0-9]+\-[0-9]+[a-z]?）$', text):
            return text
        return None

    @staticmethod
    def _is_param_explanation(text: str) -> bool:
        """
        判断是否为公式参数说明行（含有单位信息的关键行）
        匹配："式中", "其中", "式中 ——", 等
        """
        patterns = [
            r'^式中', r'^式中[：:]', r'^式中\s*——',
            r'^其中', r'^其中[：:]',
            r'注[：:]', r'^注\s*[：:]',
        ]
        for p in patterns:
            if re.search(p, text):
                return True
        return False

    @staticmethod
    def _is_likely_param(text: str) -> bool:
        """
        判断是否为参数定义行：符号 —— 含义（可能含单位）
        特征：单行含 "——" 或中文解释和英文符号混排
        """
        if '——' in text and len(text) < 80:
            return True
        # 常见参数行：大写字母开头 + 中文解释
        if re.match(r'^[A-Za-zα-ωσ]{1,5}\s*[—–\-]', text):
            return True
        return False

    # ----------------------------------------------------------
    # Step 3: 过滤公式候选 span
    # ----------------------------------------------------------

    def _get_formula_candidate_spans(self) -> List[SpanInfo]:
        """
        过滤出所有疑似公式片段（含参数说明行）
        条件（满足任一）：
          ① 字号 ≤ FORMULA_FONT_UPPER（14.0pt）的小字
          ② 单字符文本
          ③ 公式编号锚点
          ④ 包含希腊字母/数学符号的文本
          ⑤ "式中"/"其中" 等参数说明关键词——强制纳入，不限于字号
          ⑥ 参数定义行（"符号 —— 含义"格式）
        """
        greek_math = re.compile(r'[αβγδεζηθικλμνξοπρστυφχψω'
                                r'A-Zα-ωσφψΩΣ∫∑√≤≥±×÷·'
                                r'′″°‰≈≡≠∞√∏∂∇]')

        candidates = []
        # 跟踪是否已经进入参数说明区（全局状态，一页内保持）
        in_param_section = False

        for span in self.all_spans:
            t = span.text
            # 条件①：小字号
            is_small = span.fontsize <= self.FORMULA_FONT_UPPER
            # 条件②：单字符或短文本
            is_single = len(t) <= 3 and not self._is_formula_number(t)
            # 条件③：公式编号
            is_eq_num = bool(self._is_formula_number(t))
            # 条件④：含数学符号
            is_math = bool(greek_math.search(t))
            # 条件⑤："式中"关键词（强制纳入，不限字号）
            is_param_header = self._is_param_explanation(t)
            # 条件⑥：参数定义行
            is_param_line = self._is_likely_param(t)

            if is_param_header:
                in_param_section = True

            if is_eq_num or is_param_header or is_param_line or \
               (is_small and (is_single or is_math)):
                candidates.append(span)
            elif in_param_section and is_small:
                # 参数说明区内的小字行也纳入（有些参数行无特殊字符）
                candidates.append(span)
            elif not is_small:
                # 遇到正常字号文字，退出参数区
                in_param_section = False

        return candidates

    # ----------------------------------------------------------
    # Step 4: y 轴聚类 — 将 span 聚合成公式行
    # ----------------------------------------------------------

    @staticmethod
    def _span_center_y(span: SpanInfo) -> float:
        return (span.bbox[1] + span.bbox[3]) / 2

    def _cluster_into_lines(self, spans: List[SpanInfo]) -> List[List[SpanInfo]]:
        """
        将 span 列表按 y 轴聚类成行
        原理：按 y 中心坐标排序后，相邻 span 若 y 中心距 < SAME_LINE_Y_TOLERANCE 则同属一行
        """
        if not spans:
            return []

        # 按 y 中心排序
        sorted_spans = sorted(spans, key=self._span_center_y)

        lines: List[List[SpanInfo]] = []
        current_line: List[SpanInfo] = [sorted_spans[0]]

        for span in sorted_spans[1:]:
            last_y = self._span_center_y(current_line[-1])
            curr_y = self._span_center_y(span)
            if abs(curr_y - last_y) <= self.SAME_LINE_Y_TOLERANCE:
                current_line.append(span)
            else:
                lines.append(current_line)
                current_line = [span]
        lines.append(current_line)
        return lines

    # ----------------------------------------------------------
    # Step 5: x 轴合并 — 将相邻行合并成公式块
    # ----------------------------------------------------------

    @staticmethod
    def _line_bbox(line: List[SpanInfo]) -> Tuple[float, float, float, float]:
        """计算一行 span 的合并 BBox"""
        if not line:
            return (0, 0, 0, 0)
        x0 = min(s.bbox[0] for s in line)
        y0 = min(s.bbox[1] for s in line)
        x1 = max(s.bbox[2] for s in line)
        y1 = max(s.bbox[3] for s in line)
        return (x0, y0, x1, y1)

    def _lines_to_blocks(self, lines: List[List[SpanInfo]]) -> List[FormulaLine]:
        """
        将行列表转为 FormulaLine 列表（含 BBox）
        同时按 x 轴关系识别同一公式的多行结构
        """
        result: List[FormulaLine] = []
        for line_spans in lines:
            bbox = self._line_bbox(line_spans)
            result.append(FormulaLine(spans=line_spans, bbox=bbox))
        return result

    # ----------------------------------------------------------
    # Step 6: 合并相邻公式块（处理多行公式如分式）
    # ----------------------------------------------------------

    def _expand_bbox(self, bbox: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
        """扩展 BBox 边距"""
        m = self.BBOX_MARGIN
        x0, y0, x1, y1 = bbox
        page_w = self.page_rect.width
        page_h = self.page_rect.height
        return (
            max(0, x0 - m),
            max(0, y0 - m),
            min(page_w, x1 + m),
            min(page_h, y1 + m)
        )

    @staticmethod
    def _bbox_overlap_x(b1: Tuple, b2: Tuple) -> float:
        """计算两个 BBox 在 x 轴上的重叠比例"""
        overlap = min(b1[2], b2[2]) - max(b1[0], b2[0])
        if overlap <= 0:
            return 0.0
        width1 = b1[2] - b1[0]
        width2 = b2[2] - b2[0]
        return overlap / min(width1, width2) if min(width1, width2) > 0 else 0

    def _merge_formula_blocks(self, formula_lines: List[FormulaLine]) -> List[FormulaBlock]:
        """
        将相邻的 FormulaLine 合并成一个 FormulaBlock（公式 + 参数说明 + 编号）
        触发条件：
          - 上下两行 y 间距 < BLOCK_MERGE_Y_GAP（40pt）
          - "式中"关键词行：无条件纳入当前块
          - 有公式编号或参数说明时，扩展合并范围
        """
        if not formula_lines:
            return []

        sorted_lines = sorted(formula_lines, key=lambda l: l.bbox[1])

        blocks: List[FormulaBlock] = []
        current_block_lines: List[FormulaLine] = [sorted_lines[0]]
        current_eq_nums: List[str] = []

        for line in sorted_lines[1:]:
            last_line = current_block_lines[-1]
            last_bbox = last_line.bbox
            curr_bbox = line.bbox

            y_gap = curr_bbox[1] - last_bbox[3]

            # 提取公式编号
            for span in line.spans:
                eq = self._is_formula_number(span.text)
                if eq:
                    current_eq_nums.append(eq)

            # 判断：是否"式中"参数说明行
            has_param_header = any(
                self._is_param_explanation(s.text) for s in line.spans
            )
            # 判断：当前行是否参数行
            has_param_line = any(
                self._is_likely_param(s.text) for s in line.spans
            )

            # 合并条件
            should_merge = False
            if has_param_header or has_param_line:
                # "式中"或参数行 → 无条件合并到前面的公式块
                should_merge = True
            elif y_gap < self.BLOCK_MERGE_Y_GAP:
                # y 间距在阈值内 → 合并
                should_merge = True

            if should_merge:
                current_block_lines.append(line)
            else:
                # 封存当前块
                merged_bbox = self._merge_bboxes([l.bbox for l in current_block_lines])
                blocks.append(FormulaBlock(
                    lines=current_block_lines,
                    bbox=merged_bbox,
                    equation_numbers=current_eq_nums
                ))
                current_block_lines = [line]
                current_eq_nums = []

        # 最后一个块
        if current_block_lines:
            merged_bbox = self._merge_bboxes([l.bbox for l in current_block_lines])
            blocks.append(FormulaBlock(
                lines=current_block_lines,
                bbox=merged_bbox,
                equation_numbers=current_eq_nums
            ))

        return blocks

    @staticmethod
    def _merge_bboxes(bboxes: List[Tuple]) -> Tuple[float, float, float, float]:
        """合并多个 BBox"""
        x0 = min(b[0] for b in bboxes)
        y0 = min(b[1] for b in bboxes)
        x1 = max(b[2] for b in bboxes)
        y1 = max(b[3] for b in bboxes)
        return (x0, y0, x1, y1)

    # ----------------------------------------------------------
    # 主入口：定位全页公式区域
    # ----------------------------------------------------------

    def locate(self) -> List[FormulaBlock]:
        """
        定位当前页所有公式区域
        返回：FormulaBlock 列表
        """
        # ① 过滤公式候选 span
        candidates = self._get_formula_candidate_spans()
        if not candidates:
            return []

        # ② y 轴聚类成行
        lines_spans = self._cluster_into_lines(candidates)

        # ③ 转为 FormulaLine（含 BBox）
        formula_lines = self._lines_to_blocks(lines_spans)

        # ④ 合并相邻行成 FormulaBlock
        blocks = self._merge_formula_blocks(formula_lines)

        # ⑤ 过滤：只保留含公式编号的块，或含多个 span 的可信块
        validated_blocks: List[FormulaBlock] = []
        for block in blocks:
            # 条件A：有公式编号
            has_eq_num = bool(block.equation_numbers)
            # 条件B：块内 span 总数 >= 3（有足够的符号支撑）
            total_spans = sum(len(line.spans) for line in block.lines)
            is_trustworthy = total_spans >= 3

            if has_eq_num or is_trustworthy:
                # 扩展 BBox margin
                expanded = self._expand_bbox(block.bbox)
                block.bbox = expanded
                validated_blocks.append(block)

        return validated_blocks


# ============================================================
# 截图器：根据 BBox 截取公式区域图片
# ============================================================

class FormulaRegionClipper:
    """公式区域截图器"""

    def __init__(self, page: 'fitz.Page', dpi: int = 300):
        self.page = page
        self.dpi = dpi
        self.page_rect = page.rect

    def clip(self, bbox: Tuple[float, float, float, float],
             margin: int = 10) -> Tuple[bytes, Tuple]:
        """
        截取公式区域

        Args:
            bbox: 原始 BBox (x0, y0, x1, y1)
            margin: 边距扩展（pt）

        Returns:
            (image_bytes, expanded_bbox)
        """
        x0, y0, x1, y1 = bbox

        # 扩展边距
        x0 = max(0, x0 - margin)
        y0 = max(0, y0 - margin)
        x1 = min(self.page_rect.width, x1 + margin)
        y1 = min(self.page_rect.height, y1 + margin)

        # 构造裁剪区域
        clip_rect = fitz.Rect(x0, y0, x1, y1)

        # 渲染为高清图片（300 DPI）
        # DPI 换算：72pt = 1 inch，300 DPI = 300/72 ≈ 4.167 px/pt
        zoom = self.dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pixmap = self.page.get_pixmap(matrix=mat, clip=clip_rect, alpha=False)

        return pixmap.tobytes("png"), (x0, y0, x1, y1)


# ============================================================
# 完整 PDF 公式提取器
# ============================================================

class PDFFormulaExtractor:
    """
    PDF 公式提取器
    对外接口：给定 PDF 路径和页码范围，返回公式图片 + BBox 列表
    支持跨页公式合并
    """

    def __init__(self, pdf_path: str, dpi: int = 300):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")
        self.doc = fitz.open(str(pdf_path))
        self.dpi = dpi

    def extract_page(self, page_num: int) -> List[Dict]:
        """
        提取指定页的公式

        Returns:
            List[{
                'page': int,
                'formula_bbox': tuple,
                'image_bytes': bytes,
                'equation_numbers': list,
                'raw_text_preview': str  # 该区域的原始文字（参考用）
            }]
        """
        if page_num < 1 or page_num > len(self.doc):
            raise ValueError(f"页码 {page_num} 超出范围（1~{len(self.doc)}）")

        page = self.doc[page_num - 1]
        locator = FormulaRegionLocator(page)
        clipper = FormulaRegionClipper(page, self.dpi)

        blocks = locator.locate()
        results = []

        for i, block in enumerate(blocks, 1):
            img_bytes, expanded_bbox = clipper.clip(block.bbox, margin=10)

            # 提取该区域的原始文字（用于人工参考）
            raw_text = " ".join(
                span.text
                for line in block.lines
                for span in line.spans
            )

            results.append({
                'formula_index': i,
                'page': page_num,
                'formula_bbox': expanded_bbox,
                'image_bytes': img_bytes,
                'equation_numbers': block.equation_numbers,
                'raw_text_preview': raw_text[:200],
                'total_spans': sum(len(l.spans) for l in block.lines)
            })

        return results

    def extract_range(self, start_page: int, end_page: int,
                      merge_cross_page: bool = True) -> List[Dict]:
        """
        提取页码范围的公式，支持跨页合并

        Args:
            start_page / end_page: 页码范围（1-based）
            merge_cross_page: 是否合并跨页公式块
        """
        all_results = []
        # 跨页缓存
        pending_incomplete = None

        for page_num in range(start_page, end_page + 1):
            try:
                results = self.extract_page(page_num)

                if merge_cross_page and pending_incomplete and results:
                    # 尝试合并：上页的最后一个不完整块 → 本页第一个块
                    first_result = results[0]
                    if self._can_merge_across_pages(pending_incomplete, first_result):
                        merged = self._merge_result_blocks(
                            pending_incomplete, first_result
                        )
                        results[0] = merged
                    else:
                        all_results.append(pending_incomplete)
                    pending_incomplete = None

                if merge_cross_page and results:
                    # 检查本页最后一个块是否不完整 → 缓存到 pending
                    last_result = results[-1]
                    if self._is_incomplete_at_page_bottom(last_result, page_num):
                        pending_incomplete = last_result
                        results = results[:-1]

                all_results.extend(results)

            except Exception as e:
                print(f"  ⚠️ 第 {page_num} 页提取失败: {e}")

        # 最后残留的不完整块
        if pending_incomplete:
            all_results.append(pending_incomplete)

        return all_results

    def extract_all(self, merge_cross_page: bool = True) -> List[Dict]:
        """提取全 PDF 公式"""
        return self.extract_range(1, len(self.doc), merge_cross_page)

    # ----------------------------------------------------------
    # 跨页检测
    # ----------------------------------------------------------

    def _is_incomplete_at_page_bottom(self, result: Dict, page_num: int) -> bool:
        """
        判断公式块在页底是否不完整
        信号：
          ① 块底边缘接近页面底部（最后 15%）
          ② 没有公式编号
          ③ 没有"式中"参数说明
        """
        page = self.doc[page_num - 1]
        bbox = result.get('formula_bbox', (0, 0, 0, 0))
        block_bottom = bbox[3]
        page_bottom = page.rect.height

        # 信号1：块在页面底部 15%
        near_bottom = block_bottom > page_bottom * 0.85

        # 信号2：无公式编号
        has_eq_num = len(result.get('equation_numbers', [])) > 0

        # 信号3：无参数说明
        raw = result.get('raw_text_preview', '')
        has_param = any(kw in raw for kw in ['式中', '其中'])

        return near_bottom and not has_eq_num and not has_param

    def _can_merge_across_pages(self, prev: Dict, curr: Dict) -> bool:
        """
        判断两页的块是否可合并
        条件：前块不完整 + 当前块在页面顶部 15%
        """
        curr_bbox = curr.get('formula_bbox', (0, 0, 0, 0))
        return curr_bbox[1] < self.doc[0].rect.height * 0.15

    def _merge_result_blocks(self, prev: Dict, curr: Dict) -> Dict:
        """合并两个跨页的公式块"""
        return {
            'formula_index': prev['formula_index'],
            'page': prev['page'],
            'formula_bbox': (
                min(prev['formula_bbox'][0], curr['formula_bbox'][0]),
                prev['formula_bbox'][1],
                max(prev['formula_bbox'][2], curr['formula_bbox'][2]),
                max(prev['formula_bbox'][3], curr['formula_bbox'][3]),
            ),
            'image_bytes': curr.get('image_bytes', prev.get('image_bytes')),
            'equation_numbers': prev.get('equation_numbers', []) + curr.get('equation_numbers', []),
            'raw_text_preview': (prev.get('raw_text_preview', '') + ' ...跨页... ' + curr.get('raw_text_preview', ''))[:300],
            'total_spans': prev.get('total_spans', 0) + curr.get('total_spans', 0),
            'cross_page': True,
        }

    # ----------------------------------------------------------
    # Phase 0: 公式页快速检测
    # ----------------------------------------------------------

    def detect_formula_pages(self, start_page: int = 1, end_page: int = None) -> List[int]:
        """
        快速扫描指定范围，返回含公式的页码列表
        文本型 PDF：字号聚类 + 公式编号特征
        扫描型 PDF：跳回 OCR（但 doc-extractor 已做了）
        """
        if end_page is None:
            end_page = len(self.doc)

        formula_pages = []
        for page_num in range(start_page, end_page + 1):
            page = self.doc[page_num - 1]
            text = page.get_text()

            # 强信号：公式编号格式
            eq_count = len(re.findall(
                r'[（\(]\d+\.\d+(?:\.\d+)?-\d+[a-z]?[）\)]', text
            ))

            if eq_count > 0:
                formula_pages.append(page_num)
                continue

            # 中信号：字号异常密度
            try:
                blocks = page.get_text('dict').get('blocks', [])
                small_count = 0
                total_count = 0
                for blk in blocks:
                    if blk.get('type') != 0:
                        continue
                    for line in blk.get('lines', []):
                        for span in line.get('spans', []):
                            total_count += 1
                            if span['size'] <= 10.5:
                                small_count += 1

                if total_count > 20 and small_count / total_count > 0.3:
                    formula_pages.append(page_num)
            except Exception:
                pass

        return formula_pages

    def save_formula_images(self, results: List[Dict],
                            output_dir: str) -> List[str]:
        """
        将提取的公式图片保存到本地

        Returns:
            保存的文件路径列表
        """
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        saved_paths = []
        for r in results:
            fname = (f"page{r['page']:03d}_"
                     f"formula{r['formula_index']:02d}_"
                     f"{r['equation_numbers'][0] if r['equation_numbers'] else 'eq'}.png"
                     .replace('/', '-').replace('(', '').replace(')', ''))
            fpath = out_path / fname
            with open(fpath, 'wb') as f:
                f.write(r['image_bytes'])
            saved_paths.append(str(fpath))

        return saved_paths

    def __del__(self):
        try:
            self.doc.close()
        except Exception:
            pass


# ============================================================
# 调试可视化：生成公式区域标注图
# ============================================================

def debug_visualize_page(pdf_path: str, page_num: int, output_png: str):
    """
    生成调试图：在 PDF 页面上标注检测到的公式区域 BBox
    用于验证定位算法的准确性
    """
    doc = fitz.open(pdf_path)
    page = doc[page_num - 1]

    locator = FormulaRegionLocator(page)
    blocks = locator.locate()

    # 渲染全页
    pixmap = page.get_pixmap(dpi=150)
    img = fitz.Pixmap.tobytes("png")
    from PIL import Image
    import io

    # 用 PyMuPDF 直接在页面上画框
    for block in blocks:
        x0, y0, x1, y1 = block.bbox
        # 在页面上画矩形（临时）
        annot = page.add_freetext_annot(
            fitz.Rect(x0, y0, x1, y1),
            " | ".join(block.equation_numbers) or f"#{block.lines[0].spans[0].text if block.lines else '?'}",
            fontsize=6
        )

    # 保存带标注的页面
    out_pixmap = page.get_pixmap(dpi=150)
    out_pixmap.save(output_png)
    doc.close()
    print(f"[*] Debug image saved: {output_png}")


# ============================================================
# 入口
# ============================================================

if __name__ == "__main__":
    import argparse, sys

    parser = argparse.ArgumentParser(description="PDF 公式区域提取")
    parser.add_argument("--pdf", required=True, help="PDF 文件路径")
    parser.add_argument("--pages", default="all", help="页码范围，如 15-22 或 all")
    parser.add_argument("--output", default=None, help="输出目录")
    parser.add_argument("--dpi", type=int, default=300, help="截图 DPI")
    parser.add_argument("--debug", action="store_true", help="生成调试可视化图")

    args = parser.parse_args()

    # 默认输出到 TEMP_DIR / Formula_Images
    output_dir = args.output or str(FORMULA_IMAGES_DIR)
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    print(f"[*] PDF: {args.pdf}")
    extractor = PDFFormulaExtractor(args.pdf, dpi=args.dpi)
    print(f"[*] Total pages: {len(extractor.doc)}")

    # 解析页码
    if args.pages == "all":
        pages = list(range(1, len(extractor.doc) + 1))
    elif "-" in args.pages:
        start, end = args.pages.split("-")
        pages = list(range(int(start), int(end) + 1))
    else:
        pages = [int(args.pages)]

    print(f"[*] Extracting pages: {pages[0]}~{pages[-1]}")
    all_results = []

    for p in pages:
        results = extractor.extract_page(p)
        print(f"  Page {p}: detected {len(results)} formula region(s)")
        all_results.extend(results)

    # 保存图片
    saved_paths = extractor.save_formula_images(all_results, output_dir)
    print(f"\n[*] Saved {len(saved_paths)} formula images")
    for p in saved_paths:
        print(f"   {p}")

    # 生成汇总 JSON
    summary = []
    for r in all_results:
        summary.append({
            "page": r["page"],
            "index": r["formula_index"],
            "equation_numbers": r["equation_numbers"],
            "bbox": r["formula_bbox"],
            "raw_text": r["raw_text_preview"],
            "image_path": saved_paths[all_results.index(r)]
        })

    import json
    summary_path = Path(output_dir) / "extraction_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\n[*] Summary: {summary_path}")

    # 调试可视化
    if args.debug and pages:
        debug_path = Path(output_dir) / f"debug_page{pages[0]}.png"
        debug_visualize_page(args.pdf, pages[0], str(debug_path))
