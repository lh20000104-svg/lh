"""
工期估算调整器

根据项目条件（地区/季节/材料类型）自动修正活动工期：
  1. 地区效率系数 (T = T_base / factor)
  2. 材料前置期自动注入
  3. 季节影响叠加
"""

import yaml
from pathlib import Path
from typing import Optional

from .models import Activity


class ProjectContext:
    """项目上下文参数"""
    def __init__(
        self,
        region: str = "domestic",
        season: str = "normal",
        is_overseas: bool = False,
        holidays: list[str] | None = None,
    ):
        self.region = region
        self.season = season
        self.is_overseas = is_overseas
        self.holidays = holidays or []


class EstimationAdjuster:
    """
    工期估算调整器

    用法:
        adjuster = EstimationAdjuster()
        ctx = ProjectContext(region="indonesia", is_overseas=True)
        adjusted = adjuster.adjust(activities, ctx)
    """

    def __init__(self, rules_dir: Optional[Path] = None):
        if rules_dir is None:
            rules_dir = Path(__file__).parent.parent / "rules"
        self.rules_dir = Path(rules_dir)
        self._load_params()

    def _load_params(self):
        param_file = self.rules_dir / "estimation_params.yaml"
        if not param_file.exists():
            self.params = {}
            return
        with open(param_file, encoding="utf-8") as f:
            self.params = yaml.safe_load(f) or {}

    def adjust(
        self,
        activities: list[Activity],
        context: ProjectContext,
    ) -> list[Activity]:
        """
        根据项目环境调整工期

        调整顺序: region → material_leadtime → season
        """
        region_factor = self._get_region_factor(context.region)
        season_loss = self._get_season_loss(context.season)
        material_leadtimes = self._get_material_leadtimes(context.is_overseas)

        for activity in activities:
            if activity.is_summary or activity.is_milestone:
                continue

            base_duration = activity.duration_days

            # 1. 地区效率修正
            if context.region != "domestic":
                activity.duration_days = round(base_duration / region_factor)
                activity.notes = (activity.notes or "") + \
                    f" [海外修正: {base_duration}d→{activity.duration_days}d, factor={region_factor}]"

            # 2. 季节影响
            if season_loss > 0 and self._is_season_affected(activity, context.season):
                pre_season = activity.duration_days
                activity.duration_days = round(activity.duration_days * (1 + season_loss))
                activity.notes = (activity.notes or "") + \
                    f" [{context.season}+{season_loss*100:.0f}%: {pre_season}d→{activity.duration_days}d]"

            # 3. 材料前置期 (为后续步骤留接口，实际通过planner层创建独立活动)
            # 标记需要前置期的材料
            for tag in activity.process_tags:
                if tag in material_leadtimes:
                    lt = material_leadtimes[tag]
                    activity.notes = (activity.notes or "") + \
                        f" [前置: {lt['name']}={lt['total_days']}d]"

        return activities

    def get_material_lead_activities(
        self,
        activities: list[Activity],
        project_start,
        is_overseas: bool = False,
    ) -> list[Activity]:
        """
        生成材料前置期活动列表

        Returns:
            需要插入到计划中的采购/加工活动
        """
        lead_activities = []
        material_leadtimes = self._get_material_leadtimes(is_overseas)
        seen_tags = set()
        uid = 1000

        for activity in activities:
            for tag in activity.process_tags:
                if tag in material_leadtimes and tag not in seen_tags:
                    lt = material_leadtimes[tag]
                    seen_tags.add(tag)
                    uid += 1
                    lead_activities.append(Activity(
                        uid=uid, task_id=uid,
                        wbs_code=f'LEAD-{tag}',
                        name=f'{lt["name"]}-采购加工({lt["total_days"]}d)',
                        division='采购前置',
                        duration_days=lt["total_days"],
                        process_tags=[tag, 'procurement'],
                        notes=f'海外采购周期: 加工{lt["base_days"]}d + 运输{lt["overseas_add"]}d',
                    ))

        return lead_activities

    def _get_region_factor(self, region: str) -> float:
        regions = self.params.get("region_efficiency", {})
        return regions.get(region, {}).get("factor", 1.0)

    def _get_season_loss(self, season: str) -> float:
        if season == "normal":
            return 0.0
        seasons = self.params.get("season_adjustment", {})
        return seasons.get(season, {}).get("efficiency_loss", 0.0)

    def _get_material_leadtimes(self, is_overseas: bool) -> dict:
        """返回 {tag: {name, total_days}} 映射"""
        materials = self.params.get("material_leadtime", {})
        result = {}
        for key, lt in materials.items():
            base = lt.get("base_days", 0)
            overseas = lt.get("overseas_add", 0) if is_overseas else 0
            for tag in lt.get("tags", []):
                result[tag] = {
                    "name": lt.get("name", key),
                    "base_days": base,
                    "overseas_add": overseas,
                    "total_days": base + overseas,
                }
        return result

    def _is_season_affected(self, activity: Activity, season: str) -> bool:
        """判断该活动是否受季节影响"""
        seasons = self.params.get("season_adjustment", {})
        affected = seasons.get(season, {}).get("affected_work", [])
        return any(tag in affected for tag in activity.process_tags)

    def compute_overseas_factor(self, region: str) -> float:
        """获取海外项目工效系数"""
        return self._get_region_factor(region)
