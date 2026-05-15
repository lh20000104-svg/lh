"""
国家标准全文公开系统截屏合成模块

对于强制性国家标准（GB），访问 https://openstd.samr.gov.cn 在线阅览页面，
通过逐页截屏 + PyMuPDF 合成的方式生成完整 PDF。

通道优先级：2/3（搜索引擎失败后的首选）
"""

import os
import sys
import asyncio
import logging
import tempfile
import re
from pathlib import Path
from typing import Optional, Dict, List, Tuple

# 尝试导入
try:
    from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeout
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

try:
    import fitz  # PyMuPDF
    HAS_PYMUPDF = True
except ImportError:
    HAS_PYMUPDF = False

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import (
    parse_standard_query, format_filename, ensure_inbox_dir,
    normalize_standard_id, extract_year_from_id, determine_status,
)

logger = logging.getLogger(__name__)


# ─── 配置 ──────────────────────────────────────────────────────────

OPENSTD_BASE_URL = "https://openstd.samr.gov.cn"
OPENSTD_SEARCH_URL = f"{OPENSTD_BASE_URL}/bzgk/gb/std_list"
OPENSTD_DETAIL_URL = f"{OPENSTD_BASE_URL}/bzgk/gb/std_detail"

# 在线阅读页面
OPENSTD_READ_URL = f"{OPENSTD_BASE_URL}/bzgk/gb/std_read"

VIEWPORT = {"width": 1920, "height": 1080}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
)
PAGE_LOAD_TIMEOUT = 30000
ELEMENT_WAIT_TIMEOUT = 15000
SCREENSHOT_DPI = 3  # deviceScaleFactor，确保截图清晰
PAGE_RENDER_WAIT = 1.5  # 每页渲染等待时间（秒）

# 错误信息
ERR_SITE_UNREACHABLE = "国家标准全文公开系统不可达"
ERR_SEARCH_FAILED = "搜索失败"
ERR_NO_DOWNLOAD = "该标准仅支持在线阅览，切换至截图合成模式"
ERR_SCREENSHOT_FAILED = "截屏合成失败"
ERR_PYMUPDF_NOT_INSTALLED = "PyMuPDF 未安装，请运行: pip install PyMuPDF"
ERR_PLAYWRIGHT_NOT_INSTALLED = "Playwright 未安装，请运行: pip install playwright && playwright install chromium"


# ─── 核心截屏类 ───────────────────────────────────────────────────

