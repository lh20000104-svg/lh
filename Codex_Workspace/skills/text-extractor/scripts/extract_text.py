#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
text-extractor · 纯文字提取主入口
支持 PDF / Word / PPT，自动识别文件类型
"""
import sys
import argparse
from pathlib import Path

# 加载共享路径配置
_SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_SKILL_ROOT))
try:
    from _shared.config import WORKSPACE_ROOT
except ImportError:
    WORKSPACE_ROOT = Path.home() / "WorkBuddy_Workspace"


def extract_text(filepath: str) -> str:
    """根据文件类型调用对应提取器"""
    p = Path(filepath)
    suffix = p.suffix.lower()

    if suffix == ".pdf":
        from .pdf_text import extract_pdf_text
        return extract_pdf_text(str(p))
    elif suffix in (".docx", ".doc"):
        from .doc_text import extract_doc_text
        return extract_doc_text(str(p))
    elif suffix in (".pptx", ".ppt"):
        from .ppt_text import extract_ppt_text
        return extract_ppt_text(str(p))
    else:
        raise ValueError(f"不支持的文件类型: {suffix}，支持: .pdf/.docx/.pptx")


def main():
    parser = argparse.ArgumentParser(description="text-extractor · 纯文字提取")
    parser.add_argument("file", help="文件路径（PDF/Word/PPT）")
    parser.add_argument("-o", "--output", help="输出文件路径（默认输出到 stdout）")
    parser.add_argument("--batch", help="批量处理目录")
    args = parser.parse_args()

    if args.batch:
        batch_dir = Path(args.batch)
        if not batch_dir.exists():
            print(f"❌ 目录不存在: {batch_dir}")
            return

        results = []
        for p in batch_dir.rglob("*"):
            if p.suffix.lower() in (".pdf", ".docx", ".doc", ".pptx", ".ppt"):
                print(f"\n处理: {p.name}")
                try:
                    text = extract_text(str(p))
                    results.append((p.name, text[:200]))
                    print(f"  ✅ {len(text)} 字符")
                except Exception as e:
                    print(f"  ❌ {e}")
                    results.append((p.name, f"ERROR: {e}"))

        print(f"\n\n=== 批量处理汇总 ===")
        for name, preview in results:
            print(f"  {name}: {preview[:100]}")
        return

    # 单文件处理
    try:
        text = extract_text(args.file)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
            print(f"✅ 已保存: {args.output}（{len(text)} 字符）")
        else:
            print(text)
    except Exception as e:
        print(f"❌ 错误: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
