"""
规范审计员核心脚本 - standard-auditor
功能：扫描本地PDF规范文件，检测扫描件、提取规范编号、生成体检报告
"""
import sys
import io
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import fitz  # PyMuPDF
import os
import re
import csv
from datetime import datetime
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class AuditResult:
    """单文件审计结果"""
    filename: str
    filepath: str
    standard_code: Optional[str]  # 提取的规范编号
    file_quality: str  # 矢量版 / 扫描件 / 损坏
    version_status: str  # 现行 / 已废止 / 无法确认 / 未检测
    suggestion: str  # 处理建议
    page_count: int
    text_char_count: int  # 前3页字符总数
    has_images: bool
    notes: str  # 备注


class StandardAuditor:
    """规范审计员"""

    # 规范编号正则模式（优先级从高到低）
    STANDARD_PATTERNS = [
        # GB/T 系列（推荐性国家标准）
        r'GB\s*/\s*T\s*\d+[-\s]\d+[^\d]*(\d{4})?',
        # GB 系列（强制性国家标准）
        r'GB\s*\d+[-\s]\d+[^\d]*(\d{4})?',
        # JGJ 系列（建筑工程行业标准）
        r'JGJ\s*\d+[-\s]\d*[^\d]*(\d{4})?',
        # JG 系列（建筑工业行业标准）
        r'JG\s*\d+[-\s]\d*[^\d]*(\d{4})?',
        # DBJ 系列（地方标准）
        r'DBJ\s*\d+[-\s/]?\d*[^\d]*(\d{4})?',
        # DG 系列（地方标准）
        r'DG[J]?\s*\d+[-\s/]?\d*[^\d]*(\d{4})?',
        # YB 系列（冶金行业标准）
        r'YB\s*\d+[-\s]\d*[^\d]*(\d{4})?',
        # TCECS 系列（中国工程建设标准化协会标准）
        r'TCECS\s*\d+[-\s]?\d*[^\d]*(\d{4})?',
        # CJJ 系列（城镇建设行业标准）
        r'CJJ\s*\d+[-\s]\d*[^\d]*(\d{4})?',
        # CJ 系列（城镇建设行业标准）
        r'CJ\s*\d+[-\s]\d*[^\d]*(\d{4})?',
        # 通用简化模式
        r'(GB|JGJ|JG|DBJ|DG|YB|TCECS|CJJ)[-\s]?\d+[-\s]?\d*',
    ]

    # 扫描件判定阈值
    SCAN_TEXT_THRESHOLD = 50  # 前3页字符总数低于此值考虑为扫描件
    SCAN_IMAGE_MIN_SIZE = 0.7  # 图片覆盖页面面积比例 >= 70% 判定为扫描件

    def __init__(self, target_dir: str, output_dir: str = None):
        """
        初始化审计员
        :param target_dir: 要扫描的目标目录
        :param output_dir: 报告输出目录
        """
        self.target_dir = target_dir
        self.output_dir = output_dir or os.path.join(target_dir, '..', 'audit_reports')
        os.makedirs(self.output_dir, exist_ok=True)
        self.results: List[AuditResult] = []

    def scan_pdf(self, filepath: str) -> Tuple[str, int, int, bool]:
        """
        扫描单个PDF文件，判断是否为扫描件
        返回: (file_quality, page_count, text_char_count, has_large_images)
        """
        try:
            doc = fitz.open(filepath)
            page_count = len(doc)

            if page_count == 0:
                doc.close()
                return '损坏', 0, 0, False

            # 分析前3页
            sample_pages = min(3, page_count)
            total_text_len = 0
            has_large_images = False

            for i in range(sample_pages):
                page = doc[i]

                # 1. 提取文本
                text = page.get_text()
                total_text_len += len(text.strip())

                # 2. 检测页面图片（判断扫描件的关键逻辑）
                image_list = page.get_images(full=True)
                if image_list:
                    # 计算图片覆盖率
                    page_rect = page.rect
                    page_area = page_rect.width * page_rect.height

                    for img_info in image_list:
                        try:
                            xref = img_info[0]
                            img_rects = page.get_image_rects(xref)
                            for img_rect in img_rects:
                                img_area = img_rect.width * img_rect.height
                                # 如果图片面积超过页面的70%，认为是扫描件
                                if page_area > 0 and img_area / page_area >= self.SCAN_IMAGE_MIN_SIZE:
                                    has_large_images = True
                                    break
                        except:
                            continue

            doc.close()

            # 综合判断
            if total_text_len < self.SCAN_TEXT_THRESHOLD and has_large_images:
                return '扫描件', page_count, total_text_len, True
            elif total_text_len < 10:  # 几乎没有文字
                return '扫描件', page_count, total_text_len, has_large_images
            else:
                return '矢量版', page_count, total_text_len, has_large_images

        except fitz.FitzError as e:
            return '损坏', 0, 0, False
        except Exception as e:
            return '损坏', 0, 0, False

    def extract_standard_code(self, filename: str) -> Optional[str]:
        """
        从文件名中提取规范编号
        """
        # 清理文件名
        clean_name = re.sub(r'[\[\]【】\(\)（）]', ' ', filename)
        clean_name = re.sub(r'\s+', ' ', clean_name)

        for pattern in self.STANDARD_PATTERNS:
            match = re.search(pattern, clean_name, re.IGNORECASE)
            if match:
                code = match.group(0)
                # 清理多余空格
                code = re.sub(r'\s*-\s*', '-', code)
                code = re.sub(r'\s*/*\s*T\s*', '/T', code, flags=re.IGNORECASE)
                code = re.sub(r'\s+', '', code)
                # 标准化格式
                code = code.upper().replace(' ', '')
                return code

        return None

    def check_version_status(self, standard_code: str) -> str:
        """
        检查规范版本状态（可通过网络查询实现）
        目前返回默认值，实际使用时可接入API
        """
        if not standard_code:
            return '无法确认'

        # 简单规则判断
        # 如果文件名包含"废止"、"作废"等关键词
        # 可扩展网络查询逻辑

        return '未检测'  # 待实现网络查询

    def determine_suggestion(self, file_quality: str, version_status: str, standard_code: str) -> str:
        """
        根据文件质量和版本状态给出处理建议
        """
        if file_quality == '损坏':
            return '需重新下载'

        if file_quality == '扫描件':
            return '需重新下载高质量版'

        if version_status in ['已废止', '无法确认']:
            if standard_code:
                return '需下载新版'
            return '需人工核实'

        if version_status == '现行':
            return '保留'

        return '需人工审核'

    def audit_file(self, filepath: str) -> AuditResult:
        """审计单个文件"""
        filename = os.path.basename(filepath)

        # 扫描PDF
        file_quality, page_count, text_len, has_images = self.scan_pdf(filepath)

        # 提取规范编号
        standard_code = self.extract_standard_code(filename)

        # 检查版本状态
        version_status = self.check_version_status(standard_code)

        # 生成建议
        suggestion = self.determine_suggestion(file_quality, version_status, standard_code)

        return AuditResult(
            filename=filename,
            filepath=filepath,
            standard_code=standard_code,
            file_quality=file_quality,
            version_status=version_status,
            suggestion=suggestion,
            page_count=page_count,
            text_char_count=text_len,
            has_images=has_images,
            notes=''
        )

    def audit_directory(self, extensions: List[str] = ['.pdf']) -> List[AuditResult]:
        """
        扫描目录下的所有文件
        """
        self.results = []

        for root, dirs, files in os.walk(self.target_dir):
            for filename in sorted(files):
                ext = os.path.splitext(filename)[1].lower()
                if ext in extensions:
                    filepath = os.path.join(root, filename)
                    try:
                        result = self.audit_file(filepath)
                        self.results.append(result)
                    except Exception as e:
                        # 记录错误
                        self.results.append(AuditResult(
                            filename=filename,
                            filepath=filepath,
                            standard_code=None,
                            file_quality='损坏',
                            version_status='无法确认',
                            suggestion='需人工检查',
                            page_count=0,
                            text_char_count=0,
                            has_images=False,
                            notes=f'审计失败: {str(e)[:50]}'
                        ))

        return self.results

    def generate_report(self, format: str = 'csv') -> str:
        """
        生成审计报告
        :param format: 'csv' 或 'md'
        :return: 报告文件路径
        """
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

        if format == 'csv':
            return self._generate_csv_report(timestamp)
        elif format == 'md':
            return self._generate_md_report(timestamp)
        else:
            raise ValueError(f'不支持的报告格式: {format}')

    def _generate_csv_report(self, timestamp: str) -> str:
        """生成CSV格式报告"""
        output_path = os.path.join(self.output_dir, f'规范库体检报告_{timestamp}.csv')

        with open(output_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            # 写入表头
            writer.writerow([
                '序号', '文件名', '规范编号', '文件质量',
                '版本状态', '处理建议', '页数', '文字字符数',
                '含大图', '相对路径', '备注'
            ])

            # 写入数据
            for i, result in enumerate(self.results, 1):
                rel_path = os.path.relpath(result.filepath, self.target_dir)
                writer.writerow([
                    i,
                    result.filename,
                    result.standard_code or '',
                    result.file_quality,
                    result.version_status,
                    result.suggestion,
                    result.page_count,
                    result.text_char_count,
                    '是' if result.has_images else '否',
                    rel_path,
                    result.notes
                ])

        return output_path

    def _generate_md_report(self, timestamp: str) -> str:
        """生成Markdown格式报告"""
        output_path = os.path.join(self.output_dir, f'规范库体检报告_{timestamp}.md')

        # 统计
        total = len(self.results)
        scanned = sum(1 for r in self.results if r.file_quality == '扫描件')
        vector = sum(1 for r in self.results if r.file_quality == '矢量版')
        damaged = sum(1 for r in self.results if r.file_quality == '损坏')

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(f'''# 📋 规范库体检报告

生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
扫描目录: `{self.target_dir}`

## 📊 总体统计

| 指标 | 数量 |
|------|------|
| 总文件数 | {total} |
| 矢量版 | {vector} |
| 扫描件 | {scanned} |
| 损坏文件 | {damaged} |
| 扫描件比例 | {scanned/total*100:.1f}% |

## 🔍 详细清单

| 序号 | 文件名 | 规范编号 | 文件质量 | 版本状态 | 处理建议 |
|------|--------|----------|----------|----------|----------|
''')

            for i, result in enumerate(self.results, 1):
                f.write(f'| {i} | {result.filename} | {result.standard_code or "-"} | {result.file_quality} | {result.version_status} | {result.suggestion} |\n')

            # 扫描件清单
            scanned_files = [r for r in self.results if r.file_quality == '扫描件']
            if scanned_files:
                f.write('\n## ⚠️ 扫描件清单\n\n')
                for i, result in enumerate(scanned_files, 1):
                    rel_path = os.path.relpath(result.filepath, self.target_dir)
                    f.write(f'{i}. `{rel_path}`\n')

        return output_path

    def print_summary(self):
        """打印摘要"""
        total = len(self.results)
        if total == 0:
            print('No files scanned')
            return

        scanned = sum(1 for r in self.results if r.file_quality == '扫描件')
        vector = sum(1 for r in self.results if r.file_quality == '矢量版')
        damaged = sum(1 for r in self.results if r.file_quality == '损坏')

        print('\n' + '='*60)
        print('[AUDIT] Standard Library Audit Report Summary')
        print('='*60)
        print(f'Scan Directory: {self.target_dir}')
        print(f'Total Files: {total}')
        print(f'  - Vector PDF:   {vector}')
        print(f'  - Scanned PDF:  {scanned}')
        print(f'  - Damaged:      {damaged}')
        print('='*60)

    def check_duplicate_types(self, dry_run=True) -> dict:
        """
        检查同一规范编号是否同时存在矢量版和扫描件。
        如有，矢量版保留，扫描件建议删除。

        Args:
            dry_run: True=仅报告，False=执行删除

        Returns:
            dict: {
                "duplicate_groups": [...],   # 同规范号含两种类型的组
                "to_delete": [...],          # 待删除的扫描件
                "summary": {...}             # 统计摘要
            }
        """
        from collections import defaultdict

        # 按规范编号分组
        groups = defaultdict(list)
        for r in self.results:
            if r.standard_code:
                groups[r.standard_code].append(r)

        duplicate_groups = []
        to_delete = []

        for code, items in groups.items():
            vector_items = [r for r in items if r.file_quality == '矢量版']
            scan_items = [r for r in items if r.file_quality == '扫描件']

            if vector_items and scan_items:
                group_info = {
                    "standard_code": code,
                    "vector_files": [{"filename": r.filename, "filepath": r.filepath} for r in vector_items],
                    "scan_files": [{"filename": r.filename, "filepath": r.filepath} for r in scan_items],
                    "vector_count": len(vector_items),
                    "scan_count": len(scan_items),
                }
                duplicate_groups.append(group_info)
                # 所有扫描件都标记为待删除
                for r in scan_items:
                    to_delete.append({
                        "standard_code": code,
                        "filename": r.filename,
                        "filepath": r.filepath,
                        "page_count": r.page_count,
                    })

        total_vector = sum(g["vector_count"] for g in duplicate_groups)
        total_scan = sum(g["scan_count"] for g in duplicate_groups)

        summary = {
            "duplicate_groups_count": len(duplicate_groups),
            "total_vector_in_groups": total_vector,
            "total_scan_in_groups": total_scan,
            "total_to_delete": len(to_delete),
        }

        # 打印摘要
        print(f"\n{'='*60}")
        print('[DEDUP-TYPES] 同规范号文字型/扫描型去重检查')
        print('='*60)
        if not duplicate_groups:
            print("  未发现同一规范号同时存在矢量版和扫描件的情况。")
        else:
            print(f"  发现 {len(duplicate_groups)} 个规范号同时有矢量版和扫描件：")
            for g in duplicate_groups:
                print(f"\n  📌 {g['standard_code']}")
                print(f"     矢量版: {g['vector_count']} 个 → 保留")
                for vf in g["vector_files"]:
                    print(f"       ✅ {vf['filename']}")
                print(f"     扫描件: {g['scan_count']} 个 → {'待删除' if not dry_run else '建议删除'}")
                for sf in g["scan_files"]:
                    print(f"       ❌ {sf['filename']}")

            print(f"\n  共计: 保留 {total_vector} 个矢量版，"
                  f"{'删除' if not dry_run else '建议删除'} {total_scan} 个扫描件")

            if dry_run:
                print(f"\n  💡 如需执行删除，运行: auditor --dedup-types --execute")
            else:
                # 执行删除（移动到 _trash_dedup_types_）
                trash_dir = os.path.join(self.target_dir, '_trash_dedup_types_')
                os.makedirs(trash_dir, exist_ok=True)
                deleted = 0
                for item in to_delete:
                    try:
                        filename = os.path.basename(item["filepath"])
                        dest = os.path.join(trash_dir, filename)
                        # 避免重名
                        if os.path.exists(dest):
                            base, ext = os.path.splitext(filename)
                            dest = os.path.join(trash_dir, f"{base}_{datetime.now().strftime('%H%M%S')}{ext}")
                        shutil.move(item["filepath"], dest)
                        print(f"  ✅ 已删除: {filename} → {dest}")
                        deleted += 1
                    except Exception as e:
                        print(f"  ❌ 删除失败: {item['filename']} — {e}")

                print(f"\n  ✅ 去重完成，共删除 {deleted} 个扫描件，移至 {trash_dir}")

        print('='*60)

        return {
            "duplicate_groups": duplicate_groups,
            "to_delete": to_delete,
            "summary": summary,
        }


def main():
    """命令行入口"""
    import argparse

    parser = argparse.ArgumentParser(description='规范审计员 - 扫描PDF规范文件')
    parser.add_argument('target_dir', help='要扫描的目标目录')
    parser.add_argument('-o', '--output', help='报告输出目录', default=None)
    parser.add_argument('-f', '--format', choices=['csv', 'md', 'both'],
                        default='both', help='报告格式')
    parser.add_argument('--dedup-types', action='store_true',
                        help='检查同规范号文字型/扫描型重复，保留矢量版，标记删除扫描件')
    parser.add_argument('--execute', action='store_true',
                        help='执行删除（需配合 --dedup-types）')

    args = parser.parse_args()

    # 创建审计员
    auditor = StandardAuditor(args.target_dir, args.output)

    # 执行审计
    print(f'🔍 正在扫描目录: {args.target_dir}')
    results = auditor.audit_directory()

    # 打印摘要
    auditor.print_summary()

    # 生成报告
    if args.format in ['csv', 'both']:
        csv_path = auditor.generate_report('csv')
        print(f'\n📄 CSV报告已生成: {csv_path}')

    if args.format in ['md', 'both']:
        md_path = auditor.generate_report('md')
        print(f'\n📄 Markdown报告已生成: {md_path}')

    # 同规范号文字型/扫描型去重
    if args.dedup_types:
        auditor.check_duplicate_types(dry_run=not args.execute)

    print('\n✅ 审计完成！')


if __name__ == '__main__':
    main()
