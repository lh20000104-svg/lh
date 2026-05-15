"""
standard-scraper 公共工具模块

提供规范编号解析、版本比对、状态过滤、文件名格式化等底层功能。
"""

import re
import os
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Tuple

# 加载共享路径配置
_SHARED_DIR = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED_DIR))
from config import INBOX_DIR


# ─── 规范编号正则模式 ───────────────────────────────────────────────

# 支持的标准体系前缀
STANDARD_PREFIXES = [
    "GB/T", "GBZ", "GB",        # 国家标准
    "JGJ",                        # 建筑工程行业标准
    "CJJ",                        # 城镇建设行业标准
    "JG/T",                       # 建筑工程产品标准
    "CECS",                       # 工程建设标准化协会标准
    "DL/T", "DL",                # 电力行业标准
    "SL",                         # 水利行业标准
    "JTJ", "JTG", "JTS",         # 交通行业标准
    "TB",                         # 铁道行业标准
    "YS",                         # 有色冶金行业标准
    "SH",                         # 石油化工行业标准
    "SY",                         # 石油天然气行业标准
    "HG",                         # 化工行业标准
    "NB",                         # 能源行业标准
    "YB",                         # 黑色冶金行业标准
]

# 规范编号全模式（带名称）
# 匹配 "标准编号[可选名称]" 格式，名称可以为空
STANDARD_PATTERN_WITH_NAME = re.compile(
    r"((?:GB(?:\/T|Z)?|JGJ|CJJ|JG(?:\/T)?|CECS|DL(?:\/T)?|SL|JT[JGS]|TB|YS|SH|SY|HG|NB|YB)"
    r"\s*\d+\.?\d*(?:-\d{4})?(?:\s*\(\d{4}[^\)]*\))?)"
    r"(?:[\s_\-—–]+([^\d].+?))?(?:\.pdf|$)",
    re.IGNORECASE
)

# 仅规范编号的模式
STANDARD_ID_PATTERN = re.compile(
    r"((?:GB(?:\/T|Z)?|JGJ|CJJ|JG(?:\/T)?|CECS|DL(?:\/T)?|SL|JT[JGS]|TB|YS|SH|SY|HG|NB|YB)"
    r"\s*\d+\.?\d*(?:-\d{4})?(?:\s*\(\d{4}.*?\))?)",
    re.IGNORECASE
)

# 年份提取（限制合理范围 1980-2100，且必须以 - 或 ( 或空格开头、- 结尾优先）
YEAR_PATTERN = re.compile(r"(?:[-(\s])(\d{4})(?:\)|年版|版)?(?:\s|$|\.pdf|\.)", re.IGNORECASE)

# 用于从标准编号中精确提取版本年份（编号中的 -年份 模式）
VERSION_YEAR_PATTERN = re.compile(r"-(\d{4})\b")

# 废止关键词
ABOLISHED_KEYWORDS = [
    "废止", "作废", "已废止", "已作废", "abolished", "superseded", "obsolete",
    "replaced", "withdrawn", "取消", "不再使用", "失效",
]

# 现行关键词
ACTIVE_KEYWORDS = [
    "现行", "active", "current", "有效", "实施", "in force", "valid",
    "生效", "执行中",
]


# ─── 解析函数 ─────────────────────────────────────────────────────

def parse_standard_query(query: str) -> Dict[str, Optional[str]]:
    """
    从用户输入的查询字符串中解析出标准编号和规范名称。

    返回:
        dict with keys: standard_id, standard_name, year, prefix, number
        解析失败时相应字段为 None
    """
    result = {
        "standard_id": None,
        "standard_name": None,
        "year": None,
        "prefix": None,
        "base_number": None,
        "raw_query": query,
    }

    # 尝试完整匹配（带名称）
    match = STANDARD_PATTERN_WITH_NAME.search(query)
    if match:
        raw_id = match.group(1).strip()
        name = match.group(2).strip() if match.lastindex >= 2 else None
        result["standard_id"] = normalize_standard_id(raw_id)
        result["standard_name"] = clean_standard_name(name) if name else None
    else:
        # 仅匹配编号
        match = STANDARD_ID_PATTERN.search(query)
        if match:
            raw_id = match.group(1).strip()
            result["standard_id"] = normalize_standard_id(raw_id)

    # 提取前缀和基础编号
    if result["standard_id"]:
        prefix_match = re.match(
            r"(GB/T|GBZ|GB|JGJ|CJJ|JG/T|CECS|DL/T|DL|SL|JTJ|JTG|JTS|TB|YS|SH|SY|HG|NB|YB)",
            result["standard_id"], re.IGNORECASE
        )
        if prefix_match:
            result["prefix"] = prefix_match.group(1).upper()
            rest = result["standard_id"][len(prefix_match.group(1)):]
            num_match = re.search(r"(\d+\.?\d*)", rest)
            if num_match:
                result["base_number"] = num_match.group(1)

    # 提取年份（优先 -年份 模式，验证合理范围）
    if result["standard_id"]:
        result["year"] = extract_year_from_id(result["standard_id"])

    # 如果名称中还包含年份信息而 standard_id 没有年份
    if result["standard_name"] and not result["year"]:
        result["year"] = extract_year_from_id(result["standard_name"])

    return result


