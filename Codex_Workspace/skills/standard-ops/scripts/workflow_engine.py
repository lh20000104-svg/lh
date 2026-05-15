"""
规范库运营官核心脚本 - standard-ops
功能：统一调度五大工具，实现规范库全生命周期管理

使用方式：
  python workflow_engine.py full    -t "入口目录"     # 全流程
  python workflow_engine.py precheck -t "入口目录"    # 仅预检
  python workflow_engine.py extract  -t "入口目录"    # 仅提取
  python workflow_engine.py audit-dedup -t "归档目录"  # 仅同编号去重
  python workflow_engine.py clean    -a "归档目录" -t "临时目录"  # 仅清理
"""

import os
import sys
import json
import subprocess
import argparse
from datetime import datetime
from pathlib import Path

# ============================================================
# 加载共享路径配置（_shared/config.py）
# ============================================================
_SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SKILL_SHARED))
from config import (
    WORKSPACE_ROOT, INBOX_DIR, ARCHIVE_DIR, KB_ROOT, TEMP_DIR,
    FILE_DETECTOR_SCRIPT, AUDITOR_CORE_SCRIPT, CLEANER_CLI_SCRIPT,
    BATCH_PROCESS_SCRIPT,
)

# 兼容旧变量名（内部已消除硬编码，此处做别名映射）
KB_BASE = KB_ROOT
DEFAULT_ARCHIVE = ARCHIVE_DIR
DEFAULT_INBOX = INBOX_DIR
SKILLS_DIR = _SKILL_SHARED.parent    # Skills 根目录


# ============================================================
# 工具封装
# ============================================================

def run_python(script_path: str, args: list, desc: str) -> bool:
    """执行 Python 脚本，返回是否成功"""
    cmd = [sys.executable, script_path] + args
    print(f"\n{'='*60}")
    print(f"▶ {desc}")
    print(f"  命令: {' '.join(cmd)}")
    print('='*60)
    result = subprocess.run(cmd, capture_output=False)
    return result.returncode == 0


def run_file_detector(target_dir: str, output_dir: str, threshold: int = 20,
                      dry_run: bool = True, execute: bool = False) -> dict:
    """运行 file-detector 预检"""
    args = [
        target_dir,
        "-o", output_dir,
        "--threshold", str(threshold),
    ]
    if dry_run:
        args.append("--dry-run")
    if execute:
        args.append("--execute")

    success = run_python(str(FILE_DETECTOR_SCRIPT), args, "file-detector 预检")
    return {"success": success, "mode": "precheck"}


def run_auditor_dedup(target_dir: str, dry_run: bool = True,
                      execute: bool = False) -> dict:
    """运行 standard-auditor --dedup-types 同编号去重"""
    args = [target_dir]
    if dry_run:
        args.append("--dedup-types")
    if execute:
        args.extend(["--dedup-types", "--execute"])

    success = run_python(str(AUDITOR_CORE_SCRIPT), args, "standard-auditor 同编号去重")
    return {"success": success, "mode": "audit-dedup"}


def run_cleaner(archive_dir: str, temp_dir: str, dry_run: bool = True,
                execute: bool = False) -> dict:
    """运行 standard-cleaner 归档区 vs 临时区去重"""
    args = [
        "-a", archive_dir,
        "-t", temp_dir,
    ]
    if dry_run:
        args.append("--dry-run")
    if execute:
        args.append("--execute")

    success = run_python(str(CLEANER_CLI_SCRIPT), args, "standard-cleaner 去重")
    return {"success": success, "mode": "clean"}


def run_batch_extract(target_dir: str, dry_run: bool = True,
                      execute: bool = False, precheck_result: str = None) -> dict:
    """运行 batch_process 提取"""
    args = [
        "--input-dir", target_dir,
    ]
    if dry_run:
        args.append("--dry-run")
    if execute:
        args.append("--execute")
    if precheck_result:
        args.extend(["--precheck-result", precheck_result])

    success = run_python(str(BATCH_PROCESS_SCRIPT), args, "batch_process 提取")
    return {"success": success, "mode": "extract"}


