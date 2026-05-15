#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""python-docx Word 文档文字提取"""
from docx import Document


def extract_doc_text(filepath: str) -> str:
    """
    使用 python-docx 提取 Word 文档文字。
    按段落组织，保留换行结构。

    注意：
    - 不提取公式（公式域需专门解析）
    - 不提取图片内文字
    如需这些功能，请使用对应专项技能。

    Returns:
        str: 纯文本（按段落组织）
    """
    doc = Document(filepath)
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    return "\n\n".join(paragraphs)
