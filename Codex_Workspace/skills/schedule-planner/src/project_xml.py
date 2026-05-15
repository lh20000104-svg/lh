"""
Project XML (MSPDI) 生成器

将 ScheduleResult 转写为 Microsoft Project 可直接打开的 XML 文件。
完整支持: WBS层级、FS/SS/FF/SF依赖+偏移量、工艺间隙、资源分配、日历例外。

用法:
    from src.models import ScheduleResult
    from src.project_xml import ProjectXMLGenerator
    
    generator = ProjectXMLGenerator()
    xml_str = generator.generate(result)
    generator.write_file(result, "output/project.xml")
"""

from datetime import date, datetime
from xml.dom import minidom
from xml.etree.ElementTree import Element, SubElement, tostring

from .models import (
    Activity,
    CalendarException,
    Dependency,
    ProjectCalendar,
    RelationType,
    ResourceDef,
    ScheduleResult,
)

# Project XML 命名空间
MSPDI_NS = "http://schemas.microsoft.com/project"


class RelationTypeMS:
    """MSPDI 中的关系类型编码"""
    FS = 1
    SS = 2
    FF = 3
    SF = 4

    @classmethod
    def from_relation(cls, rel: RelationType) -> int:
        return getattr(cls, rel.name)


class ConstraintTypeMS:
    """MSPDI 中的约束类型"""
    AS_SOON_AS_POSSIBLE = 1       # 尽早开始（默认）
    MUST_FINISH_ON = 4            # 必须完成于
    MUST_START_ON = 0             # 必须开始于
    FINISH_NO_LATER_THAN = 5


