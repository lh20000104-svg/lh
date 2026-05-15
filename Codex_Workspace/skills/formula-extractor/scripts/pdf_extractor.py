"""
PDF 公式区域提取模块
支持电子版（文字+图像）和扫描版（截图）两种模式
"""

import os
import io
import json
from pathlib import Path
from typing import Optional


class FormulaBlock:
    """公式区域数据模型"""

    def __init__(self, page: int, image_path: str = None, image_data: bytes = None,
                 raw_text: str = ""):
        self.page = page
        self.image_path = image_path  # 本地截图路径
        self.image_data = image_data  # 原始图像字节
        self.raw_text = raw_text  # 电子版原始文字（若有）


class PDFExtractor:
    """PDF 公式提取器"""

    def __init__(self, pdf_path: str):
        self.pdf_path = Path(pdf_path)
        if not self.pdf_path.exists():
            raise FileNotFoundError(f"PDF 文件不存在: {pdf_path}")

        # 延迟导入，pdf_path 可能未安装
        try:
            import fitz  # pymupdf
            self.fitz = fitz
        except ImportError:
            raise ImportError("请先安装 pymupdf: pip install pymupdf")

        self.doc = fitz.open(str(pdf_path))

    def extract(self, pages: str = "all") -> list:
        """
        从 PDF 中提取所有公式区域
        返回 FormulaBlock 列表
        """
        blocks = []

        page_range = self._parse_page_range(pages)

        for page_num in page_range:
            if page_num < 1 or page_num > len(self.doc):
                continue

            page = self.doc[page_num - 1]  # fitz 页码从 0 开始

            # Step 1: 尝试提取电子版文字（电子版规范）
            text_blocks = page.get_text("dict")["blocks"]

            for block in text_blocks:
                if block.get("type") == 0:  # 文字块
                    formulas = self._extract_formulas_from_text_block(block, page_num)
                    blocks.extend(formulas)

                elif block.get("type") == 1:  # 图像块
                    # 电子版中的嵌入图像（可能是公式图像）
                    img_data = self._extract_image_from_block(page, block)
                    if img_data:
                        blocks.append(FormulaBlock(
                            page=page_num,
                            image_data=img_data
                        ))

            # Step 2: 扫描版策略：基于关键词定位公式区域并截图
            # 常见公式标识关键词
            formula_keywords = [
                '=', '公式', '计算', 'σ', 'ε', 'α', 'β', 'γ',  # 希腊字母
                '∫', '∑', '√', '÷', '×', '·',  # 数学符号
                'N', 'M', 'V', 'f', 'A', 'E',    # 工程符号
            ]

            page_text = page.get_text()
            if any(kw in page_text for kw in formula_keywords):
                # 找到疑似公式区域，截图整页供 VLM 处理
                page_pixmap = page.get_pixmap(dpi=300)
                img_bytes = page_pixmap.tobytes("png")
                blocks.append(FormulaBlock(
                    page=page_num,
                    image_data=img_bytes,
                    raw_text=page_text[:500]  # 保留前500字上下文
                ))

        return blocks

    def _parse_page_range(self, pages: str) -> list:
        """解析页码范围字符串"""
        if pages.lower() == "all":
            return list(range(1, len(self.doc) + 1))

        result = []
        for part in pages.split(","):
            part = part.strip()
            if "-" in part:
                start, end = part.split("-")
                result.extend(range(int(start), int(end) + 1))
            else:
                result.append(int(part))
        return sorted(set(result))

    def _extract_formulas_from_text_block(self, block: dict, page_num: int) -> list:
        """
        从文字块中提取疑似公式区域
        电子版 PDF 可以直接获取文字，但需要判断是否为公式
        """
        blocks = []

        # 启发式规则：包含以下特征的视为公式
        formula_indicators = [
            '=', 'σ', 'ε', 'α', 'β', 'γ', 'δ',  # 符号
            '∫', '∑', '√', '÷', '×', '·',        # 运算符
            'A_c', 'f_c', 'f_y', 'M_u', 'V_u',   # 工程符号
            'N/m', 'kN', 'MPa', 'mm', 'm²', 'm³',  # 单位
        ]

        lines = block.get("lines", [])
        for line in lines:
            text = "".join(span["text"] for span in line.get("spans", []))
            if any(ind in text for ind in formula_indicators):
                # 尝试截取该行公式区域（整页截图 + 文字定位）
                # 简化处理：截取整页，由 VLM 二次识别
                page = self.doc[page_num - 1]
                pixmap = page.get_pixmap(dpi=300)
                blocks.append(FormulaBlock(
                    page=page_num,
                    image_data=pixmap.tobytes("png"),
                    raw_text=text
                ))

        return blocks

    def _extract_image_from_block(self, page, block: dict) -> Optional[bytes]:
        """从图像块提取图片数据"""
        try:
            images = block.get("images", [])
            if not images:
                return None

            # 取第一张图片
            xref = images[0]["xref"]
            img_data = self.doc.extract_image(xref)
            return img_data.get("image")

        except Exception:
            return None

    def __del__(self):
        """关闭文档"""
        try:
            self.doc.close()
        except Exception:
            pass
