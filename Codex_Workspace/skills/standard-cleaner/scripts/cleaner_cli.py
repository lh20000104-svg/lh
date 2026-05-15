"""
规范库去重与清理工具 - standard-cleaner
以规范编号为唯一主键，比对归档区与临时区，识别冗余件与版本更新文件。

三步工作流：
  1. 扫描 01_Archive_PDF/ → 提取所有已归档 PDF 的规范编号
  2. 扫描临时文件夹 → 提取待处理文件的规范编号
  3. 比对判定 → 完全重复→建议删除，版本更新→标记提醒，新文件→保留

安全机制：Dry-Run 默认仅生成 Excel 报告，确认后才执行删除。归档区文件永不触碰。
"""

import os, re, sys, csv, shutil, argparse
from datetime import datetime
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 强制 UTF-8 输出（Windows GBK 兼容）
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
if sys.stderr.encoding != 'utf-8':
    try:
        sys.stderr.reconfigure(encoding='utf-8')
    except Exception:
        pass

# ============================================================
# 数据模型
# ============================================================

@dataclass
class StandardFile:
    filepath: str
    filename: str
    full_code: str
    base_code: str
    year: Optional[int]
    source: str

@dataclass
class DuplicateEntry:
    temp_filepath: str
    temp_filename: str
    temp_full_code: str
    temp_year: Optional[int]
    archive_filepath: str
    archive_filename: str
    archive_full_code: str
    archive_year: Optional[int]
    action: str   # '删除' / '版本更新' / '跳过'
    reason: str

@dataclass
class CleanResult:
    total_temp_files: int = 0
    total_archive_files: int = 0
    duplicates: List[DuplicateEntry] = field(default_factory=list)
    new_files: List[StandardFile] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


# ============================================================
# 规范编号提取引擎
# ============================================================

class StandardCodeExtractor:
    """规范编号正则提取器，与 standard-auditor 保持一致的规则"""

    STANDARD_PATTERNS = [
        r'GB\s*/\s*T\s*\d+[-\s.]?\d+',      # GB/T 推荐性国标
        r'GB\s*\d+[-\s.]?\d+',                # GB 强制性国标
        r'JGJ\s*\d+[-\s.]?\d*',               # JGJ 建筑工程行标
        r'(?<!J)JG(?!J)\s*\d+[-\s.]?\d*',    # JG 建筑工业行标（避免与JGJ重复）
        r'DBJ?\s*\d+[-\s./]?\d*',             # DBJ 地方标准
        r'DG[J]?\s*\d+[-\s./]?\d*',           # DG 地方标准
        r'YB\s*\d+[-\s.]?\d*',                # YB 冶金行标
        r'TCECS\s*\d+[-\s.]?\d*',             # TCECS 协会标准
        r'CJJ\s*\d+[-\s.]?\d*',               # CJJ 城镇建设行标
        r'(?<!J)CJ(?!J)\s*\d+[-\s.]?\d*',    # CJ 城镇建设行标
        r'(GB|JGJ|DBJ|DG|YB|TCECS|CJJ|CJ|JG)\s*\d+[-\s./]?\d*',  # 后备
    ]

    YEAR_PATTERN = re.compile(r'[-\s(（]*(19\d{2}|20\d{2})[^\d]*')

    @classmethod
    def extract_code(cls, filename: str) -> Optional[str]:
        """从文件名提取规范编号，返回标准化格式 如 GB50010-2010，失败返回 None"""
        clean_name = re.sub(r'[\[\]【】\(\)（）]', ' ', filename)
        clean_name = re.sub(r'\s+', ' ', clean_name).strip()
        for pattern in cls.STANDARD_PATTERNS:
            match = re.search(pattern, clean_name, re.IGNORECASE)
            if match:
                code = match.group(0)
                code = re.sub(r'\s*/\s*T\s*', '/T', code, flags=re.IGNORECASE)
                code = re.sub(r'\s*[.\-]\s*', '-', code)
                code = re.sub(r'\s+', '', code).upper()
                return code
        return None

    @classmethod
    def parse_parts(cls, full_code: str) -> Tuple[str, Optional[int]]:
        """拆分编号为基础编号和年份 如 GB50010-2010 → ('GB50010', 2010)"""
        if not full_code:
            return ('', None)
        year_match = cls.YEAR_PATTERN.search(full_code)
        if year_match:
            year = int(year_match.group(1))
            base = full_code[:year_match.start()]
            base = re.sub(r'[-\s.]+$', '', base)
            return (base.strip(), year)
        return (full_code, None)


