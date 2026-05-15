"""
standard-namer — 规范文件统一命名工具

从文件名提取: 标准系列 + 编号 + 年份 + 规范名称
输出格式: {系列}{编号}-{年份}_{标准名称}.{ext}

用法:
  python standard_namer.py --dir <目录> --dry-run    # 预览
  python standard_namer.py --dir <目录> --execute     # 执行
"""

import os, re, sys, argparse, csv
from pathlib import Path
from collections import defaultdict
from typing import Optional, Tuple


# ============================================================
# 解析引擎
# ============================================================

# 规范系列前缀识别
SERIES_PATTERNS = [
    # (regex, normalize_to)
    (r'GB\s*/\s*T', 'GB/T'),
    (r'JGJ\s*/\s*T', 'JGJ/T'),
    (r'CJJ\s*/\s*T', 'CJJ/T'),
    (r'CECS\s*/\s*T', 'CECS/T'),
    (r'DB\d{2}\s*/\s*T', None),   # 地方标准保持原样
    (r'YB\s*/\s*T', 'YB/T'),
    (r'\bGB\b(?![/\s]*T)', 'GB'),
    (r'\bJGJ\b(?![/\s]*T)', 'JGJ'),
    (r'\bCJJ\b(?![/\s]*T)', 'CJJ'),
    (r'\bCECS\b(?![/\s]*T)', 'CECS'),
    (r'\bDB\d{2}\b(?![/\s]*T)', None),
    (r'\bYB\b(?![/\s]*T)', 'YB'),
    (r'\bDL\b', 'DL'),
    (r'\bRFJ\b', 'RFJ'),
    (r'\bASTM\b', 'ASTM'),
    (r'\bSNI\b', 'SNI'),
    (r'\bISO\b', 'ISO'),
    (r'\bEN\s*\d', 'EN'),
]


