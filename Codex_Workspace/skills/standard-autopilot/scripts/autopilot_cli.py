#!/usr/bin/env python3
"""
autopilot_cli.py — 规范库全链路自动驾驶 主入口
==============================================
三阶段管线编排：
  --full          完整运行: 分析 → 匹配 → 下载+提取
  --analyze-only  仅分析
  --analyze       分析
  --match         网盘匹配 (自动加载分析结果)
  --download      下载+提取 (自动加载匹配结果)
  --dry-run       试运行 (不下载)
  --from-report   从已有 gap_report.json 继续
"""

import os, sys, json, argparse
from pathlib import Path

# ============================================================
# 路径初始化
# ============================================================

# 统一路径管理
from utils import script_dir, add_skill_paths
SCRIPT = script_dir(__file__)
add_skill_paths(SCRIPT)

from config import (
    GAP_REPORT_PATH, BD_INDEX_CACHE, DOWNLOAD_MANIFEST,
    AUTOPILOT_CACHE, CN_STANDARDS_ARCHIVE, CN_STANDARDS_KB,
    PIPELINE_LOG
)


def print_banner():
    print("""
╔══════════════════════════════════════════╗
║  🚀 standard-autopilot v1.0             ║
║  规范库全链路自动驾驶                     ║
║  分析 → 匹配 → 下载 → 提取              ║
╚══════════════════════════════════════════╝
""")


def print_config():
    """打印当前管线配置。"""
    print(f"📂 配置信息:")
    print(f"   归档库: {CN_STANDARDS_ARCHIVE}")
    print(f"   知识库: {CN_STANDARDS_KB}")
    print(f"   缓存目录: {AUTOPILOT_CACHE}")
    print(f"   分析报告: {GAP_REPORT_PATH}")
    print(f"   网盘索引: {BD_INDEX_CACHE}")
    print(f"   下载清单: {DOWNLOAD_MANIFEST}")
    print(f"   运行日志: {PIPELINE_LOG}")
    print()


def main():
    parser = argparse.ArgumentParser(
        description='standard-autopilot — 规范库全链路自动驾驶',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python autopilot_cli.py --full                 # 完整三阶段运行
  python autopilot_cli.py --analyze-only         # 仅分析
  python autopilot_cli.py --analyze --match      # 分析 + 匹配 (不下载)
  python autopilot_cli.py --analyze --match --dry-run  # 试运行
  python autopilot_cli.py --from-report gap_report.json --download  # 从已有报告继续
  python autopilot_cli.py --match --from-index bdpan_index.json     # 使用外部索引
"""
    )

    # 阶段控制
    parser.add_argument('--full', action='store_true',
                        help='完整三阶段运行 (分析 → 匹配 → 下载)')
    parser.add_argument('--analyze', action='store_true',
                        help='阶段1: 深度分析')
    parser.add_argument('--analyze-only', action='store_true',
                        help='仅分析，不匹配不下载')
    parser.add_argument('--match', action='store_true',
                        help='阶段2: 网盘匹配')
    parser.add_argument('--download', action='store_true',
                        help='阶段3: 下载 + 提取')

    # 路径覆盖
    parser.add_argument('--archive-dir', default=None,
                        help='归档 PDF 目录 (覆盖默认)')
    parser.add_argument('--kb-dir', default=None,
                        help='知识库 MD 目录 (覆盖默认)')
    parser.add_argument('--master', default=None,
                        help='主目录 CSV (覆盖内置)')
    parser.add_argument('--from-report', default=None,
                        help='使用已有的 gap_report.json')
    parser.add_argument('--from-index', default=None,
                        help='使用已有的网盘索引 JSON')
    parser.add_argument('--from-manifest', default=None,
                        help='使用已有的 download_manifest.json')

    # 选项
    parser.add_argument('--dry-run', action='store_true',
                        help='试运行 (匹配但不下载)')
    parser.add_argument('--refresh-index', action='store_true',
                        help='强制刷新百度网盘索引')
    parser.add_argument('--skip-extraction', action='store_true',
                        help='跳过提取阶段')
    parser.add_argument('--max-downloads', type=int, default=None,
                        help='最多下载文件数')
    parser.add_argument('--no-excel', action='store_true',
                        help='不生成 Excel 报告')

    args = parser.parse_args()
    print_banner()
    print_config()

    # 确保缓存目录存在
    AUTOPILOT_CACHE.mkdir(parents=True, exist_ok=True)

    gap_report = None
    bdpan_index = None
    download_manifest = None

    # ---- 阶段1: 深度分析 ----
    if args.full or args.analyze or args.analyze_only:
        print("=" * 50)
        print("📊 阶段1: 深度分析")
        print("=" * 50)

        from analyzer import analyze, export_excel

        report = analyze(
            archive_dir=args.archive_dir,
            kb_dir=args.kb_dir,
            master_path=args.master,
        )

        # 保存报告
        report_path = args.from_report or str(GAP_REPORT_PATH)
        Path(report_path).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"📁 分析报告: {report_path}")

        if not args.no_excel:
            export_excel(report)

        gap_report = report

    else:
        # 尝试加载已有报告
        report_path = args.from_report or str(GAP_REPORT_PATH)
        if Path(report_path).exists():
            gap_report = json.loads(Path(report_path).read_text(encoding='utf-8'))
            print(f"📁 加载已有分析报告: {report_path}")
        elif args.match or args.download:
            print(f"❌ 无分析报告，请先运行: --analyze")
            return

    # ---- 阶段2: 网盘匹配 ----
    if args.full or args.match:
        if args.analyze_only:
            print("\n✅ 仅分析模式，跳过匹配和下载")
            return

        print("\n" + "=" * 50)
        print("🔍 阶段2: 网盘匹配")
        print("=" * 50)

        from bdpan_indexer import load_cached_index, match_with_gap_report

        idx_path = args.from_index or str(BD_INDEX_CACHE)
        bdpan_index = load_cached_index(
            cache_path=idx_path,
            force_refresh=args.refresh_index,
        )

        if gap_report:
            download_manifest = match_with_gap_report(gap_report, bdpan_index)

        if args.dry_run:
            print("\n📋 试运行模式 — 匹配结果:")
            print(f"   匹配成功: {download_manifest['summary']['matched']}")
            print(f"   未找到:   {download_manifest['summary']['not_found']}")
            print("\n   📄 匹配文件列表:")
            for item in download_manifest.get('matched', []):
                print(f"     {item['standard_code']}: {item['bdpan_name']} "
                      f"({item['size_mb']}MB) [{item['match_confidence']}]")

    # ---- 阶段3: 下载+提取 ----
    if args.full or args.download:
        if args.dry_run:
            return

        print("\n" + "=" * 50)
        print("📥 阶段3: 下载 + 提取")
        print("=" * 50)

        from pipeline_orchestrator import run_pipeline

        manifest_path = args.from_manifest or str(DOWNLOAD_MANIFEST)

        if args.from_manifest and not Path(manifest_path).exists():
            print(f"❌ manifest 不存在: {manifest_path}")
            return

        run_pipeline(
            manifest_path=manifest_path,
            max_downloads=args.max_downloads,
            skip_extraction=args.skip_extraction,
            dry_run=False,
        )

    # 完成
    print("\n" + "=" * 50)
    print("✅ standard-autopilot 管线结束")
    print(f"   分析报告: {GAP_REPORT_PATH}")
    print(f"   下载清单: {DOWNLOAD_MANIFEST}")
    print(f"   运行日志: {PIPELINE_LOG}")
    print("=" * 50)


if __name__ == '__main__':
    main()
