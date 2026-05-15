"""
章节检测器 — 从规范 MD 文件中解析章节目录，定位每章的内容范围。

输入：MD 文件路径
输出：[{chapter_no, chapter_name, start_line, end_line, content}]
"""

import re
import sys
from pathlib import Path
from typing import Optional

# 导入共享配置
_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED))
from config import AI_KB_DIR


def read_md_file(filepath: str) -> tuple[str, list[str]]:
    """读取 MD 文件，返回 (全部内容, 按行列表)"""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()
    lines = content.split("\n")
    return content, lines


def extract_yaml_frontmatter(lines: list[str]) -> dict:
    """提取 YAML 前置元数据"""
    if not lines or lines[0].strip() != "---":
        return {}
    end_idx = None
    for i in range(1, min(len(lines), 20)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}
    meta = {}
    for line in lines[1:end_idx]:
        if ":" in line:
            key, _, val = line.partition(":")
            meta[key.strip()] = val.strip()
    return meta


def get_spec_info(lines: list[str]) -> dict:
    """识别规范编号和名称"""
    meta = extract_yaml_frontmatter(lines)
    spec_code = meta.get("spec_code", "")
    # 从标题行提取
    title = ""
    for line in lines[:20]:
        line_stripped = line.strip()
        if line_stripped.startswith("# ") and not line_stripped.startswith("## "):
            title = line_stripped[2:].strip()
            break
    # 尝试从内容中提取 GB/JGJ/CJJ 编号
    spec_no = ""
    for line in lines[:50]:
        m = re.search(r"(GB\s*\d+[.\-]*\d*|JGJ\s*\d+[.\-]*\d*|CJJ\s*\d+[.\-]*\d*|DGTJ\s*\d+[.\-]*\d*)", line)
        if m:
            spec_no = re.sub(r"\s+", " ", m.group(1)).strip()
            break
    return {"spec_code": spec_code, "spec_no": spec_no, "title": title}


def find_page_markers(lines: list[str]) -> dict[int, int]:
    """
    查找所有 ## 第 N 页 标记
    返回 {页码: 行号}
    """
    markers = {}
    for i, line in enumerate(lines):
        m = re.match(r"^##\s*第\s*(\d+)\s*页", line)
        if m:
            page_num = int(m.group(1))
            markers[page_num] = i
    return markers


def find_toc_range(lines: list[str]) -> Optional[tuple[int, int]]:
    """
    找到目录页码范围。
    策略：找到所有包含 dot-leader (连续4+个点号) 的行，
    以它们的起始和结束行为目录范围。
    返回 (start_line, end_line) 或 None
    """
    dot_leader_lines = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        # 目录特征：数字或附录开头 + 内容 + 多个点号 + 页码
        if re.search(r"\.{4,}\s*\d+\s*$", stripped) and len(stripped) > 10:
            # 确认前面有数字编号
            if re.match(r"^(\d{1,2}(\.\d+)?\s+|附录\s*[A-Z])", stripped):
                dot_leader_lines.append(i)
    
    if not dot_leader_lines:
        return None
    
    # 向前扩展到目录标题
    toc_start = max(0, dot_leader_lines[0] - 3)
    # 向后扩展到最后一个dot-leader行
    toc_end = dot_leader_lines[-1]
    
    return (toc_start, toc_end)