# ============================================================
# 流水线模式
# ============================================================

def pipeline_full(temp_dir: str, archive_dir: str = None,
                  threshold: int = 20, dry_run: bool = True,
                  execute: bool = False) -> list:
    """
    全流程流水线：
    ① file-detector 预检
    ② batch_process 提取（矢量版/小扫描件）
    ③ standard-auditor --dedup-types
    """
    results = []

    # 默认目录
    archive_dir = archive_dir or str(DEFAULT_ARCHIVE)

    # 生成报告目录
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    report_base = Path(temp_dir) / f"ops_reports_{timestamp}"
    os.makedirs(report_base, exist_ok=True)

    # ① 预检
    print(f"\n{'#'*60}")
    print(f"# 步骤 1/3: file-detector 预检")
    print(f"# 阈值: {threshold} 分钟 | 模式: {'execute' if execute else 'dry-run'}")
    print(f"{'#'*60}")

    precheck_result = run_file_detector(
        temp_dir,
        str(report_base / "detection"),
        threshold=threshold,
        dry_run=dry_run,
        execute=execute
    )
    results.append(precheck_result)

    # ② 提取（从预检报告中读取待提取列表）
    skip_large_dir = Path(report_base / "detection")
    process_files = []
    skip_files = []

    # 读取预检报告
    for f in skip_large_dir.glob("file_detection_report_*.json"):
        try:
            with open(f, encoding='utf-8') as fp:
                data = json.load(fp)
                for item in data.get("results", []):
                    if item.get("decision") == "process":
                        process_files.append(item["filepath"])
                    else:
                        skip_files.append(item["filepath"])
        except Exception:
            pass

    if process_files:
        print(f"\n{'#'*60}")
        print(f"# 步骤 2/3: batch_process 提取 ({len(process_files)} 个文件)")
        print(f"# 跳过 {len(skip_files)} 个扫描大文件")
        print(f"{'#'*60}")

        # 创建临时输入目录（只放待提取文件）
        extract_input = report_base / "extract_input"
        os.makedirs(extract_input, exist_ok=True)
        for fp in process_files:
            if os.path.exists(fp):
                import shutil
                shutil.copy(fp, extract_input / Path(fp).name)

        # 传入预检报告路径，让 batch_process 跳过内部重复检测
        precheck_dir = str(report_base / "detection")
        extract_result = run_batch_extract(
            str(extract_input),
            dry_run=dry_run,
            execute=execute,
            precheck_result=precheck_dir
        )
        results.append(extract_result)
    else:
        print("\n⏭️  无待提取文件，跳过提取步骤")

    # ③ 同编号去重
    print(f"\n{'#'*60}")
    print(f"# 步骤 3/3: standard-auditor --dedup-types 去重")
    print(f"{'#'*60}")

    dedup_result = run_auditor_dedup(
        str(DEFAULT_ARCHIVE),
        dry_run=dry_run,
        execute=execute
    )
    results.append(dedup_result)

    return results


def pipeline_precheck(temp_dir: str, threshold: int = 20,
                     dry_run: bool = True, execute: bool = False) -> list:
    """仅预检"""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output_dir = Path(temp_dir) / f"detection_reports_{timestamp}"

    result = run_file_detector(
        temp_dir,
        str(output_dir),
        threshold=threshold,
        dry_run=dry_run,
        execute=execute
    )
    return [result]


def pipeline_extract(temp_dir: str, dry_run: bool = True,
                     execute: bool = False) -> list:
    """仅提取"""
    result = run_batch_extract(temp_dir, dry_run=dry_run, execute=execute)
    return [result]


def pipeline_audit_dedup(archive_dir: str = None, dry_run: bool = True,
                         execute: bool = False) -> list:
    """仅同编号去重"""
    archive_dir = archive_dir or str(DEFAULT_ARCHIVE)
    result = run_auditor_dedup(archive_dir, dry_run=dry_run, execute=execute)
    return [result]


