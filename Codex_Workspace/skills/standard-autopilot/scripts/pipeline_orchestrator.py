#!/usr/bin/env python3
"""
pipeline_orchestrator.py — 下载+提取编排器
==========================================
阶段3: 读取 download_manifest.json → 逐文件下载到 00_Inbox →
      批量触发 doc-extractor batch_process.py → 监控进度 → 输出日志

下载策略:
  - ≤50MB: 直接下载 (bdpan download)
  - >50MB: 后台 nohup + 轮询
  - 并发数: 1 (避免 API 限流)

提取策略:
  - 每下载完 5 个文件触发一次 process_inbox()
  - 失败文件记录到 error log
"""

import os, sys, json, subprocess, time, shutil
from pathlib import Path
from datetime import datetime
from typing import Optional

# ============================================================
# 路径初始化
# ============================================================

# 统一路径管理（含跨技能导入: standard-namer, file-detector）
from utils import script_dir, add_skill_paths
SCRIPT = script_dir(__file__)
add_skill_paths(SCRIPT, "standard-namer", "file-detector")

from config import (
    INBOX_DIR, AUTOPILOT_CACHE, DOWNLOAD_MANIFEST,
    PIPELINE_LOG, BATCH_PROCESS_SCRIPT, AI_KB_DIR, ARCHIVE_DIR
)

# ============================================================
# 常量
# ============================================================

BATCH_SIZE = 5            # 每下载几个触发一次提取
SMALL_FILE_MB = 50        # 小文件阈值
BDPAN_TIMEOUT_SMALL = 300  # 小文件下载超时(秒)

# 已存在于 Archive 的文件跳过
EXISTING_NAMES: set = set()


# ============================================================
# 日志
# ============================================================

class PipelineLogger:
    """管线日志记录（逐行写入，进程崩溃不丢日志）。"""
    def __init__(self, log_path: str):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        # 清空旧日志（新运行覆盖）
        self._file = open(self.log_path, 'w', encoding='utf-8')

    def log(self, msg: str, level: str = "INFO"):
        ts = datetime.now().strftime('%H:%M:%S')
        line = f"[{ts}] [{level}] {msg}"
        print(line, flush=True)
        self._file.write(line + '\n')
        self._file.flush()

    def flush(self):
        self._file.flush()

    def close(self):
        self._file.close()


logger: Optional[PipelineLogger] = None


def _log(msg: str, level: str = "INFO"):
    """安全日志：logger 未初始化时直接 print。"""
    if logger:
        logger.log(msg, level)
    else:
        print(f"[{level}] {msg}", flush=True)


# ============================================================
# 下载操作
# ============================================================

def _run_bdpan(args: list, timeout: int = 300) -> tuple[bool, str]:
    """执行 bdpan 命令。"""
    cmd = ['bdpan'] + args
    try:
        result = subprocess.run(
            cmd, capture_output=True, timeout=timeout,
            encoding='utf-8', errors='replace',
        )
        stdout = (result.stdout or '').strip()
        stderr = (result.stderr or '').strip()
        return result.returncode == 0, stdout + '\n' + stderr
    except subprocess.TimeoutExpired:
        return False, "超时"
    except FileNotFoundError:
        return False, "bdpan 未安装"


