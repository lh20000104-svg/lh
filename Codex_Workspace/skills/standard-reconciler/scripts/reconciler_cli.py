"""
standard-reconciler CLI - 一站式规范对标工具

用法:
  # 使用内置主目录 + 最新审计报告
  python reconciler_cli.py --audit-report <audit_csv> --output <output_xlsx>

  # 使用外部主目录
  python reconciler_cli.py --master <master_csv> --audit-report <audit_csv> --output <output_xlsx>
"""

import os
import sys
import argparse
from datetime import datetime

from pathlib import Path

# 添加 scripts 目录到 path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

# 加载共享路径配置
_SHARED_DIR = Path(SCRIPT_DIR).parent.parent / "_shared"
sys.path.insert(0, str(_SHARED_DIR))
from config import ARCHIVE_DIR, WORKSPACE_ROOT

from reconciler_core import Reconciler


def get_builtin_master_path():
    """获取内置主目录路径"""
    path = os.path.join(SKILL_DIR, 'references', 'builtin_master_list.csv')
    if os.path.exists(path):
        return path
    return None


def get_latest_audit_report():
    """自动查找最新的审计报告"""
    search_dirs = [
        # 知识库归档区审计报告目录（使用 config 路径）
        os.path.join(str(ARCHIVE_DIR), 'audit_reports'),
        # 当前目录
        os.getcwd(),
    ]

    for search_dir in search_dirs:
        if not os.path.exists(search_dir):
            continue
        csv_files = [f for f in os.listdir(search_dir)
                     if f.startswith('规范库体检报告') and f.endswith('.csv')]
        if csv_files:
            # 按文件名中的时间戳排序，取最新
            csv_files.sort(reverse=True)
            return os.path.join(search_dir, csv_files[0])

    return None


def get_default_output_path():
    """获取默认输出路径"""
    output_dir = os.path.join(str(ARCHIVE_DIR), 'reconciler_reports')
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return os.path.join(output_dir, f'规范库缺漏与更新明细表_{timestamp}.xlsx')


def main():
    parser = argparse.ArgumentParser(
        description='标准规范对标工具 - 建立行业主目录并进行全量碰撞对标',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 使用内置主目录 + 自动查找最新审计报告
  python reconciler_cli.py

  # 指定审计报告
  python reconciler_cli.py -a "path/to/规范库体检报告.csv"

  # 完全自定义
  python reconciler_cli.py -m master.csv -a audit.csv -o report.xlsx
        """
    )

    parser.add_argument(
        '--master', '-m',
        default=None,
        help='主目录 CSV 文件路径 (不指定则使用内置核心主目录)'
    )
    parser.add_argument(
        '--audit-report', '-a',
        default=None,
        help='standard-auditor 体检报告 CSV (模式B：精准版本比对)'
    )
    parser.add_argument(
        '--kb-dir', '-k',
        default=None,
        help='知识库目录直接扫描 (模式A：快速对标)'
    )
    parser.add_argument(
        '--scan-archive', action='store_true',
        help='同时扫描 01_Archive（配合 -k 使用，需要 standard-namer 已统一命名）'
    )
    parser.add_argument(
        '--output', '-o',
        default=None,
        help='输出 Excel 路径 (不指定则自动生成)'
    )

    args = parser.parse_args()

    # 确定主目录
    master_path = args.master or get_builtin_master_path()
    if not master_path:
        print("[ERROR] 未找到主目录文件。请使用 -m 指定路径，或确保内置主目录存在。")
        sys.exit(1)

    # 确定输出路径
    output_path = args.output or get_default_output_path()

    # 确定本地数据源（二选一）
    use_kb_dir = bool(args.kb_dir)
    audit_path = args.audit_report

    if use_kb_dir:
        # 模式A：直接扫描知识库
        kb_dir = args.kb_dir
    elif not audit_path:
        audit_path = get_latest_audit_report()
        if not audit_path:
            print("[ERROR] 未找到审计报告。请用 -a 指定 CSV 路径，或用 -k 指定知识库目录。")
            sys.exit(1)

    print(f"""
============================================
  standard-reconciler 标准规范对标引擎
============================================

主目录:    {master_path}""")

    if use_kb_dir:
        print(f"本地源:   KB直接扫描 ({kb_dir})")
        print(f"模式:     快速对标（无版本精判）")
    else:
        print(f"审计报告:  {audit_path}")
        print(f"模式:     精确对标（含版本比对）")
    print(f"输出文件:  {output_path}")
    print()

    # 执行对标
    r = Reconciler()
    r.load_master_csv(master_path)

    if use_kb_dir:
        r.load_kb_directory(kb_dir)
        if args.scan_archive:
            # 同时扫描 01_Archive（需要 standard-namer 已执行统一命名）
            archive_dir = kb_dir.replace('02_AI_KB', '01_Archive')
            if os.path.exists(archive_dir):
                r.load_kb_directory(archive_dir)
                print(f"[SCAN] 同时扫描 Archive: {archive_dir}")
    else:
        r.load_audit_csv(audit_path)

    r.reconcile()
    r.export_xlsx(output_path)

    print("\n[OK] 对标完成!")


if __name__ == '__main__':
    main()
