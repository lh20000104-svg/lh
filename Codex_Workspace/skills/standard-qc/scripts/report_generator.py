"""
报告生成器 — 生成规范质控的 Markdown 和 Excel 报告
"""

import json
import re
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

# 导入共享配置
_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED))
from config import TEMP_DIR


def ensure_report_dir() -> Path:
    """确保报告输出目录存在"""
    report_dir = TEMP_DIR / "qc_reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    return report_dir


def analyze_chapter_result(
    ch: dict,
    deepseek_result: dict,
    glm_result: dict,
) -> dict:
    """
    分析单个章节的质控结果，提取问题
    
    返回 {
        "chapter_no": str,
        "chapter_name": str,
        "char_count": int,
        "issues": [{type, severity, description, source, detail}],
        "deepseek_summary": str,
        "glm_summary": str,
        "deepseek_tokens": int,
        "glm_tokens": int,
    }
    """
    issues = []
    
    # 提取 DeepSeek 问题
    if deepseek_result.get("success"):
        ds_content = deepseek_result["content"]
        issues.extend(_extract_issues(ds_content, "DeepSeek"))
    
    # 提取 GLM 问题
    if glm_result.get("success"):
        glm_content = glm_result["content"]
        issues.extend(_extract_issues(glm_content, "GLM"))
    
    # 汇总摘要
    ds_ok = deepseek_result.get("success", False)
    glm_ok = glm_result.get("success", False)
    
    return {
        "chapter_no": ch.get("chapter_no", ""),
        "chapter_name": ch.get("chapter_name", ""),
        "char_count": ch.get("char_count", 0),
        "issues": issues,
        "deepseek_summary": _truncate(deepseek_result.get("content", ""), 200) if ds_ok else "API 调用失败",
        "glm_summary": _truncate(glm_result.get("content", ""), 200) if glm_ok else "API 调用失败",
        "deepseek_tokens": deepseek_result.get("tokens", 0) if ds_ok else 0,
        "glm_tokens": glm_result.get("tokens", 0) if glm_ok else 0,
        "api_errors": bool(deepseek_result.get("error") or glm_result.get("error")),
    }


def _extract_issues(content: str, source: str) -> list[dict]:
    """从 LLM 回答中提取问题条目"""
    issues = []
    
    # 跳过标签：这些是 emoji 后面的标题行，不是实质内容
    skip_labels = {"明确错误", "疑似问题", "应补充内容", "确认正确的部分",
                    "确认正确", "错误", "问题", "补充"}
    
    # 提取 ❌ 明确错误
    for m in re.finditer(r"❌\s*(.+?)(?=\n[⚠️✅📋❌]|\n\n|\Z)", content, re.DOTALL):
        text = m.group(1).strip()
        if text and len(text) > 6 and text not in skip_labels:
            issues.append({
                "type": "明确错误",
                "severity": "高",
                "description": _truncate(text, 200),
                "source": source,
                "detail": text,
            })
    
    # 提取 ⚠️ 疑似问题
    for m in re.finditer(r"⚠️\s*(.+?)(?=\n[⚠️✅📋❌]|\n\n|\Z)", content, re.DOTALL):
        text = m.group(1).strip()
        if text and len(text) > 6 and text not in skip_labels:
            issues.append({
                "type": "疑似问题",
                "severity": "中",
                "description": _truncate(text, 200),
                "source": source,
                "detail": text,
            })
    
    # 提取 📋 应补充内容
    for m in re.finditer(r"📋\s*(.+?)(?=\n[⚠️✅📋❌]|\n\n|\Z)", content, re.DOTALL):
        text = m.group(1).strip()
        if text and len(text) > 6 and text not in skip_labels:
            issues.append({
                "type": "缺失内容",
                "severity": "中",
                "description": _truncate(text, 200),
                "source": source,
                "detail": text,
            })
    
    return issues


def _truncate(text: str, max_len: int) -> str:
    """截断文本"""
    if len(text) <= max_len:
        return text
    return text[:max_len] + "..."