def download_file(bdpan_path: str, local_name: str, size_mb: float = 0) -> bool:
    """
    下载单个文件到 00_Inbox。

    Args:
        bdpan_path: 百度网盘路径
        local_name: 本地保存的文件名
        size_mb: 文件大小 (MB), 0 = 未知

    Returns: True if success
    """
    local_path = INBOX_DIR / local_name

    # 幂等性：已存在则跳过
    if local_path.exists():
        existing_size = local_path.stat().st_size / 1048576
        if size_mb > 0 and abs(existing_size - size_mb) < 1:  # 大小相近
            _log(f"  ⏭ 已存在: {local_name} ({existing_size:.1f}MB)", "SKIP")
            return True

    if size_mb > SMALL_FILE_MB:
        # ---- 大文件：后台下载 ----
        _log(f"  📥 后台下载: {local_name} ({size_mb:.1f}MB)", "DOWNLOAD")
        ok, output = _run_bdpan(
            ['download', bdpan_path, str(local_path)],
            timeout=max(600, int(size_mb / 50 * 60)))  # 按大小估算超时
        if ok:
            _log(f"  ✅ 下载完成: {local_name}", "SUCCESS")
            return True
        else:
            _log(f"  ❌ 下载失败: {local_name} — {output[:100]}", "ERROR")
            return False
    else:
        # ---- 小文件：直接下载 ----
        _log(f"  📥 下载: {local_name} ({size_mb:.1f}MB)", "DOWNLOAD")
        ok, output = _run_bdpan(
            ['download', bdpan_path, str(local_path)],
            timeout=BDPAN_TIMEOUT_SMALL)

        if ok:
            if local_path.exists():
                dl_size = local_path.stat().st_size / 1048576
                _log(f"  ✅ 下载完成: {local_name} ({dl_size:.1f}MB)", "SUCCESS")
                return True
            else:
                _log(f"  ❌ 下载失败(文件不存在): {local_name}", "ERROR")
                return False
        else:
            _log(f"  ❌ 下载失败: {local_name} — {output[:100]}", "ERROR")
            return False


# ============================================================
# 提取触发
# ============================================================

def trigger_extraction():
    """
    触发 batch_process.py 的 process_inbox() 函数处理当前 Inbox 文件。
    通过 subprocess 调用 CLI。
    """
    _log("🔧 触发文档提取管线...", "EXTRACT")

    # 检查 Inbox 是否有文件
    pending_files = list(INBOX_DIR.glob("*.pdf"))
    if not pending_files:
        _log("  ℹ️ Inbox 无待处理文件", "INFO")
        return True

    _log(f"  📋 Inbox 待处理: {len(pending_files)} 个文件")

    script = str(BATCH_PROCESS_SCRIPT)

    try:
        result = subprocess.run(
            [sys.executable, script],
            cwd=str(INBOX_DIR),
            capture_output=True,
            encoding='utf-8', errors='replace',
            timeout=1800,  # 30分钟超时
        )

        # 记录关键输出
        for line in result.stdout.splitlines():
            if any(kw in line.lower() for kw in ['error', 'fail', '成功', '完成', 'skip', 'warning']):
                _log(f"  {line.strip()}", "EXTRACT")

        if result.returncode == 0:
            _log(f"  ✅ 提取完成", "SUCCESS")
            return True
        else:
            _log(f"  ⚠️ 提取返回非 0: {result.returncode}", "WARN")
            return False

    except subprocess.TimeoutExpired:
        _log(f"  ⚠️ 提取超时 (30分钟)", "WARN")
        return False
    except Exception as e:
        _log(f"  ❌ 提取异常: {e}", "ERROR")
        return False


# ============================================================
# 主编排流程
# ============================================================

def process_file_with_quality_route(pdf_path: Path, info: dict = None) -> dict:
    """
    单个文件的智能处理：质量比对 + 类型检测 + 路由提取。

    Args:
        pdf_path: Inbox 中的 PDF 文件
        info: 可选 {standard_code, category, expected_pages}

    Returns:
        {status, decision, grade, route, md_path}
    """
    from quality_selector import compare_and_decide
    from standard_namer import parse_filename

    # 解析标准编号
    code = info.get('standard_code', '') if info else ''
    if not code:
        parsed = parse_filename(pdf_path.stem)
        if parsed and parsed.get('series') and parsed.get('number'):
            code = f"{parsed['series']}{parsed['number']}"

    # ---- 阶段 A: 质量比对 ----
    compare_info = {
        'standard_code': code,
        'category': (info or {}).get('category', 'default'),
        'expected_pages': (info or {}).get('expected_pages', 200),
    }
    result = compare_and_decide(pdf_path, compare_info)

    decision = result['decision']
    _log(f"  🔬 质量比对: {decision.upper()} — {result['reason']}")
    _log(f"     新版 {result['new_quality'].grade}级 ({result['new_score']:.3f})"
               + (f" vs 旧版 {result['old_quality'].grade}级 ({result['old_score']:.3f})"
                  if result['old_score'] else ""))

    # ---- 执行决策 ----
    if decision == 'keep' and result['old_pdf_path']:
        # 旧版更好，删新版
        _log(f"  🗑 删除新版(不如旧版): {pdf_path.name}")
        try:
            pdf_path.unlink()
        except Exception:
            pass
        return {"status": "keep_old", "decision": decision, "reason": result['reason']}

    if decision == 'replace' and result['old_pdf_path']:
        # 新版更好，删旧版 Archive + AI_KB
        _log(f"  🔄 替换旧版: {Path(result['old_pdf_path']).name}")
        try:
            # 删旧 PDF
            Path(result['old_pdf_path']).unlink(missing_ok=True)
            # 找并删旧 MD
            old_stem = Path(result['old_pdf_path']).stem
            for md in AI_KB_DIR.rglob(f"*{old_stem}*.md"):
                md.unlink(missing_ok=True)
                _log(f"  🗑 删除旧 MD: {md.name}")
        except Exception as e:
            _log(f"  ⚠️ 清理旧版失败: {e}")

    if decision == 'both':
        _log(f"  ⚡ 质量相近，一并处理")

    # ---- 阶段 B: 类型检测 + 路由提取 ----
    route = detect_and_extract(pdf_path, code)
    return {"status": f"extracted_{route}", "decision": decision, "route": route}


