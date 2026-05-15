#!/usr/bin/env python3
"""
vlm-table-extractor · VLM 增强提取工具
支持两种模式：
  --tables     仅提取表格（默认，快，针对 OCR 表格丢失场景）
  --full-text  提取全文（逐页 VLM 识别，用于无文字型 PDF 的大扫描件）
"""

import os
import io
import sys
import base64
import time
import shutil
import argparse
from pathlib import Path

# ============================================================
# 导入共享 VLM Client（含自动 fallback）
# ============================================================
_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED))
from vlm_client import call_vlm, get_quota_summary, load_api_key


# ============================================================
# 核心提取函数
# ============================================================

def _render_pages(pdf_path: str, dpi: int = 200):
    """将 PDF 转换为 PIL 图片列表，返回 (images, total)。"""
    from pdf2image import convert_from_path
    poppler = None
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        poppler = os.path.dirname(pdftoppm)
    images = convert_from_path(pdf_path, poppler_path=poppler, dpi=dpi)
    return images, len(images)


def _call_vlm(img_b64: str, prompt: str) -> str | None:
    """调用 VLM 模型，自动 fallback（额度耗尽时切换）。"""
    return call_vlm(img_b64, prompt)


def _page_to_b64(img) -> str:
    buf = io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _make_header(pdf_path: str, mode: str, pages: int, total: int,
                 elapsed: float, chars: int | None = None) -> str:
    """生成 YAML frontmatter 头。"""
    mode_label = {
        'tables': 'VLM table extraction (auto-fallback)',
        'full-text': 'VLM full text extraction (auto-fallback)',
    }.get(mode, mode)

    extra = f"Characters: {chars}\n" if chars is not None else ""
    return f"""---
source: {Path(pdf_path).name}
mode: {mode}
method: {mode_label}
pages: {pages}/{total}
extraction_time_sec: {elapsed:.0f}
{extra}extracted_at: {time.strftime('%Y-%m-%dT%H:%M:%S')}
---
"""


# ============================================================
# 表格提取模式
# ============================================================

def extract_tables(pdf_path: str, max_pages: int | None = None,
                  output_dir: str | None = None) -> str | None:
    """
    仅提取扫描件中的表格。
    每页调用一次 VLM（自动 fallback），仅请求表格，返回 Markdown 表格列表。

    Returns:
        完整 Markdown 内容（含 header），或 None（无表格）。
    """
    print(f"📊 表格提取模式: {Path(pdf_path).name}")

    images, total = _render_pages(pdf_path, dpi=200)
    pages = min(total, max_pages or total)
    print(f"   {total} 页，待处理 {pages} 页")

    all_tables = []
    table_count = 0
    t0 = time.time()

    TABLE_PROMPT = (
        "这张规范页面上如果有表格，请将表格完整精确地转换为 Markdown 表格格式输出。"
        "如果没有表格，只回复「无表格」。不要输出其他内容。"
    )

    for i in range(pages):
        img = images[i]
        img_b64 = _page_to_b64(img)
        text = _call_vlm(img_b64, TABLE_PROMPT)

        if text and '无表格' not in text and '|' in text:
            all_tables.append(f"\n## 第 {i + 1} 页\n\n{text.strip()}")
            table_count += 1
            print(f"   📊 第 {i + 1}/{pages} 页: 发现表格 (累计 {table_count} 个)")
        else:
            print(f"   · 第 {i + 1}/{pages} 页: 无表格")

        if (i + 1) % 10 == 0:
            elapsed = time.time() - t0
            eta = elapsed / (i + 1) * (pages - i - 1)
            print(f"   ⏱ 进度 {i + 1}/{pages} | {elapsed:.0f}s | ETA {eta:.0f}s")

    elapsed = time.time() - t0
    print(f"\n✅ 完成: {table_count} 个表格 | {elapsed:.0f}s ({elapsed / pages:.1f}s/页)")

    if not all_tables:
        return None

    header = _make_header(pdf_path, 'tables', pages, total, elapsed)
    body = "\n# 表格提取结果\n\n> 以下表格由 VLM（自动 fallback）从扫描件中提取，补充 OCR 遗漏的表格结构。\n"
    return header + body + "\n".join(all_tables)


# ============================================================
# 全文提取模式（新增）
# ============================================================