# ============================================================
# 文件扫描器
# ============================================================

class DirectoryScanner:
    """递归扫描目录，提取规范文件信息"""

    SUPPORTED_EXTENSIONS = {'.pdf'}

    def __init__(self, extractor: StandardCodeExtractor = None):
        self.extractor = extractor or StandardCodeExtractor()

    def scan(self, root_dir: str, source_label: str) -> Tuple[List[StandardFile], List[str]]:
        """递归扫描，返回 (文件记录列表, 错误信息列表)"""
        files: List[StandardFile] = []
        errors: List[str] = []

        if not os.path.isdir(root_dir):
            errors.append(f"目录不存在或无法访问: {root_dir}")
            return files, errors

        for dirpath, dirnames, filenames in os.walk(root_dir):
            dirnames[:] = [d for d in dirnames if not d.startswith('.')]
            for filename in sorted(filenames):
                ext = os.path.splitext(filename)[1].lower()
                if ext not in self.SUPPORTED_EXTENSIONS:
                    continue
                filepath = os.path.join(dirpath, filename)
                try:
                    full_code = self.extractor.extract_code(filename)
                except Exception as e:
                    errors.append(f"提取编号失败: {filepath} — {e}")
                    continue
                if full_code is None:
                    errors.append(f"无法识别规范编号: {filepath}")
                    continue
                base_code, year = self.extractor.parse_parts(full_code)
                files.append(StandardFile(
                    filepath=filepath, filename=filename,
                    full_code=full_code, base_code=base_code,
                    year=year, source=source_label
                ))
        return files, errors


# ============================================================
# 去重比对引擎
# ============================================================

class DedupEngine:
    """以 base_code 为唯一主键进行比对"""

    def __init__(self):
        self.archive_index: Dict[str, StandardFile] = {}

    def build_archive_index(self, archive_files: List[StandardFile]):
        """构建归档区索引。同一基础编号保留年份最新的。"""
        for sf in archive_files:
            key = sf.base_code
            if key not in self.archive_index:
                self.archive_index[key] = sf
            else:
                existing = self.archive_index[key]
                if sf.year is not None and existing.year is not None and sf.year > existing.year:
                    self.archive_index[key] = sf

    def compare(self, temp_files: List[StandardFile]) -> Tuple[List[DuplicateEntry], List[StandardFile]]:
        """比对临时区与归档区，返回 (重复列表, 新文件列表)"""
        duplicates: List[DuplicateEntry] = []
        new_files: List[StandardFile] = []

        for temp_sf in temp_files:
            key = temp_sf.base_code
            if key in self.archive_index:
                archive_sf = self.archive_index[key]
                action, reason = self._determine_action(temp_sf, archive_sf)
                duplicates.append(DuplicateEntry(
                    temp_filepath=temp_sf.filepath, temp_filename=temp_sf.filename,
                    temp_full_code=temp_sf.full_code, temp_year=temp_sf.year,
                    archive_filepath=archive_sf.filepath, archive_filename=archive_sf.filename,
                    archive_full_code=archive_sf.full_code, archive_year=archive_sf.year,
                    action=action, reason=reason
                ))
            else:
                new_files.append(temp_sf)
        return duplicates, new_files

    def _determine_action(self, temp_sf: StandardFile, archive_sf: StandardFile) -> Tuple[str, str]:
        t_year, a_year = temp_sf.year, archive_sf.year
        if t_year and a_year and t_year > a_year:
            return ('版本更新', f"临时区为 {t_year} 版，归档区为 {a_year} 版，建议重新提取新版内容")
        if t_year and a_year and t_year == a_year:
            return ('删除', '完全重复，归档区已存在相同版本')
        if t_year and a_year and t_year < a_year:
            return ('删除', f"临时区为 {t_year} 旧版，归档区已有 {a_year} 新版")
        return ('删除', '编号重复（年份信息不完整），归档区已存在该规范')


