"""
工期计划数据模型

WBSNode → Activity → Dependency → GapSpec → ScheduleResult
五层结构体，支撑从项目输入到 Project XML 的完整映射
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional, Literal


class RelationType(str, Enum):
    FS = "FS"   # Finish-to-Start
    SS = "SS"   # Start-to-Start
    FF = "FF"   # Finish-to-Finish
    SF = "SF"   # Start-to-Finish


@dataclass
class GapSpec:
    """条件化工艺间隙 — 不是固定值，是运行时计算的条件函数"""
    gap_type: str                          # "concrete_cure" | "water_test" | "ndt" | "settlement"
    computed_days: float                   # 运行时计算后的实际天数
    description: str = ""                  # 人读说明

    def __post_init__(self):
        if self.computed_days < 0:
            raise ValueError(f"gap days must be >= 0, got {self.computed_days}")


@dataclass
class Dependency:
    """工序间依赖关系 — 完整约束定义"""
    predecessor_id: str                    # 前置活动的 wbs_code 或 task_id
    relation: RelationType = RelationType.FS
    lag_days: float = 0                    # 偏移量（正=滞后, 负=提前）
    gap: Optional[GapSpec] = None          # 工艺间隙（运行时会加到 lag_days 上）

    @property
    def effective_lag(self) -> float:
        return self.lag_days + (self.gap.computed_days if self.gap else 0)


@dataclass
class ResourceDef:
    """资源定义"""
    uid: int
    name: str
    max_units: float                       # 最大可用数量（班组数、台数）
    resource_type: int = 1                 # 1=工时资源, 0=材料资源


@dataclass
class ResourceAssignment:
    """资源到活动的分配"""
    resource_uid: int
    units: float                           # 该活动占用的资源量


@dataclass
class Activity:
    """可调度的最小单元（叶子节点）"""
    uid: int                               # Project 内部 UID
    task_id: int                           # 显示行号
    wbs_code: str                          # "01-02-A"
    name: str
    division: str                          # 分部工程名称
    zone: Optional[str] = None             # 施工段标识
    duration_days: float = 0
    start_date: Optional[date] = None
    finish_date: Optional[date] = None
    predecessors: list[Dependency] = field(default_factory=list)
    resource_assignments: list[ResourceAssignment] = field(default_factory=list)
    process_tags: list[str] = field(default_factory=list)  # ["concrete", "waterproof"]
    notes: str = ""
    is_summary: bool = False               # 汇总节点（非叶子）
    is_milestone: bool = False
    is_critical: bool = False
    outline_level: int = 1

    @property
    def outline_number(self) -> str:
        """根据 wbs_code 生成 OutlineNumber（不含根节点前缀）"""
        parts = self.wbs_code.split("-")
        result = []
        for p in parts:
            try:
                result.append(str(int(p)))
            except ValueError:
                result.append(p)  # 非数字编码（如里程碑 M1）保留原样
        return ".".join(result)

    @property
    def all_predecessors_satisfied(self) -> bool:
        """所有前置是否已排程（用于拓扑排序验证）"""
        # 由调度器维护，这里仅作接口定义
        return True


@dataclass
class CalendarException:
    """日历例外（假期、特殊停工日）"""
    uid: int
    name: str
    from_date: datetime
    to_date: datetime
    exception_type: int = 1                # 1=非工作日


@dataclass
class ProjectCalendar:
    """项目日历"""
    name: str = "标准"
    working_days: list[int] = field(default_factory=lambda: [2, 3, 4, 5, 6])  # Mon-Fri
    work_start: str = "08:00:00"
    work_end: str = "17:00:00"
    lunch_start: str = "12:00:00"
    lunch_end: str = "13:00:00"
    exceptions: list[CalendarException] = field(default_factory=list)

    @property
    def hours_per_day(self) -> float:
        """每日工作小时数"""
        morning = self._parse_time(self.lunch_start) - self._parse_time(self.work_start)
        afternoon = self._parse_time(self.work_end) - self._parse_time(self.lunch_end)
        return (morning + afternoon) / 3600

    @staticmethod
    def _parse_time(t: str) -> int:
        h, m, s = map(int, t.split(":"))
        return h * 3600 + m * 60 + s


@dataclass
class ScheduleResult:
    """工期计划编排的完整结果 — Project XML 生成器的输入"""
    project_name: str
    project_start: date
    project_finish: date
    total_days: float
    tasks: list[Activity] = field(default_factory=list)
    resources: list[ResourceDef] = field(default_factory=list)
    calendar: ProjectCalendar = field(default_factory=ProjectCalendar)
    critical_path: list[str] = field(default_factory=list)  # 关键路径上的 wbs_code 列表
    warnings: list[str] = field(default_factory=list)
    unmatched: list[dict] = field(default_factory=list)
