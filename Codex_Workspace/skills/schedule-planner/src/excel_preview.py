"""
Excel 预览生成器

将 ScheduleResult 导出为可读的 Excel 表格，用于导入 Project 前的人工校验。
包含两个 Sheet: 工期计划明细 + 关键路径汇总
"""

from .models import ScheduleResult, Activity


class ExcelPreviewGenerator:
    """ScheduleResult → Excel 预览文件"""

    def generate(self, result: ScheduleResult, output_path: str) -> str:
        """生成 Excel 预览文件，返回文件路径"""
        try:
            import openpyxl
            self._xl = openpyxl
        except ImportError:
            print("[跳过] openpyxl 未安装，跳过 Excel 预览生成。安装命令: pip install openpyxl")
            return ""

        wb = self._xl.Workbook()

        # Sheet 1: 工期计划明细
        ws1 = wb.active
        ws1.title = "工期计划明细"
        self._write_schedule_sheet(ws1, result)

        # Sheet 2: 关键路径
        ws2 = wb.create_sheet("关键路径")
        self._write_critical_path_sheet(ws2, result)

        # Sheet 3: 说明
        ws3 = wb.create_sheet("使用说明")
        self._write_instructions(ws3)

        wb.save(output_path)
        return output_path

    def _write_schedule_sheet(self, ws, result: ScheduleResult):
        headers = [
            "WBS编码", "任务名称", "分部工程", "施工段",
            "工期(天)", "开始日期", "结束日期",
            "前置任务", "搭接类型", "偏移量(天)", "工艺间隙",
            "关键路径", "备注"
        ]
        ws.append(headers)

        # 写入根节点
        ws.append([result.project_name, "", "", "",
                   result.total_days, str(result.project_start), str(result.project_finish),
                   "", "", "", "", "", ""])

        leaves = [t for t in result.tasks if not t.is_summary]
        for task in leaves:
            preds = []
            for dep in task.predecessors:
                pred_name = self._find_task_name(dep.predecessor_id, result.tasks)
                preds.append(f"{pred_name}({dep.relation}{'+' + str(int(dep.lag_days)) + 'd' if dep.lag_days else ''})")

            gap_desc = ""
            for dep in task.predecessors:
                if dep.gap:
                    gap_desc = f"{dep.gap.gap_type}={dep.gap.computed_days}d"

            ws.append([
                task.wbs_code, task.name, task.division, task.zone or "",
                task.duration_days,
                str(task.start_date) if task.start_date else "",
                str(task.finish_date) if task.finish_date else "",
                "; ".join(preds), "", "", gap_desc,
                "★" if task.is_critical else "", task.notes
            ])

        # 设置列宽
        col_widths = [12, 20, 12, 8, 10, 12, 12, 30, 10, 12, 14, 8, 20]
        for i, w in enumerate(col_widths, 1):
            ws.column_dimensions[self._xl.utils.get_column_letter(i)].width = w

    def _write_critical_path_sheet(self, ws, result: ScheduleResult):
        ws.append(["序号", "WBS编码", "任务名称", "工期(天)", "开始", "结束", "累计工期"])
        cumulative = 0
        for i, wbs in enumerate(result.critical_path, 1):
            task = self._find_task_by_wbs(wbs, result.tasks)
            if task:
                cumulative += task.duration_days
                ws.append([i, wbs, task.name, task.duration_days,
                          str(task.start_date), str(task.finish_date), cumulative])

    def _write_instructions(self, ws):
        ws.append(["使用说明"])
        ws.append([])
        ws.append(["1. 本文件为工期计划预览，用于导入 Project 前的人工校验"])
        ws.append(["2. 正式导入请使用同目录下的 project.xml 文件"])
        ws.append(["3. 在 Project 中: File → Open → 选择 project.xml → 直接打开"])
        ws.append(["4. 导入后请检查: WBS层级、依赖关系、关键路径是否正确"])

    @staticmethod
    def _find_task_name(wbs_code: str, tasks: list[Activity]) -> str:
        for t in tasks:
            if t.wbs_code == wbs_code:
                return t.name
        return wbs_code

    @staticmethod
    def _find_task_by_wbs(wbs_code: str, tasks: list[Activity]) -> Activity | None:
        for t in tasks:
            if t.wbs_code == wbs_code:
                return t
        return None