# ============================================================
# 报告生成器
# ============================================================

class ReportGenerator:
    """生成《拟清理重复规范清单》Excel 报告"""

    def __init__(self, output_dir: str):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def generate(self, result: CleanResult, archive_dir: str, temp_dir: str) -> str:
        try:
            import openpyxl
            return self._generate_xlsx(result, archive_dir, temp_dir)
        except ImportError:
            return self._generate_csv(result, archive_dir, temp_dir)

    def _generate_xlsx(self, result: CleanResult, archive_dir: str, temp_dir: str) -> str:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = os.path.join(self.output_dir, f'拟清理重复规范清单_{timestamp}.xlsx')
        wb = openpyxl.Workbook()

        # --- 统计摘要 ---
        ws = wb.active
        ws.title = '统计摘要'
        ws.column_dimensions['A'].width = 30
        ws.column_dimensions['B'].width = 50
        title_font = Font(name='微软雅黑', size=14, bold=True)
        hdr_font = Font(name='微软雅黑', size=11, bold=True)
        nml_font = Font(name='微软雅黑', size=11)

        ws.merge_cells('A1:B1')
        ws['A1'] = '规范库去重清理报告 — 统计摘要'
        ws['A1'].font = title_font
        ws['A3'] = '生成时间'; ws['B3'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        ws['A3'].font = hdr_font; ws['B3'].font = nml_font

        rows = [
            ('归档区路径', archive_dir), ('临时区路径', temp_dir), ('', ''),
            ('归档区文件数', result.total_archive_files),
            ('临时区文件数', result.total_temp_files), ('', ''),
            ('建议删除（完全重复）', sum(1 for d in result.duplicates if d.action == '删除')),
            ('版本更新提醒（不删除）', sum(1 for d in result.duplicates if d.action == '版本更新')),
            ('跳过', sum(1 for d in result.duplicates if d.action == '跳过')),
            ('新文件（保留）', len(result.new_files)), ('', ''),
            ('重要提醒', '请仔细核查后，使用 --execute 参数执行清理'),
        ]
        for i, (label, value) in enumerate(rows, start=4):
            ws.cell(row=i, column=1, value=label).font = hdr_font if label else nml_font
            ws.cell(row=i, column=2, value=value).font = nml_font

        # --- 拟清理清单 ---
        ws2 = wb.create_sheet('拟清理清单')
        self._write_dup_sheet(ws2, result.duplicates)

        # --- 版本更新提醒 ---
        version_updates = [d for d in result.duplicates if d.action == '版本更新']
        if version_updates:
            ws3 = wb.create_sheet('版本更新提醒')
            self._write_ver_sheet(ws3, version_updates)

        # --- 新文件 ---
        if result.new_files:
            ws4 = wb.create_sheet('新增文件')
            self._write_new_sheet(ws4, result.new_files)

        # --- 错误日志 ---
        if result.errors:
            ws5 = wb.create_sheet('扫描错误')
            ds = [{'序号': str(i), '错误信息': e} for i, e in enumerate(result.errors, 1)]
            self._write_simple_sheet(ws5, ds, ['序号', '错误信息'], [6, 80])

        wb.save(output_path)
        return output_path

    def _write_dup_sheet(self, ws, duplicates):
        from openpyxl.styles import Font
        headers = ['序号', '建议动作', '临时区文件', '临时区编号', '临时区年份',
                   '归档区文件', '归档区编号', '归档区年份', '判定原因']
        widths = [6, 12, 40, 20, 10, 40, 20, 10, 35]
        self._setup_header(ws, headers, widths)

        sorted_dups = sorted(duplicates, key=lambda d: (0 if d.action == '删除' else 1, d.temp_full_code))
        for i, dup in enumerate(sorted_dups, 1):
            row = i + 1
            ws.cell(row=row, column=1, value=i)
            ws.cell(row=row, column=2, value=dup.action)
            ws.cell(row=row, column=3, value=dup.temp_filepath)
            ws.cell(row=row, column=4, value=dup.temp_full_code)
            ws.cell(row=row, column=5, value=dup.temp_year if dup.temp_year else '未知')
            ws.cell(row=row, column=6, value=dup.archive_filepath)
            ws.cell(row=row, column=7, value=dup.archive_full_code)
            ws.cell(row=row, column=8, value=dup.archive_year if dup.archive_year else '未知')
            ws.cell(row=row, column=9, value=dup.reason)
            cell = ws.cell(row=row, column=2)
            if dup.action == '删除':
                cell.font = Font(name='微软雅黑', color='FF0000', bold=True)
            elif dup.action == '版本更新':
                cell.font = Font(name='微软雅黑', color='FF8C00', bold=True)

    def _write_ver_sheet(self, ws, version_updates):
        headers = ['序号', '临时区文件', '临时区编号', '临时区年份',
                   '归档区文件', '归档区编号', '归档区年份', '提醒']
        widths = [6, 40, 20, 10, 40, 20, 10, 50]
        self._setup_header(ws, headers, widths)
        for i, dup in enumerate(version_updates, 1):
            row = i + 1
            for j, val in enumerate([i, dup.temp_filepath, dup.temp_full_code, dup.temp_year,
                                      dup.archive_filepath, dup.archive_full_code, dup.archive_year,
                                      dup.reason], 1):
                ws.cell(row=row, column=j, value=val)

    def _write_new_sheet(self, ws, new_files):
        headers = ['序号', '文件路径', '文件名', '规范编号', '年份']
        widths = [6, 50, 40, 20, 10]
        self._setup_header(ws, headers, widths)
        for i, sf in enumerate(new_files, 1):
            row = i + 1
            for j, val in enumerate([i, sf.filepath, sf.filename, sf.full_code,
                                      sf.year or '未知'], 1):
                ws.cell(row=row, column=j, value=val)

    def _write_simple_sheet(self, ws, data_rows, headers, widths):
        """通用简表写入"""
        self._setup_header(ws, headers, widths)
        for i, row_data in enumerate(data_rows, 1):
            for j, h in enumerate(headers, 1):
                ws.cell(row=i + 1, column=j, value=row_data.get(h, ''))

    def _setup_header(self, ws, headers, widths):
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        header_font = Font(name='微软雅黑', size=11, bold=True, color='FFFFFF')
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
        header_align = Alignment(horizontal='center', vertical='center')
        thin_border = Border(left=Side(style='thin'), right=Side(style='thin'),
                             top=Side(style='thin'), bottom=Side(style='thin'))
        for i, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=i, value=header)
            cell.font = header_font; cell.fill = header_fill
            cell.alignment = header_align; cell.border = thin_border
        if widths:
            for i, w in enumerate(widths, 1):
                ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = 'A2'

    def _generate_csv(self, result, archive_dir, temp_dir):
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = os.path.join(self.output_dir, f'拟清理重复规范清单_{timestamp}.csv')
        with open(output_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['序号', '建议动作', '临时区文件', '临时区编号', '临时区年份',
                             '归档区文件', '归档区编号', '归档区年份', '判定原因'])
            for i, dup in enumerate(result.duplicates, 1):
                writer.writerow([i, dup.action, dup.temp_filepath, dup.temp_full_code,
                                 dup.temp_year or '未知', dup.archive_filepath,
                                 dup.archive_full_code, dup.archive_year or '未知', dup.reason])
        print("\n缺少 openpyxl 库，已降级为 CSV 格式。安装: pip install openpyxl")
        return output_path


