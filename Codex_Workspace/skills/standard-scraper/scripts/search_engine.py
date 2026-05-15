"""
搜索引擎直链抓取模块

使用 Playwright 无头浏览器在必应/谷歌上以 filetype:pdf + 规范编号 搜索，
提取 PDF 直链并下载。

通道优先级：1/3（首选通道）
"""

import os
import re
import asyncio
import logging
import time
from pathlib import Path
from typing import Optional, Dict, List, Tuple
from urllib.parse import urlparse, unquote, urljoin, quote

# 尝试导入，如果不可用在执行时给出友好提示
try:
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

import httpx

# 导入公共工具
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import (
    parse_standard_query, filter_active_candidates, find_latest_version,
    format_filename, ensure_inbox_dir, is_pdf_url,
    extract_candidate_from_search_result, compare_versions,
    determine_status, normalize_standard_id,
)

logger = logging.getLogger(__name__)


# ─── 配置 ──────────────────────────────────────────────────────────

BING_DOMAIN = os.environ.get("BING_DOMAIN", "cn.bing.com")
BING_SEARCH_URL = f"https://{BING_DOMAIN}/search"

# Google 备用
GOOGLE_SEARCH_URL = "https://www.google.com/search"

# Playwright 配置
VIEWPORT = {"width": 1920, "height": 1080}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
)
PAGE_LOAD_TIMEOUT = 30000  # ms
ELEMENT_WAIT_TIMEOUT = 15000  # ms
DOWNLOAD_TIMEOUT = 120  # seconds

# 必应搜索结果容器选择器
BING_RESULT_SELECTORS = [
    "#b_results .b_algo",
    "#b_results > li.b_algo",
    ".b_algo",
]

# 错误信息模板
ERR_CAPTCHA = "检测到验证码/人机验证阻拦"
ERR_NO_RESULTS = "搜索无结果"
ERR_TIMEOUT = "搜索超时"
ERR_NO_PDF_LINK = "搜索结果中无 PDF 直链"
ERR_DOWNLOAD_FAILED = "PDF 下载失败"
ERR_PLAYWRIGHT_NOT_INSTALLED = "Playwright 未安装，请运行: pip install playwright && playwright install chromium"


# ─── 搜索构建 ─────────────────────────────────────────────────────

def build_search_query(standard_id: str, standard_name: Optional[str] = None) -> str:
    """
    构建必应/谷歌搜索查询（单个规范精确搜索模式）。

    示例输出: "GB 50010-2010" filetype:pdf
    或: "GB 50010" "混凝土结构" filetype:pdf
    """
    # 核心编号
    base_id = standard_id.replace(" ", " ").strip()
    query = f'"{base_id}" filetype:pdf'

    # 如果有规范名称，增加名称关键词
    if standard_name and len(standard_name) >= 4:
        short_name = standard_name[:12]
        query = f'"{base_id}" "{short_name}" filetype:pdf'

    return query


def build_cloud_drive_search_query(standard_id: str, standard_name: Optional[str] = None) -> List[str]:
    """
    构建面向云盘的搜索查询列表（site:pan.baidu.com 等域名限定）。

    返回: 多个搜索词变体
    """
    base_id = standard_id.replace(" ", " ").strip()
    queries = []

    # 变体 1: site:pan.baidu.com + 规范编号
    queries.append(f'"{base_id}" site:pan.baidu.com')

    # 变体 2: site:aliyundrive.com
    queries.append(f'"{base_id}" site:aliyundrive.com')

    # 变体 3: 规范编号 + 网盘关键词
    if standard_name and len(standard_name) >= 3:
        queries.append(f'"{base_id}" "{standard_name[:8]}" 网盘')

    # 变体 4: site:pan.quark.cn
    queries.append(f'"{base_id}" site:pan.quark.cn')

    return queries