def normalize_standard_id(raw_id: str) -> str:
    """规范化标准编号，删除多余空格，统一大小写和分隔符。"""
    # 去除首尾空白
    id_str = raw_id.strip()
    # 统一为半角空格（中文空格等）
    id_str = re.sub(r"\s+", " ", id_str)
    # 前缀统一大写
    for prefix in ["gb/t", "gbz", "gb", "dl/t", "jg/t"]:
        if id_str.lower().startswith(prefix):
            id_str = prefix.upper() + id_str[len(prefix):]
            break
    # 去除可能导致问题的特殊字符（保留数字、字母、点、横线、斜杠、括号、空格、冒号）
    id_str = re.sub(r"[^\w\.\-\/\s\(\)\:]", "", id_str)
    return id_str.strip()


def clean_standard_name(raw_name: str) -> str:
    """清理规范名称，去除常见的噪音文本。"""
    name = raw_name.strip()
    # 去除文件扩展名（带点或不带点）
    name = re.sub(r"\.?(pdf|doc|docx|txt|html?)$", "", name, flags=re.IGNORECASE)
    # 去除常见噪音
    name = re.sub(r"^(电子版|高清版|扫描版|无水印|带书签|完整版|最新版|正式版|PDF)\s*", "", name)
    name = re.sub(r"\s*(电子版|高清版|扫描版|无水印|带书签|完整版|最新版|正式版|PDF)$", "", name)
    # 去除多余空格
    name = re.sub(r"\s+", "", name)
    # 截断过长名称
    if len(name) > 80:
        name = name[:77] + "..."
    return name or None


def extract_year_from_id(standard_id: str) -> Optional[str]:
    """从标准编号中提取版本年份（优先匹配 -年份 模式，再过滤合理范围）。"""
    # 1. 优先用 VERSION_YEAR_PATTERN 匹配 -YYYY
    v_match = VERSION_YEAR_PATTERN.search(standard_id)
    if v_match:
        year_str = v_match.group(1)
        if _is_valid_year(year_str):
            return year_str

    # 2. 回退到 YEAR_PATTERN，但只取合理范围（1980-2099）
    years = YEAR_PATTERN.findall(standard_id)
    valid_years = [y for y in years if _is_valid_year(y)]
    if valid_years:
        return max(valid_years, key=int)

    return None


def _is_valid_year(year_str: str) -> bool:
    """检查是否在合理的规范版本年份范围内。"""
    try:
        y = int(year_str)
        return 1980 <= y <= 2099
    except ValueError:
        return False


# ─── 版本比对 ─────────────────────────────────────────────────────

def compare_versions(v1: str, v2: str) -> int:
    """
    比较两个标准编号的版本新旧。

    返回:
        >0: v1 比 v2 新
        <0: v1 比 v2 旧
        =0: 版本相同
    """
    y1 = extract_year_from_id(v1)
    y2 = extract_year_from_id(v2)

    # 比较版本年份
    if y1 and y2:
        y1_int, y2_int = int(y1), int(y2)
        if y1_int != y2_int:
            return y1_int - y2_int

    # 同年比较：有修订标注的 > 无修订标注的
    has_revision1 = bool(re.search(r"\(\d{4}", v1))
    has_revision2 = bool(re.search(r"\(\d{4}", v2))

    if has_revision1 and not has_revision2:
        return 1
    if has_revision2 and not has_revision1:
        return -1

    return 0


