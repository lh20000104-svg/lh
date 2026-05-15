"""
云盘搜索引擎 + 考试社群网盘合集检索模块

在云盘专用搜索引擎（大圣盘、千帆搜索等）中搜索网盘公开分享链接，
以及通过搜索引擎搜索考试培训机构整理的规范合集资源。

通道优先级：
- 云盘搜索引擎：2/5（搜索引擎直链失败后）
- 考试社群网盘合集：3/5（云盘搜索引擎失败后）
"""

import os
import sys
import re
import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Optional, Dict, List, Tuple
from urllib.parse import urlparse, parse_qs, urljoin

# Playwright
try:
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import (
    parse_standard_query, format_filename, ensure_inbox_dir,
    normalize_standard_id, extract_year_from_id, determine_status,
    generate_fallback_list,
)

logger = logging.getLogger(__name__)


# ─── 配置 ──────────────────────────────────────────────────────────

VIEWPORT = {"width": 1920, "height": 1080}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
)
PAGE_LOAD_TIMEOUT = 30000  # ms
ELEMENT_WAIT_TIMEOUT = 15000  # ms

# ─── 云盘搜索引擎配置 ──────────────────────────────────────────────

# 可用的云盘专用搜索引擎列表
CLOUD_DRIVE_ENGINES = [
    {
        "name": "大圣盘",
        "url": "https://www.dashengpan.com",
        "search_url": "https://www.dashengpan.com/search",
        "param_name": "keyword",
        "result_selector": ".search-result-item, .result-item, .list-item",
        "link_selector": "a[href*='pan.baidu.com'], a[href*='aliyundrive.com'], a[href*='pan.quark.cn']",
    },
    {
        "name": "千帆搜索",
        "url": "https://pan.qianfan.run",
        "search_url": "https://pan.qianfan.run/search",
        "param_name": "q",
        "result_selector": ".result, .search-result, .item",
        "link_selector": "a[href*='pan.baidu.com'], a[href*='aliyundrive.com'], a[href*='pan.quark.cn']",
    },
    {
        "name": "找资源",
        "url": "https://www.zhaozpu.com",
        "search_url": "https://www.zhaozpu.com/search",
        "param_name": "keyword",
        "result_selector": ".result, .item, .search-item",
        "link_selector": "a[href*='pan.baidu.com'], a[href*='aliyundrive.com'], a[href*='pan.quark.cn']",
    },
]

# 云盘域名识别正则
CLOUD_DRIVE_DOMAINS = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:pan\.baidu\.com|yunpan\.360\.cn|aliyundrive\.com|"
    r"pan\.quark\.cn|www\.123pan\.com|lanzou[a-z]?\.com)"
    r"[^\s]*",
    re.IGNORECASE
)

# 百度网盘提取码模式
EXTRACT_CODE_PATTERN = re.compile(
    r"提取码[：:\s]*([a-zA-Z0-9]{4})|"
    r"密码[：:\s]*([a-zA-Z0-9]{4})|"
    r"pwd[=:]\s*([a-zA-Z0-9]{4})",
    re.IGNORECASE
)


# ─── 合集搜索关键词库 ──────────────────────────────────────────────

COLLECTION_KEYWORDS = {
    # 考试导向
    "exam_general": [
        "2026版 一级建造师 必考现行规范汇编 完整版下载",
        "注册结构工程师 规范合集 百度网盘",
        "一建备考 规范大全 网盘下载",
        "一建建筑实务 规范汇编 分享",
    ],
    # 分部分项
    "discipline": {
        "地基基础": [
            "地基基础 规范汇编 PDF 百度网盘",
            "岩土工程规范合集 网盘",
        ],
        "主体结构": [
            "主体结构 规范合集 阿里云盘",
            "混凝土结构 常用规范 网盘",
        ],
        "钢结构": [
            "钢结构施工 规范合集 夸克网盘",
            "钢结构设计规范汇编 下载",
        ],
        "机电安装": [
            "机电安装 标准大全 百度网盘",
            "建筑电气规范合集 网盘",
        ],
        "通用": [
            "现行建筑施工质量验收规范大全 PDF",
            "土建常用规范合集 最新修订版",
            "建筑施工 规范大全 完整版 网盘",
            "土木工程规范库 百度网盘",
        ],
    },
    # 机构/公众号导向
    "source": [
        "\"土木智库\" 规范大全",
        "\"建筑规范大全\" 百度网盘",
        "\"建工网\" 规范汇编",
        "\"环球网校\" 规范合集",
        "site:zhihu.com 注册结构 规范合集 网盘",
        "site:zhihu.com 土木工程 规范库",
    ],
}


