"""
多单体并行编排器

将活动按建筑分组，每组独立编排（各自的依赖链互不干扰），
最后合并为一个统一的工期计划。

使用场景: 多栋独立建筑（非流水段），如博菱二期5栋单体。
"""

from datetime import date
from typing import Optional

from .models import Activity, ProjectCalendar, ResourceDef, ScheduleResult
from .planner import SchedulePlanner
from .estimator import ProjectContext


def group_by_building(activities: list[Activity]) -> dict[str, list[Activity]]:
    """
    按建筑分组活动
    
    分组依据:
      1. zone 字段（如 "WS3", "WHWS1"）
      2. division 后缀（如 "地基与基础-WS3" → WS3）
      3. wbs_code 前缀（如 "WS3-01" → WS3）
    """
    groups: dict[str, list[Activity]] = {}
    unassigned: list[Activity] = []

    for act in activities:
        building = _extract_building(act)
        if building:
            if building not in groups:
                groups[building] = []
            groups[building].append(act)
        else:
            unassigned.append(act)

    # 未归类的作为共享活动（如采购、准备等）
    if unassigned:
        groups["_shared"] = unassigned

    return groups


def _extract_building(activity: Activity) -> Optional[str]:
    """从活动属性中提取建筑标识"""
    # 1. zone 字段
    if activity.zone:
        return activity.zone

    # 2. wbs_code 前缀（XXX-01 → XXX）
    if activity.wbs_code and "-" in activity.wbs_code:
        prefix = activity.wbs_code.split("-")[0]
        if prefix and not prefix.startswith("0") and len(prefix) >= 2:
            return prefix

    # 3. division 后缀
    if activity.division and "-" in activity.division:
        suffix = activity.division.split("-")[-1]
        if suffix and len(suffix) >= 2:
            return suffix

    return None


class MultiBuildingPlanner:
    """
    多单体并行编排器

    用法:
        planner = MultiBuildingPlanner()
        result = planner.plan(activities, project_name='Borine Phase 2',
                              project_start=date(2025,1,16))
    """

    def __init__(self):
        self.single_planner = SchedulePlanner()

    def plan(
        self,
        activities: list[Activity],
        project_start: date,
        project_name: str = "多单体工程",
        resources: Optional[list[ResourceDef]] = None,
        calendar: Optional[ProjectCalendar] = None,
        context: Optional[ProjectContext] = None,
        shared_start_first: bool = True,  # 共享活动(采购等)先启动
    ) -> ScheduleResult:
        """
        编排多单体工期计划

        流程:
          1. 按建筑分组
          2. 每组独立运行 SchedulePlanner（各自的依赖链）
          3. 合并所有任务到统一 ScheduleResult
          4. 共享活动(准备/采购)先启动

        Args:
            shared_start_first: 共享活动是否先于各建筑启动
        """
        groups = group_by_building(activities)
        shared = groups.pop("_shared", [])

        all_tasks = []
        max_finish = project_start
        uid_offset = 1
        tid_offset = 1

        # 编排共享活动
        if shared:
            shared_result = self.single_planner.plan(
                shared, project_start,
                project_name=f"{project_name}-准备",
                context=context,
            )
            all_tasks.extend(shared_result.tasks)
            uid_offset = max((t.uid for t in shared_result.tasks), default=1) + 1
            tid_offset = max((t.task_id for t in shared_result.tasks), default=1) + 1
            max_finish = shared_result.project_finish

        # 编排各建筑（全部并行，从同一日开始）
        for building, building_acts in sorted(groups.items()):
            bldg_result = self.single_planner.plan(
                building_acts, project_start,
                project_name=f"{project_name}-{building}",
                context=context,
            )

            # 重新编号 UID/TID 避免冲突
            for task in bldg_result.tasks:
                if task.uid > 0:
                    task.uid += uid_offset
                if task.task_id > 0:
                    task.task_id += tid_offset
                all_tasks.append(task)

            uid_offset += max((t.uid for t in bldg_result.tasks), default=100)
            tid_offset += max((t.task_id for t in bldg_result.tasks), default=100)
            max_finish = max(max_finish, bldg_result.project_finish)

        # 组装合并结果
        total_days = (max_finish - project_start).days

        return ScheduleResult(
            project_name=project_name,
            project_start=project_start,
            project_finish=max_finish,
            total_days=total_days,
            tasks=all_tasks,
            resources=resources or [],
            calendar=calendar or ProjectCalendar(),
            critical_path=[],  # 多单体各自有独立关键路径
            warnings=self._collect_warnings(groups, len(shared)),
        )

    def _collect_warnings(self, groups: dict, shared_count: int) -> list[str]:
        warnings = []
        warnings.append(f"多单体并行编排: {len(groups)}栋建筑 + {shared_count}项共享活动")
        return warnings