def parse_filename(filename: str) -> Optional[dict]:
    """从文件名解析规范信息

    Returns:
        dict: {series, number, year, name} 或 None（无法识别）
    """
    original = filename
    # 去掉扩展名
    stem = filename
    ext = ''
    for suffix in ['.pdf', '.PDF', '.md', '.MD', '.doc', '.docx', '.ppt', '.pptx']:
        if stem.lower().endswith(suffix):
            stem = stem[:-len(suffix)]
            ext = suffix
            break

    # 去掉书名号
    stem = stem.replace('《', '').replace('》', '')
    # 去掉末尾多余空格和标点
    stem = stem.strip().rstrip('._- ')

    # 第一步：找到规范编号（系列+编号+年份）
    # 搜索模式: {系列}{可选/T}{空格}{编号}{-}{年份}
    code_match = None
    code_series = ''
    code_num = ''
    code_year = ''

    # 尝试匹配「系列 编号-年份」格式
    m = re.search(
        r'(GB[/\s]*T?|JGJ[/\s]*T?|CJJ[/\s]*T?|CECS[/\s]*T?|'
        r'DB\d{2}[/\s]*T?|DGT?J[/\s]*T?|'  # 新增 DGTJ 格式
        r'YB[/\s]*T?|DL[/\s]*T?|RFJ|ASTM|SNI|ISO|'
        r'EN\s*\d{1,4})'
        r'[\s-]*'  # 允许更多分隔符
        r'(\d{1,6})'
        r'(?:[-/]\s*(\d{2,4}))?',
        stem, re.IGNORECASE
    )
    if m:
        code_series = m.group(1).strip().upper()
        code_num = m.group(2)
        code_year = m.group(3) or ''

        # 标准化系列名
        code_series = re.sub(r'\s+', '', code_series)
        if code_series == 'GBT':
            code_series = 'GB/T'
        elif code_series == 'JGJT':
            code_series = 'JGJ/T'
        elif code_series == 'CJJT':
            code_series = 'CJJ/T'

        code_match = m

    if not code_match:
        return None

    # 第二步：提取规范名称（编号前后的文字）
    prefix = stem[:code_match.start()].strip()
    suffix = stem[code_match.end():].strip()

    # 清洗名称
    name = prefix + ' ' + suffix
    name = name.strip()
    # 去重复的编号字符串
    name = re.sub(r'(GB[/\s]*T?\s*\d{4,6}\s*[-/]?\s*\d{0,4})', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s+', ' ', name).strip()
    # 去章节标记残留（单字母/数字前缀，如 "B " 或 "A " 或 "1 "）
    name = re.sub(r'^[A-Za-z0-9]\s+', '', name)
    # 去括号里的重复年份
    name = re.sub(r'[（(]\s*\d{4}\s*年版?\s*[）)]', '', name)
    # 截断超长名称（如印尼语全称翻译），保留前 60 字符
    if len(name) > 60:
        name = name[:60].rstrip(' -_.')
    name = re.sub(r'[（(]\s*\d{4}\s*版?\s*[）)]', '', name)
    # 去掉首尾无意义字符
    name = name.strip('._-（(）) 　')

    # 构造统一名称
    if code_year:
        unified = f'{code_series}{code_num}-{code_year}'
    else:
        unified = f'{code_series}{code_num}'

    if name:
        # 文件名安全化：替换非法字符
        safe_name = name.replace('/', '_').replace('\\', '_').replace(':', '_')
        safe_name = re.sub(r'[<>"|?*]', '', safe_name)
        unified += '_' + safe_name

    return {
        'series': code_series,
        'number': code_num,
        'year': code_year,
        'name': name,
        'unified': unified,
        'ext': ext,
        'original': original,
    }


def rename_file(filepath: Path, parsed: dict, dry_run: bool = True) -> Tuple[bool, str]:
    """重命名单个文件"""
    new_name = parsed['unified'] + parsed['ext']
    new_path = filepath.parent / new_name

    if new_path == filepath:
        return True, '已标准'

    if new_path.exists():
        # 冲突处理：加序号
        for i in range(2, 100):
            alt_name = f"{parsed['unified']}_dup{i}{parsed['ext']}"
            alt_path = filepath.parent / alt_name
            if not alt_path.exists():
                new_path = alt_path
                break

    if dry_run:
        return True, f'→ {new_name}'

    try:
        filepath.rename(new_path)
        return True, f'✅ {new_name}'
    except Exception as e:
        return False, f'❌ {e}'


def scan_and_rename(target_dir: str, dry_run: bool = True, exts: list = None,
                    output_csv: str = None) -> dict:
    """扫描目录并重命名

    Args:
        target_dir: 目标目录
        dry_run: True=只预览不修改
        exts: 限定文件扩展名 ['.pdf', '.md']，None=全部
        output_csv: 输出对照表路径

    Returns:
        dict: {total, renamed, skipped, failed, results: [...]}
    """
    root = Path(target_dir)
    if not root.exists():
        return {'error': f'目录不存在: {target_dir}'}

    if exts is None:
        exts = ['.pdf', '.PDF', '.md', '.MD', '.doc', '.docx', '.ppt', '.pptx']

    results = []
    stats = {'total': 0, 'renamed': 0, 'skipped': 0, 'failed': 0, 'already_standard': 0}

    for fpath in sorted(root.rglob('*')):
        if not fpath.is_file():
            continue
        if fpath.suffix.lower() not in [e.lower() for e in exts]:
            continue
        if '.obsidian' in str(fpath):
            continue

        stats['total'] += 1
        parsed = parse_filename(fpath.name)

        if parsed is None:
            results.append({
                'path': str(fpath.relative_to(root)),
                'original': fpath.name,
                'status': 'skipped',
                'reason': '无法识别规范编号',
            })
            stats['skipped'] += 1
            continue

        ok, msg = rename_file(fpath, parsed, dry_run)
        results.append({
            'path': str(fpath.relative_to(root)),
            'original': parsed['original'],
            'unified': parsed['unified'] + parsed['ext'],
            'series': parsed['series'],
            'number': parsed['number'],
            'year': parsed['year'],
            'name': parsed['name'],
            'status': 'ok' if ok else 'failed',
            'detail': msg,
        })

        if ok:
            if '已标准' in msg:
                stats['already_standard'] += 1
            else:
                stats['renamed'] += 1
        else:
            stats['failed'] += 1

    # 输出 CSV
    if output_csv and results:
        with open(output_csv, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'path', 'original', 'unified', 'series', 'number', 'year', 'name',
                'status', 'detail', 'reason'
            ])
            writer.writeheader()
            writer.writerows(results)
        print(f'[CSV] {output_csv}')

    # 汇总
    print(f"""
{'预览' if dry_run else '执行'}完成
──────────────────────────
  扫描文件: {stats['total']}
  可重命名: {stats['renamed']}
  已标准:   {stats['already_standard']}
  跳过:     {stats['skipped']}
  失败:     {stats['failed']}
""")

    return {'stats': stats, 'results': results}


# ============================================================
# CLI
# ============================================================

def main():
    parser = argparse.ArgumentParser(description='规范文件统一命名工具')
    parser.add_argument('--dir', '-d', required=True, help='目标目录')
    parser.add_argument('--dry-run', action='store_true', default=True,
                        help='预览模式（默认）')
    parser.add_argument('--execute', dest='dry_run', action='store_false',
                        help='执行重命名')
    parser.add_argument('--ext', nargs='*', default=['.pdf', '.PDF', '.md', '.MD'],
                        help='限定扩展名')
    parser.add_argument('--output', '-o', default=None, help='输出 CSV 对照表')
    args = parser.parse_args()

    scan_and_rename(args.dir, dry_run=args.dry_run, exts=args.ext,
                    output_csv=args.output)


if __name__ == '__main__':
    if sys.platform == 'win32':
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    main()