def parse_toc_chapters(lines: list[str], toc_range: tuple[int, int]) -> list[dict]:
    """
    从目录行中提取主章节列表（过滤子章节和附录）
    目录格式示例：
      "1 总则 ................................................................... 1"
      "2.1 术语 .................................................................. 2"
      "附录A 计算参数 ......................................................... 200"
    返回 [{chapter_no, chapter_name, print_page}] — 仅主章节
    """
    start, end = toc_range
    all_entries = []
    
    for i in range(start, min(end + 1, len(lines))):
        line = lines[i].strip()
        if not line or len(line) < 8:
            continue
        
        # 匹配：数字编号 + 章节名 + 多个点号 + 页码
        # 支持 "1 总则" 和 "2.1 术语" 两种格式
        m = re.match(
            r"^(\d{1,2}(?:\.\d+)?)\s+(\S.+?)\s*\.{4,}\s*(\d{1,3})\s*$",
            line
        )
        if not m:
            # 附录格式
            m = re.match(
                r"^(附录\s*[A-Za-z])\s+(\S.+?)\s*\.{4,}\s*(\d{1,3})\s*$",
                line
            )
        if not m:
            continue
        
        entry_no = m.group(1).strip()
        entry_name = m.group(2).strip()
        entry_name = re.sub(r"\s+", " ", entry_name)
        
        try:
            print_page = int(m.group(3))
        except ValueError:
            continue
        
        if print_page < 0 or print_page > 500:
            continue
        
        all_entries.append({
            "chapter_no": entry_no,
            "chapter_name": entry_name,
            "print_page": print_page
        })
    
    # 过滤：只保留主章节（编号不含小数点）和附录
    chapters = []
    seen_nos = set()
    for entry in all_entries:
        no = entry["chapter_no"]
        if "." in no:
            continue  # 跳过子章节
        if no in seen_nos:
            continue  # 去重
        seen_nos.add(no)
        chapters.append(entry)
    
    return chapters


def map_print_to_md_page(print_page: int, page_markers: dict[int, int], offset: int) -> int:
    """将印刷页码映射到 MD 页码"""
    md_page = print_page + offset
    # 如果映射后的 MD 页码不存在标记，找最近的
    if md_page not in page_markers:
        # 找 <= md_page 的最大页码
        valid = [p for p in page_markers.keys() if p <= md_page]
        if valid:
            md_page = max(valid)
    return md_page


def calibrate_offset(lines: list[str], page_markers: dict[int, int], toc_chapters: list[dict]) -> int:
    """
    校准印刷页码 → MD 页码的偏移量
    
    策略：用目录中第一个主章节的印刷页码，找到它在 MD 中的实际位置
    偏移量 = MD页码 - 印刷页码
    """
    if not toc_chapters or not page_markers:
        return 0
    
    # 取第一个主章节（通常是"1 总则"）
    first_ch = toc_chapters[0]
    target_print = first_ch["print_page"]  # 如 1
    
    # 在正文中搜索该章节的条款编号（如 "1.0.1"、"1.1.1"）来确定内容位置
    chapter_no = first_ch["chapter_no"]
    if chapter_no.isdigit():
        pattern = re.compile(rf"^{chapter_no}\.\d+\.\d+\s")
    else:
        # 附录
        pattern = re.compile(rf"^{chapter_no}\s")
    
    for i, line in enumerate(lines):
        if pattern.match(line.strip()):
            # 找到该章节的第一个条款，确定它所在的 MD 页码
            for md_page in sorted(page_markers.keys(), reverse=True):
                if page_markers[md_page] <= i:
                    offset = md_page - target_print
                    return offset
    
    # 回退：默认值（常见于 GB 标准）
    return 14


def detect_chapters(filepath: str) -> list[dict]:
    """
    主入口：检测 MD 文件中所有章节及其内容范围
    
    返回 [{chapter_no, chapter_name, start_line, end_line, char_count, content}]
    """
    content, lines = read_md_file(filepath)
    spec_info = get_spec_info(lines)
    page_markers = find_page_markers(lines)
    
    if not page_markers:
        return []
    
    # 找目录段
    toc_range = find_toc_range(lines)
    if toc_range is None:
        # 回退：直接按常见章名关键词搜索
        return _fallback_chapter_detection(lines, page_markers, spec_info)
    
    # 解析目录
    toc_chapters = parse_toc_chapters(lines, toc_range)
    if not toc_chapters or len(toc_chapters) < 2:
        return _fallback_chapter_detection(lines, page_markers, spec_info)
    
    # 校准偏移量
    offset = calibrate_offset(lines, page_markers, toc_chapters)
    
    # 构建章节列表
    chapters = []
    sorted_pages = sorted(page_markers.keys())
    max_page = max(sorted_pages) if sorted_pages else 0
    
    for idx, toc_ch in enumerate(toc_chapters):
        md_start_page = map_print_to_md_page(toc_ch["print_page"], page_markers, offset)
        # 下一章的印刷页码（或文件末尾）
        if idx + 1 < len(toc_chapters):
            next_print_page = toc_chapters[idx + 1]["print_page"]
            md_end_page = map_print_to_md_page(next_print_page, page_markers, offset) - 1
        else:
            md_end_page = max_page
        
        # 确保合理范围
        md_start_page = max(1, md_start_page)
        md_end_page = max(md_start_page, min(md_end_page, max_page))
        
        # 提取行范围
        start_line = page_markers.get(md_start_page, 0)
        # end_page + 1 的下一个页码标记（或文件末尾）
        end_page_next = md_end_page + 1
        end_line = page_markers.get(end_page_next, len(lines))
        
        # 提取内容
        chapter_lines = lines[start_line:end_line]
        chapter_text = "\n".join(chapter_lines)
        
        chapters.append({
            "chapter_no": toc_ch["chapter_no"],
            "chapter_name": toc_ch["chapter_name"],
            "print_page_start": toc_ch["print_page"],
            "md_page_start": md_start_page,
            "md_page_end": md_end_page,
            "start_line": start_line,
            "end_line": end_line,
            "char_count": len(chapter_text),
            "content": chapter_text,
        })
    
    return chapters


