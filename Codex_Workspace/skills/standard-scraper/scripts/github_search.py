"""
GitHub / Gitee 开源仓库检索模块

在 GitHub 和 Gitee 公开代码仓库中通过 API 搜索规范 PDF 文件。
作为前三通道全部失败时的兜底方案。

通道优先级：3/3（兜底通道）
"""

import os
import sys
import re
import logging
from pathlib import Path
from typing import Optional, Dict, List

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import (
    parse_standard_query, filter_active_candidates, find_latest_version,
    format_filename, ensure_inbox_dir, is_pdf_url, normalize_standard_id,
    extract_year_from_id, determine_status,
)

logger = logging.getLogger(__name__)


# ─── 配置 ──────────────────────────────────────────────────────────

GITHUB_API_URL = "https://api.github.com"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")

GITEE_API_URL = "https://gitee.com/api/v5"
GITEE_TOKEN = os.environ.get("GITEE_TOKEN", "")

USER_AGENT = (
    "standard-scraper/1.0 (GitHub/Gitee open source standard document retrieval)"
)

SEARCH_TIMEOUT = 30  # 秒
DOWNLOAD_TIMEOUT = 120  # 秒

# GitHub 默认每页结果数
GITHUB_PER_PAGE = 30
GITEE_PER_PAGE = 20

# 错误信息
ERR_NO_RESULTS = "开源仓库中未找到该规范"
ERR_RATE_LIMITED = "API 速率限制，请稍后重试或提供 Token"
ERR_DOWNLOAD_FAILED = "PDF 文件下载失败"


# ─── GitHub 搜索 ──────────────────────────────────────────────────

def _github_headers() -> Dict[str, str]:
    """构建 GitHub API 请求头。"""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github.v3+json",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    return headers


async def search_github_code(
    standard_id: str, standard_name: Optional[str] = None
) -> List[Dict]:
    """
    在 GitHub 公开仓库中搜索规范文件。

    使用 GitHub Search Code API（无需 Token 也可搜索公开仓库）。

    参数:
        standard_id: 标准编号（如 "GB 50010-2010"）
        standard_name: 规范名称（可选，用于提高搜索精度）

    返回:
        候选列表，每条包含 standard_id, title, url, repo, status 等
    """
    # 构建搜索词（多轮尝试，逐步放宽）
    base_query = standard_id.replace(" ", " ")
    search_queries = []

    # 精确搜索：filename:pdf + 规范编号
    main_query = f'"{base_query}" filename:pdf'
    if standard_name:
        short_name = standard_name[:8] if len(standard_name) > 8 else standard_name
        main_query += f' "{short_name}"'
    search_queries.append(main_query)

    # 放宽搜索：规范编号 + 仓库描述关键词（面向程序员整理的规范库）
    search_queries.append(f'"{base_query}" AND (规范库 OR 标准大全 OR 规范合集 OR standard library)')
    search_queries.append(f'"{base_query}" extension:pdf')

    logger.info(f"GitHub 搜索词数量: {len(search_queries)}")

    headers = _github_headers()
    candidates = []

    for query_idx, search_query in enumerate(search_queries):
        if candidates:
            break  # 找到结果就不再继续

        logger.info(f"GitHub 搜索 [{query_idx+1}/{len(search_queries)}]: {search_query}")

        try:
            async with httpx.AsyncClient(timeout=SEARCH_TIMEOUT) as client:
                for page in range(1, 3):  # 每种查询最多搜2页
                    response = await client.get(
                        f"{GITHUB_API_URL}/search/code",
                        params={
                            "q": search_query,
                            "per_page": GITHUB_PER_PAGE,
                            "page": page,
                        },
                        headers=headers,
                    )

                    if response.status_code == 403:
                        logger.warning("GitHub API 速率限制")
                        break

                    if response.status_code != 200:
                        logger.warning(f"GitHub API 错误: {response.status_code}")
                        break

                    data = response.json()
                    items = data.get("items", [])

                    if not items:
                        break

                    for item in items:
                        repo_name = item.get("repository", {}).get("full_name", "")
                        path = item.get("path", "")
                        html_url = item.get("html_url", "")
                        name = item.get("name", path)

                        # 构建原始文件下载 URL
                        default_branch = item.get("repository", {}).get("default_branch", "master")
                        raw_url = (
                            f"https://raw.githubusercontent.com/{repo_name}"
                            f"/{default_branch}/{path}"
                        )

                        # 从文件名和路径中提取状态
                        text_for_status = f"{name} {path}"

                        candidate = {
                            "standard_id": normalize_standard_id(standard_id),
                            "title": name,
                            "url": raw_url,
                            "html_url": html_url,
                            "repo": repo_name,
                            "status": determine_status(text_for_status),
                            "source": f"GitHub ({repo_name})",
                            "year": extract_year_from_id(name),
                        }
                        candidates.append(candidate)

                    # 如果结果数少于 per_page，说明没有更多了
                    if len(items) < GITHUB_PER_PAGE:
                        break

            logger.info(f"GitHub 搜索 [{query_idx+1}] 结果数: {len(candidates)}")

        except httpx.TimeoutException:
            logger.warning(f"GitHub 搜索 [{query_idx+1}] 超时")
            continue
        except Exception as e:
            logger.error(f"GitHub 搜索 [{query_idx+1}] 异常: {e}")
            continue

    logger.info(f"GitHub 搜索完成，共找到 {len(candidates)} 条候选")
    return candidates