def pipeline_clean(archive_dir: str, temp_dir: str,
                   dry_run: bool = True, execute: bool = False) -> list:
    """仅清理"""
    result = run_cleaner(archive_dir, temp_dir, dry_run=dry_run, execute=execute)
    return [result]


# ============================================================
# 命令行入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="规范库运营官 - 统一调度五大工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # 全流程（dry-run 预览）
  python workflow_engine.py full -t "E:\\01 工作目录\\06规范图集"

  # 全流程（正式执行）
  python workflow_engine.py full -t "E:\\..." --execute

  # 仅预检
  python workflow_engine.py precheck -t "E:\\..."

  # 仅同编号去重
  python workflow_engine.py audit-dedup -t "C:\\...\\01_Archive"

  # 仅清理
  python workflow_engine.py clean -a "C:\\...\\01_Archive" -t "E:\\..."

模式说明:
  full         - 全流程：预检→提取→归档→去重
  precheck     - 仅 file-detector 预检
  extract      - 仅 batch_process 提取
  audit-dedup  - 仅 standard-auditor --dedup-types 去重
  clean        - 仅 standard-cleaner 去重（归档区 vs 临时区）
"""
    )
    parser.add_argument('mode', choices=['full', 'precheck', 'extract', 'audit-dedup', 'clean'],
                       help='运行模式')
    parser.add_argument('-t', '--temp', help='临时待处理目录（入口文件）')
    parser.add_argument('-a', '--archive', help='归档区根目录')
    parser.add_argument('-o', '--output', help='报告输出目录')
    parser.add_argument('--threshold', type=int, default=20,
                        help='跳过阈值（分钟，默认20）')
    parser.add_argument('--dry-run', action='store_true', default=True,
                        help='Dry-Run 模式（默认）')
    parser.add_argument('--execute', action='store_true',
                        help='正式执行（需确认）')

    args = parser.parse_args()

    # 检查必填参数
    if args.mode in ['full', 'precheck', 'extract', 'clean'] and not args.temp:
        print("❌ 错误：full/precheck/extract/clean 模式需要 -t 参数指定临时目录")
        sys.exit(1)
    if args.mode == 'clean' and not args.archive:
        print("❌ 错误：clean 模式需要 -a 参数指定归档区目录")
        sys.exit(1)

    dry_run = not args.execute
    execute = args.execute

    # 执行前确认
    if execute:
        print("\n" + "!" * 60)
        print("⚠️  即将正式执行操作（dry-run=False）！")
        print("!" * 60)
        confirm = input("\n输入 'yes' 确认: ")
        if confirm.strip().lower() != 'yes':
            print("❌ 已取消。")
            return

    # 打印头部
    print(f"""
{'='*60}
规范库运营官 v1.0
{'='*60}
模式: {args.mode}
临时目录: {args.temp or '(未指定)'}
归档目录: {args.archive or str(DEFAULT_ARCHIVE)}
阈值: {args.threshold} 分钟
执行模式: {'正式执行' if execute else 'Dry-Run 预览'}
{'='*60}
""")

    # 执行流水线
    if args.mode == 'full':
        results = pipeline_full(args.temp, args.archive, args.threshold, dry_run, execute)
    elif args.mode == 'precheck':
        results = pipeline_precheck(args.temp, args.threshold, dry_run, execute)
    elif args.mode == 'extract':
        results = pipeline_extract(args.temp, dry_run, execute)
    elif args.mode == 'audit-dedup':
        results = pipeline_audit_dedup(args.archive, dry_run, execute)
    elif args.mode == 'clean':
        results = pipeline_clean(args.archive, args.temp, dry_run, execute)

    # 汇总
    print(f"\n{'='*60}")
    print("📊 执行汇总")
    print('='*60)
    for r in results:
        status = "✅ 成功" if r["success"] else "❌ 失败"
        print(f"  {status} - {r['mode']}")

    print(f"\n{'='*60}")
    print("✅ 规范库运营官执行完毕！")
    print('='*60)


if __name__ == '__main__':
    main()