class ProjectXMLGenerator:
    """ScheduleResult → Project MSPDI XML"""

    HOURS_PER_DAY = 8
    DM_PER_DAY = 4800              # Project 内部 LinkLag 单位：十分之一分钟
    VERSION = "16"

    def generate(self, result: ScheduleResult) -> str:
        """生成完整的 MSPDI XML 字符串"""
        root = Element("Project", xmlns=MSPDI_NS)

        SubElement(root, "SaveVersion").text = self.VERSION
        SubElement(root, "Name").text = result.project_name
        SubElement(root, "Title").text = result.project_name
        SubElement(root, "StartDate").text = self._format_datetime(result.project_start)
        SubElement(root, "CalendarUID").text = "1"

        # 日历
        root.append(self._build_calendars(result.calendar))

        # 资源
        if result.resources:
            root.append(self._build_resources(result.resources))

        # 任务（定义 + 依赖关系）
        root.append(self._build_tasks(result.tasks, result.project_start))

        # 资源分配
        if result.resources:
            root.append(self._build_assignments(result.tasks))

        return self._pretty_xml(root)

    def write_file(self, result: ScheduleResult, filepath: str) -> str:
        """生成 XML 并写入文件，返回文件路径"""
        xml_str = self.generate(result)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(xml_str)
        return filepath

    # ---- 日历 ----

    def _build_calendars(self, calendar: ProjectCalendar) -> Element:
        cal_elem = Element("Calendars")
        cal = SubElement(cal_elem, "Calendar")
        SubElement(cal, "UID").text = "1"
        SubElement(cal, "Name").text = calendar.name
        SubElement(cal, "IsBaseCalendar").text = "1"

        weekdays = SubElement(cal, "WeekDays")
        for day_type in range(1, 8):  # 1=Sun → 7=Sat
            wd = SubElement(weekdays, "WeekDay")
            SubElement(wd, "DayType").text = str(day_type)
            is_working = day_type in calendar.working_days
            SubElement(wd, "DayWorking").text = "1" if is_working else "0"

            if is_working:
                working_times = SubElement(wd, "WorkingTimes")
                # 上午
                wt1 = SubElement(working_times, "WorkingTime")
                SubElement(wt1, "FromTime").text = calendar.work_start
                SubElement(wt1, "ToTime").text = calendar.lunch_start
                # 下午
                wt2 = SubElement(working_times, "WorkingTime")
                SubElement(wt2, "FromTime").text = calendar.lunch_end
                SubElement(wt2, "ToTime").text = calendar.work_end

        # 例外（假期等）
        if calendar.exceptions:
            exceptions = SubElement(cal, "Exceptions")
            for exc in calendar.exceptions:
                ex = SubElement(exceptions, "Exception")
                SubElement(ex, "UID").text = str(exc.uid)
                SubElement(ex, "Name").text = exc.name
                SubElement(ex, "Type").text = str(exc.exception_type)
                tp = SubElement(ex, "TimePeriod")
                SubElement(tp, "FromDate").text = self._format_datetime(exc.from_date)
                SubElement(tp, "ToDate").text = self._format_datetime(exc.to_date)

        return cal_elem

    # ---- 任务 ----

    def _build_tasks(self, tasks: list[Activity], project_start: date) -> Element:
        """构建任务节点（分两遍：定义 + 依赖）"""
        tasks_elem = Element("Tasks")

        # 插入项目根节点
        root_task = self._project_root_task(tasks)
        tasks_elem.append(self._task_element(root_task))

        # 第一遍：任务定义
        for task in sorted(tasks, key=lambda t: t.uid):
            tasks_elem.append(self._task_element(task))

        # 第二遍：依赖关系（通过独立的 Task 包装 PredecessorLink）
        for task in tasks:
            if task.predecessors:
                dep_task = SubElement(tasks_elem, "Task")
                SubElement(dep_task, "UID").text = str(task.uid)
                for dep in task.predecessors:
                    pred_uid = self._resolve_predecessor_uid(dep.predecessor_id, tasks)
                    if pred_uid is not None:
                        link = SubElement(dep_task, "PredecessorLink")
                        SubElement(link, "PredecessorUID").text = str(pred_uid)
                        SubElement(link, "Type").text = str(
                            RelationTypeMS.from_relation(dep.relation)
                        )
                        # LinkLag 包含偏移量 + 工艺间隙（单位：十分之一分钟）
                        total_lag = dep.effective_lag
                        SubElement(link, "LinkLag").text = str(self._days_to_dm(total_lag))

        return tasks_elem

    def _project_root_task(self, tasks: list[Activity]) -> Activity:
        """自动生成项目根节点（汇总所有叶子任务的工期）"""
        leaves = [t for t in tasks if not t.is_summary]
        total_hours = sum(t.duration_days for t in leaves) * self.HOURS_PER_DAY

        return Activity(
            uid=0,
            task_id=0,
            wbs_code="0",
            name="项目根节点",
            division="",
            duration_days=sum(t.duration_days for t in leaves),
            is_summary=True,
            outline_level=1,
        )

    def _task_element(self, task: Activity) -> Element:
        """生成单个 Task 节点"""
        t = Element("Task")

        SubElement(t, "UID").text = str(task.uid)
        SubElement(t, "ID").text = str(task.task_id)
        SubElement(t, "Name").text = task.name

        if task.is_summary:
            SubElement(t, "Summary").text = "1"
            return t  # 汇总节点不需要细节字段

        SubElement(t, "OutlineNumber").text = task.outline_number
        SubElement(t, "OutlineLevel").text = str(task.outline_level)
        SubElement(t, "WBS").text = task.wbs_code

        # 工期
        duration_hours = int(task.duration_days * self.HOURS_PER_DAY)
        SubElement(t, "Duration").text = f"PT{duration_hours}H0M0S"
        SubElement(t, "DurationFormat").text = "7"  # 7=天

        # 时间
        if task.start_date:
            SubElement(t, "Start").text = self._format_datetime(task.start_date)
        if task.finish_date:
            SubElement(t, "Finish").text = self._format_datetime(task.finish_date)

        # 里程碑
        if task.is_milestone:
            SubElement(t, "Milestone").text = "1"
            SubElement(t, "Duration").text = "PT0H0M0S"

        # 关键路径
        if task.is_critical:
            SubElement(t, "Critical").text = "1"

        # 约束
        SubElement(t, "ConstraintType").text = str(ConstraintTypeMS.AS_SOON_AS_POSSIBLE)
        SubElement(t, "CalendarUID").text = "-1"
        SubElement(t, "Priority").text = "500"

        if task.notes:
            SubElement(t, "Notes").text = task.notes

        return t

    def _resolve_predecessor_uid(self, wbs_code: str, tasks: list[Activity]) -> int | None:
        """根据 wbs_code 查找前置任务的 UID"""
        for task in tasks:
            if task.wbs_code == wbs_code:
                return task.uid
        return None

    # ---- 资源 ----

    def _build_resources(self, resources: list[ResourceDef]) -> Element:
        res_elem = Element("Resources")
        for res in resources:
            r = SubElement(res_elem, "Resource")
            SubElement(r, "UID").text = str(res.uid)
            SubElement(r, "ID").text = str(res.uid + 1)
            SubElement(r, "Name").text = res.name
            SubElement(r, "Type").text = str(res.resource_type)
            SubElement(r, "MaxUnits").text = str(res.max_units)
        return res_elem

    def _build_assignments(self, tasks: list[Activity]) -> Element:
        assign_elem = Element("Assignments")
        uid_counter = 0
        for task in tasks:
            for ra in task.resource_assignments:
                a = SubElement(assign_elem, "Assignment")
                SubElement(a, "UID").text = str(uid_counter)
                SubElement(a, "TaskUID").text = str(task.uid)
                SubElement(a, "ResourceUID").text = str(ra.resource_uid)
                SubElement(a, "Units").text = str(ra.units)
                uid_counter += 1
        return assign_elem

    # ---- 工具方法 ----

    @staticmethod
    def _format_datetime(d: date | datetime) -> str:
        """格式化为 Project XML 的 ISO 8601"""
        if isinstance(d, datetime):
            return d.strftime("%Y-%m-%dT%H:%M:%S")
        return f"{d.isoformat()}T08:00:00"

    @staticmethod
    def _days_to_dm(days: float) -> int:
        """天数 → Project LinkLag 单位（十分之一分钟）"""
        return int(days * ProjectXMLGenerator.DM_PER_DAY)

    @staticmethod
    def _pretty_xml(elem: Element) -> str:
        """美化 XML 输出"""
        raw = tostring(elem, encoding="unicode")
        dom = minidom.parseString(raw)
        return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + \
               dom.documentElement.toprettyxml(indent="  ")