# ============================================================
# 清理执行器
# ============================================================

class CleanupExecutor:
    def __init__(self, dry_run: bool = True):
        self.dry_run = dry_run
        self.deleted = self.skipped = self.errors = 0

    def execute(self, duplicates: List[DuplicateEntry], trash_dir: str = None) -> Tuple[int, int, int]:
        to_delete = [d for d in duplicates if d.action == '删除']
        version_updates = [d for d in duplicates if d.action == '版本更新']
        self.skipped = len(version_updates)
        if version_updates:
            print(f"\n🔔 版本更新提醒（不删除）: {len(version_updates)} 个文件")

        if not to_delete:
            if self.dry_run:
                print("\n✅ 无需清理的重复文件")
            return self.deleted, self.skipped, self.errors

        if trash_dir is None and not self.dry_run:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            trash_dir = os.path.join(os.path.dirname(to_delete[0].temp_filepath), f'_trash_{timestamp}')
            os.makedirs(trash_dir, exist_ok=True)
            print(f"\n📁 回收站目录: {trash_dir}")

        total = len(to_delete)
        print(f"\n{'[DRY-RUN] 模拟 ' if self.dry_run else '[EXECUTE] 执行 '}处理 {total} 个重复文件")

        for i, dup in enumerate(to_delete):
            filepath = dup.temp_filepath
            if not os.path.isfile(filepath):
                print(f"  ⚠️ [{i+1}/{total}] 文件不存在，跳过: {os.path.basename(filepath)}")
                self.skipped += 1; continue

            if self.dry_run:
                print(f"  📋 [{i+1}/{total}] (模拟) 删除: {os.path.basename(filepath)}")
                self.deleted += 1
            else:
                try:
                    if trash_dir:
                        dest = os.path.join(trash_dir, dup.temp_filename)
                        base, ext = os.path.splitext(dest)
                        counter = 1
                        while os.path.exists(dest):
                            dest = f"{base}_{counter}{ext}"; counter += 1
                        shutil.move(filepath, dest)
                    else:
                        os.remove(filepath)
                    print(f"  ✅ [{i+1}/{total}] 已删除: {os.path.basename(filepath)}")
                    self.deleted += 1
                except PermissionError:
                    print(f"  ❌ [{i+1}/{total}] 权限不足: {os.path.basename(filepath)}")
                    self.errors += 1
                except OSError as e:
                    print(f"  ❌ [{i+1}/{total}] 删除失败: {os.path.basename(filepath)} — {e}")
                    self.errors += 1
            if self.errors > 5:
                print(f"\n⚠️ 错误数超过阈值 (5)，终止清理。")
                break
        return self.deleted, self.skipped, self.errors


