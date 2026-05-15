"""
流水分段识别器

A+B 结合方案：
  A: 从 zone 字段显式提取区段标识，自动生成段间流水关系
  B: 无显式标注时，根据总工期和工序数反推建议分区方案

核心逻辑：
  1. 检测 zone 模式 → 提取区段列表
  2. 按 (分部, 工艺标签, 区段) 三维分组
  3. 生成横向段间 FS 依赖（同工艺同分部，前段→后段）
  4. 修正跨段纵向依赖（断开不合理的跨段串行链）
  5. 自动推断分区建议（B方案，无zone时触发）

流水公式：
  m = 施工段数
  n = 施工过程数（同一工艺链的步骤数）
  K = 流水步距（相邻段开始同一工艺的时间间隔）
  T = (m + n - 1) × K + ΣG
"""

import re
from collections import defaultdict
from typing import Optional

from .models import Activity, Dependency, RelationType


class ZoneInfo:
    """区段信息"""
    def __init__(self, zone_name: str, activities: list[Activity]):
        self.zone_name = zone_name
        self.activities = activities
        self.processes: list[str] = []  # 按顺序的工艺标签列表

    @property
    def count(self) -> int:
        return len(self.activities)


class FlowGroup:
    """流水组：同一分部+同一工艺链的不同区段"""
    def __init__(self, division: str, process_tag: str):
        self.division = division
        self.process_tag = process_tag
        self.zones: dict[str, list[Activity]] = defaultdict(list)  # zone_name → activities

    def add(self, zone: str, activity: Activity):
        self.zones[zone].append(activity)

    @property
    def zone_names(self) -> list[str]:
        return list(self.zones.keys())

    @property
    def zone_count(self) -> int:
        return len(self.zones)

    @property
    def is_flow_scenario(self) -> bool:
        """是否构成流水场景（至少2个区段）"""
        return self.zone_count >= 2


