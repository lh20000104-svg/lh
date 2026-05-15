#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""python-pptx PPT 文字提取"""
from pptx import Presentation


def extract_ppt_text(filepath: str) -> str:
    """
    使用 python-pptx 提取 PPT 文字。
    按幻灯片组织，每页内按形状组织。

    注意：
    - 不提取嵌入图片中的文字
    - 不提取动画文本（仅首帧）
    如需这些功能，请使用对应专项技能。

    Returns:
        str: 纯文本（按幻灯片组织）
    """
    prs = Presentation(filepath)
    slides_text = []
    for i, slide in enumerate(prs.slides, 1):
        shapes_text = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    if para.text.strip():
                        shapes_text.append(para.text.strip())
        if shapes_text:
            slides_text.append(f"--- 第 {i} 页 ---\n" + "\n".join(shapes_text))

    return "\n\n".join(slides_text)
