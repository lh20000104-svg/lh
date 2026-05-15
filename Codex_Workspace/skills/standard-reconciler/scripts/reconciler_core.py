"""
规范对标引擎核心 - standard-reconciler
功能：本地审计报告 vs 行业主目录 → 全量碰撞对标 → Excel 报告

输入: master_list.csv + audit_report.csv
输出: 规范库缺漏与更新明细表.xlsx (待采集/待更新/已对齐 三标签页)
"""

import csv, os, re
from pathlib import Path
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Dict, Optional, Tuple

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False


# ============================================================
# 编号标准化引擎
# ============================================================

def _clean_code(raw: str) -> str:
    """清洗原始编号字符串"""
    if not raw:
        return ""
    c = str(raw).strip()
    # 去掉 .PDF 后缀 (auditor 输出常见)
    c = re.sub(r'\.PDF$', '', c, flags=re.IGNORECASE)
    c = re.sub(r'\.pdf$', '', c, flags=re.IGNORECASE)
    # 去掉末尾的中文和非编号字符
    c = re.sub(r'[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+$', '', c)
    # 去掉末尾的非字母数字连字符
    c = re.sub(r'[^A-Za-z0-9/\-]$', '', c)
    return c.strip()


def normalize_code(code: str) -> str:
    """标准化规范编号: 去空格、统一大小写、统一 /T 写法"""
    if not code:
        return ""
    c = _clean_code(code)
    c = re.sub(r'\s+', '', str(c).upper())
    c = c.replace('GBT', 'GB/T').replace('JGJT', 'JGJ/T').replace('CJJT', 'CJJ/T')
    c = c.replace('DLT', 'DL/T').replace('YBT', 'YB/T')
    # 修复重复的 /T
    c = re.sub(r'/T/T', '/T', c)
    # 处理 JGT → JG/T  (产品标准)
    if re.match(r'^JGT\d', c):
        c = c.replace('JGT', 'JG/T', 1)
    return c


def extract_code_base(code: str) -> str:
    """提取不带年份的规范编号（用于匹配）"""
    base = normalize_code(code)
    # 移除末尾的年份
    base = re.sub(r'[-/]\d{4}$', '', base)
    return base


def extract_year(code: str) -> Optional[int]:
    """从规范编号中提取年份"""
    c = normalize_code(code)
    # 找最后一个 4 位数字（年份）
    years = re.findall(r'[-/](\d{4})', c)
    if years:
        return int(years[-1])
    # 尝试直接在字符串末尾找
    m = re.search(r'(\d{4})$', c)
    return int(m.group(1)) if m else None


# ============================================================
# 数据模型
# ============================================================

@dataclass
class MasterRecord:
    """主目录记录"""
    category: str = ""
    standard_code: str = ""
    standard_name: str = ""
    publish_date: str = ""
    effective_date: str = ""
    status: str = "现行"
    remarks: str = ""

    @property
    def code_base(self) -> str:
        return extract_code_base(self.standard_code)

    @property
    def year(self) -> Optional[int]:
        return extract_year(self.standard_code)


@dataclass
class LocalRecord:
    """本地审计记录"""
    filename: str = ""
    standard_code: str = ""
    file_quality: str = ""
    version_status: str = ""
    suggestion: str = ""
    page_count: int = 0
    text_char_count: int = 0
    has_images: bool = False
    rel_path: str = ""
    notes: str = ""
    # 来源文件中的原始规范化编号（可能来自文件名或正文）
    derived_code: str = ""

    @property
    def code_base(self) -> str:
        return extract_code_base(self.derived_code or self.standard_code)

    @property
    def year(self) -> Optional[int]:
        return extract_year(self.derived_code or self.standard_code)


@dataclass
class MatchResult:
    """单条对标结果"""
    master: MasterRecord
    locals: List[LocalRecord] = field(default_factory=list)
    match_type: str = ""  # missing / outdated / aligned / fuzzy / extra
    note: str = ""


# ============================================================
# 对标引擎
# ============================================================