def find_latest_version(versions: List[str]) -> Optional[str]:
    """从版本列表中找出最新版本。"""
    if not versions:
        return None
    latest = versions[0]
    for v in versions[1:]:
        if compare_versions(v, latest) > 0:
            latest = v
    return latest


# ─── 状态过滤 ─────────────────────────────────────────────────────

def is_abolished(text: str) -> bool:
    """
    检测文本中是否包含废止标记。
    对中文规范文档标题和描述有效。
    """
    text_lower = text.lower()
    for keyword in ABOLISHED_KEYWORDS:
        if keyword in text_lower:
            return True
    return False


def is_active(text: str) -> bool:
    """检测文本中是否包含现行/有效标记。"""
    text_lower = text.lower()
    for keyword in ACTIVE_KEYWORDS:
        if keyword in text_lower:
            return True
    return False


def determine_status(text: str) -> str:
    """
    从文本中判定规范状态。

    返回: "现行" | "废止" | "未知"
    """
    if is_abolished(text):
        return "废止"
    if is_active(text):
        return "现行"
    return "未知"


def filter_active_candidates(candidates: List[Dict]) -> List[Dict]:
    """
    过滤候选结果，排除已废止的。

    每个候选字典需包含:
        - standard_id: str
        - title (可选): str  用于状态检测的文本
        - status (可选): str  预判状态
        - url: str
    """
    active = []
    for c in candidates:
        status = c.get("status", "")
        if not status:
            # 从 title 中推断
            text_to_check = c.get("title", "") + " " + c.get("standard_id", "")
            status = determine_status(text_to_check)

        if status == "现行" or status == "未知":
            # "未知"也保留，交给人工判断
            c["detected_status"] = status
            active.append(c)

    return active


# ─── 文件名格式化 ─────────────────────────────────────────────────

def format_filename(
    standard_id: str,
    standard_name: Optional[str] = None,
    status: str = "现行",
    extension: str = "pdf"
) -> str:
    """
    生成归档用的标准化文件名。

    格式: [状态]标准号_名称.pdf
    示例: [现行]GB_50010-2010_混凝土结构设计规范.pdf

    规则:
    - 不允许的 Windows 文件名字符会被替换或删除
    - 名称过长时截断保留核心部分
    """
    status_str = status if status else "未知"
    # 标准号中的斜杠替换为下划线
    safe_id = standard_id.replace("/", "_").replace("\\", "_").replace(" ", "_")

    if standard_name:
        # 清理名称中的非法字符
        illegal_chars = r'[<>:"/\\|?*]'
        safe_name = re.sub(illegal_chars, "", standard_name)
        safe_name = safe_name.replace(" ", "")
        # 截断名称避免过长
        if len(safe_name) > 60:
            safe_name = safe_name[:60]
        filename = f"[{status_str}]{safe_id}_{safe_name}.{extension}"
    else:
        filename = f"[{status_str}]{safe_id}.{extension}"

    return filename


def get_inbox_dir() -> str:
    """获取归档目标目录（优先环境变量，其次 config）。"""
    env_dir = os.environ.get("INBOX_DIR", "")
    if env_dir:
        return env_dir
    return str(INBOX_DIR)


def ensure_inbox_dir() -> str:
    """确保归档目录存在并返回路径。"""
    inbox = get_inbox_dir()
    os.makedirs(inbox, exist_ok=True)
    return inbox


# ─── 搜索结果解析辅助 ─────────────────────────────────────────────

def is_pdf_url(url: str) -> bool:
    """判断 URL 是否指向 PDF 文件。"""
    if not url:
        return False
    url_lower = url.lower()
    # 直接以 .pdf 结尾
    if url_lower.endswith(".pdf"):
        return True
    # 包含 .pdf? 参数
    if ".pdf?" in url_lower:
        return True
    # 常见的内容类型标识
    return False


def extract_candidate_from_search_result(
    title: str, url: str, snippet: str = ""
) -> Optional[Dict]:
    """从搜索引擎单条结果中提取候选规范信息。"""
    match = STANDARD_ID_PATTERN.search(title)
    if not match:
        match = STANDARD_ID_PATTERN.search(snippet)

    if not match:
        return None

    standard_id = normalize_standard_id(match.group(1))
    text_for_status = f"{title} {snippet}"
    status = determine_status(text_for_status)

    return {
        "standard_id": standard_id,
        "title": title,
        "url": url,
        "snippet": snippet,
        "status": status,
        "year": extract_year_from_id(standard_id),
    }


