"""
规范质控主控脚本 — 串联章节检测、LLM查询、报告生成全流程

用法：
  python qc_runner.py                           # 运行所有 MD 文件
  python qc_runner.py -f "GB50017"              # 运行匹配文件
  python qc_runner.py -m deepseek               # 仅用 DeepSeek
  python qc_runner.py -f "GB50017" --chapters "1,2,3"  # 指定章节
"""

import sys
import time
import argparse
from pathlib import Path
from datetime import datetime

# 导入共享配置和本地模块
_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED))
from config import AI_KB_DIR

from chapter_detector import detect_chapters, get_spec_info, get_spec_name_from_file
from llm_querier import load_api_config, query_both, query_knowledge, get_spec_name
from report_generator import (
    analyze_chapter_result,
    compute_total_stats,
    generate_markdown_report,
    generate_excel_report,
    ensure_report_dir,
)


def run_qc(
    filepath: str,
    models: list[str] = ["deepseek", "glm"],
    chapter_filter: list[str] = None,
    dry_run: bool = False,
) -> dict:
    """
    对单个 MD 文件执行完整质控流程
    
    返回统计信息字典
    """
    file_path = Path(filepath)
    print(f"\n{'='*60}")
    print(f"📄 文件: {file_path.name}")
    print(f"{'='*60}")
    
    # 1. 章节检测
    print("🔍 正在检测章节...")
    chapters = detect_chapters(str(file_path))
    spec_info = get_spec_info(open(filepath, "r", encoding="utf-8").read().split("\n"))
    spec_name = get_spec_name(spec_info)
    
    if not chapters:
        print("  ⚠️ 未检测到章节，跳过")
        return {"total_chapters": 0}
    
    # 章节过滤
    if chapter_filter:
        chapters = [ch for ch in chapters if ch["chapter_no"] in chapter_filter]
    
    print(f"  检测到 {len(chapters)} 个章节")
    for ch in chapters:
        print(f"    第{ch['chapter_no']}章 {ch['chapter_name']} ({ch['char_count']:,}字)")
    
    if dry_run:
        print("  🏁 干运行模式，跳过 API 调用")
        return {"total_chapters": len(chapters)}
    
    # 2. 加载 API 配置
    print("\n🔑 加载 API 配置...")
    apis = load_api_config()
    active_apis = {k: v for k, v in apis.items() if k in models}
    
    if not active_apis:
        print("  ❌ 没有可用的 API 配置")
        return {"total_chapters": 0}
    
    for name in active_apis:
        print(f"  {name}: ✓")
    
    # 3. 逐章质控
    print(f"\n🔄 开始逐章质控（共 {len(chapters)} 章）...")
    chapter_results = []
    
    for idx, ch in enumerate(chapters):
        ch_no = ch["chapter_no"]
        ch_name = ch["chapter_name"]
        ch_content = ch.get("content", "")
        
        print(f"\n  [{idx+1}/{len(chapters)}] 第{ch_no}章 {ch_name} ({ch['char_count']:,}字)")
        
        # 对每个模型调用
        deepseek_result = {"success": False, "content": "", "error": "未调用", "tokens": 0}
        glm_result = {"success": False, "content": "", "error": "未调用", "tokens": 0}
        
        for model_name in models:
            api_config = active_apis.get(model_name)
            if not api_config:
                continue
            
            print(f"    → {model_name} 查询中...", end=" ", flush=True)
            
            result = query_both(
                api_config, spec_name, ch_no, ch_name, ch_content
            )
            
            # 合并 knowledge + verification 的结果
            k = result.get("knowledge", {})
            v = result.get("verification", {})
            
            combined_content = ""
            if k.get("success"):
                combined_content += f"## 知识回忆\n{k['content']}\n\n"
            if v.get("success"):
                combined_content += f"## 内容校验\n{v['content']}"
            
            combined_tokens = k.get("tokens", 0) + v.get("tokens", 0)
            combined_success = k.get("success", False) or v.get("success", False)
            combined_error = ""
            if k.get("error"):
                combined_error += f"[知识] {k['error']}; "
            if v.get("error"):
                combined_error += f"[校验] {v['error']}"
            
            if model_name == "deepseek":
                deepseek_result = {
                    "success": combined_success,
                    "content": combined_content,
                    "error": combined_error.strip("; "),
                    "tokens": combined_tokens,
                }
            elif model_name == "glm":
                glm_result = {
                    "success": combined_success,
                    "content": combined_content,
                    "error": combined_error.strip("; "),
                    "tokens": combined_tokens,
                }
            
            status = "✓" if combined_success else "✗"
            print(f"{status} ({combined_tokens} tokens)")
            time.sleep(1.5)  # 避免速率限制
        
        # 分析结果
        analysis = analyze_chapter_result(ch, deepseek_result, glm_result)
        chapter_results.append(analysis)
        
        if analysis["issues"]:
            print(f"    📊 发现问题: {len(analysis['issues'])} 条")
        
        # 章节间延迟
        if idx < len(chapters) - 1:
            time.sleep(2)
    
    # 4. 生成报告
    print(f"\n📝 生成报告...")
    total_stats = compute_total_stats(chapter_results)
    
    report_dir = ensure_report_dir()
    date_str = datetime.now().strftime("%Y-%m-%d")
    safe_name = spec_info.get("spec_no", Path(filepath).stem)
    safe_name = safe_name.replace("/", "-").replace("\\", "-")[:50]
    output_base = report_dir / f"{date_str}_{safe_name}_质控报告"
    
    # Markdown 报告
    md_path = generate_markdown_report(
        spec_info, filepath, chapter_results, total_stats, output_base
    )
    print(f"  ✅ Markdown: {md_path}")
    
    # Excel 报告
    xlsx_path = generate_excel_report(
        spec_info, filepath, chapter_results, total_stats, output_base
    )
    if xlsx_path:
        print(f"  ✅ Excel: {xlsx_path}")
    
    # 5. 打印摘要
    print(f"\n{'='*60}")
    print(f"📊 质控完成: {spec_name}")
    print(f"{'='*60}")
    print(f"  章节数:    {total_stats['total_chapters']}")
    print(f"  总字符:    {total_stats['total_chars']:,}")
    print(f"  问题总数:  {total_stats['total_issues']}")
    print(f"  🔴 错误:   {total_stats['errors']}")
    print(f"  🟡 疑似:   {total_stats['warnings']}")
    print(f"  📋 缺失:   {total_stats['missing']}")
    print(f"  Token:     DS={total_stats['ds_tokens']:,}, GLM={total_stats['glm_tokens']:,}")
    
    return total_stats