class Reconciler:
    """规范对标引擎"""

    def __init__(self):
        self.master_list: List[MasterRecord] = []
        self.local_list: List[LocalRecord] = []
        self.matched: List[MatchResult] = []
        self.missing: List[MasterRecord] = []      # 主目录有，本地无
        self.outdated: List[MatchResult] = []       # 本地版本旧
        self.aligned: List[MatchResult] = []        # 已对齐
        self.fuzzy: List[MatchResult] = []          # 疑似匹配
        self.extra: List[LocalRecord] = []          # 本地多余

    # ---------- 加载 ----------

    def load_master_csv(self, path: str):
        """加载主目录 CSV"""
        self.master_list = []
        with open(path, 'r', encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                mr = MasterRecord(
                    category=row.get('领域', ''),
                    standard_code=row.get('规范编号', ''),
                    standard_name=row.get('标准名称', ''),
                    publish_date=row.get('发布日期', ''),
                    effective_date=row.get('实施日期', ''),
                    status=row.get('状态', '现行'),
                    remarks=row.get('备注', '')
                )
                if mr.standard_code:
                    self.master_list.append(mr)
        print(f"[LOAD] Master list: {len(self.master_list)} records")

    def load_audit_csv(self, path: str):
        """加载 local audit CSV，并智能补全规范编号"""
        self.local_list = []
        with open(path, 'r', encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                filename = row.get('文件名', '')
                std_code = row.get('规范编号', '').strip()

                lr = LocalRecord(
                    filename=filename,
                    standard_code=std_code,
                    file_quality=row.get('文件质量', ''),
                    version_status=row.get('版本状态', ''),
                    suggestion=row.get('处理建议', ''),
                    page_count=int(row.get('页数', 0) or 0),
                    text_char_count=int(row.get('文字字符数', 0) or 0),
                    has_images=row.get('含大图', '') == '是',
                    rel_path=row.get('相对路径', ''),
                    notes=row.get('备注', '')
                )

                # 智能补全：如果规范编号为空，从文件名提取
                if not lr.standard_code:
                    lr.derived_code = self._extract_code_from_filename(filename)
                else:
                    lr.derived_code = lr.standard_code

                self.local_list.append(lr)

        # 统计
        with_code = sum(1 for r in self.local_list if r.code_base)
        print(f"[LOAD] Audit report: {len(self.local_list)} files ({with_code} with code)")

    def load_kb_directory(self, kb_dir: str = None):
        """【模式A：直接扫描】直接扫描知识库 MD 目录，无需 auditor CSV

        从 02_AI_KB 下所有 .md 文件的文件名和 YAML header 提取规范清单。
        与 load_audit_csv 互斥调用——二选一即可。

        Args:
            kb_dir: 知识库根目录。默认自动从 config 获取
        """
        if kb_dir is None:
            from pathlib import Path as _Path2
            _SHARED = _Path2(__file__).resolve().parents[2] / "_shared"
            import sys as _sys2
            _sys2.path.insert(0, str(_SHARED))
            from config import AI_KB_DIR
            kb_dir = str(AI_KB_DIR)

        self.local_list = []
        scanned = 0
        std_found = 0

        # 规范编号正则
        STD_RE = [
            (r'GB[/\s-]?T?\s*(\d{4,6})', 'GB'),
            (r'JGJ[/\s-]?T?\s*(\d{1,4})', 'JGJ'),
            (r'CJJ[/\s-]?\s*(\d{1,4})', 'CJJ'),
            (r'CECS[/\s-]?\s*(\d{1,5})', 'CECS'),
            (r'DB\d{2}[/\s-]?T?\s*(\d{4})', 'DB'),
            (r'YB[/\s-]?\s*(\d{4})', 'YB'),
            (r'GB\s+(\d{5,6})', 'GB'),
        ]

        for md_file in Path(kb_dir).rglob('*.md'):
            if '.obsidian' in str(md_file):
                continue
            scanned += 1
            fn = md_file.name

            code = ""
            for pattern, series in STD_RE:
                m = re.search(pattern, fn, re.IGNORECASE)
                if m:
                    code = f"{series}{m.group(1)}"
                    break
            if not code:
                continue

            std_found += 1
            rel = str(md_file.relative_to(Path(kb_dir)))

            # 从 YAML header 补充信息
            std_type = ""
            char_count = 0
            try:
                with open(md_file, encoding='utf-8') as mf:
                    content = mf.read()
                char_count = len(content)
                if content.startswith('---'):
                    end = content.index('---', 3)
                    for line in content[3:end].split('\n'):
                        line = line.strip()
                        if line.startswith('Standard_Type:'):
                            std_type = line.split(':', 1)[1].strip().strip('"\'')
                        elif line.startswith('Char_Count:'):
                            try:
                                char_count = int(line.split(':', 1)[1].strip())
                            except:
                                pass
            except:
                pass

            self.local_list.append(LocalRecord(
                filename=fn,
                standard_code=code,
                derived_code=code,
                rel_path=rel,
                text_char_count=char_count,
                notes=f'类型:{std_type}' if std_type else '',
            ))

        with_code = sum(1 for r in self.local_list if r.code_base)
        # 按标准体系统计
        from collections import Counter as _Counter
        cnt = _Counter()
        for lr in self.local_list:
            m = re.match(r'^([A-Z]+)', lr.code_base)
            if m:
                cnt[m.group(1)] += 1
        summary = ', '.join(f'{k}:{v}' for k, v in sorted(cnt.items()))
        print(f"[LOAD] KB scan: {scanned} MD → {std_found} standards | {summary}")
        return std_found

    def _extract_code_from_filename(self, filename: str) -> str:
        """从文件名中智能提取规范编号"""
        patterns = [
            r'(GB\s*/?\s*T?\s*\d+[-\s]\d+)',
            r'(JGJ\s*/?\s*T?\s*\d+[-\s]\d*)',
            r'(CJJ\s*/?\s*T?\s*\d+[-\s]\d*)',
            r'(DL\s*/?\s*T?\s*\d+[-\s]\d*)',
            r'(DBJ\s*\d+[-\s/]?\d*)',
            r'(DG\s*\d+[-\s/]?\d*)',
            r'(YB\s*\d+[-\s]\d*)',
            r'(TCECS\s*\d+[-\s]?\d*)',
        ]
        for p in patterns:
            m = re.search(p, filename, re.IGNORECASE)
            if m:
                return m.group(1)
        return ""

    # ---------- 对标 ----------

    def reconcile(self):
        """执行全量碰撞对标"""
        # 构建主目录索引 (code_base → MasterRecord)
        master_index: Dict[str, MasterRecord] = {}
        for mr in self.master_list:
            if mr.status == '废止':
                continue  # 跳过已废止
            key = mr.code_base
            if key:
                # 如果重复，保留年份更新的
                existing = master_index.get(key)
                if not existing or (mr.year and existing.year and mr.year > existing.year):
                    master_index[key] = mr

        # 构建本地索引
        local_index: Dict[str, List[LocalRecord]] = {}
        local_used: Set[int] = set()  # 已匹配的本地记录索引

        for i, lr in enumerate(self.local_list):
            key = lr.code_base
            if key:
                local_index.setdefault(key, []).append(lr)

        # 对每条主目录记录进行匹配
        for mr in self.master_list:
            if mr.status == '废止':
                continue
            key = mr.code_base
            if not key:
                continue

            if key in local_index:
                # 找到匹配
                local_records = local_index[key]
                # 标记已使用
                for idx, lr in enumerate(self.local_list):
                    if lr.code_base == key:
                        local_used.add(idx)

                # 判断版本
                mr_year = mr.year
                local_years = [lr.year for lr in local_records if lr.year]
                max_local_year = max(local_years) if local_years else None

                result = MatchResult(master=mr, locals=local_records)

                if mr_year and max_local_year and max_local_year < mr_year:
                    result.match_type = 'outdated'
                    result.note = f'本地版 {max_local_year} → 主目录 {mr_year}'
                    self.outdated.append(result)
                else:
                    result.match_type = 'aligned'
                    self.aligned.append(result)
            else:
                # 缺失
                self.missing.append(mr)

        # 可疑匹配 (本地有但编号格式不完全一致的)
        # 如主目录 GB/T50010-2010，本地 GB50010-2010
        remaining_master = [mr for mr in self.master_list
                           if mr.status != '废止' and mr.code_base and mr.code_base not in local_index]

        for lr in self.local_list:
            if not lr.code_base:
                continue
            for mr in remaining_master:
                # 简单前缀相似度判断
                mr_prefix = re.sub(r'[/-].*', '', mr.code_base)
                lr_prefix = re.sub(r'[/-].*', '', lr.code_base)
                if mr_prefix == lr_prefix:
                    # 编号前缀相同，可能只是 /T 差异
                    nums_mr = re.findall(r'\d+', mr.code_base)
                    nums_lr = re.findall(r'\d+', lr.code_base)
                    if nums_mr == nums_lr:
                        # 数字部分完全相同
                        result = MatchResult(master=mr, locals=[lr], match_type='fuzzy')
                        result.note = f'编号差异: {mr.standard_code} vs {lr.derived_code}'
                        self.fuzzy.append(result)
                        # 从 missing 中移除
                        if mr in self.missing:
                            self.missing.remove(mr)
                        break

        # 本地多余的 (未匹配到主目录)
        for i, lr in enumerate(self.local_list):
            if i not in local_used and lr.code_base:
                self.extra.append(lr)

        # 打印统计
        print(f"\n{'='*50}")
        print(f"对标完成 - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"{'='*50}")
        print(f"  主目录条目:    {len(self.master_list)}")
        print(f"  本地文件:      {len(self.local_list)}")
        print(f"  缺失(待采集):  {len(self.missing)}")
        print(f"  待更新:        {len(self.outdated)}")
        print(f"  已对齐:        {len(self.aligned)}")
        print(f"  疑似匹配:      {len(self.fuzzy)}")
        print(f"  本地多余:      {len(self.extra)}")
        print(f"{'='*50}")

    # ---------- Excel 输出 ----------

    # 样式常量
    HEADER_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    HEADER_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    MISSING_FILL = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")  # 浅黄
    OUTDATED_FILL = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")  # 浅橙
    ALIGNED_FILL = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")  # 浅绿
    FUZZY_FILL = PatternFill(start_color="D9E2F3", end_color="D9E2F3", fill_type="solid")  # 浅蓝
    BODY_FONT = Font(name="微软雅黑", size=9)
    THIN_BORDER = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    CENTER = Alignment(horizontal='center', vertical='center', wrap_text=True)
    LEFT_WRAP = Alignment(horizontal='left', vertical='center', wrap_text=True)

    def export_xlsx(self, output_path: str):
        """导出 Excel 对标报告"""
        if not HAS_OPENPYXL:
            raise ImportError("需要 openpyxl 库: pip install openpyxl")

        wb = Workbook()
        # 删除默认 sheet
        wb.remove(wb.active)

        # --- Sheet 1: 待采集 ---
        ws1 = wb.create_sheet("待采集", 0)
        self._write_missing_sheet(ws1)

        # --- Sheet 2: 待更新 ---
        ws2 = wb.create_sheet("待更新", 1)
        self._write_outdated_sheet(ws2)

        # --- Sheet 3: 已对齐 ---
        ws3 = wb.create_sheet("已对齐", 2)
        self._write_aligned_sheet(ws3)

        # --- Sheet 4: 疑似匹配 (可选) ---
        if self.fuzzy:
            ws4 = wb.create_sheet("疑似匹配", 3)
            self._write_fuzzy_sheet(ws4)

        # --- Sheet 5: 本地多余 (可选) ---
        if self.extra:
            ws5 = wb.create_sheet("本地多余", 4)
            self._write_extra_sheet(ws5)

        # --- 摘要 Sheet ---
        ws_summary = wb.create_sheet("摘要", 5)
        self._write_summary_sheet(ws_summary)

        # 保存
        os.makedirs(os.path.dirname(output_path) or '.', exist_ok=True)
        wb.save(output_path)
        print(f"\n[OK] Excel report saved: {output_path}")

    def _apply_style(self, ws, headers: List[str], col_widths: Dict[int, int],
                     header_fill=None, data_fill=None):
        """通用样式应用"""
        hfill = header_fill or self.HEADER_FILL
        dfill = data_fill or PatternFill()

        # Header
        for c, h in enumerate(headers, 1):
            cell = ws.cell(row=1, column=c, value=h)
            cell.font = self.HEADER_FONT
            cell.fill = hfill
            cell.alignment = self.CENTER
            cell.border = self.THIN_BORDER

        # Column widths
        for c, w in col_widths.items():
            ws.column_dimensions[get_column_letter(c)].width = w

        # Data rows
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(headers)):
            for cell in row:
                cell.font = self.BODY_FONT
                cell.border = self.THIN_BORDER
                if data_fill and data_fill.fgColor and data_fill.fgColor.rgb != '00000000':
                    cell.fill = dfill
                if cell.column == 1:  # 序号居中
                    cell.alignment = self.CENTER
                elif cell.column in (2, 6, 7):  # 编号、日期居中
                    cell.alignment = self.CENTER
                else:
                    cell.alignment = self.LEFT_WRAP

        # 冻结首行
        ws.freeze_panes = 'A2'

    def _write_missing_sheet(self, ws):
        """待采集标签页"""
        headers = ['序号', '规范编号', '标准名称', '领域', '发布日期', '实施日期', '状态', '备注']
        widths = {1: 6, 2: 22, 3: 50, 4: 14, 5: 14, 6: 14, 7: 10, 8: 20}

        for i, mr in enumerate(self.missing, 1):
            ws.cell(row=i+1, column=1, value=i)
            ws.cell(row=i+1, column=2, value=mr.standard_code)
            ws.cell(row=i+1, column=3, value=mr.standard_name)
            ws.cell(row=i+1, column=4, value=mr.category)
            ws.cell(row=i+1, column=5, value=mr.publish_date)
            ws.cell(row=i+1, column=6, value=mr.effective_date)
            ws.cell(row=i+1, column=7, value=mr.status)
            ws.cell(row=i+1, column=8, value=mr.remarks)

        self._apply_style(ws, headers, widths, data_fill=self.MISSING_FILL)

    def _write_outdated_sheet(self, ws):
        """待更新标签页"""
        headers = ['序号', '主目录编号', '标准名称', '主目录年份',
                   '本地文件', '本地年份', '文件质量', '需更新原因', '备注']
        widths = {1: 6, 2: 22, 3: 45, 4: 12, 5: 40, 6: 12, 7: 10, 8: 30, 9: 20}

        for i, result in enumerate(self.outdated, 1):
            mr = result.master
            ws.cell(row=i+1, column=1, value=i)
            ws.cell(row=i+1, column=2, value=mr.standard_code)
            ws.cell(row=i+1, column=3, value=mr.standard_name)
            ws.cell(row=i+1, column=4, value=str(mr.year) if mr.year else '-')
            # 本地信息
            if result.locals:
                lr = result.locals[0]
                ws.cell(row=i+1, column=5, value=lr.filename)
                ws.cell(row=i+1, column=6, value=str(lr.year) if lr.year else '-')
                ws.cell(row=i+1, column=7, value=lr.file_quality)
            ws.cell(row=i+1, column=8, value=result.note)
            ws.cell(row=i+1, column=9, value=mr.remarks)

        self._apply_style(ws, headers, widths, data_fill=self.OUTDATED_FILL)

    def _write_aligned_sheet(self, ws):
        """已对齐标签页"""
        headers = ['序号', '规范编号', '标准名称', '本地文件', '文件质量',
                   '页数', '主目录年份', '领域', '备注']
        widths = {1: 6, 2: 22, 3: 45, 4: 40, 5: 10, 6: 8, 7: 12, 8: 14, 9: 20}

        for i, result in enumerate(self.aligned, 1):
            mr = result.master
            ws.cell(row=i+1, column=1, value=i)
            ws.cell(row=i+1, column=2, value=mr.standard_code)
            ws.cell(row=i+1, column=3, value=mr.standard_name)
            if result.locals:
                lr = result.locals[0]
                ws.cell(row=i+1, column=4, value=lr.filename)
                ws.cell(row=i+1, column=5, value=lr.file_quality)
                ws.cell(row=i+1, column=6, value=lr.page_count)
            ws.cell(row=i+1, column=7, value=str(mr.year) if mr.year else '-')
            ws.cell(row=i+1, column=8, value=mr.category)
            ws.cell(row=i+1, column=9, value=mr.remarks)

        self._apply_style(ws, headers, widths, data_fill=self.ALIGNED_FILL)

    def _write_fuzzy_sheet(self, ws):
        """疑似匹配标签页"""
        headers = ['序号', '主目录编号', '标准名称', '本地文件', '本地编号', '差异说明', '建议']
        widths = {1: 6, 2: 22, 3: 45, 4: 40, 5: 22, 6: 40, 7: 20}

        for i, result in enumerate(self.fuzzy, 1):
            mr = result.master
            ws.cell(row=i+1, column=1, value=i)
            ws.cell(row=i+1, column=2, value=mr.standard_code)
            ws.cell(row=i+1, column=3, value=mr.standard_name)
            if result.locals:
                lr = result.locals[0]
                ws.cell(row=i+1, column=4, value=lr.filename)
                ws.cell(row=i+1, column=5, value=lr.derived_code)
            ws.cell(row=i+1, column=6, value=result.note)
            ws.cell(row=i+1, column=7, value='需人工确认')

        self._apply_style(ws, headers, widths, data_fill=self.FUZZY_FILL)

    def _write_extra_sheet(self, ws):
        """本地多余标签页"""
        headers = ['序号', '本地文件', '本地编号', '文件质量', '页数', '备注']
        widths = {1: 6, 2: 40, 3: 22, 4: 10, 5: 8, 6: 30}

        for i, lr in enumerate(self.extra, 1):
            ws.cell(row=i+1, column=1, value=i)
            ws.cell(row=i+1, column=2, value=lr.filename)
            ws.cell(row=i+1, column=3, value=lr.derived_code or lr.standard_code)
            ws.cell(row=i+1, column=4, value=lr.file_quality)
            ws.cell(row=i+1, column=5, value=lr.page_count)
            ws.cell(row=i+1, column=6, value='主目录中未找到对应条目')

        self._apply_style(ws, headers, widths)

    def _write_summary_sheet(self, ws):
        """摘要标签页"""
        ws.column_dimensions['A'].width = 20
        ws.column_dimensions['B'].width = 15
        ws.column_dimensions['C'].width = 40

        title_font = Font(name='微软雅黑', size=14, bold=True)
        subtitle_font = Font(name='微软雅黑', size=11, bold=True)
        label_font = Font(name='微软雅黑', size=10, bold=True)
        body_font = Font(name='微软雅黑', size=10)

        row = 1
        ws.cell(row=row, column=1, value='规范库缺漏与更新明细表').font = title_font
        row = 3
        ws.cell(row=row, column=1, value=f'生成时间: {datetime.now().strftime("%Y-%m-%d %H:%M")}').font = body_font
        row = 4
        ws.cell(row=row, column=1, value=f'主目录条目: {len(self.master_list)}').font = body_font
        ws.cell(row=row, column=2, value=f'本地文件: {len(self.local_list)}').font = body_font

        row = 6
        ws.cell(row=row, column=1, value='对标结果').font = subtitle_font

        stats = [
            ('[待采集] 缺失', len(self.missing), '主目录有、本地完全缺失的现行规范'),
            ('[待更新] 版本落后', len(self.outdated), '本地版本落后于主目录的最新版本'),
            ('[已对齐] 一致', len(self.aligned), '本地版本与主目录一致'),
            ('[疑似匹配] 需确认', len(self.fuzzy), '编号相似但格式差异，需人工确认'),
            ('[本地多余]', len(self.extra), '本地有但主目录中未找到对应条目'),
        ]

        for i, (label, count, desc) in enumerate(stats):
            r = row + 1 + i
            ws.cell(row=r, column=1, value=label).font = label_font
            ws.cell(row=r, column=2, value=count).font = Font(name='微软雅黑', size=12, bold=True)
            ws.cell(row=r, column=3, value=desc).font = body_font

        # 行动建议
        row = row + 1 + len(stats) + 1
        ws.cell(row=row, column=1, value='行动建议').font = subtitle_font
        suggestions = [
            '1. 优先处理【待采集】列表，按领域分批下载缺失规范',
            '2. 对【待更新】列表逐项确认是否需要升级版本',
            '3. 对【疑似匹配】列表人工核实编号对应关系',
            '4. 对【本地多余】列表判断是否需要保留（可能是内部标准/图集）',
        ]
        for i, s in enumerate(suggestions):
            ws.cell(row=row+1+i, column=1, value=s).font = body_font


# ============================================================
# 命令行入口
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description='规范对标引擎 - standard-reconciler')
    parser.add_argument('--master', '-m', required=True,
                        help='主目录 CSV 文件路径')
    parser.add_argument('--audit-report', '-a', required=True,
                        help='standard-auditor 生成的体检报告 CSV 路径')
    parser.add_argument('--output', '-o', required=True,
                        help='输出 Excel 文件路径 (.xlsx)')

    args = parser.parse_args()

    r = Reconciler()
    r.load_master_csv(args.master)
    r.load_audit_csv(args.audit_report)
    r.reconcile()
    r.export_xlsx(args.output)


if __name__ == '__main__':
    main()