def get_collection_keywords(discipline: Optional[str] = None) -> List[str]:
    """
    根据用户需求选取合集搜索关键词。

    参数:
        discipline: 分部分项名称（如 "地基基础"、"钢结构"），None 表示通用合集

    返回: 搜索关键词列表（去重后的优先组合）
    """
    keywords = []

    # 1. 先加考试通用关键词
    keywords.extend(COLLECTION_KEYWORDS["exam_general"][:2])

    # 2. 加分部分项关键词
    if discipline and discipline in COLLECTION_KEYWORDS["discipline"]:
        keywords.extend(COLLECTION_KEYWORDS["discipline"][discipline])
    else:
        keywords.extend(COLLECTION_KEYWORDS["discipline"]["通用"])

    # 3. 加来源关键词
    keywords.extend(COLLECTION_KEYWORDS["source"][:2])

    # 去重
    seen = set()
    unique = []
    for kw in keywords:
        if kw not in seen:
            seen.add(kw)
            unique.append(kw)

    return unique[:6]  # 最多6组


# ─── 搜索结果解析 ─────────────────────────────────────────────────

def extract_cloud_drive_links(
    text: str
) -> List[Dict[str, Optional[str]]]:
    """
    从文本中提取云盘分享链接。

    返回: 每个元素为 dict with keys: url, type, extract_code
    """
    links = []
    for match in CLOUD_DRIVE_DOMAINS.finditer(text):
        url = match.group(0)
        if not url.startswith("http"):
            url = "https://" + url

        # 判断网盘类型
        drive_type = "unknown"
        if "pan.baidu.com" in url:
            drive_type = "baidu"
        elif "aliyundrive.com" in url:
            drive_type = "aliyun"
        elif "pan.quark.cn" in url:
            drive_type = "quark"
        elif "lanzou" in url:
            drive_type = "lanzou"
        elif "123pan.com" in url:
            drive_type = "123pan"

        # 提取密码
        extract_code = None
        code_match = EXTRACT_CODE_PATTERN.search(text)
        if code_match:
            extract_code = code_match.group(1) or code_match.group(2) or code_match.group(3)

        links.append({
            "url": url,
            "type": drive_type,
            "extract_code": extract_code,
        })

    # 去重
    seen_urls = set()
    unique_links = []
    for link in links:
        if link["url"] not in seen_urls:
            seen_urls.add(link["url"])
            unique_links.append(link)

    return unique_links


def parse_search_result_item(
    title: str, url: str, snippet: str = ""
) -> Optional[Dict]:
    """从云盘搜索结果条目中提取结构化信息。"""
    drive_links = extract_cloud_drive_links(f"{url} {snippet}")

    return {
        "title": title.strip(),
        "url": url.strip(),
        "snippet": snippet.strip(),
        "drive_links": drive_links,
        "has_cloud_drive": len(drive_links) > 0,
    }


# ─── 核心云盘搜索类 ───────────────────────────────────────────────