class OpenStdScraper:
    """
    国家标准全文公开系统截屏爬虫。

    支持两种模式：
    1. 直接下载模式：检测到下载按钮时直接下载
    2. 截屏合成模式：无下载按钮时逐页截屏 → PyMuPDF 合成
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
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
            device_scale_factor=SCREENSHOT_DPI,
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

    async def search_standard(
        self, standard_id: str
    ) -> Optional[Dict]:
        """
        在国家标准全文公开系统中搜索规范。

        参数:
            standard_id: 如 "GB 50010-2010"

        返回:
            dict with keys: standard_id, name, status, detail_url, read_url
            或 None 表示未找到
        """
        logger.info(f"国家标准系统搜索: {standard_id}")

        page = await self.context.new_page()

        try:
            # 访问搜索页
            await page.goto(OPENSTD_SEARCH_URL, timeout=PAGE_LOAD_TIMEOUT,
                           wait_until="networkidle")

            # 等待搜索框加载
            search_input = await page.wait_for_selector(
                'input[type="text"], input[placeholder*="搜索"], input[placeholder*="标准"]',
                timeout=ELEMENT_WAIT_TIMEOUT
            )

            if not search_input:
                logger.warning("未找到搜索框")
                return None

            # 输入标准编号（仅输入数字部分，提高兼容性）
            search_term = standard_id.replace("GB ", "").replace("GB/T ", "").strip()
            await search_input.fill(search_term)
            # 按回车搜索
            await search_input.press("Enter")

            # 等待搜索结果
            await asyncio.sleep(2)

            # 查找结果列表
            result_links = await page.query_selector_all(
                "table a[href*='std_detail'], .result-list a, a[href*='stdNo']"
            )

            if not result_links:
                # 尝试更宽泛的选择器
                result_links = await page.query_selector_all("a[href*='std_detail']")

            if not result_links:
                logger.warning(f"未找到规范 '{standard_id}' 的搜索结果")
                return None

            # 获取第一个结果
            first_result = result_links[0]
            detail_url = await first_result.get_attribute("href")
            name = await first_result.inner_text()

            if detail_url and not detail_url.startswith("http"):
                detail_url = OPENSTD_BASE_URL + detail_url

            return {
                "standard_id": standard_id,
                "name": name.strip(),
                "detail_url": detail_url,
                "status": "未知",
            }

        except PlaywrightTimeout:
            logger.warning("搜索页面加载超时")
            return None
        except Exception as e:
            logger.error(f"搜索异常: {e}")
            return None
        finally:
            await page.close()

    async def check_download_availability(
        self, detail_url: str
    ) -> Tuple[bool, Optional[str]]:
        """
        检查规范详情页是否有下载按钮。

        返回: (has_download, download_url_or_read_url)
        """
        logger.info(f"检查下载可用性: {detail_url}")

        page = await self.context.new_page()

        try:
            await page.goto(detail_url, timeout=PAGE_LOAD_TIMEOUT,
                           wait_until="networkidle")

            # 查找下载按钮
            download_selectors = [
                "a:has-text('下载')",
                "button:has-text('下载')",
                "a:has-text('Download')",
                ".download-btn",
                "[title*='下载']",
                "[onclick*='download']",
                "a[id*='download']",
            ]

            for selector in download_selectors:
                try:
                    btn = await page.wait_for_selector(selector, timeout=3000)
                    if btn:
                        href = await btn.get_attribute("href")
                        if href:
                            if not href.startswith("http"):
                                href = OPENSTD_BASE_URL + href
                            logger.info(f"找到下载按钮: {href}")
                            await page.close()
                            return (True, href)
                except PlaywrightTimeout:
                    continue

            # 无下载按钮 → 查找在线阅读入口
            read_selectors = [
                "a:has-text('在线阅读')",
                "a:has-text('在线预览')",
                "button:has-text('阅读')",
                "a:has-text('查看')",
                "[onclick*='read']",
            ]

            for selector in read_selectors:
                try:
                    btn = await page.wait_for_selector(selector, timeout=3000)
                    if btn:
                        # 点击阅读按钮
                        await btn.click()
                        await asyncio.sleep(2)
                        read_url = page.url
                        logger.info(f"切换到在线阅读: {read_url}")
                        await page.close()
                        return (False, read_url)
                except PlaywrightTimeout:
                    continue

            # 最后尝试：直接构造在线阅读 URL
            # URL 模式通常为: /bzgk/gb/std_read?stdNo=GB+50010-2010
            await page.close()
            return (False, detail_url)  # 返回详情页 URL，后续手动构建

        except Exception as e:
            logger.error(f"检查下载可用性异常: {e}")
            await page.close()
            return (False, detail_url)

    async def screenshot_standard(
        self, read_url: str, standard_id: str, standard_name: Optional[str] = None
    ) -> List[str]:
        """
        从在线阅读页面逐页截取高清截图。

        参数:
            read_url: 在线阅读页面 URL
            standard_id: 标准编号
            standard_name: 规范名称

        返回: 截图文件路径列表
        """
        logger.info(f"开始截屏: {read_url}")

        page = await self.context.new_page()
        screenshot_paths = []

        try:
            await page.goto(read_url, timeout=PAGE_LOAD_TIMEOUT,
                           wait_until="networkidle")
            await asyncio.sleep(2)  # 等待 JS 渲染完成

            # 获取总页数
            total_pages = await self._get_total_pages(page)
            logger.info(f"检测到总页数: {total_pages}")

            if total_pages == 0:
                total_pages = 1  # 至少截一页

            # 临时目录存储截图
            temp_dir = tempfile.mkdtemp(prefix="openstd_")

            for page_num in range(1, total_pages + 1):
                logger.info(f"截取第 {page_num}/{total_pages} 页...")

                # 翻到指定页
                if page_num > 1:
                    await self._navigate_to_page(page, page_num)

                # 等待页面渲染
                await asyncio.sleep(PAGE_RENDER_WAIT)

                # 找到内容区域并截图
                content_area = await self._find_content_area(page)

                if content_area:
                    screenshot_path = os.path.join(temp_dir, f"page_{page_num:04d}.png")
                    await content_area.screenshot(path=screenshot_path, type="png")
                else:
                    # 找不到内容区域，全页截图
                    screenshot_path = os.path.join(temp_dir, f"page_{page_num:04d}.png")
                    await page.screenshot(path=screenshot_path, full_page=False)

                screenshot_paths.append(screenshot_path)

            return screenshot_paths

        except Exception as e:
            logger.error(f"截屏异常: {e}")
            return screenshot_paths
        finally:
            await page.close()

    # ─── 内部方法 ──────────────────────────────────────────────────

    async def _get_total_pages(self, page) -> int:
        """从页面中提取总页数。"""
        page_indicators = [
            r"(\d+)\s*/\s*(\d+)\s*页",      # "1 / 150 页"
            r"第\s*(\d+)\s*/\s*(\d+)\s*页",  # "第 1/150 页"
            r"共\s*(\d+)\s*页",               # "共 150 页"
            r"(\d+)\s*of\s*(\d+)",            # "1 of 150"
            r"total[:\s]*(\d+)",              # "total: 150"
        ]

        try:
            page_text = await page.inner_text("body")
            for pattern in page_indicators:
                match = re.search(pattern, page_text, re.IGNORECASE)
                if match:
                    groups = match.groups()
                    if len(groups) == 2:
                        return int(groups[1])
                    else:
                        return int(groups[0])
        except Exception:
            pass

        # 尝试通过输入框获取
        try:
            total_input = await page.query_selector(
                "input[max], [data-total], [aria-valuemax], #totalPages"
            )
            if total_input:
                for attr in ["max", "data-total", "aria-valuemax"]:
                    val = await total_input.get_attribute(attr)
                    if val and val.isdigit():
                        return int(val)
                text = await total_input.input_value() if total_input else ""
                if text.isdigit():
                    return int(text)
        except Exception:
            pass

        return 0

    async def _navigate_to_page(self, page, target_page: int):
        """导航到指定页码。"""
        # 尝试方法 1：页码输入框
        try:
            page_input = await page.query_selector(
                "input[type='text'][value], input.page-num, input#pageNum, "
                "input[aria-label*='页码'], input[placeholder*='页码']"
            )
            if page_input:
                await page_input.click()
                await page_input.fill("")
                await page_input.fill(str(target_page))
                await page_input.press("Enter")
                await asyncio.sleep(PAGE_RENDER_WAIT)
                return
        except Exception:
            pass

        # 尝试方法 2：点击翻页按钮
        try:
            next_btn = await page.query_selector(
                "button:has-text('下一页'), a:has-text('下一页'), "
                "button.next-page, .page-next, [aria-label='Next page']"
            )
            if next_btn:
                # 多次点击直到到达目标页
                current = target_page - 1  # 假设从首页开始
                for _ in range(current):
                    await next_btn.click()
                    await asyncio.sleep(0.5)
                return
        except Exception:
            pass

        # 尝试方法 3：通过 URL 参数跳转
        try:
            current_url = page.url
            if "?" in current_url:
                new_url = re.sub(r"([?&]page=)\d+", rf"\g<1>{target_page}", current_url)
            else:
                new_url = f"{current_url}?page={target_page}"
            await page.goto(new_url, timeout=PAGE_LOAD_TIMEOUT)
        except Exception:
            logger.warning(f"无法导航到第 {target_page} 页")

    async def _find_content_area(self, page):
        """找到页面中的核心内容区域。"""
        content_selectors = [
            ".page-content", "#page-content",
            ".document-viewer", "#document-viewer",
            ".pdf-viewer", ".reader-content",
            ".main-content", "#content",
            ".viewer-container", "#viewer",
            "iframe#reader", "iframe.viewer",
        ]

        for selector in content_selectors:
            try:
                el = await page.query_selector(selector)
                if el:
                    # 如果是 iframe，切入其中
                    tag = await el.evaluate("el => el.tagName.toLowerCase()")
                    if tag == "iframe":
                        frame = await el.content_frame()
                        if frame:
                            # 获取 iframe 内 body
                            body = await frame.query_selector("body")
                            if body:
                                return body
                    return el
            except Exception:
                continue

        return None


# ─── PDF 合成 ─────────────────────────────────────────────────────

def stitch_screenshots_to_pdf(
    screenshot_paths: List[str],
    output_path: str,
) -> bool:
    """
    将多张截图合成为单个 PDF 文件。

    使用 PyMuPDF 将 PNG 截图逐页插入 PDF。

    参数:
        screenshot_paths: 截图文件路径列表（按页码排序）
        output_path: 输出 PDF 文件路径

    返回: 成功 True，失败 False
    """
    if not HAS_PYMUPDF:
        logger.error(ERR_PYMUPDF_NOT_INSTALLED)
        return False

    if not screenshot_paths:
        logger.error("无截图文件可供合成")
        return False

    try:
        doc = fitz.open()  # 创建空白 PDF

        for i, img_path in enumerate(screenshot_paths):
            logger.info(f"合成第 {i+1}/{len(screenshot_paths)} 页: {img_path}")

            # 以图片方式打开
            img_doc = fitz.open(img_path)
            # 将图片页转换为 PDF 页
            rect = img_doc[0].rect
            page = doc.new_page(width=rect.width, height=rect.height)

            # 将图片渲染到新页上
            pix = img_doc[0].get_pixmap()
            img_bytes = pix.tobytes("png")

            # 在页面中插入图片
            page.insert_image(page.rect, stream=img_bytes)

            img_doc.close()

        # 保存 PDF
        doc.save(output_path, garbage=4, deflate=True)
        doc.close()

        logger.info(f"PDF 合成成功: {output_path}")
        return True

    except Exception as e:
        logger.error(f"PDF 合成失败: {e}")
        return False


# ─── 顶层接口 ─────────────────────────────────────────────────────

async def search_and_screenshot(
    query: str,
    headless: bool = True,
) -> Dict:
    """
    国家标准全文公开系统通道主入口。

    参数:
        query: 用户原始查询
        headless: 是否使用无头模式

    返回:
        dict with keys: success, standard_id, standard_name, filename,
                        file_path, channel, candidates, error
    """
    if not HAS_PYMUPDF:
        return {
            "success": False,
            "standard_id": "",
            "standard_name": None,
            "filename": None,
            "file_path": None,
            "channel": "国家标准全文公开系统",
            "candidates": [],
            "error": ERR_PYMUPDF_NOT_INSTALLED,
        }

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
            "channel": "国家标准全文公开系统",
            "candidates": [],
            "error": "无法从查询中提取规范编号",
        }

    # 检查是否为 GB 类型（该系统主要覆盖强制性国家标准）
    norm_prefix = parsed.get("prefix", "").upper()
    if norm_prefix not in ("GB", "GBZ"):
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "国家标准全文公开系统",
            "candidates": [],
            "error": f"该系统仅支持强制性国家标准(GB)，当前类型为 {norm_prefix}",
        }

    scraper = OpenStdScraper(headless=headless)

    try:
        await scraper.start()

        # 1. 搜索规范
        search_result = await scraper.search_standard(standard_id)
        if not search_result:
            return {
                "success": False,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": None,
                "file_path": None,
                "channel": "国家标准全文公开系统",
                "candidates": [],
                "error": "在国家标准全文公开系统中未找到该规范",
            }

        detail_url = search_result["detail_url"]

        # 2. 检查是否有下载按钮
        can_download, resource_url = await scraper.check_download_availability(detail_url)

        if can_download:
            # 直接下载模式（使用 httpx 下载 PDF）
            logger.info(f"发现下载链接: {resource_url}")
            filename = format_filename(standard_id, standard_name, "现行")
            inbox_dir = ensure_inbox_dir()
            file_path = os.path.join(inbox_dir, filename)

            async with httpx.AsyncClient(
                timeout=120, follow_redirects=True,
                headers={"User-Agent": USER_AGENT, "Referer": detail_url}
            ) as client:
                response = await client.get(resource_url)
                if response.status_code == 200:
                    with open(file_path, "wb") as f:
                        f.write(response.content)
                    file_size = f"{len(response.content) / (1024*1024):.1f} MB"
                    return {
                        "success": True,
                        "standard_id": standard_id,
                        "standard_name": standard_name,
                        "filename": filename,
                        "file_path": file_path,
                        "channel": "国家标准全文公开系统（直接下载）",
                        "candidates": [],
                        "error": None,
                        "file_size": file_size,
                    }

            # 下载失败，转入截图模式
            logger.warning("直接下载失败，切换至截屏合成模式")

        # 3. 截屏合成模式
        read_url = resource_url  # 可能是在线阅读 URL
        logger.info(f"截屏合成模式: {read_url}")

        screenshot_paths = await scraper.screenshot_standard(
            read_url, standard_id, standard_name
        )

        if not screenshot_paths:
            return {
                "success": False,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": None,
                "file_path": None,
                "channel": "国家标准全文公开系统",
                "candidates": [{
                    "standard_id": standard_id,
                    "title": standard_name or "",
                    "url": detail_url,
                    "source": "openstd.samr.gov.cn",
                    "note": "截屏失败",
                }],
                "error": ERR_SCREENSHOT_FAILED,
            }

        # 4. 合成 PDF
        filename = format_filename(standard_id, standard_name, "现行")
        inbox_dir = ensure_inbox_dir()
        file_path = os.path.join(inbox_dir, filename)

        stitch_success = stitch_screenshots_to_pdf(screenshot_paths, file_path)

        # 清理临时截图
        temp_dir = os.path.dirname(screenshot_paths[0]) if screenshot_paths else ""
        for p in screenshot_paths:
            try:
                os.remove(p)
            except Exception:
                pass
        if temp_dir:
            try:
                os.rmdir(temp_dir)
            except Exception:
                pass

        if stitch_success:
            file_size = ""
            try:
                file_size = f"{os.path.getsize(file_path) / (1024*1024):.1f} MB"
            except Exception:
                pass
            return {
                "success": True,
                "standard_id": standard_id,
                "standard_name": standard_name,
                "filename": filename,
                "file_path": file_path,
                "channel": "国家标准全文公开系统（截屏合成）",
                "candidates": [],
                "error": None,
                "file_size": file_size,
            }

        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "国家标准全文公开系统",
            "candidates": [{
                "standard_id": standard_id,
                "title": standard_name or "",
                "url": detail_url,
                "source": "openstd.samr.gov.cn",
                "note": "PDF 合成失败",
            }],
            "error": ERR_SCREENSHOT_FAILED,
        }

    except RuntimeError as e:
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "国家标准全文公开系统",
            "candidates": [],
            "error": str(e),
        }
    finally:
        await scraper.stop()


# ─── 同步包装器 ───────────────────────────────────────────────────

def search_and_screenshot_sync(query: str, headless: bool = True) -> Dict:
    """同步包装器。"""
    return asyncio.run(search_and_screenshot(query, headless=headless))


# ─── 测试入口 ─────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        result = await search_and_screenshot(
            "GB 50010-2010 混凝土结构设计规范",
            headless=True
        )
        print(f"结果: {'成功' if result['success'] else '失败'}")
        print(f"通道: {result.get('channel', 'N/A')}")
        print(f"文件: {result.get('filename', 'N/A')}")
        print(f"路径: {result.get('file_path', 'N/A')}")
        print(f"错误: {result.get('error', 'N/A')}")

    asyncio.run(main())
