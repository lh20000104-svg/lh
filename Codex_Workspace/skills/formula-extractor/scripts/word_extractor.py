"""
Word 公式域提取模块
支持 OMML（Office Math Markup Language）公式域的解析与渲染
"""

from pathlib import Path
from typing import Optional


class FormulaBlock:
    """与 pdf_extractor 保持一致的数据模型"""

    def __init__(self, page: int = None, image_data: bytes = None,
                 raw_text: str = "", omml: str = ""):
        self.page = page
        self.image_data = image_data
        self.raw_text = raw_text
        self.omml = omml  # Office Math XML


class WordExtractor:
    """Word 文档公式提取器"""

    def __init__(self, docx_path: str):
        self.docx_path = Path(docx_path)
        if not self.docx_path.exists():
            raise FileNotFoundError(f"Word 文件不存在: {docx_path}")

        try:
            from docx import Document
            self.Document = Document
        except ImportError:
            raise ImportError("请先安装 python-docx: pip install python-docx")

        self.doc = Document(str(docx_path))

    def extract(self) -> list:
        """
        从 Word 文档中提取所有公式
        返回 FormulaBlock 列表
        """
        blocks = []

        # 方法1: 提取 OMML 公式域
        omml_blocks = self._extract_omml_formulas()
        blocks.extend(omml_blocks)

        # 方法2: 提取嵌入的公式图片
        image_blocks = self._extract_embedded_images()
        blocks.extend(image_blocks)

        # 方法3: 提取普通文字中的疑似公式行
        text_blocks = self._extract_text_formulas()
        blocks.extend(text_blocks)

        return blocks

    def _extract_omml_formulas(self) -> list:
        """提取 OMML 公式域"""
        blocks = []

        # Word 中的公式存储在 <w:oMath> 标签中
        # 通过 lxml 解析 document.xml
        try:
            import lxml.etree as ET
        except ImportError:
            return blocks

        try:
            # .docx is a ZIP package; Office Math lives in word/document.xml.
            import io
            import zipfile

            with zipfile.ZipFile(self.docx_path) as zf:
                document_xml = zf.read("word/document.xml")

            tree = ET.parse(io.BytesIO(document_xml))
            root = tree.getroot()

            # 查找所有 oMath 元素
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            omaths = root.findall('.//w:oMath', ns)

            for i, omath in enumerate(omaths, 1):
                # 获取 OMML XML 字符串
                omml_str = ET.tostring(omath, encoding='unicode')

                blocks.append(FormulaBlock(
                    page=None,
                    omml=omml_str,
                    raw_text=f"[OMML 公式 {i}]"
                ))

        except Exception:
            pass

        return blocks

    def _extract_embedded_images(self) -> list:
        """提取 Word 中嵌入的图片（可能是公式图片）"""
        blocks = []

        for rel_id, rel in self.doc.part.rels.items():
            if "image" in rel.reltype:
                try:
                    img_data = rel.target_part.blob
                    blocks.append(FormulaBlock(
                        page=None,
                        image_data=img_data,
                        raw_text=f"[嵌入图片: {rel_id}]"
                    ))
                except Exception:
                    pass

        return blocks

    def _extract_text_formulas(self) -> list:
        """提取普通文字中包含公式特征的段落"""
        blocks = []

        formula_indicators = [
            '=', 'σ', 'ε', 'α', 'β', 'γ', 'δ',
            '∫', '∑', '√', '÷', '×', '·',
            'A_c', 'f_c', 'f_y', 'M_u', 'V_u',
            'N/m', 'kN', 'MPa', 'mm²', 'm³',
        ]

        for para in self.doc.paragraphs:
            text = para.text.strip()
            if any(ind in text for ind in formula_indicators):
                blocks.append(FormulaBlock(
                    page=None,
                    raw_text=text
                ))

        # 同时检查表格中的公式
        for table in self.doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    text = cell.text.strip()
                    if any(ind in text for ind in formula_indicators):
                        blocks.append(FormulaBlock(
                            page=None,
                            raw_text=text
                        ))

        return blocks