class CloudDriveSearcher:
    """
    云盘资源搜索器。

    支持三种搜索模式：
    1. 云盘专用引擎搜索（大圣盘、千帆搜索等）
    2. 通用搜索引擎的网盘合集搜索（必应 + 合集关键词）
    3. 知乎/论坛专栏搜索（site: 限定）
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.all_links: List[Dict] = []  # 收集所有发现的网盘链接

    async def start(self):
        """启动浏览器。"""
        if not HAS_PLAYWRIGHT:
            raise RuntimeError("Playwright 未安装，请运行: pip install playwright && playwright install chromium")

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        self.context = await self.browser.new_context(
            viewport=VIEWPORT,
            user_agent=USER_AGENT,
            locale="zh-CN",
        )
        await self.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => false });
        """)

    async def stop(self):
        """关闭浏览器资源。"""
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    # ── 模式 1：云盘专用引擎搜索 ──────────────────────────────────

    async def search_drive_engines(
        self, query: str
    ) -> List[Dict]:
        """
        依次在云盘专用搜索引擎中搜索。

        参数:
            query: 搜索词（如 "GB 50010 PDF" 或 "土建规范合集 百度网盘"）

        返回: 搜索结果列表
        """
        all_results = []

        for engine in CLOUD_DRIVE_ENGINES:
            try:
                results = await self._search_single_engine(engine, query)
                if results:
                    logger.info(f"{engine['name']}: {len(results)} 条结果")
                    all_results.extend(results)
            except Exception as e:
                logger.warning(f"{engine['name']} 搜索失败: {e}")

        return all_results

    async def _search_single_engine(self, engine: Dict, query: str) -> List[Dict]:
        """在单个云盘搜索引擎中搜索。"""
        page = await self.context.new_page()
        results = []

        try:
            # 构建搜索 URL
            from urllib.parse import quote
            search_url = f"{engine['search_url']}?{engine['param_name']}={quote(query)}"
            logger.info(f"访问: {engine['name']} -> {search_url}")

            await page.goto(search_url, timeout=PAGE_LOAD_TIMEOUT,
                           wait_until="domcontentloaded")
            await asyncio.sleep(2)  # 等待 JS 渲染

            # 提取结果
            items = await page.query_selector_all(engine["result_selector"])

            for item in items:
                try:
                    # 标题
                    title_el = await item.query_selector("a, .title, h3")
                    title = await title_el.inner_text() if title_el else ""

                    # 网盘链接
                    link_el = await item.query_selector(engine["link_selector"])
                    drive_url = await link_el.get_attribute("href") if link_el else ""

                    # 摘要/描述
                    snippet_el = await item.query_selector(".desc, .summary, p")
                    snippet = await snippet_el.inner_text() if snippet_el else ""

                    if drive_url or title:
                        parsed = parse_search_result_item(
                            title or drive_url, drive_url or "", snippet
                        )
                        parsed["source"] = engine["name"]
                        results.append(parsed)
                        # 收集网盘链接
                        self.all_links.extend(parsed.get("drive_links", []))
                except Exception:
                    continue

        except PlaywrightTimeout:
            logger.warning(f"{engine['name']} 搜索超时")
        except Exception as e:
            logger.error(f"{engine['name']} 搜索异常: {e}")
        finally:
            await page.close()

        return results

    # ── 模式 2：通用搜索引擎搜索云盘合集 ───────────────────────────

    async def search_collection_on_bing(
        self, standard_id: Optional[str] = None,
        discipline: Optional[str] = None,
    ) -> List[Dict]:
        """
        在必应中搜索考试培训机构和热心同行整理的规范合集。

        使用合集关键词和 site: 限定搜索知乎、论坛等平台。
        """
        keywords = get_collection_keywords(discipline)

        all_results = []

        for kw in keywords[:4]:  # 最多试4组关键词
            if standard_id:
                search_kw = f"{standard_id} {kw}"
            else:
                search_kw = kw

            results = await self._search_bing_for_single_kw(search_kw)
            all_results.extend(results)

            if len(all_results) >= 5:
                break  # 找到足够结果

        return all_results

    async def _search_bing_for_single_kw(self, keyword: str) -> List[Dict]:
        """在必应中搜索单个关键词。"""
        bing_url = f"https://cn.bing.com/search?q={keyword}&setlang=zh-cn"

        page = await self.context.new_page()
        results = []

        try:
            await page.goto(bing_url, timeout=PAGE_LOAD_TIMEOUT,
                           wait_until="domcontentloaded")
            await asyncio.sleep(1.5)

            # 提取搜索结果
            items = await page.query_selector_all(".b_algo, #b_results > li")

            for item in items:
                try:
                    title_el = await item.query_selector("h2 a, h3 a")
                    if not title_el:
                        continue
                    title = await title_el.inner_text()
                    url = await title_el.get_attribute("href")

                    snippet_el = await item.query_selector(".b_caption p, p")
                    snippet = await snippet_el.inner_text() if snippet_el else ""

                    # 检查是否包含网盘链接
                    full_text = f"{title} {snippet} {url}"
                    drive_links = extract_cloud_drive_links(full_text)

                    result = {
                        "title": title.strip(),
                        "url": url.strip(),
                        "snippet": snippet.strip(),
                        "drive_links": drive_links,
                        "has_cloud_drive": len(drive_links) > 0,
                        "source": "必应搜索",
                    }
                    results.append(result)

                    if drive_links:
                        self.all_links.extend(drive_links)

                except Exception:
                    continue

        except Exception as e:
            logger.error(f"必应搜索异常: {e}")
        finally:
            await page.close()

        return results

    # ── 模式 3：知乎/论坛搜索 ──────────────────────────────────────

    async def search_on_platforms(
        self, query: str
    ) -> List[Dict]:
        """
        在知乎专栏、土木论坛等平台搜索规范分享帖。

        使用 site: 限定搜索。
        """
        platform_queries = [
            f"{query} site:zhihu.com",
            f"{query} site:tmcad.com",       # 土木在线
            f"{query} site:co188.com",        # 土木在线论坛
        ]

        all_results = []

        for kw in platform_queries[:2]:
            results = await self._search_bing_for_single_kw(kw)
            for r in results:
                r["source"] = "知乎/论坛搜索"
            all_results.extend(results)

        return all_results