def detect_and_extract(pdf_path: Path, code: str = "") -> str:
    """
    检测 PDF 类型并路由提取。

    Returns: 'vector' | 'ocr' | 'vlm' | 'skip'
    """
    # 1. file-detector 判定类型
    try:
        from file_detector import detect_pdf_type
        detection = detect_pdf_type(str(pdf_path))
    except ImportError:
        _log(f"  ⚠️ file-detector 不可用，默认走 pdfplumber")
        detection = None

    if detection:
        _log(f"  📋 类型: {detection.file_type} | 页数: {detection.page_count} | "
                    f"字符/页: {detection.avg_text_per_page:.0f}")

        # 矢量版 → pdfplumber 走 batch_process
        if detection.file_type == '矢量版':
            _log(f"  ➡ 路由: pdfplumber 提取")
            result = process_single_via_batch(pdf_path)
            return 'vector' if result else 'skip'

        # 扫描件 → 判断 OCR 时间
        ocr_mins = detection.page_count * 0.2  # OCR_RATE_PER_PAGE

        if ocr_mins <= 20:
            # 小扫描件 → OCR
            _log(f"  ➡ 路由: pytesseract OCR ({ocr_mins:.0f}分钟)")
            result = process_single_via_batch(pdf_path)
            return 'ocr' if result else 'skip'
        else:
            # 大扫描件 → VLM
            _log(f"  ➡ 路由: VLM 全文提取 ({ocr_mins:.0f}分钟)")
            result = process_single_via_vlm(pdf_path)
            return 'vlm' if result else 'skip'

    # fallback: 直接走 batch_process
    _log(f"  ➡ 路由: batch_process (无 file-detector)")
    result = process_single_via_batch(pdf_path)
    return 'vector' if result else 'skip'


def process_single_via_batch(pdf_path: Path) -> bool:
    """调用 batch_process.process_single_file 处理单个文件。"""
    try:
        sys.path.insert(0, str(Path(str(BATCH_PROCESS_SCRIPT)).parent))
        from batch_process import process_single_file
        result = process_single_file(str(pdf_path), skip_drawings=False)
        if result and result.get('status') == 'success':
            _log(f"  ✅ 提取完成: {result.get('content_length', 0)} 字 → {result.get('md_path', '?')}")
            return True
        else:
            status = result.get('status', '?') if result else 'None'
            _log(f"  ⚠️ 提取返回: {status}")
            return False
    except Exception as e:
        _log(f"  ❌ batch_process 失败: {e}")
        return False


