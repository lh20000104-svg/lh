#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdfplumber PDF 纯文字提取"""
import pdfplumber


def extract_pdf_text(filepath: str) -> str:
    """
    使用 pdfplumber 提取 PDF 文字。

    注意：
    - 扫描版 PDF（无文字层）返回空字符串
    - 公式仅提取为文字，无结构
    - 表格仅提取为分隔符文本
    如需这些功能，请使用对应专项技能。

    Returns:
        str: 按页组织的纯文本
    """
    pages_text = []
    with pdfplumber.open(filepath) as pdf:
        total = len(pdf.pages)
        for i, page in enumerate(pdf.pages):
            text = page.extract_text()
            if text and text.strip():
                pages_text.append(f"--- 第 {i+1} 页 ---\n{text.strip()}")

    return "\n\n".join(pages_text)


def get_pdf_info(filepath: str) -> dict:
    """获取 PDF 基本信息"""
    with pdfplumber.open(filepath) as pdf:
        return {
            "pages": len(pdf.pages),
            "metadata": pdf.metadata,
        }