# ─── 顶层接口 ─────────────────────────────────────────────────────

async def search_single_standard(
    query: str,
    headless: bool = True,
) -> Dict:
    """
    云盘引擎搜索单个规范。

    参数:
        query: 用户原始查询（如 "下载 GB 50010-2010"）

    返回: 同标准响应格式
    """
    parsed = parse_standard_query(query)
    standard_id = parsed.get("standard_id", "")
    standard_name = parsed.get("standard_name")

    if not standard_id:
        return {
            "success": False,
            "standard_id": "",
            "standard_name": None,
            "filename": None,
            "file_path": None,
            "channel": "云盘搜索引擎",
            "candidates": [],
            "error": "无法从查询中提取规范编号",
        }

    searcher = CloudDriveSearcher(headless=headless)
    channel_errors = []

    try:
        await searcher.start()

        # 1. 云盘专用引擎搜索
        drive_query = f"{standard_id} PDF 网盘"
        drive_results = await searcher.search_drive_engines(drive_query)

        # 2. 提取所有云盘链接
        all_drive_links = searcher.all_links

        # 3. 去重
        seen = set()
        unique_links = []
        for link_info in all_drive_links:
            if link_info["url"] not in seen:
                seen.add(link_info["url"])
                unique_links.append(link_info)

        if not unique_links:
            channel_errors.append({
                "channel": "云盘搜索引擎",
                "status": "失败",
                "note": "未找到该规范的网盘分享链接",
            })
            # 尝试合集搜索
            collection_results = await searcher.search_collection_on_bing(standard_id)
            for r in collection_results:
                if r.get("has_cloud_drive"):
                    unique_links.extend(r["drive_links"])

        if not unique_links:
            channel_errors.append({
                "channel": "考试社群/云盘合集",
                "status": "失败",
                "note": "未找到该规范的网盘合集资源",
            })

        if not unique_links:
            return {
                "success": False,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": None,
                "file_path": None,
                "channel": "云盘搜索引擎",
                "candidates": drive_results,
                "error": "所有云盘搜索渠道均未找到该规范",
                "channel_errors": channel_errors,
            }

        # 4. 返回网盘链接（供用户手动获取或 AI 进一步处理）
        best_link = unique_links[0]

        # 构建候选项
        candidates = [{
            "standard_id": standard_id,
            "title": standard_name or standard_id,
            "url": best_link["url"],
            "drive_type": best_link["type"],
            "extract_code": best_link.get("extract_code"),
            "source": "云盘搜索",
            "status": "未知",
            "note": f"网盘类型: {best_link['type']}"
                     + (f", 提取码: {best_link['extract_code']}" if best_link.get("extract_code") else ""),
        }]

        return {
            "success": True,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": f"[云盘链接]{standard_id}.txt",  # 链接无法直接下载，记录信息
            "file_path": None,
            "channel": "云盘搜索引擎",
            "candidates": candidates,
            "error": None,
            "drive_links_found": unique_links,
        }

    except RuntimeError as e:
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "云盘搜索引擎",
            "candidates": [],
            "error": str(e),
        }
    finally:
        await searcher.stop()


