"""
施工方案章节 RAG 检索助手 — 为 LLM 生成提供知识上下文

用法:
    python rag_retrieve.py --query "移动式操作平台" --section "施工工艺技术"
    python rag_retrieve.py --query "基坑支护" --section "安全保证措施" --limit 8
"""

import sys
import os
import json
import argparse
from pathlib import Path

# 加载 chapter_index
_SKILL_DIR = Path(__file__).resolve().parents[1]
_STANDARD_OPS = _SKILL_DIR.parent / "standard-ops" / "scripts"
sys.path.insert(0, str(_STANDARD_OPS))

from chapter_index import search_chapters, get_chapter_content


def retrieve_concepts(query: str, limit: int = 8) -> list:
    """检索相关规范概念（术语、定义、技术参数）"""
    results = search_chapters(query, limit=limit)
    output = []
    for r in results:
        content = get_chapter_content(r['filepath'], r['chapter_number'])
        output.append({
            "chapter_id": f"{r['chapter_number']} {r['chapter_title']}",
            "filename": r['filename'],
            "discipline": r.get('discipline', ''),
            "gb50300": r.get('gb50300_code', ''),
            "standard_type": r.get('standard_type', ''),
            "content": content['full_content'] if content else r.get('content_preview', ''),
        })
    return output


def retrieve_standards(query: str, limit: int = 6) -> list:
    """检索相关规范条文（编号引用）"""
    results = search_chapters(query, limit=limit)
    output = []
    for r in results:
        content = get_chapter_content(r['filepath'], r['chapter_number'])
        output.append({
            "clause_id": r['chapter_number'],
            "clause_title": r['chapter_title'],
            "spec_source": r['filename'],
            "content": content['full_content'][:1000] if content else '',
        })
    return output


def retrieve_examples(section_type: str, limit: int = 3) -> list:
    """检索类似方案的同一章节作为参考"""
    results = search_chapters(section_type, limit=limit)
    output = []
    for r in results:
        output.append({
            "section_name": r['chapter_title'],
            "from_plan": r['filename'],
            "gb50300": r.get('gb50300_code', ''),
            "preview": r.get('content_preview', '')[:500],
        })
    return output


def build_rag_context(query: str, section_type: str = "", limit: int = 8) -> dict:
    """构建完整的 RAG 上下文"""
    context = {
        "query": query,
        "section_type": section_type,
        "concepts": retrieve_concepts(query, limit),
        "standards": retrieve_standards(query, limit),
        "examples": retrieve_examples(section_type, min(limit, 5)),
    }
    return context


def format_for_llm(context: dict) -> str:
    """将检索结果格式化为 LLM prompt 的上下文段落"""
    parts = []

    # 规范条文
    if context['standards']:
        parts.append("## 检索到的规范条文\n")
        for s in context['standards']:
            parts.append(f"### {s['clause_id']} {s['clause_title']}")
            parts.append(f"来源: {s['spec_source']}")
            parts.append(f"{s['content'][:800]}\n")

    # 类似方案
    if context['examples']:
        parts.append("## 已有的类似方案章节（参考结构）\n")
        for e in context['examples']:
            parts.append(f"- [{e['section_name']}] — {e['from_plan']}")
            if e['preview']:
                parts.append(f"  {e['preview'][:200].replace(chr(10), ' ')}\n")

    # 技术概念
    if context['concepts']:
        parts.append("## 相关技术概念\n")
        for c in context['concepts'][:5]:
            parts.append(f"- {c['chapter_id']}: {c['content'][:200].replace(chr(10), ' ')}\n")

    return '\n'.join(parts)


def main():
    parser = argparse.ArgumentParser(description="施工方案章节 RAG 检索助手")
    parser.add_argument("--query", "-q", required=True, help="检索关键词")
    parser.add_argument("--section", "-s", default="", help="章节类型（如 施工工艺技术）")
    parser.add_argument("--limit", "-l", type=int, default=8, help="检索结果数")
    parser.add_argument("--output", "-o", default="-", help="输出文件（默认 stdout）")
    parser.add_argument("--format", "-f", default="text",
                        choices=["text", "json"],
                        help="输出格式（text=LLM可读, json=结构化）")

    args = parser.parse_args()
    context = build_rag_context(args.query, args.section, args.limit)

    if args.format == "json":
        output_text = json.dumps(context, ensure_ascii=False, indent=2)
    else:
        output_text = format_for_llm(context)

    if args.output == "-":
        print(output_text)
    else:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(output_text)


if __name__ == "__main__":
    main()
