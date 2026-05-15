# -*- coding: utf-8 -*-
"""
工时估算工具 - 根据工程量清单估算分部分项工程持续时间（天）
用于排总进度计划

用法:
  python worktime_estimate.py --input items.csv --output result.xlsx [--method all] [--workers N] [--adjustment 0.8]

输入格式 (CSV):
  分部工程,分项工程,工作内容,工程量,单位

输出: Excel (.xlsx) 文件，包含估算结果
"""

import argparse
import csv
import sys
import os
import io

# Windows 控制台 UTF-8 输出
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    print("正在安装 openpyxl...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "openpyxl", "-q"])
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

# 生产率参考数据库（综合产量：单位/人·天 或 单位/台班）
# 格式: { 关键词: (单位, 产量下限, 产量上限, 产量类型, 默认投入) }
# 产量类型: labor=人·天, machine=台班
PRODUCTIVITY_DB = {
    # 土方工程
    "人工挖土ⅠⅡ类": ("m³", 4, 6, "labor", 5),
    "人工挖土ⅢⅣ类": ("m³", 2, 4, "labor", 5),
    "机械挖土": ("m³", 300, 500, "machine", 1),
    "土方回填人工": ("m³", 3, 5, "labor", 8),
    "土方回填机械": ("m³", 200, 400, "machine", 1),
    # 基础工程
    "预制方桩打桩": ("根", 8, 12, "machine", 1),
    "管桩": ("根", 10, 15, "machine", 1),
    "钻孔灌注桩800": ("m", 8, 12, "machine", 1),
    "钻孔灌注桩1000": ("m", 6, 10, "machine", 1),
    "钻孔灌注桩1200": ("m", 4, 8, "machine", 1),
    "人工挖孔桩": ("m", 0.8, 1.2, "labor", 3),
    "水泥搅拌桩": ("m", 150, 250, "machine", 1),
    "CFG桩": ("m", 200, 350, "machine", 1),
    "独立基础浇筑": ("m³", 2, 4, "labor", 6),
    "筏板基础浇筑": ("m³", 3, 5, "labor", 8),
    # 混凝土工程
    "柱混凝土": ("m³", 3, 5, "labor", 6),
    "梁板混凝土": ("m³", 5, 8, "labor", 8),
    "墙混凝土": ("m³", 4, 6, "labor", 6),
    "楼梯混凝土": ("m³", 2, 3, "labor", 4),
    "后浇带浇筑": ("m³", 2, 4, "labor", 4),
    # 钢筋工程
    "钢筋制作": ("t", 0.3, 0.6, "labor", 5),
    "钢筋绑扎基础": ("t", 0.2, 0.4, "labor", 8),
    "钢筋绑扎柱": ("t", 0.15, 0.3, "labor", 6),
    "钢筋绑扎梁": ("t", 0.2, 0.4, "labor", 8),
    "钢筋绑扎板": ("t", 0.3, 0.6, "labor", 8),
    "钢筋绑扎墙": ("t", 0.15, 0.3, "labor", 6),
    # 模板工程
    "木模基础": ("m²", 5, 10, "labor", 8),
    "木模柱": ("m²", 4, 8, "labor", 6),
    "木模梁板": ("m²", 6, 12, "labor", 8),
    "木模墙": ("m²", 5, 9, "labor", 6),
    "铝模安装": ("m²", 10, 18, "labor", 10),
    "模板拆除": ("m²", 15, 25, "labor", 6),
    # 砌筑工程
    "加气混凝土砌块": ("m³", 2, 4, "labor", 5),
    "砖墙": ("m³", 1.5, 3, "labor", 5),
    # 钢结构工程
    "钢柱安装": ("根", 0.5, 2, "labor", 4),
    "钢梁安装": ("根", 1, 5, "labor", 4),
    "钢屋架安装": ("榀", 0.5, 1.5, "labor", 4),
    "高强螺栓": ("套", 100, 200, "labor", 4),
    "钢结构焊接": ("m", 3, 12, "labor", 3),
    "钢结构防腐": ("m²", 15, 30, "labor", 6),
    "楼承板铺设": ("m²", 20, 40, "labor", 6),
    # 脚手架工程
    "外架搭设": ("m²", 8, 15, "labor", 6),
    "外架拆除": ("m²", 20, 35, "labor", 6),
    "内支撑架搭设": ("m³", 3, 6, "labor", 6),
    # 防水工程
    "SBS防水卷材": ("m²", 15, 30, "labor", 4),
    "聚氨酯防水": ("m²", 20, 40, "labor", 4),
    "屋面保温": ("m²", 30, 50, "labor", 5),
    # 装饰装修
    "内墙抹灰": ("m²", 12, 20, "labor", 6),
    "外墙抹灰": ("m²", 8, 15, "labor", 6),
    "墙面贴砖": ("m²", 6, 12, "labor", 5),
    "地面贴砖": ("m²", 8, 15, "labor", 5),
    "内墙涂料": ("m²", 25, 40, "labor", 6),
    "吊顶安装": ("m²", 8, 15, "labor", 5),
    "门窗安装": ("樘", 2, 5, "labor", 3),
    # 机电安装
    "电缆敷设": ("m", 50, 120, "labor", 4),
    "桥架安装": ("m", 10, 20, "labor", 4),
    "配电箱安装": ("台", 2, 4, "labor", 2),
    "灯具安装": ("套", 15, 30, "labor", 4),
    "给水管PPR": ("m", 20, 40, "labor", 4),
    "排水管PVC": ("m", 25, 45, "labor", 4),
    "消防管道": ("m", 8, 15, "labor", 4),
    "风管制作安装": ("m²", 3, 8, "labor", 4),
    "卫生洁具安装": ("套", 2, 4, "labor", 2),
    # 预制构件
    "预制柱安装": ("根", 3, 6, "machine", 1),
    "预制梁安装": ("根", 4, 8, "machine", 1),
    "预制叠合板安装": ("块", 5, 10, "machine", 1),
    "预制墙板安装": ("块", 3, 6, "machine", 1),
    "预制楼梯安装": ("跑", 3, 6, "machine", 1),
}


def match_productivity(work_content: str) -> tuple | None:
    """根据工作内容关键词匹配生产率数据"""
    content_lower = work_content.strip()
    
    # 精确匹配优先
    for key, value in PRODUCTIVITY_DB.items():
        if key in content_lower or key.replace("Ⅰ", "一").replace("Ⅱ", "二").replace("Ⅲ", "三").replace("Ⅳ", "四") in content_lower:
            return (key, value)
    
    # 模糊匹配
    fuzzy_rules = [
        ("挖土", "人工挖土ⅠⅡ类"),
        ("回填", "土方回填人工"),
        ("灌注桩", "钻孔灌注桩800"),
        ("管桩", "管桩"),
        ("搅拌桩", "水泥搅拌桩"),
        ("混凝土", "柱混凝土"),
        ("钢筋", "钢筋绑扎梁"),
        ("模板", "木模梁板"),
        ("拆除", "模板拆除"),
        ("砌体", "加气混凝土砌块"),
        ("砌块", "加气混凝土砌块"),
        ("砌筑", "加气混凝土砌块"),
        ("钢柱", "钢柱安装"),
        ("钢梁", "钢梁安装"),
        ("焊接", "钢结构焊接"),
        ("防腐", "钢结构防腐"),
        ("防水", "SBS防水卷材"),
        ("抹灰", "内墙抹灰"),
        ("贴砖", "地面贴砖"),
        ("涂料", "内墙涂料"),
        ("吊顶", "吊顶安装"),
        ("门窗", "门窗安装"),
        ("电缆", "电缆敷设"),
        ("桥架", "桥架安装"),
        ("灯具", "灯具安装"),
        ("给水", "给水管PPR"),
        ("排水", "排水管PVC"),
        ("消防", "消防管道"),
        ("风管", "风管制作安装"),
        ("预制", "预制柱安装"),
        ("外架", "外架搭设"),
        ("脚手架", "外架搭设"),
    ]
    
    for keyword, db_key in fuzzy_rules:
        if keyword in content_lower:
            return (db_key, PRODUCTIVITY_DB[db_key])
    
    return None


def estimate_duration(quantity: float, unit: str, work_content: str, 
                      method: str = "all", adjustment: float = 1.0) -> dict:
    """
    估算单项工程的持续时间
    
    参数:
        quantity: 工程量数值
        unit: 工程量单位
        work_content: 工作内容描述
        method: 计算方式 (quota/experience/composite/all)
        adjustment: 综合修正系数
    
    返回:
        dict 包含估算结果
    """
    match_result = match_productivity(work_content)
    
    result = {
        "work_content": work_content,
        "quantity": quantity,
        "unit": unit,
        "method": method,
        "adjustment": adjustment,
        "matched": False,
        "quota_days": None,
        "experience_days": None,
        "composite_days": None,
        "final_days": None,
        "note": "",
    }
    
    if match_result:
        key, (prod_unit, low, high, prod_type, default_workers) = match_result
        result["matched"] = True
        result["match_key"] = key
        result["prod_unit"] = prod_unit
        result["prod_range"] = f"{low}~{high}"
        result["prod_type"] = "台班" if prod_type == "machine" else "人·天"
        result["default_workers"] = default_workers
        
        # 取平均值作为基准产量
        avg_prod = (low + high) / 2
        
        if method in ("quota", "all"):
            # 定额法: 工程量 / 综合产量 × 修正系数
            if prod_type == "machine":
                duration = (quantity / avg_prod) * adjustment
            else:
                duration = (quantity / avg_prod) * adjustment
            result["quota_days"] = round(duration, 1)
        
        if method in ("experience", "all"):
            # 经验法: 基于定额法结果，增加 10~20% 浮动作为经验修正
            if result["quota_days"] is not None:
                exp_factor = 1.1 + (high - low) / (2 * avg_prod) * 0.2
                result["experience_days"] = round(result["quota_days"] * exp_factor, 1)
        
        if method in ("composite", "all"):
            # 综合法: 取定额法和经验法的加权平均
            if result["quota_days"] is not None and result["experience_days"] is not None:
                result["composite_days"] = round(
                    (result["quota_days"] * 0.6 + result["experience_days"] * 0.4), 1
                )
        
        # 确定最终工期
        if method == "all":
            result["final_days"] = result["composite_days"]
            result["note"] = "综合法（定额60%+经验40%）"
        elif method == "quota":
            result["final_days"] = result["quota_days"]
            result["note"] = "定额法"
        elif method == "experience":
            result["final_days"] = result["experience_days"]
            result["note"] = "经验法"
        elif method == "composite":
            result["final_days"] = result["composite_days"]
            result["note"] = "综合法"
    else:
        result["note"] = "未匹配到定额数据，需手动输入产量或使用经验系数"
    
    # 向上取整到0.5天
    if result["final_days"] is not None:
        result["final_days"] = round(result["final_days"] * 2) / 2
    
    return result


def read_csv_input(filepath: str) -> list[dict]:
    """读取CSV格式的工程量清单"""
    items = []
    with open(filepath, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                quantity = float(row.get("工程量", 0))
            except (ValueError, TypeError):
                quantity = 0
            items.append({
                "分部工程": row.get("分部工程", "").strip(),
                "分项工程": row.get("分项工程", "").strip(),
                "工作内容": row.get("工作内容", "").strip(),
                "工程量": quantity,
                "单位": row.get("单位", "").strip(),
            })
    return items


def write_excel_output(results: list[dict], output_path: str, method: str, adjustment: float):
    """输出Excel估算结果"""
    wb = openpyxl.Workbook()
    
    # --- Sheet 1: 估算结果汇总 ---
    ws = wb.active
    ws.title = "工时估算结果"
    
    # 表头样式
    header_font = Font(name="微软雅黑", bold=True, size=11, color="FFFFFF")
    header_fill = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell_alignment = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin")
    )
    
    # 标题行
    ws.merge_cells("A1:K1")
    title_cell = ws["A1"]
    title_cell.value = "建筑工程工时估算表"
    title_cell.font = Font(name="微软雅黑", bold=True, size=14)
    title_cell.alignment = Alignment(horizontal="center")
    
    # 参数信息行
    ws.merge_cells("A2:K2")
    info_cell = ws["A2"]
    info_cell.value = f"计算方式: {method} | 修正系数: {adjustment} | 生成时间: {__import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M')}"
    info_cell.font = Font(name="微软雅黑", size=9, color="666666")
    info_cell.alignment = Alignment(horizontal="center")
    
    # 表头
    headers = ["序号", "分部工程", "分项工程", "工作内容", "工程量", "单位", 
               "匹配定额", "产量范围", "定额法(天)", "经验法(天)", "综合法(天)", "最终工期(天)", "备注"]
    col_widths = [6, 15, 15, 25, 10, 8, 15, 14, 12, 12, 12, 12, 25]
    
    for col_idx, (header, width) in enumerate(zip(headers, col_widths), 1):
        cell = ws.cell(row=3, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    
    # 数据行
    warn_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    
    for row_idx, item in enumerate(results, 4):
        data = [
            row_idx - 3,
            item.get("分部工程", ""),
            item.get("分项工程", ""),
            item.get("work_content", item.get("工作内容", "")),
            item.get("quantity", item.get("工程量", 0)),
            item.get("unit", item.get("单位", "")),
            item.get("match_key", "-"),
            item.get("prod_range", "-"),
            item.get("quota_days", "-"),
            item.get("experience_days", "-"),
            item.get("composite_days", "-"),
            item.get("final_days", "-"),
            item.get("note", ""),
        ]
        
        for col_idx, value in enumerate(data, 1):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            cell.alignment = cell_alignment
            cell.border = thin_border
            cell.font = Font(name="微软雅黑", size=10)
        
        # 未匹配项高亮警告
        if not item.get("matched", False):
            for col_idx in range(1, len(data) + 1):
                ws.cell(row=row_idx, column=col_idx).fill = warn_fill
    
    # 汇总行
    summary_row = len(results) + 4
    ws.merge_cells(f"A{summary_row}:I{summary_row}")
    ws.cell(row=summary_row, column=1, value="合计").font = Font(name="微软雅黑", bold=True, size=11)
    ws.cell(row=summary_row, column=1).alignment = Alignment(horizontal="right")
    
    total = sum(item.get("final_days") or 0 for item in results)
    total_cell = ws.cell(row=summary_row, column=12, value=total)
    total_cell.font = Font(name="微软雅黑", bold=True, size=11, color="C00000")
    total_cell.alignment = cell_alignment
    
    # --- Sheet 2: 分部工程汇总 ---
    ws2 = wb.create_sheet("分部工程汇总")
    
    # 按分部工程汇总
    section_summary = {}
    for item in results:
        section = item.get("分部工程", "未分类")
        days = item.get("final_days") or 0
        section_summary[section] = section_summary.get(section, 0) + days
    
    ws2.merge_cells("A1:C1")
    ws2["A1"].value = "分部工程工期汇总"
    ws2["A1"].font = Font(name="微软雅黑", bold=True, size=14)
    ws2["A1"].alignment = Alignment(horizontal="center")
    
    for col_idx, header in enumerate(["序号", "分部工程", "工期(天)"], 1):
        cell = ws2.cell(row=2, column=col_idx, value=header)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
        cell.border = thin_border
    
    ws2.column_dimensions["A"].width = 8
    ws2.column_dimensions["B"].width = 25
    ws2.column_dimensions["C"].width = 12
    
    for idx, (section, days) in enumerate(sorted(section_summary.items(), key=lambda x: -x[1]), 1):
        ws2.cell(row=idx + 2, column=1, value=idx).border = thin_border
        ws2.cell(row=idx + 2, column=2, value=section).border = thin_border
        ws2.cell(row=idx + 2, column=2).font = Font(name="微软雅黑", size=10)
        ws2.cell(row=idx + 2, column=3, value=round(days, 1)).border = thin_border
    
    # --- Sheet 3: 使用说明 ---
    ws3 = wb.create_sheet("使用说明")
    ws3.column_dimensions["A"].width = 80
    instructions = [
        "【工时估算表使用说明】",
        "",
        "1. 黄色高亮行为未匹配到定额数据的工作项，需手动填写工期",
        "2. 最终工期已按0.5天精度向上取整",
        "3. 修正系数默认1.0，可根据实际情况调整：",
        "   - 海外项目建议 0.5~0.8",
        "   - 雨季施工建议 0.7~0.85",
        "   - 标准层重复建议 1.1~1.3",
        "4. 计算方式说明：",
        "   - 定额法：基于标准产量直接计算",
        "   - 经验法：定额法 × 经验修正系数",
        "   - 综合法：定额法×60% + 经验法×40%",
        "",
        "5. 本估算为初步工期参考，实际排程应考虑：",
        "   - 工序间的逻辑关系（搭接、串联）",
        "   - 模板周转次数",
        "   - 混凝土养护时间（7~14天）",
        "   - 材料进场时间",
        "   - 关键路径分析",
    ]
    for idx, line in enumerate(instructions, 1):
        ws3.cell(row=idx, column=1, value=line).font = Font(name="微软雅黑", size=10)
    
    wb.save(output_path)
    return output_path


def create_sample_csv(output_path: str):
    """创建示例CSV文件"""
    sample_data = [
        ["分部工程", "分项工程", "工作内容", "工程量", "单位"],
        ["地基与基础", "土方工程", "机械挖土", "5000", "m³"],
        ["地基与基础", "土方工程", "土方回填人工", "2000", "m³"],
        ["地基与基础", "桩基工程", "钻孔灌注桩800", "2400", "m"],
        ["主体结构", "混凝土工程", "柱混凝土", "800", "m³"],
        ["主体结构", "混凝土工程", "梁板混凝土", "3000", "m³"],
        ["主体结构", "钢筋工程", "钢筋绑扎梁", "500", "t"],
        ["主体结构", "钢筋工程", "钢筋绑扎板", "400", "t"],
        ["主体结构", "模板工程", "木模梁板", "25000", "m²"],
        ["主体结构", "砌筑工程", "加气混凝土砌块", "1500", "m³"],
        ["钢结构", "钢结构安装", "钢柱安装", "60", "根"],
        ["钢结构", "钢结构安装", "钢梁安装", "200", "根"],
        ["钢结构", "钢结构安装", "楼承板铺设", "15000", "m²"],
        ["建筑装饰", "抹灰工程", "内墙抹灰", "30000", "m²"],
        ["建筑装饰", "涂料工程", "内墙涂料", "30000", "m²"],
        ["建筑电气", "电气安装", "电缆敷设", "5000", "m"],
        ["建筑电气", "电气安装", "灯具安装", "2000", "套"],
        ["建筑给排水", "给排水安装", "给水管PPR", "3000", "m"],
        ["建筑给排水", "给排水安装", "排水管PVC", "2500", "m"],
    ]
    
    with open(output_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerows(sample_data)
    
    return output_path


def main():
    parser = argparse.ArgumentParser(description="建筑工程工时估算工具")
    parser.add_argument("--input", "-i", help="输入CSV文件路径")
    parser.add_argument("--output", "-o", default="工时估算结果.xlsx", help="输出Excel文件路径")
    parser.add_argument("--method", "-m", default="all", choices=["quota", "experience", "composite", "all"],
                        help="计算方式: quota(定额法), experience(经验法), composite(综合法), all(全部)")
    parser.add_argument("--workers", "-w", type=int, default=0, help="每日投入人数（0=使用默认值）")
    parser.add_argument("--adjustment", "-a", type=float, default=1.0, help="综合修正系数（默认1.0）")
    parser.add_argument("--sample", "-s", action="store_true", help="生成示例CSV文件")
    
    args = parser.parse_args()
    
    if args.sample:
        sample_path = "工程量清单示例.csv"
        create_sample_csv(sample_path)
        print(f"✅ 示例文件已生成: {sample_path}")
        print(f"   使用方式: python worktime_estimate.py -i {sample_path} -o 工时估算结果.xlsx")
        return
    
    if not args.input:
        print("❌ 请指定输入文件: python worktime_estimate.py -i 工程量清单.csv")
        print("   或使用 --sample 生成示例文件")
        sys.exit(1)
    
    if not os.path.exists(args.input):
        print(f"❌ 文件不存在: {args.input}")
        sys.exit(1)
    
    # 读取输入
    items = read_csv_input(args.input)
    print(f"📋 读取到 {len(items)} 项工程量数据")
    
    # 逐项估算
    results = []
    for item in items:
        est = estimate_duration(
            quantity=item["工程量"],
            unit=item["单位"],
            work_content=item["工作内容"],
            method=args.method,
            adjustment=args.adjustment,
        )
        # 合并原始数据
        est["分部工程"] = item["分部工程"]
        est["分项工程"] = item["分项工程"]
        results.append(est)
    
    # 统计匹配情况
    matched = sum(1 for r in results if r["matched"])
    unmatched = len(results) - matched
    
    print(f"✅ 匹配定额: {matched} 项 | 未匹配: {unmatched} 项")
    print(f"📊 计算方式: {args.method} | 修正系数: {args.adjustment}")
    
    # 输出结果
    write_excel_output(results, args.output, args.method, args.adjustment)
    print(f"📁 结果已保存: {args.output}")
    
    # 打印简要结果
    print("\n" + "=" * 80)
    print(f"{'序号':>4} {'工作内容':<20} {'工程量':>8} {'单位':>4} {'工期(天)':>8} {'备注'}")
    print("-" * 80)
    for idx, r in enumerate(results, 1):
        days_str = str(r["final_days"]) if r["final_days"] is not None else "待定"
        note = "✓" if r["matched"] else "⚠ 未匹配"
        print(f"{idx:>4} {r['work_content']:<20} {r['quantity']:>8} {r['unit']:>4} {days_str:>8} {note}")
    print("=" * 80)
    
    total = sum(r.get("final_days") or 0 for r in results)
    print(f"{'合计工期':>20} {total:>24} 天")


if __name__ == "__main__":
    main()