# ============================================================
# 主控制器
# ============================================================

class StandardCleaner:
    def __init__(self, archive_dir: str, temp_dir: str, output_dir: str = None):
        self.archive_dir = os.path.abspath(archive_dir)
        self.temp_dir = os.path.abspath(temp_dir)
        self.output_dir = output_dir or os.path.join(self.archive_dir, 'cleaner_reports')
        self.extractor = StandardCodeExtractor()
        self.scanner = DirectoryScanner(self.extractor)
        self.dedup_engine = DedupEngine()
        self.result = CleanResult()

    def dry_run(self) -> Tuple[str, CleanResult]:
        print("=" * 60)
        print("🔍 规范库去重清理 - Dry-Run 模式")
        print(f"归档区: {self.archive_dir}")
        print(f"临时区: {self.temp_dir}")
        print("=" * 60)

        print("\n📂 [1/3] 扫描归档区...")
        archive_files, archive_errors = self.scanner.scan(self.archive_dir, 'archive')
        self.result.total_archive_files = len(archive_files)
        self.result.errors.extend(archive_errors)
        print(f"  → 找到 {len(archive_files)} 个规范文件，{len(archive_errors)} 个错误")

        print("📂 [2/3] 扫描临时区...")
        temp_files, temp_errors = self.scanner.scan(self.temp_dir, 'temp')
        self.result.total_temp_files = len(temp_files)
        self.result.errors.extend(temp_errors)
        print(f"  → 找到 {len(temp_files)} 个规范文件，{len(temp_errors)} 个错误")

        if not archive_files:
            print("\n⚠️ 归档区未找到有效规范文件。"); return ("", self.result)
        if not temp_files:
            print("\n✅ 临时区未找到有效规范文件。"); return ("", self.result)

        print("🔄 [3/3] 比对去重...")
        self.dedup_engine.build_archive_index(archive_files)
        duplicates, new_files = self.dedup_engine.compare(temp_files)
        self.result.duplicates = duplicates; self.result.new_files = new_files
        print(f"  → 重复项: {len(duplicates)}（建议删除: {sum(1 for d in duplicates if d.action == '删除')}，版本更新: {sum(1 for d in duplicates if d.action == '版本更新')}）")
        print(f"  → 新文件: {len(new_files)}")

        if duplicates or new_files or self.result.errors:
            reporter = ReportGenerator(self.output_dir)
            report_path = reporter.generate(self.result, self.archive_dir, self.temp_dir)
            print(f"\n📄 报告已生成: {report_path}")
            return (report_path, self.result)
        print("\n✅ 所有文件均为新文件，无需清理。")
        return ("", self.result)

    def execute_from_report(self) -> Tuple[int, int, int]:
        if not self.result.duplicates:
            print("⚠️ 没有可清理的重复项。请先执行 dry_run()。")
            return (0, 0, 0)
        to_del = sum(1 for d in self.result.duplicates if d.action == '删除')
        ver_up = sum(1 for d in self.result.duplicates if d.action == '版本更新')
        print(f"\n{'='*60}\n⚠️  执行删除操作！\n将删除: {to_del} 个 / 跳过版本更新: {ver_up} 个\n{'='*60}")
        executor = CleanupExecutor(dry_run=False)
        return executor.execute(self.result.duplicates)