def extract_full_text(pdf_path: str, max_pages: int | None = None,
                     output_dir: str | None = None) -> str:
    """
    用 VLM（自动 fallback）逐页提取扫描件全文（含文字、表格、公式）。
    用于无文字型 PDF 的大扫描件全文提取。

    Returns:
        完整 Markdown 内容（含 header）。
    """
    print(f"📄 全文提取模式: {Path(pdf_path).name}")

    images, total = _render_pages(pdf_path, dpi=200)
    pages = min(total, max_pages or total)
    print(f"   {total} 页，待处理 {pages} 页（VLM 逐页识别，自动 fallback）")

    all_pages = []
    t0 = time.time()

    FULLTEXT_PROMPT = (
        "请将这张规范页面的所有文字内容完整提取出来，保持原格式和章节结构。"
        "如果有表格，用 Markdown 表格格式。如果有公式，用 LaTeX 格式（$$...$$）。"
        "只输出提取的文字内容，不要添加额外说明。"
    )

    for i in range(pages):
        img = images[i]
        img_b64 = _page_to_b64(img)
        text = _call_vlm(img_b64, FULLTEXT_PROMPT)

        if text:
            all_pages.append(f"\n## 第 {i + 1} 页\n\n{text.strip()}")
            print(f"   ✅ 第 {i + 1}/{pages} 页: 已提取")
        else:
            all_pages.append(f"\n## 第 {i + 1} 页\n\n[提取失败]")
            print(f"   ⚠️ 第 {i + 1}/{pages} 页: 失败")

        if (i + 1) % 10 == 0 or i == pages - 1:
            elapsed = time.time() - t0
            if i < pages - 1:
                eta = elapsed / (i + 1) * (pages - i - 1)
                print(f"   ⏱ {i + 1}/{pages} | {elapsed:.0f}s | ETA {eta:.0f}s")
            else:
                print(f"   ⏱ {i + 1}/{pages} 完成 | {elapsed:.0f}s")

    elapsed = time.time() - t0
    chars = sum(len(p) for p in all_pages)
    print(f"\n✅ 全文: {chars} 字 | {elapsed:.0f}s ({elapsed / pages:.1f}s/页)")

    header = _make_header(pdf_path, 'full-text', pages, total, elapsed, chars)
    return header + "\n".join(all_pages)


# ============================================================
# CLI 入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="vlm-table-extractor: VLM 扫描件增强提取工具（自动 fallback）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
模式说明:
  --tables     仅提取表格（默认，快，~15s/页，适合补强 OCR 表格）
  --full-text  提取全文（慢，~15s/页，用于无文字型 PDF 的大扫描件）

示例:
  # 仅提取表格
  python vlm_extract.py "规范.pdf"

  # 提取全文（用于大扫描件）
  python vlm_extract.py "规范.pdf" --full-text

  # 仅处理前 50 页
  python vlm_extract.py "规范.pdf" --full-text -n 50

  # 指定输出目录
  python vlm_extract.py "规范.pdf" --full-text -o "./output/"
"""
    )
    parser.add_argument('pdf', help='PDF 文件路径')
    parser.add_argument('-n', '--max-pages', type=int, default=None,
                        help='最多处理页数（None=全部）')
    parser.add_argument('-o', '--output', '--out-dir', dest='output',
                        default=None, help='输出目录（默认与 PDF 同目录）')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--tables', action='store_true',
                       help='仅提取表格（默认模式）')
    group.add_argument('--full-text', action='store_true',
                       help='提取全文（用于无文字型 PDF 的大扫描件）')

    args = parser.parse_args()

    # 确定模式
    mode = 'full-text' if args.full_text else 'tables'

    # 加载 API Key
    if not load_api_key():
        print("❌ 错误: 未找到 DASHSCOPE_API_KEY")
        print("   请设置环境变量: $env:DASHSCOPE_API_KEY='your-key'")
        print("   或配置 ~/.workbuddy/config/qwen.env")
        sys.exit(1)

    # 打印 VLM fallback 信息
    summary = get_quota_summary()
    print(f"🤖 VLM 模型: {' → '.join(summary['chain'])}")
    print(f"   首选: {summary['primary']} | 兜底: {summary['chain'][-1]}")

    # 执行提取
    t0 = time.time()
    if mode == 'full-text':
        content = extract_full_text(args.pdf, args.max_pages, args.output)
    else:
        content = extract_tables(args.pdf, args.max_pages, args.output)

    elapsed = time.time() - t0
    print(f"\n⏱  总耗时: {elapsed:.0f}s")

    # 保存结果
    out_dir = Path(args.output) if args.output else Path(args.pdf).parent
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf_stem = Path(args.pdf).stem
    suffix = '_vlm_tables.md' if mode == 'tables' else '_vlm_fulltext.md'
    out_path = out_dir / (pdf_stem + suffix)

    out_path.write_text(content or '', encoding='utf-8')
    print(f"📁 保存: {out_path}")
    print(f"   → 如需导入知识库，请移动到 02_AI_KB/ 目录")


if __name__ == '__main__':
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