def main():
    parser = argparse.ArgumentParser(description="规范质控 — AI 交叉验证")
    parser.add_argument("-f", "--file", help="文件名关键词（模糊匹配）")
    parser.add_argument("-m", "--model", default="both",
                        choices=["deepseek", "glm", "both"],
                        help="使用的模型 (默认: both)")
    parser.add_argument("--chapters", help="指定章节，逗号分隔，如 '1,2,3,6'")
    parser.add_argument("--dry-run", action="store_true", help="仅检测章节，不调用 API")
    parser.add_argument("--all", action="store_true", help="处理所有 MD 文件")
    args = parser.parse_args()
    
    # 确定模型
    if args.model == "both":
        models = ["deepseek", "glm"]
    else:
        models = [args.model]
    
    # 章节过滤
    chapter_filter = None
    if args.chapters:
        chapter_filter = [c.strip() for c in args.chapters.split(",")]
    
    # 查找文件
    target_files = []
    if args.all:
        target_files = sorted(AI_KB_DIR.glob("*.md"))
        # 排除索引文件
        target_files = [f for f in target_files if "📚" not in f.name and "canvas" not in f.name.lower()]
    elif args.file:
        keyword = args.file.lower()
        for f in sorted(AI_KB_DIR.glob("*.md")):
            if keyword in f.name.lower() and "📚" not in f.name:
                target_files.append(f)
        if not target_files:
            # 模糊搜索（在文件名和文件内容中搜索）
            for f in sorted(AI_KB_DIR.glob("*.md")):
                if "📚" in f.name:
                    continue
                with open(f, "r", encoding="utf-8", errors="ignore") as fh:
                    head = fh.read(200)
                if keyword in head.lower():
                    target_files.append(f)
    else:
        # 默认：找 GB50017（钢规）
        for f in sorted(AI_KB_DIR.glob("*钢规*正文*.md")):
            target_files.append(f)
        if not target_files:
            target_files = sorted([f for f in AI_KB_DIR.glob("*.md") if "📚" not in f.name and "canvas" not in f.name.lower()])[:1]
    
    if not target_files:
        print("❌ 没有找到匹配的文件")
        print(f"知识库路径: {AI_KB_DIR}")
        if AI_KB_DIR.exists():
            for f in sorted(AI_KB_DIR.glob("*.md")):
                if "📚" not in f.name:
                    print(f"  {f.name[:80]}")
        sys.exit(1)
    
    print(f"找到 {len(target_files)} 个文件待质控")
    
    # 逐文件运行
    all_stats = []
    for f in target_files:
        stats = run_qc(str(f), models=models, chapter_filter=chapter_filter, dry_run=args.dry_run)
        all_stats.append(stats)
    
    # 汇总
    if len(all_stats) > 1:
        print(f"\n{'='*60}")
        print(f"📊 全量汇总")
        print(f"{'='*60}")
        total_chapters = sum(s.get("total_chapters", 0) for s in all_stats)
        total_issues = sum(s.get("total_issues", 0) for s in all_stats)
        print(f"  文件数: {len(all_stats)}")
        print(f"  总章节: {total_chapters}")
        print(f"  总问题: {total_issues}")


if __name__ == "__main__":
    main()