async def search_github_repos(
    standard_id: str
) -> List[Dict]:
    """
    在 GitHub 搜索包含规范相关描述的仓库。

    部分仓库虽不直接包含 PDF，但 readme 中有说明和链接。
    """
    search_query = f'"{standard_id}" 规范 OR 标准 OR standard'

    logger.info(f"GitHub 仓库搜索: {search_query}")

    headers = _github_headers()
    candidates = []

    try:
        async with httpx.AsyncClient(timeout=SEARCH_TIMEOUT) as client:
            response = await client.get(
                f"{GITHUB_API_URL}/search/repositories",
                params={
                    "q": search_query,
                    "per_page": 10,
                    "sort": "updated",
                },
                headers=headers,
            )

            if response.status_code != 200:
                logger.warning(f"GitHub 仓库搜索错误: {response.status_code}")
                return []

            data = response.json()
            items = data.get("items", [])

            for item in items:
                repo_name = item.get("full_name", "")
                description = item.get("description", "")
                html_url = item.get("html_url", "")

                # 这些仓库可能包含有价值的信息
                candidates.append({
                    "standard_id": standard_id,
                    "title": description or repo_name,
                    "url": html_url,
                    "html_url": html_url,
                    "repo": repo_name,
                    "status": "未知",
                    "source": f"GitHub Repo ({repo_name})",
                    "note": "仓库描述匹配，需手动检查是否有规范文件",
                })

            return candidates

    except Exception as e:
        logger.error(f"GitHub 仓库搜索异常: {e}")
        return []


# ─── Gitee 搜索 ───────────────────────────────────────────────────

def _gitee_headers() -> Dict[str, str]:
    """构建 Gitee API 请求头。"""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    return headers


def _gitee_params(base_params: Dict) -> Dict:
    """为 Gitee API 请求添加 Token（如已配置）。"""
    params = dict(base_params)
    if GITEE_TOKEN:
        params["access_token"] = GITEE_TOKEN
    return params


async def search_gitee_repos(
    standard_id: str, standard_name: Optional[str] = None
) -> List[Dict]:
    """
    在 Gitee 公开仓库中搜索规范文件。

    Gitee API 的 code search 功能有限，主要搜索仓库层面的描述和文件。
    """
    search_query = standard_id.replace(" ", " ")

    logger.info(f"Gitee 搜索: {search_query}")

    headers = _gitee_headers()
    candidates = []

    try:
        async with httpx.AsyncClient(timeout=SEARCH_TIMEOUT) as client:
            # 搜索仓库
            for page in range(1, 4):
                params = _gitee_params({
                    "q": search_query,
                    "per_page": GITEE_PER_PAGE,
                    "page": page,
                    "sort": "updated",
                })

                response = await client.get(
                    f"{GITEE_API_URL}/search/repositories",
                    params=params,
                    headers=headers,
                )

                if response.status_code != 200:
                    logger.warning(f"Gitee API 错误: {response.status_code}")
                    break

                data = response.json()
                if not isinstance(data, list) or not data:
                    break

                for item in data:
                    repo_name = item.get("full_name", "")
                    description = item.get("description", "")
                    html_url = item.get("html_url", "")

                    candidates.append({
                        "standard_id": standard_id,
                        "title": description or repo_name,
                        "url": html_url,
                        "html_url": html_url,
                        "repo": repo_name,
                        "status": "未知",
                        "source": f"Gitee ({repo_name})",
                        "note": "仓库匹配，需手动检查",
                    })

                if len(data) < GITEE_PER_PAGE:
                    break

            logger.info(f"Gitee 搜索结果数: {len(candidates)}")
            return candidates

    except httpx.TimeoutException:
        logger.warning("Gitee 搜索超时")
        return []
    except Exception as e:
        logger.error(f"Gitee 搜索异常: {e}")
        return []


# ─── 下载逻辑 ─────────────────────────────────────────────────────