def process_single_via_vlm(pdf_path: Path) -> bool:
    """调用 vlm-table-extractor 做全文 VLM 提取。"""
    try:
        vlm_script_dir = Path(str(BATCH_PROCESS_SCRIPT)).parents[2] / "vlm-table-extractor" / "scripts"
        sys.path.insert(0, str(vlm_script_dir))
        from vlm_extract import extract_full_text as vlm_fulltext

        content = vlm_fulltext(str(pdf_path), max_pages=None, output_dir=None)
        if not content:
            _log(f"  ❌ VLM 提取无结果")
            return False

        # 保存到 AI_KB
        import re
        md_name = pdf_path.stem + "_vlm_fulltext.md"
        # 简单分类
        category = "99_General"
        filename_stem = pdf_path.stem.lower()
        if any(k in filename_stem for k in ['结构', '混凝土', '抗震']):
            category = "02_Structure"
        elif any(k in filename_stem for k in ['地基', '基础', '基坑']):
            category = "01_Foundation"
        elif any(k in filename_stem for k in ['消防', '防火']):
            category = "13_Fire_Safety"
        elif any(k in filename_stem for k in ['暖通', '通风', '空调', '节能']):
            category = "06_HVAC"
        elif any(k in filename_stem for k in ['电气']):
            category = "05_Electrical"
        elif any(k in filename_stem for k in ['给水', '排水', '水']):
            category = "07_Plumbing"
        elif any(k in filename_stem for k in ['安全', '施工']):
            category = "14_Safety"

        out_dir = AI_KB_DIR / "Technical_Standards" / "CN_Standards" / category
        out_dir.mkdir(parents=True, exist_ok=True)
        md_path = out_dir / md_name
        md_path.write_text(content, encoding='utf-8')
        _log(f"  ✅ VLM 提取完成: {len(content)} 字 → {md_path}")
        return True
    except ImportError as e:
        _log(f"  ❌ VLM 模块导入失败: {e}")
        return False
    except Exception as e:
        _log(f"  ❌ VLM 提取异常: {e}")
        return False