def generate_markdown_report(
    spec_info: dict,
    filepath: str,
    chapter_results: list[dict],
    total_stats: dict,
    output_path: Path,
) -> Path:
    """生成 Markdown 纠错报告"""
    
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    spec_name = spec_info.get("title", Path(filepath).stem)
    spec_no = spec_info.get("spec_no", "未知编号")
    
    lines = []
    lines.append(f"# 规范质控报告")
    lines.append(f"")
    lines.append(f"**规范**：{spec_no} 《{spec_name}》")
    lines.append(f"**源文件**：{Path(filepath).name}")
    lines.append(f"**质控时间**：{now}")
    lines.append(f"**质控模型**：DeepSeek V4 Pro + GLM-5.1")
    lines.append(f"")
    
    # 总体统计
    lines.append(f"## 总体摘要")
    lines.append(f"")
    lines.append(f"| 统计项 | 数值 |")
    lines.append(f"|--------|------|")
    lines.append(f"| 分析章节数 | {total_stats.get('total_chapters', 0)} |")
    lines.append(f"| 总字符数 | {total_stats.get('total_chars', 0):,} |")
    lines.append(f"| 发现问题总数 | {total_stats.get('total_issues', 0)} |")
    lines.append(f"| 明确错误 | {total_stats.get('errors', 0)} |")
    lines.append(f"| 疑似问题 | {total_stats.get('warnings', 0)} |")
    lines.append(f"| 缺失内容项 | {total_stats.get('missing', 0)} |")
    lines.append(f"| DeepSeek 总 token | {total_stats.get('ds_tokens', 0):,} |")
    lines.append(f"| GLM 总 token | {total_stats.get('glm_tokens', 0):,} |")
    lines.append(f"")
    
    # 逐章详情
    lines.append(f"## 逐章质控结果")
    lines.append(f"")
    
    for i, cr in enumerate(chapter_results):
        ch_no = cr["chapter_no"]
        ch_name = cr["chapter_name"]
        issues = cr["issues"]
        
        lines.append(f"### {i+1}. 第{ch_no}章 {ch_name}")
        lines.append(f"")
        lines.append(f"- 字符数：{cr['char_count']:,}")
        lines.append(f"- API 状态：{'⚠️ 有错误' if cr.get('api_errors') else '✅ 正常'}")
        lines.append(f"")
        
        if issues:
            lines.append(f"#### 发现问题 ({len(issues)} 条)")
            lines.append(f"")
            for j, issue in enumerate(issues, 1):
                sev_emoji = "🔴" if issue["severity"] == "高" else "🟡"
                lines.append(f"{j}. {sev_emoji} [{issue['type']}] ({issue['source']})")
                lines.append(f"   {issue['description']}")
                lines.append(f"")
        else:
            lines.append(f"✅ 未发现明显问题")
            lines.append(f"")
        
        # 模型摘要
        if cr["deepseek_summary"] and cr["deepseek_summary"] != "API 调用失败":
            lines.append(f"**DeepSeek 摘要**：{cr['deepseek_summary']}")
        if cr["glm_summary"] and cr["glm_summary"] != "API 调用失败":
            lines.append(f"**GLM 摘要**：{cr['glm_summary']}")
        lines.append(f"")
        lines.append(f"---")
        lines.append(f"")
    
    # 写入文件
    md_path = output_path.with_suffix(".md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    
    return md_path


def generate_excel_report(
    spec_info: dict,
    filepath: str,
    chapter_results: list[dict],
    total_stats: dict,
    output_path: Path,
) -> Path:
    """生成 Excel 纠错详情表"""
    
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    except ImportError:
        print("⚠️ openpyxl 未安装，跳过 Excel 报告生成")
        return None
    
    wb = openpyxl.Workbook()
    
    # Sheet 1: 总体摘要
    ws_summary = wb.active
    ws_summary.title = "总体摘要"
    
    spec_no = spec_info.get("spec_no", "未知")
    spec_name = spec_info.get("title", Path(filepath).stem)
    
    summary_data = [
        ["规范编号", spec_no],
        ["规范名称", spec_name],
        ["源文件", Path(filepath).name],
        ["质控时间", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["质控模型", "DeepSeek V4 Pro + GLM-5.1"],
        ["", ""],
        ["分析章节数", total_stats.get("total_chapters", 0)],
        ["总字符数", total_stats.get("total_chars", 0)],
        ["发现问题总数", total_stats.get("total_issues", 0)],
        ["明确错误", total_stats.get("errors", 0)],
        ["疑似问题", total_stats.get("warnings", 0)],
        ["缺失内容项", total_stats.get("missing", 0)],
        ["DeepSeek Token", total_stats.get("ds_tokens", 0)],
        ["GLM Token", total_stats.get("glm_tokens", 0)],
    ]
    
    for row in summary_data:
        ws_summary.append(row)
    
    # Sheet 2: 逐章详情
    ws_detail = wb.create_sheet("逐章详情")
    
    headers = ["章节", "章节名", "字符数", "问题类型", "严重度", "问题描述", "来源模型", "详细信息"]
    ws_detail.append(headers)
    
    # 表头样式
    header_font = Font(bold=True, size=11)
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font_white = Font(bold=True, size=11, color="FFFFFF")
    
    for col_idx, header in enumerate(headers, 1):
        cell = ws_detail.cell(row=1, column=col_idx)
        cell.font = header_font_white
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    
    # 问题行样式
    error_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
    warning_fill = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
    
    row_idx = 2
    for cr in chapter_results:
        issues = cr["issues"]
        if issues:
            for issue in issues:
                ws_detail.append([
                    cr["chapter_no"],
                    cr["chapter_name"],
                    cr["char_count"],
                    issue["type"],
                    issue["severity"],
                    issue["description"],
                    issue["source"],
                    issue.get("detail", ""),
                ])
                # 着色
                fill = error_fill if issue["severity"] == "高" else warning_fill
                for c in range(1, 9):
                    ws_detail.cell(row=row_idx, column=c).fill = fill
                row_idx += 1
        else:
            ws_detail.append([
                cr["chapter_no"],
                cr["chapter_name"],
                cr["char_count"],
                "无问题",
                "-",
                "✅ 未发现明显问题",
                "-",
                "",
            ])
            row_idx += 1
    
    # 调整列宽
    ws_detail.column_dimensions["A"].width = 8
    ws_detail.column_dimensions["B"].width = 25
    ws_detail.column_dimensions["C"].width = 10
    ws_detail.column_dimensions["D"].width = 12
    ws_detail.column_dimensions["E"].width = 8
    ws_detail.column_dimensions["F"].width = 50
    ws_detail.column_dimensions["G"].width = 12
    ws_detail.column_dimensions["H"].width = 60
    
    xlsx_path = output_path.with_suffix(".xlsx")
    wb.save(xlsx_path)
    
    return xlsx_path


def compute_total_stats(chapter_results: list[dict]) -> dict:
    """计算总体统计"""
    total_chars = 0
    total_issues = 0
    errors = 0
    warnings = 0
    missing = 0
    ds_tokens = 0
    glm_tokens = 0
    
    for cr in chapter_results:
        total_chars += cr.get("char_count", 0)
        total_issues += len(cr.get("issues", []))
        ds_tokens += cr.get("deepseek_tokens", 0)
        glm_tokens += cr.get("glm_tokens", 0)
        
        for issue in cr.get("issues", []):
            if issue["type"] == "明确错误":
                errors += 1
            elif issue["type"] == "疑似问题":
                warnings += 1
            elif issue["type"] == "缺失内容":
                missing += 1
    
    return {
        "total_chapters": len(chapter_results),
        "total_chars": total_chars,
        "total_issues": total_issues,
        "errors": errors,
        "warnings": warnings,
        "missing": missing,
        "ds_tokens": ds_tokens,
        "glm_tokens": glm_tokens,
    }