async def download_from_url(url: str, file_path: str) -> bool:
    """
    从 URL 下载文件到指定路径。

    返回: 成功 True，失败 False
    """
    logger.info(f"下载文件: {url} -> {file_path}")

    headers = {"User-Agent": USER_AGENT}

    # GitHub 文件下载可能需要 Token
    if "github.com" in url and GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    try:
        async with httpx.AsyncClient(
            timeout=DOWNLOAD_TIMEOUT,
            follow_redirects=True,
            headers=headers,
        ) as client:
            response = await client.get(url)

            if response.status_code == 200:
                content = response.content

                # 验证是否为 PDF
                if content[:5] == b"%PDF-" or is_pdf_url(url):
                    os.makedirs(os.path.dirname(file_path) or ".", exist_ok=True)
                    with open(file_path, "wb") as f:
                        f.write(content)
                    logger.info(f"下载成功: {file_path}")
                    return True
                else:
                    logger.warning(f"文件不是 PDF: {url}")
                    return False
            else:
                logger.warning(f"下载失败: HTTP {response.status_code}")
                return False

    except Exception as e:
        logger.error(f"下载异常: {e}")
        return False


# ─── 顶层接口 ─────────────────────────────────────────────────────

async def search_and_download(
    query: str,
) -> Dict:
    """
    开源仓库检索通道主入口。

    在 GitHub 和 Gitee 公开仓库中搜索并下载规范文件。

    参数:
        query: 用户原始查询

    返回:
        dict with keys: success, standard_id, standard_name, filename,
                        file_path, channel, candidates, error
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
            "channel": "开源仓库",
            "candidates": [],
            "error": "无法从查询中提取规范编号",
        }

    # 1. GitHub 代码搜索（找 PDF 文件）
    github_candidates = await search_github_code(standard_id, standard_name)

    # 2. Gitee 仓库搜索
    gitee_candidates = await search_gitee_repos(standard_id, standard_name)

    # 3. GitHub 仓库搜索（补充）
    github_repo_candidates = await search_github_repos(standard_id)

    # 合并所有候选
    all_candidates = github_candidates + gitee_candidates + github_repo_candidates

    if not all_candidates:
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "开源仓库",
            "candidates": [],
            "error": ERR_NO_RESULTS,
        }

    # 4. 过滤废止规范
    active_candidates = filter_active_candidates(all_candidates)

    # 5. 过滤出有 URL 的（GitHub raw URL 可以直接下载）
    downloadable = [c for c in active_candidates if c.get("url")]

    if not downloadable:
        # 所有结果都无法直接下载，返回给用户手动处理
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "开源仓库",
            "candidates": active_candidates,
            "error": "找到匹配的仓库，但无直接 PDF 下载链接，需手动检查",
        }

    # 6. 版本选择
    if parsed.get("year"):
        target_year = parsed["year"]
        target_candidate = None
        for c in downloadable:
            if c.get("year") == target_year:
                target_candidate = c
                break
        if not target_candidate:
            target_candidate = downloadable[0]
    else:
        # 选最新版
        target_candidate = max(
            downloadable,
            key=lambda c: int(c.get("year") or "0")
        )

    # 7. 下载
    filename = format_filename(
        target_candidate.get("standard_id", standard_id),
        standard_name or target_candidate.get("title"),
        target_candidate.get("detected_status", "现行")
    )
    inbox_dir = ensure_inbox_dir()
    file_path = os.path.join(inbox_dir, filename)

    target_url = target_candidate.get("url", "")
    if not target_url:
        return {
            "success": False,
            "standard_id": standard_id,
            "standard_name": standard_name,
            "filename": None,
            "file_path": None,
            "channel": "开源仓库",
            "candidates": all_candidates,
            "error": "目标 URL 无效",
        }

    success = await download_from_url(target_url, file_path)

    if success:
        try:
            file_size = f"{os.path.getsize(file_path) / (1024*1024):.1f} MB"
        except Exception:
            file_size = "未知"
        return {
            "success": True,
            "standard_id": target_candidate.get("standard_id", standard_id),
            "standard_name": standard_name or target_candidate.get("title", ""),
            "filename": filename,
            "file_path": file_path,
            "channel": f"开源仓库 ({target_candidate.get('source', '')})",
            "candidates": all_candidates,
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
            "channel": "开源仓库",
            "candidates": all_candidates,
            "error": ERR_DOWNLOAD_FAILED,
        }


# ─── 同步包装器 ───────────────────────────────────────────────────

def search_and_download_sync(query: str) -> Dict:
    """同步包装器。"""
    return asyncio.run(search_and_download(query))


# ─── 测试入口 ─────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def main():
        result = await search_and_download("GB 50010-2010")
        print(f"结果: {'成功' if result['success'] else '失败'}")
        print(f"通道: {result.get('channel', 'N/A')}")
        print(f"文件: {result.get('filename', 'N/A')}")
        print(f"候选数: {len(result.get('candidates', []))}")
        print(f"错误: {result.get('error', 'N/A')}")

    asyncio.run(main())