# 云盘域名识别正则（用于在搜索结果中检测网盘链接）
CLOUD_DRIVE_DOMAIN_PATTERN = re.compile(
    r"(?:https?://)?(?:www\.)?"
    r"(?:pan\.baidu\.com|aliyundrive\.com|pan\.quark\.cn|"
    r"www\.123pan\.com|lanzou[a-z]?\.com)"
    r"[^\s]*",
    re.IGNORECASE
)

# 百度网盘提取码模式
EXTRACT_CODE_PATTERN = re.compile(
    r"提取码[：:\s]*([a-zA-Z0-9]{4})|密码[：:\s]*([a-zA-Z0-9]{4})|pwd[=:]\s*([a-zA-Z0-9]{4})",
    re.IGNORECASE
)


# ─── 核心搜索类 ───────────────────────────────────────────────────

class SearchEngineScraper:
    """
    搜索引擎 PDF 直链抓取器。

    使用 Playwright 自动搜索、解析结果页、提取 PDF 直链并下载。
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        # 收集搜索结果（供回退时使用）
        self.candidates: List[Dict] = []

    async def start(self):
        """启动浏览器。"""
        if not HAS_PLAYWRIGHT:
            raise RuntimeError(ERR_PLAYWRIGHT_NOT_INSTALLED)

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ]
        )
        self.context = await self.browser.new_context(
            viewport=VIEWPORT,
            user_agent=USER_AGENT,
            locale="zh-CN",
        )
        # 添加反检测脚本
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

    async def search_bing(
        self, standard_id: str, standard_name: Optional[str] = None
    ) -> List[Dict]:
        """
        在必应上搜索规范 PDF。

        返回: 候选结果列表，每条包含 standard_id, title, url, status, snippet
        """
        query = build_search_query(standard_id, standard_name)
        search_url = f"{BING_SEARCH_URL}?q={query}&setlang=zh-cn"

        logger.info(f"必应搜索: {search_url}")

        page = await self.context.new_page()

        try:
            # 导航到搜索页
            await page.goto(search_url, timeout=PAGE_LOAD_TIMEOUT, wait_until="domcontentloaded")

            # 检测是否被验证码阻挡
            await self._check_captcha(page)

            # 等待搜索结果加载
            await self._wait_for_results(page)

            # 提取搜索结果
            candidates = await self._extract_bing_results(page)
            logger.info(f"必应搜索结果数: {len(candidates)}")

            return candidates

        except PlaywrightTimeout:
            logger.warning("必应搜索超时")
            return []
        except Exception as e:
            logger.error(f"必应搜索异常: {e}")
            return []
        finally:
            await page.close()

    async def search_cloud_drive_domains(
        self, standard_id: str, standard_name: Optional[str] = None
    ) -> List[Dict]:
        """
        在必应中使用 site: 限定搜索云盘域名上的规范文件。

        搜索 pan.baidu.com、aliyundrive.com、pan.quark.cn 等域名下
        是否有该规范的分享链接。
        """
        queries = build_cloud_drive_search_query(standard_id, standard_name)
        all_candidates = []

        for query in queries[:3]:  # 最多试3组
            search_url = f"{BING_SEARCH_URL}?q={quote(query)}&setlang=zh-cn"
            logger.info(f"云盘域名搜索: {search_url}")

            page = await self.context.new_page()

            try:
                await page.goto(search_url, timeout=PAGE_LOAD_TIMEOUT,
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

                        # 检查是否包含云盘链接
                        full_text = f"{title} {snippet} {url}"
                        if CLOUD_DRIVE_DOMAIN_PATTERN.search(full_text):
                            # 提取提取码
                            code_match = EXTRACT_CODE_PATTERN.search(full_text)
                            extract_code = None
                            if code_match:
                                extract_code = (
                                    code_match.group(1) or
                                    code_match.group(2) or
                                    code_match.group(3)
                                )

                            drive_match = CLOUD_DRIVE_DOMAIN_PATTERN.search(full_text)
                            drive_url = drive_match.group(0) if drive_match else url

                            candidate = extract_candidate_from_search_result(title, drive_url, snippet)
                            if candidate:
                                candidate["source"] = "云盘域名搜索"
                                candidate["drive_url"] = drive_url
                                candidate["extract_code"] = extract_code
                                candidate["note"] = (
                                    f"云盘分享链接"
                                    + (f"，提取码: {extract_code}" if extract_code else "")
                                )
                                all_candidates.append(candidate)
                    except Exception:
                        continue

            except PlaywrightTimeout:
                logger.warning(f"云盘域名搜索超时: {query}")
            except Exception as e:
                logger.error(f"云盘域名搜索异常: {e}")
            finally:
                await page.close()

            if all_candidates:
                break

        logger.info(f"云盘域名搜索结果数: {len(all_candidates)}")
        return all_candidates

    async def search_google(
        self, standard_id: str, standard_name: Optional[str] = None
    ) -> List[Dict]:
        """
        在谷歌上搜索规范 PDF（备用搜索引擎）。

        注意：国内网络环境下谷歌可能不可用，仅在必应失败时尝试。
        """
        query = build_search_query(standard_id, standard_name)
        search_url = f"{GOOGLE_SEARCH_URL}?q={query}&hl=zh-CN"

        logger.info(f"谷歌搜索: {search_url}")

        page = await self.context.new_page()

        try:
            await page.goto(search_url, timeout=PAGE_LOAD_TIMEOUT, wait_until="domcontentloaded")
            await self._check_captcha(page)

            # Google 结果容器
            results = await page.query_selector_all("div.g, div[data-sokoban-container]")
            candidates = []

            for r in results:
                try:
                    title_el = await r.query_selector("h3")
                    if not title_el:
                        continue
                    title = await title_el.inner_text()

                    link_el = await r.query_selector("a[href]")
                    if not link_el:
                        continue
                    url = await link_el.get_attribute("href")

                    snippet_el = await r.query_selector("div[data-sncf], span.st")
                    snippet = await snippet_el.inner_text() if snippet_el else ""

                    if not url:
                        continue

                    candidate = extract_candidate_from_search_result(title, url, snippet)
                    if candidate:
                        candidate["source"] = "Google"
                        candidates.append(candidate)
                except Exception:
                    continue

            logger.info(f"Google 搜索结果数: {len(candidates)}")
            return candidates

        except PlaywrightTimeout:
            logger.warning("Google 搜索超时")
            return []
        except Exception as e:
            logger.error(f"Google 搜索异常: {e}")
            return []
        finally:
            await page.close()

    async def download_pdf(self, url: str, save_path: str) -> bool:
        """
        下载 PDF 文件到指定路径。

        返回: 成功 True，失败 False
        """
        logger.info(f"下载 PDF: {url} -> {save_path}")

        # 先用 httpx 尝试直接下载（更快）
        try:
            async with httpx.AsyncClient(
                timeout=DOWNLOAD_TIMEOUT,
                follow_redirects=True,
                headers={"User-Agent": USER_AGENT}
            ) as client:
                response = await client.get(url)
                if response.status_code == 200:
                    content_type = response.headers.get("content-type", "")
                    content = response.content

                    # 验证是否为 PDF（检查文件头）
                    if content[:5] == b"%PDF-" or "application/pdf" in content_type:
                        os.makedirs(os.path.dirname(save_path) or ".", exist_ok=True)
                        with open(save_path, "wb") as f:
                            f.write(content)
                        logger.info(f"PDF 下载成功: {save_path}")
                        return True
                    else:
                        logger.warning(f"下载的不是 PDF: content-type={content_type}")
        except Exception as e:
            logger.warning(f"httpx 下载失败: {e}，尝试 Playwright 下载...")

        # httpx 失败，使用 Playwright 下载（可处理需要 Cookie 或 JS 的场景）
        try:
            if not self.context:
                await self.start()

            page = await self.context.new_page()
            try:
                async with page.expect_download(timeout=DOWNLOAD_TIMEOUT * 1000) as download_info:
                    await page.goto(url, timeout=PAGE_LOAD_TIMEOUT, wait_until="commit")

                download = await download_info.value
                save_path_temp = await download.path()

                if save_path_temp:
                    os.makedirs(os.path.dirname(save_path) or ".", exist_ok=True)
                    os.replace(save_path_temp, save_path)
                    logger.info(f"Playwright PDF 下载成功: {save_path}")
                    return True
            finally:
                await page.close()
        except Exception as e:
            logger.error(f"Playwright 下载失败: {e}")

        return False

    # ─── 内部方法 ──────────────────────────────────────────────────

    async def _check_captcha(self, page):
        """检测页面是否被验证码阻挡。"""
        captcha_indicators = [
            "验证码", "captcha", "人机验证", "请完成安全验证",
            "Are you a robot", "Verify you are human",
            "cf-challenge", "recaptcha",
        ]
        try:
            content = await page.content()
            content_lower = content.lower()
            for indicator in captcha_indicators:
                if indicator.lower() in content_lower:
                    logger.warning(f"检测到可能的验证码: {indicator}")
        except Exception:
            pass

    async def _wait_for_results(self, page):
        """等待搜索结果加载完成。"""
        for selector in BING_RESULT_SELECTORS:
            try:
                await page.wait_for_selector(selector, timeout=ELEMENT_WAIT_TIMEOUT)
                return
            except PlaywrightTimeout:
                continue
        # 如果没有找到已知容器，等待任意结果出现
        try:
            await page.wait_for_selector("a[href*='.pdf']", timeout=ELEMENT_WAIT_TIMEOUT)
        except PlaywrightTimeout:
            logger.warning("搜索结果中未找到 PDF 链接")

    async def _extract_bing_results(self, page) -> List[Dict]:
        """从必应搜索结果页提取候选列表。"""
        candidates = []

        # 方法 1：使用已知的搜索结果容器
        for selector in BING_RESULT_SELECTORS:
            results = await page.query_selector_all(selector)
            if results:
                break

        if not results:
            # 方法 2：直接查找包含 PDF 链接的 a 标签
            results = []

        for r in results:
            try:
                # 标题
                title_el = await r.query_selector("h2 a, h3 a, a")
                if not title_el:
                    continue
                title = await title_el.inner_text()

                # 链接
                link_el = await r.query_selector("a[href]")
                if not link_el:
                    continue
                url = await link_el.get_attribute("href")

                # 摘要
                snippet_el = await r.query_selector(".b_caption p, .b_algoSlug, p")
                snippet = await snippet_el.inner_text() if snippet_el else ""

                if not url:
                    continue

                candidate = extract_candidate_from_search_result(title, url, snippet)
                if candidate:
                    candidate["source"] = "Bing"
                    candidates.append(candidate)
            except Exception as e:
                continue

        # 补充：查找页面中所有 PDF 直链
        pdf_links = await page.query_selector_all("a[href*='.pdf']")
        for link_el in pdf_links:
            try:
                href = await link_el.get_attribute("href")
                text = await link_el.inner_text()
                if href and is_pdf_url(href):
                    # 检查是否已存在
                    if not any(c["url"] == href for c in candidates):
                        candidate = extract_candidate_from_search_result(text, href, "")
                        if candidate:
                            candidate["source"] = "Bing (direct)"
                            candidates.append(candidate)
            except Exception:
                continue

        return candidates


# ─── 顶层接口 ─────────────────────────────────────────────────────

async def search_and_download(
    query: str,
    headless: bool = True,
) -> Dict:
    """
    搜索引擎通道主入口。

    参数:
        query: 用户原始查询（如 "下载 GB 50010-2010"）
        headless: 是否使用无头模式

    返回:
        dict with keys:
            success: bool
            standard_id: str
            standard_name: str | None
            filename: str | None
            file_path: str | None
            channel: str
            candidates: list    # 所有候选（供回退用）
            error: str | None
    """
    # 解析查询
    parsed = parse_standard_query(query)
    standard_id = parsed["standard_id"]
    standard_name = parsed["standard_name"]

    if not standard_id:
        return {
            "success": False,
            "standard_id": "",
            "standard_name": None,
            "filename": None,
            "file_path": None,
            "channel": "搜索引擎",
            "candidates": [],
            "error": "无法从查询中提取规范编号",
        }

    scraper = SearchEngineScraper(headless=headless)

    try:
        await scraper.start()

        # 1. 必应搜索
        candidates = await scraper.search_bing(standard_id, standard_name)

        # 2. 必应无结果时尝试谷歌
        if not candidates:
            logger.info("必应无结果，尝试谷歌...")
            google_candidates = await scraper.search_google(standard_id, standard_name)
            candidates.extend(google_candidates)

        # 3. 过滤废止规范
        active_candidates = filter_active_candidates(candidates)

        if not active_candidates:
            return {
                "success": False,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": None,
                "file_path": None,
                "channel": "搜索引擎",
                "candidates": candidates,
                "error": "未找到现行版本的规范",
            }

        # 4. 版本选择：优先精确匹配年份，否则选最新版
        target_candidate = None

        if parsed.get("year"):
            # 用户指定了年份 → 精确匹配
            target_year = parsed["year"]
            for c in active_candidates:
                c_year = c.get("year")
                if c_year == target_year:
                    target_candidate = c
                    break
            if not target_candidate:
                # 精确年份没找到，再取最新
                target_candidate = active_candidates[0]
        else:
            # 未指定年份 → 取最新版本
            target_candidate = max(
                active_candidates,
                key=lambda c: int(c.get("year") or "0")
            )

        # 5. 确认目标 URL 是 PDF
        target_url = target_candidate["url"]
        if not is_pdf_url(target_url):
            # 尝试智能推断 PDF 直链
            logger.info(f"URL 不是直接 PDF，尝试访问详情页: {target_url}")
            # 暂时直接使用该 URL，因为某些网站的 PDF 链接隐藏较深
            # 后续可扩展为访问详情页查找下载链接

        # 6. 下载 PDF
        filename = format_filename(
            target_candidate["standard_id"],
            standard_name or target_candidate.get("title"),
            target_candidate.get("detected_status", "现行")
        )
        inbox_dir = ensure_inbox_dir()
        file_path = os.path.join(inbox_dir, filename)

        success = await scraper.download_pdf(target_url, file_path)

        if success:
            file_size = f"{os.path.getsize(file_path) / (1024*1024):.1f} MB"
            return {
                "success": True,
                "standard_id": target_candidate["standard_id"],
                "standard_name": standard_name or target_candidate.get("title", ""),
                "filename": filename,
                "file_path": file_path,
                "channel": "搜索引擎",
                "candidates": active_candidates,
                "error": None,
                "file_size": file_size,
            }
        else:
            return {
                "success": False,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": None,
                "file_path": None,
                "channel": "搜索引擎",
                "candidates": active_candidates,
                "error": ERR_DOWNLOAD_FAILED,
            }

    except RuntimeError as e:
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "搜索引擎",
            "candidates": [],
            "error": str(e),
        }
    finally:
        await scraper.stop()


# ─── 同步包装器 ───────────────────────────────────────────────────

def search_and_download_sync(query: str, headless: bool = True) -> Dict:
    """同步包装器，方便在非异步环境中调用。"""
    return asyncio.run(search_and_download(query, headless=headless))


# ─── 测试入口 ─────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        result = await search_and_download(
            "GB 50010-2010 混凝土结构设计规范",
            headless=True
        )
        print(f"结果: {'成功' if result['success'] else '失败'}")
        print(f"标准: {result['standard_id']}")
        print(f"文件: {result.get('filename', 'N/A')}")
        print(f"路径: {result.get('file_path', 'N/A')}")
        print(f"错误: {result.get('error', 'N/A')}")
        print(f"候选数: {len(result.get('candidates', []))}")

    asyncio.run(main())