# ============================================================
# 命令行入口
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description='规范库去重与清理工具 (standard-cleaner)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # Dry-Run（安全模式，仅生成报告）
  python cleaner_cli.py -a "C:\\...\\01_Archive_PDF" -t "E:\\01 工作目录\\06规范图集" --dry-run

  # 指定自定义输出目录
  python cleaner_cli.py -a "C:\\...\\01_Archive_PDF" -t "E:\\01 工作目录\\06规范图集" -o "C:\\Reports"

  # 执行清理（先用 dry-run 确认后再执行）
  python cleaner_cli.py -a "C:\\...\\01_Archive_PDF" -t "E:\\01 工作目录\\06规范图集" --execute

  # 直接删除不回收（慎用）
  python cleaner_cli.py -a "C:\\...\\01_Archive_PDF" -t "E:\\01 工作目录\\06规范图集" --execute --no-trash
        """
    )
    parser.add_argument('-a', '--archive', required=True, help='归档区根目录')
    parser.add_argument('-t', '--temp', required=True, help='临时待处理目录')
    parser.add_argument('-o', '--output', help='报告输出目录（默认：归档区/cleaner_reports/）')
    parser.add_argument('--dry-run', action='store_true', default=True, help='Dry-Run 模式（默认）')
    parser.add_argument('--execute', action='store_true', help='执行模式：实际删除冗余文件')
    parser.add_argument('--no-trash', action='store_true', help='直接删除不回收（慎用）')

    args = parser.parse_args()

    if not os.path.isdir(args.archive):
        print(f"❌ 归档区目录不存在: {args.archive}"); sys.exit(1)
    if not os.path.isdir(args.temp):
        print(f"❌ 临时区目录不存在: {args.temp}"); sys.exit(1)

    cleaner = StandardCleaner(archive_dir=args.archive, temp_dir=args.temp, output_dir=args.output)
    report_path, result = cleaner.dry_run()

    if not args.execute:
        return

    if not result.duplicates:
        print("\n✅ 无重复项。"); return
    to_delete = [d for d in result.duplicates if d.action == '删除']
    if not to_delete:
        print("\n✅ 无需删除的文件（仅有版本更新提醒）。"); return

    print("\n" + "!" * 60)
    print("⚠️  即将真正删除文件！请确认已核查 Dry-Run 报告。")
    print("!" * 60)
    confirm = input(f"\n输入 'yes' 确认删除 {len(to_delete)} 个文件: ")
    if confirm.strip().lower() != 'yes':
        print("❌ 已取消。"); return

    deleted, skipped, errors = cleaner.execute_from_report()
    print(f"\n{'='*60}\n📊 执行结果: 删除 {deleted} / 跳过 {skipped} / 错误 {errors}\n{'='*60}")

    if args.execute and not args.no_trash and errors == 0:
        print("\n💡 提示：文件已移至回收站（_trash_* 目录）。确认无误后可手动清空。")


if __name__ == '__main__':
    main()