def _fallback_chapter_detection(lines: list[str], page_markers: dict[int, int], spec_info: dict) -> list[dict]:
    """
    回退方案：通过常见章名关键词搜索定位章节
    """
    # 常见章名模式
    chapter_patterns = [
        r"^(\d{1,2})\s*[\.、\s]\s*(总\s*则|术语|符号|基本|材料|荷载|结构分析|稳定性|受弯|轴心|拉弯|压弯|剪力墙|塑性|弯矩|连\s*接|节\s*点|钢管|组合梁|钢管混凝土|疲劳|抗震|防护|构造|地基|基础|混凝土|预应力|钢结构|木结构|砌体)",
    ]
    
    chapters = []
    chapter_starts = []
    
    for i, line in enumerate(lines):
        for pat in chapter_patterns:
            if re.search(pat, line.strip()):
                chapter_starts.append((i, line.strip()[:60]))
                break
    
    if len(chapter_starts) < 2:
        return []
    
    # 构建粗略的章节列表
    for idx, (start_i, title) in enumerate(chapter_starts):
        end_i = chapter_starts[idx + 1][0] if idx + 1 < len(chapter_starts) else len(lines)
        content = "\n".join(lines[start_i:end_i])
        
        chapters.append({
            "chapter_no": f"auto-{idx+1}",
            "chapter_name": title,
            "print_page_start": idx + 1,
            "md_page_start": idx + 1,
            "md_page_end": idx + 1,
            "start_line": start_i,
            "end_line": end_i,
            "char_count": len(content),
            "content": content,
        })
    
    return chapters


def get_spec_name_from_file(filepath: str) -> str:
    """从文件路径提取规范名称（用于报告标题）"""
    name = Path(filepath).stem
    # 截断到合理长度
    if len(name) > 50:
        name = name[:50]
    return name


# ============================================================
# 命令行测试
# ============================================================
if __name__ == "__main__":
    import json
    
    # 测试 GB50017
    test_file = str(AI_KB_DIR / "《钢规》（正文）（建工出版社）20180 《钢规》（正文）（建工出版社）20180307.md")
    
    if not Path(test_file).exists():
        # 模糊搜索
        for f in AI_KB_DIR.glob("*钢规*正文*.md"):
            test_file = str(f)
            break
    
    if Path(test_file).exists():
        chapters = detect_chapters(test_file)
        print(f"文件: {Path(test_file).name}")
        print(f"检测到 {len(chapters)} 个章节:")
        for ch in chapters:
            print(f"  第{ch['chapter_no']}章 {ch['chapter_name']} (印刷p{ch['print_page_start']} → MD p{ch['md_page_start']}-{ch['md_page_end']}, {ch['char_count']}字)")
    else:
        print(f"找不到测试文件: {test_file}")
        print(f"AI_KB_DIR = {AI_KB_DIR}")
        # 列出目录内容
        if AI_KB_DIR.exists():
            for f in sorted(AI_KB_DIR.glob("*.md")):
                print(f"  {f.name[:80]}")
