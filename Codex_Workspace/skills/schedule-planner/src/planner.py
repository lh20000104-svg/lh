"""
工期计划编排引擎主入口

串联整个编排流程:
  工时估算结果 + WBS + 约束
    → 依赖图构建 (DependencyBuilder)
    → 流水分段识别 (FlowRecognizer)
    → 间隙注入 (GapInjector)
    → CPM 计算 (CPMSolver)
    → ScheduleResult
    → ProjectXMLGenerator → project.xml
"""

from datetime import date
from pathlib import Path
from typing import Optional
from collections import defaultdict

from .models import (
    Activity,
    Dependency,
    GapSpec,
    ProjectCalendar,
    ResourceDef,
    ScheduleResult,
)
from .dependency_builder import DependencyBuilder
from .flow_recognizer import FlowRecognizer
from .gap_injector import GapInjector
from .cpm_solver import CPMSolver
from .estimator import EstimationAdjuster, ProjectContext


class SchedulePlanner:
    """
    工期计划编排引擎

    Usage:
        planner = SchedulePlanner()
        result = planner.plan(activities, project_start="2026-05-15")
        planner.export_xml(result, "output/project.xml")
    """

    def __init__(self, rules_dir: Optional[Path] = None):
        if rules_dir is None:
            rules_dir = Path(__file__).parent.parent / "rules"
        self.rules_dir = Path(rules_dir)
        self.dep_builder = DependencyBuilder(rules_dir)
        self.flow_recognizer = FlowRecognizer()
        self.gap_injector = GapInjector(rules_dir)
        self.cpm_solver = CPMSolver()
        self.estimator = EstimationAdjuster(rules_dir)

    def plan(
        self,
        activities: list[Activity],
        project_start: date | str,
        project_name: str = "工期计划",
        resources: Optional[list[ResourceDef]] = None,
        calendar: Optional[ProjectCalendar] = None,
        context: Optional[ProjectContext] = None,
    ) -> ScheduleResult:
        """
        完整的工期计划编排

        Args:
            activities: 活动列表（含工时估算结果，尚未排程）
            project_start: 项目开始日期
            project_name: 项目名称
            resources: 资源定义列表
            calendar: 项目日历

        Returns:
            ScheduleResult: 排好的工期计划
        """
        if isinstance(project_start, str):
            project_start = date.fromisoformat(project_start)

        # Step 0: 工期估算调整 — 地区/季节/海外修正
        if context:
            self.estimator.adjust(activities, context)
            # 插入材料前置期活动
            lead_activities = self.estimator.get_material_lead_activities(
                activities, project_start, context.is_overseas
            )
            activities = activities + lead_activities

        # Step 1: 依赖图构建 — 匹配工艺链，推断依赖关系
        build_result = self.dep_builder.build(activities)

        # Step 2: 将推断的依赖写入活动（dep_builder 只返回关系，不修改活动）
        self._apply_built_dependencies(activities, build_result)

        # Step 3: 流水分段识别 — 仅在同建筑多段场景下生效
        # 多单体独立建筑不触发流水（zone标记为不同building时）
        flow_result = self.flow_recognizer.recognize(activities)
        flow_warnings = []

        if flow_result["has_zones"] and flow_result["zone_count"] >= 2:
            # 判断是否为流水段（同建筑多段）vs 独立单体（不同建筑）
            # 简化：zone数 > 1 且所有zone包含"段"或数字编号 → 流水段
            zone_order = flow_result.get("zone_order", [])
            is_flow = any(('段' in z) for z in zone_order if z)
            
            if is_flow:
                flow_warnings.append(
                    f"检测到{flow_result['zone_count']}个流水段: {', '.join(zone_order)}"
                )
                zone_deps = self.flow_recognizer.generate_dependencies(activities)
                self._apply_zone_dependencies(activities, zone_deps)
            else:
                flow_warnings.append(
                    f"检测到{flow_result['zone_count']}栋独立建筑: {', '.join(zone_order)}"
                )
        elif flow_result.get("suggestion") and flow_result["suggestion"].get("suggested_zones", 1) > 1:
            sug = flow_result["suggestion"]
            flow_warnings.append(
                f"未检测到施工段标注。建议分{sug['suggested_zones']}段施工（"
                f"{sug['reason']}），在活动的 zone 字段标注区段后重试"
            )

        # Step 4: 间隙注入 — 为每个活动计算工艺间隙
        gap_results = self.gap_injector.inject_all(activities)

        # 间隙注入到依赖关系 —— 关键:
        # 如果活动 A 有间隙 (如混凝土养护)，
        # 则所有依赖 A 的后续活动 B 的前驱依赖上要附加该间隙
        for activity in activities:
            gaps = gap_results.get(activity.wbs_code, [])
            if not gaps:
                continue
            # 查找所有以本活动为前置的依赖
            for other in activities:
                for dep in other.predecessors:
                    if dep.predecessor_id == activity.wbs_code and not dep.gap:
                        dep.gap = gaps[0]  # 取第一个有效间隙
                        break

        # Step 5: CPM 计算 — 拓扑排序 + 正向/反向传递 + 关键路径
        scheduled = self.cpm_solver.solve(activities, project_start)
        critical_path = self.cpm_solver.get_critical_path()

        # Step 6: 组装结果
        # 添加汇总节点（分部层级）
        summary_tasks = self._build_summary_tasks(scheduled)

        result = ScheduleResult(
            project_name=project_name,
            project_start=project_start,
            project_finish=self._compute_finish_date(scheduled),
            total_days=self.cpm_solver.project_duration,
            tasks=scheduled + summary_tasks,
            resources=resources or [],
            calendar=calendar or ProjectCalendar(),
            critical_path=critical_path,
            warnings=flow_warnings,
            unmatched=build_result.get("unmatched", []),
        )

        # 检查关键里程碑
        self._add_warnings(result)

        return result

    def export_xml(self, result: ScheduleResult, output_path: str) -> str:
        """导出为 Project XML 文件"""
        from .project_xml import ProjectXMLGenerator
        generator = ProjectXMLGenerator()
        return generator.write_file(result, output_path)

    def export_excel(self, result: ScheduleResult, output_path: str) -> str:
        """导出为 Excel 预览文件"""
        from .excel_preview import ExcelPreviewGenerator
        generator = ExcelPreviewGenerator()
        return generator.generate(result, output_path)

    def export_gantt(self, result: ScheduleResult, output_path: str) -> str:
        """导出为交互式 HTML 甘特图"""
        from .gantt_renderer import render_gantt
        return render_gantt(result, output_path)

    def _apply_built_dependencies(self, activities: list[Activity], build_result: dict):
        """将依赖图构建器的结果写入活动的 predecessors 列表"""
        dependency_map = build_result.get("dependency_map", {})
        activity_map = {a.wbs_code: a for a in activities}

        for successor_wbs, deps in dependency_map.items():
            if successor_wbs in activity_map:
                activity = activity_map[successor_wbs]
                existing_pred_ids = {d.predecessor_id for d in activity.predecessors}
                for dep in deps:
                    if dep.predecessor_id not in existing_pred_ids:
                        activity.predecessors.append(dep)
                        existing_pred_ids.add(dep.predecessor_id)

    def _apply_zone_dependencies(self, activities: list[Activity], zone_deps: list[Dependency]):
        """
        将流水分段的段间依赖写入活动

        对每个 zone_dep，找到同一分部、同一工艺、不同区段的后段活动，
        为其添加 FS 依赖（前段同工艺 → 后段同工艺）
        """
        if not zone_deps:
            return

        activity_map = {a.wbs_code: a for a in activities}

        # 按 zone + division + primary_tag 建立索引
        indexed: dict[tuple[str, str, str], list[Activity]] = defaultdict(list)
        for a in activities:
            if a.zone and not a.is_summary:
                tag = a.process_tags[0] if a.process_tags else ""
                indexed[(a.zone, a.division, tag)].append(a)

        for dep in zone_deps:
            pred = activity_map.get(dep.predecessor_id)
            if not pred:
                continue

            pred_tag = pred.process_tags[0] if pred.process_tags else ""

            # 找到后段同工艺的活动
            for (zone, division, tag), acts in indexed.items():
                if zone != pred.zone and division == pred.division and tag == pred_tag:
                    for act in acts:
                        existing = {d.predecessor_id for d in act.predecessors}
                        if dep.predecessor_id not in existing:
                            act.predecessors.append(Dependency(
                                predecessor_id=dep.predecessor_id,
                                relation=dep.relation,
                            ))

    def _build_summary_tasks(self, activities: list[Activity]) -> list[Activity]:
        """自动生成分部工程汇总节点"""
        from collections import defaultdict

        divisions = defaultdict(list)
        for a in activities:
            if a.division:
                divisions[a.division].append(a)

        summaries = []
        uid_offset = max((a.uid for a in activities), default=100) + 1
        task_id_offset = max((a.task_id for a in activities), default=100) + 1

        for div_name, div_activities in divisions.items():
            div_start = min(a.start_date for a in div_activities if a.start_date)
            div_finish = max(a.finish_date for a in div_activities if a.finish_date)
            div_duration = sum(a.duration_days for a in div_activities)

            summary = Activity(
                uid=uid_offset,
                task_id=task_id_offset,
                wbs_code=f"SUM_{div_name}",
                name=div_name,
                division=div_name,
                start_date=div_start if div_start else None,
                finish_date=div_finish if div_finish else None,
                duration_days=div_duration,
                is_summary=True,
                outline_level=2,
            )
            summaries.append(summary)
            uid_offset += 1
            task_id_offset += 1

        return summaries

    @staticmethod
    def _compute_finish_date(activities: list[Activity]) -> date:
        """计算项目结束日期"""
        dates = [a.finish_date for a in activities if a.finish_date]
        return max(dates) if dates else date.today()

    def _add_warnings(self, result: ScheduleResult):
        """检测并添加排程警告"""
        # 关键路径过长警告
        if result.critical_path and len(result.critical_path) > 20:
            result.warnings.append(
                f"关键路径包含 {len(result.critical_path)} 个节点，建议检查是否可并行优化"
            )

        # 未匹配项警告
        if result.unmatched:
            names = []
            for u in result.unmatched:
                if isinstance(u, dict):
                    names.append(u.get("name", u.get("work_item", "未知")))
                elif hasattr(u, 'name'):
                    names.append(u.name)
                else:
                    names.append(str(u))
            result.warnings.append(
                f"{len(result.unmatched)} 项工作未匹配到工艺链: {', '.join(names[:3])}"
                + ("..." if len(names) > 3 else "")
            )

        # 总工期提示
        if result.total_days > 365:
            result.warnings.append(f"总工期 {result.total_days} 天（超过1年），建议确认合理性")