def run_pipeline(manifest_path: str = None, max_downloads: int = None,
                 skip_extraction: bool = False, dry_run: bool = False,
                 batch_size: int = 5, quality_mode: bool = True):
    """
    执行下载+提取编排。

    Args:
        manifest_path: download_manifest.json 路径
        max_downloads: 最多下载文件数 (None=全部)
        skip_extraction: 跳过提取阶段
        dry_run: 试运行模式
        quality_mode: 启用质量比对 (默认 True)
    """
    global logger
    logger = PipelineLogger(str(PIPELINE_LOG))

    manifest_path = manifest_path or str(DOWNLOAD_MANIFEST)
    manifest_file = Path(manifest_path)

    if not manifest_file.exists():
        _log(f"❌ manifest 不存在: {manifest_path}", "ERROR")
        return

    manifest = json.loads(manifest_file.read_text(encoding='utf-8'))
    matched = manifest.get('matched', [])

    if not matched:
        _log("ℹ️ manifest 中无匹配文件，无需下载", "INFO")
        return

    # 按优先级排序
    matched.sort(key=lambda x: x.get('priority_score', 0), reverse=True)

    total = len(matched)
    if max_downloads:
        matched = matched[:max_downloads]

    _log(f"\n🚀 阶段3: 下载+提取编排开始")
    _log(f"  总计: {total} 个待下载 (本次处理 {len(matched)})")
    _log(f"  模式: {'试运行(不下载)' if dry_run else '正式运行'}")
    _log(f"  质量比对: {'启用' if quality_mode else '禁用'}")
    _log(f"  Inbox: {INBOX_DIR}")

    # 确保 Inbox 目录存在
    INBOX_DIR.mkdir(parents=True, exist_ok=True)

    # 如果是质量比对模式且文件已下载（直接从 Inbox 处理）
    if quality_mode and not dry_run:
        inbox_pdfs = sorted(INBOX_DIR.glob("*.pdf"))
        if inbox_pdfs:
            _log(f"\n📊 Inbox 文件数: {len(inbox_pdfs)}")
            stats = {"replace": 0, "keep": 0, "both": 0, "new_only": 0,
                     "vector": 0, "ocr": 0, "vlm": 0, "error": 0}

            for i, pdf in enumerate(inbox_pdfs):
                _log(f"\n━━━ [{i+1}/{len(inbox_pdfs)}] {pdf.name[:50]} ━━━")

                # 从 manifest 中查找对应信息
                item_info = None
                for item in matched:
                    if item.get('bdpan_name', '') == pdf.name or \
                       pdf.stem in item.get('bdpan_name', ''):
                        item_info = item
                        break

                info = {
                    'standard_code': (item_info or {}).get('standard_code', ''),
                    'category': (item_info or {}).get('category', 'default'),
                }

                try:
                    result = process_file_with_quality_route(pdf, info)
                    decision = result.get('decision', '?')
                    route = result.get('route', 'skip')
                    stats[decision] = stats.get(decision, 0) + 1
                    if result['status'].startswith('extracted'):
                        stats[route] = stats.get(route, 0) + 1
                except Exception as e:
                    _log(f"  ❌ 处理异常: {e}")
                    stats['error'] += 1

            _log(f"\n{'='*50}")
            _log(f"✅ 质量比对 + 提取完成")
            _log(f"  替换: {stats.get('replace',0)} | 保留旧版: {stats.get('keep',0)} | 并存: {stats.get('both',0)} | 全新: {stats.get('new_only',0)}")
            _log(f"  路由: 矢量{stats.get('vector',0)} | OCR{stats.get('ocr',0)} | VLM{stats.get('vlm',0)} | 失败{stats['error']}")

            logger.flush()
            return

    # 传统下载流程（文件尚未下载时）
    success_downloads = 0
    failed_downloads = 0
    failed_list = []

    for i, item in enumerate(matched):
        code = item['standard_code']
        name = item.get('standard_name', '')
        bdpan_path = item['bdpan_path']
        bdpan_name = item.get('bdpan_name', Path(bdpan_path).name)

        _log(f"\n━━━ [{i+1}/{len(matched)}] {code} ({name[:30]}) ━━━")

        if dry_run:
            _log(f"  📋 将下载: {bdpan_name} ({item.get('size_mb', '?')}MB)")
            _log(f"     → {INBOX_DIR / bdpan_name}")
            continue

        # 下载
        success = download_file(bdpan_path, bdpan_name, item.get('size_mb', 0))

        if success:
            success_downloads += 1
        else:
            failed_downloads += 1
            failed_list.append({
                "standard_code": code,
                "standard_name": name,
                "bdpan_name": bdpan_name,
            })

        # 每 BATCH_SIZE 个触发一次提取
        if not skip_extraction and (i + 1) % batch_size == 0:
            _log(f"\n  --- 触发第 {(i + 1) // batch_size} 批提取 ---")
            trigger_extraction()

        time.sleep(1)

    if not dry_run:
        if not skip_extraction and len(matched) % batch_size != 0:
            _log(f"\n  --- 最后一批提取 ---")
            trigger_extraction()

        _log(f"\n{'='*50}")
        _log(f"✅ 阶段3 完成")
        _log(f"  下载成功: {success_downloads}")
        _log(f"  下载失败: {failed_downloads}")
        if failed_list:
            _log(f"  失败清单:")
            for f in failed_list:
                _log(f"    - {f['standard_code']}: {f['bdpan_name']}")

    logger.flush()
    return failed_list


# ============================================================
# CLI 入口
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description='下载+提取编排器')
    parser.add_argument('--manifest', default=str(DOWNLOAD_MANIFEST),
                        help='download_manifest.json 路径')
    parser.add_argument('--max-downloads', type=int, default=None,
                        help='最多下载文件数')
    parser.add_argument('--skip-extraction', action='store_true',
                        help='跳过提取阶段')
    parser.add_argument('--dry-run', action='store_true',
                        help='试运行（不实际下载）')
    parser.add_argument('--batch-size', type=int, default=BATCH_SIZE,
                        help='每批提取前的下载数')
    args = parser.parse_args()

    # 允许通过环境变量覆盖批大小
    batch_size = int(os.environ.get('AUTOPILOT_BATCH_SIZE', args.batch_size))

    run_pipeline(
        manifest_path=args.manifest,
        max_downloads=args.max_downloads,
        skip_extraction=args.skip_extraction,
        dry_run=args.dry_run,
        batch_size=batch_size,
    )


if __name__ == '__main__':
    main()