class FlowRecognizer:
    """
    流水分段识别器

    识别活动列表中的流水分段模式，生成段间依赖关系。

    支持:
      - 显式标注: zone="A区", "B区", "1段", "2段", "Zone 1" ...
      - 自动推断: 无标注时建议最优分区数
    """

    # 区段模式匹配
    ZONE_PATTERNS = [
        r"([A-E])区",           # A区, B区
        r"(\d+)段",             # 1段, 2段
        r"([一二三四五])区",      # 一区, 二区
        r"区\s*([A-E])",        # 区 A, 区 B
        r"Zone\s*(\d+)",        # Zone 1, Zone 2
        r"Part\s*(\d+)",        # Part 1, Part 2
        r"([A-E])\s*区",        # A 区, B 区
        r"段\s*(\d+)",          # 段 1, 段 2
    ]

    def __init__(self):
        self.zones: dict[str, ZoneInfo] = {}
        self.flow_groups: list[FlowGroup] = []
        self.suggestion: Optional[dict] = None  # 自动推断建议

    def recognize(self, activities: list[Activity]) -> dict:
        """
        主入口：分析活动列表，识别流水分段

        返回:
          {
            "has_zones": bool,              # 是否检测到区段标注
            "zones": {name: ZoneInfo},       # 区段信息
            "flow_groups": [FlowGroup],      # 流水组（需要生成段间依赖的）
            "suggestion": dict or None,      # 分区建议（B方案）
            "zone_count": int,               # 区段总数
          }
        """
        leaf_activities = [a for a in activities if not a.is_summary and not a.is_milestone]

        # Step 1: 按 zone 字段分组
        zone_map = self._group_by_zone(leaf_activities)

        if not zone_map or len(zone_map) <= 1:
            # B方案：无显式标注，生成推断建议
            self.suggestion = self._suggest_zones(leaf_activities)
            return {
                "has_zones": False,
                "zones": {},
                "flow_groups": [],
                "suggestion": self.suggestion,
                "zone_count": self.suggestion.get("suggested_zones", 1) if self.suggestion else 1,
            }

        # Step 2: 构建 ZoneInfo
        self.zones = {}
        for zone_name, zone_activities in zone_map.items():
            self.zones[zone_name] = ZoneInfo(zone_name, zone_activities)

        # Step 3: 按 (分部, 工艺标签) 构建流水组
        self.flow_groups = self._build_flow_groups(leaf_activities)

        # Step 4: 排序区段
        zone_order = self._sort_zone_names(list(self.zones.keys()))

        return {
            "has_zones": True,
            "zones": self.zones,
            "flow_groups": self.flow_groups,
            "suggestion": None,
            "zone_count": len(self.zones),
            "zone_order": zone_order,
        }

    def generate_dependencies(self, activities: list[Activity]) -> list[Dependency]:
        """
        生成流水分段的段间依赖关系

        横向依赖：同一工艺、同一分部、相邻区段 → FS
          Z1.钢筋 → Z2.钢筋 → Z3.钢筋
          Z1.模板 → Z2.模板 → Z3.模板

        返回: 需要添加到活动上的额外 Dependency 列表
        """
        extra_deps = []

        for group in self.flow_groups:
            if not group.is_flow_scenario:
                continue

            sorted_zones = self._sort_zone_names(group.zone_names)

            # 为每对相邻区段生成横向 FS 依赖
            for i in range(len(sorted_zones) - 1):
                prev_zone = sorted_zones[i]
                next_zone = sorted_zones[i + 1]

                prev_activities = group.zones[prev_zone]
                next_activities = group.zones[next_zone]

                # 前段同工艺 → 后段同工艺 (FS)
                # 如果同一工艺在同一区段有多项活动，取第一个作为依赖目标
                for prev_act in prev_activities:
                    for next_act in next_activities:
                        extra_deps.append(Dependency(
                            predecessor_id=prev_act.wbs_code,
                            relation=RelationType.FS,
                        ))
                        break  # 同一段只连一次
                    break  # 只取第一个前段活动

        return extra_deps

    def compute_flow_step(self, group: FlowGroup) -> float:
        """
        计算流水步距 K

        K = max(各段同工艺活动的工期)

        Args:
            group: 流水组

        Returns:
            流水步距（天）
        """
        if not group.is_flow_scenario:
            return 0

        max_duration = 0
        for zone_name, activities in group.zones.items():
            for activity in activities:
                max_duration = max(max_duration, activity.duration_days)

        return max_duration

    def compute_flow_duration(self, group: FlowGroup, gap_days: float = 0) -> float:
        """
        计算流水施工总工期

        T = (m + n - 1) × K + G

        Args:
            group: 流水组
            gap_days: 额外的工艺间隙

        Returns:
            流水总工期（天）
        """
        m = group.zone_count  # 施工段数
        n = len(set(act.process_tags[0] for act in group.zones[group.zone_names[0]]
                    if act.process_tags))  # 施工过程数（简化）
        if n == 0:
            n = 1
        K = self.compute_flow_step(group)

        return (m + n - 1) * K + gap_days

    # ---- 内部方法 ----

    def _group_by_zone(self, activities: list[Activity]) -> dict[str, list[Activity]]:
        """按 zone 字段分组"""
        zone_map = defaultdict(list)
        for activity in activities:
            zone = self._extract_zone(activity.zone or "")
            if zone:
                zone_map[zone].append(activity)
            else:
                # 无 zone → 归为默认区 "默认段"
                zone_map["默认段"].append(activity)
        return dict(zone_map)

    def _extract_zone(self, zone_text: str) -> str:
        """从 zone 文本中提取标准化的区段名称"""
        if not zone_text:
            return ""

        # 匹配已知模式
        for pattern in self.ZONE_PATTERNS:
            match = re.search(pattern, zone_text)
            if match:
                return f"区{match.group(1)}"

        # 无匹配则原样返回
        return zone_text.strip()

    def _build_flow_groups(self, activities: list[Activity]) -> list[FlowGroup]:
        """
        构建流水组

        同一分部 + 同一工艺标签 + 不同区段 → 一个流水组
        """
        groups: dict[tuple, FlowGroup] = {}

        for activity in activities:
            zone = self._extract_zone(activity.zone or "")
            if not zone:
                continue

            # 使用主要工艺标签作为分组键
            primary_tag = activity.process_tags[0] if activity.process_tags else "unknown"
            key = (activity.division, primary_tag)

            if key not in groups:
                groups[key] = FlowGroup(activity.division, primary_tag)

            groups[key].add(zone, activity)

        return list(groups.values())

    def _sort_zone_names(self, zone_names: list[str]) -> list[str]:
        """区段名称排序（A < B < C, 1 < 2 < 3）"""
        def sort_key(name):
            # 尝试提取数字
            match = re.search(r'(\d+)', name)
            if match:
                return (0, int(match.group(1)))
            # 尝试提取字母
            match = re.search(r'([A-E])', name)
            if match:
                return (1, ord(match.group(1)))
            # 中文数字
            cn_num = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}
            match = re.search(r'([一二三四五])', name)
            if match:
                return (2, cn_num.get(match.group(1), 99))
            return (9, name)

        return sorted(zone_names, key=sort_key)

    def _suggest_zones(self, activities: list[Activity]) -> dict:
        """
        自动推断最优分区数（B方案）

        启发式规则：
          1. 地下室：通常 2~3 段（后浇带分割）
          2. 标准层：每层 1 段，但可多层为一段
          3. 总工期约束：如工期较长可多分段以并行
        """
        # 目前返回基准建议
        total_duration = sum(a.duration_days for a in activities if not a.is_summary)
        activity_count = len([a for a in activities if not a.is_summary])

        # 简单启发式：活动数 > 10 且总工期 > 60d → 建议分2段
        if activity_count > 10 and total_duration > 60:
            zones = 2
        elif activity_count > 20 and total_duration > 120:
            zones = 3
        else:
            zones = 1  # 不推荐分段

        return {
            "suggested_zones": zones,
            "reason": (
                f"共{activity_count}项活动，总基准工期{total_duration:.0f}天，"
                f"建议分{zones}段施工"
            ),
            "estimated_duration_single": total_duration,
            "estimated_duration_multi": total_duration / zones if zones > 0 else total_duration,
        }

    @property
    def has_explicit_zones(self) -> bool:
        return len(self.zones) > 1