async def search_collection(
    discipline: Optional[str] = None,
    headless: bool = True,
) -> Dict:
    """
    搜索规范合集/大全。

    参数:
        discipline: 分部分项名称（可选，如 "钢结构"、"机电安装"）

    返回: 搜索结果
    """
    searcher = CloudDriveSearcher(headless=headless)

    try:
        await searcher.start()

        # 1. 云盘专用引擎搜索合集
        collection_query = "土建常用规范合集 最新修订版"
        if discipline:
            collection_query = f"{discipline} 规范汇编 百度网盘"

        drive_results = await searcher.search_drive_engines(collection_query)

        # 2. 必应合集搜索
        bing_results = await searcher.search_collection_on_bing(
            discipline=discipline
        )

        # 3. 收集所有网盘链接
        all_links = searcher.all_links

        # 去重
        seen = set()
        unique_links = []
        for link_info in all_links:
            if link_info["url"] not in seen:
                seen.add(link_info["url"])
                unique_links.append(link_info)

        all_results = drive_results + bing_results

        return {
            "success": len(unique_links) > 0,
            "standard_id": f"合集_{discipline or '通用'}",
            "standard_name": f"土建规范合集 ({discipline or '通用'})",
            "filename": None,
            "file_path": None,
            "channel": "考试社群/云盘合集",
            "candidates": all_results,
            "error": None if unique_links else "未找到规范合集",
            "drive_links_found": unique_links,
            "total_results": len(all_results),
        }

    except Exception as e:
        return {
            "success": False,
            "standard_id": "",
            "standard_name": None,
            "filename": None,
            "file_path": None,
            "channel": "考试社群/云盘合集",
            "candidates": [],
            "error": str(e),
        }
    finally:
        await searcher.stop()


# ─── 同步包装器 ───────────────────────────────────────────────────

def search_single_standard_sync(query: str, headless: bool = True) -> Dict:
    return asyncio.run(search_single_standard(query, headless=headless))


def search_collection_sync(discipline: Optional[str] = None, headless: bool = True) -> Dict:
    return asyncio.run(search_collection(discipline, headless=headless))


# ─── 测试入口 ─────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        # 测试关键词生成
        print("=== 合集关键词 ===")
        keywords = get_collection_keywords("钢结构")
        for i, kw in enumerate(keywords, 1):
            print(f"  {i}. {kw}")

        print("\n=== 云盘链接提取测试 ===")
        test_text = "下载链接: https://pan.baidu.com/s/1abc1234 提取码: abcd"
        links = extract_cloud_drive_links(test_text)
        for link in links:
            print(f"  {link['type']}: {link['url']} (提取码: {link.get('extract_code')})")

    asyncio.run(main())