# ─── 报告生成 ─────────────────────────────────────────────────────

def generate_markdown_report(
    standard_id: str,
    standard_name: Optional[str],
    success: bool,
    channel: str = "",
    filename: Optional[str] = None,
    file_path: Optional[str] = None,
    file_size: Optional[str] = None,
    error_details: Optional[List[Dict]] = None,
) -> str:
    """生成下载结果报告。"""
    lines = []
    lines.append(f"## {'📥 规范抓取报告' if success else '⚠️ 规范抓取报告（未成功）'}")
    lines.append("")
    lines.append(f"- **目标规范**：{standard_id} {standard_name or ''}")
    lines.append(f"- **抓取通道**：{channel or '—'}")
    lines.append(f"- **结果**：{'✅ 成功' if success else '❌ 失败'}")

    if success:
        lines.append(f"- **文件名**：{filename or '—'}")
        lines.append(f"- **保存路径**：{file_path or '—'}")
        if file_size:
            lines.append(f"- **文件大小**：{file_size}")

    if error_details and not success:
        lines.append("")
        lines.append("### 失败详情")
        lines.append("")
        lines.append("| 通道 | 状态 | 备注 |")
        lines.append("|------|------|------|")
        for det in error_details:
            ch = det.get("channel", "—")
            st = det.get("status", "—")
            note = det.get("note", "—")
            lines.append(f"| {ch} | {st} | {note} |")

    return "\n".join(lines)


def generate_fallback_list(
    standard_id: str,
    standard_name: Optional[str],
    candidates: List[Dict],
    channel_errors: List[Dict],
) -> str:
    """
    生成《待人工获取规范清单》Markdown 内容。

    candidates: 搜索过程中发现但无法自动下载的候选条目
    channel_errors: 各通道失败原因
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 待人工获取规范清单",
        "",
        f"> 生成时间：{now}",
        f"> 目标规范：{standard_id} {standard_name or ''}",
        "",
        "## 搜索摘要",
        "",
        "| 通道 | 状态 | 备注 |",
        "|------|------|------|",
    ]

    for err in channel_errors:
        ch = err.get("channel", "—")
        st = err.get("status", "—")
        note = err.get("note", "—")
        lines.append(f"| {ch} | {st} | {note} |")

    lines.append("")
    lines.append("## 候选详情")
    lines.append("")
    lines.append("| # | 来源 | 版本 | 状态 | 详情页 URL | 备注 |")
    lines.append("|---|------|------|------|------------|------|")

    for i, c in enumerate(candidates[:10], 1):  # 最多列10条
        source = c.get("source", "—")
        version = c.get("standard_id", "—")
        status = c.get("detected_status", c.get("status", "—"))
        url = c.get("url", "—")
        note = c.get("note", "—")
        # 对 URL 进行 Markdown 转义
        lines.append(f"| {i} | {source} | {version} | {status} | {url} | {note} |")

    lines.append("")
    lines.append("## 建议操作")
    lines.append("")
    lines.append("- 访问上述详情页 URL 手动下载")
    lines.append("- 若涉及付费或 VIP 权限，确认账号状态后重试")
    lines.append("- 也可尝试其他搜索引擎或直接访问出版社官网")

    return "\n".join(lines)


# ─── 测试入口 ─────────────────────────────────────────────────────

if __name__ == "__main__":
    # 快速自测
    test_queries = [
        "GB 50010-2010 混凝土结构设计规范",
        "下载 JGJ 120-2012",
        "GB/T 50314-2021 智能建筑设计标准 pdf",
        "CECS 28:2012",
    ]

    for q in test_queries:
        result = parse_standard_query(q)
        print(f"Input: {q}")
        print(f"  -> standard_id: {result['standard_id']}")
        print(f"  -> standard_name: {result['standard_name']}")
        print(f"  -> year: {result['year']}")
        print()

    # 测试版本比对
    versions = [
        "GB 50010-2002",
        "GB 50010-2010",
        "GB 50010-2010(2015年版)",
    ]
    latest = find_latest_version(versions)
    print(f"Latest from {versions}: {latest}")

    # 测试文件名
    print(format_filename("GB 50010-2010", "混凝土结构设计规范"))
    print(format_filename("JGJ 120-2012", "建筑基坑支护技术规程"))
    print(format_filename("GB/T 50314-2021"))
