"""
条件化间隙注入器

根据 rules/gap_formulas.yaml 中的条件化公式，
为每个活动计算其工艺间隙，并注入到依赖关系的间隙字段中。

核心逻辑:
  base_value + sum(satisfied_factors.add_days) → clamped to [min, max]
"""

import yaml
from pathlib import Path
from typing import Optional

from .models import Activity, Dependency, GapSpec


class GapFormula:
    """单个间隙类型的计算公式"""
    def __init__(self, gap_type: str, data: dict):
        self.gap_type: str = gap_type
        self.name: str = data.get("name", gap_type)
        self.base: float = data.get("base", 0)
        self.factors: list[dict] = data.get("factors", [])
        self.min: float = data.get("min", 0)
        self.max: float = data.get("max", 999)
        self.description: str = data.get("description", "")

    def compute(self, context: dict) -> tuple[float, str]:
        """
        根据上下文计算工艺间隙

        Args:
            context: 活动属性字典，
              { "volume_per_pour": 1200, "season": "winter", ... }

        Returns:
            (computed_days, reason_string)
        """
        days = self.base
        reasons = [f"基础 {self.base}d"]

        for factor in self.factors:
            condition = factor.get("condition", "")
            if self._evaluate_condition(condition, context):
                add = factor.get("add_days", 0)
                if add > 0:
                    days += add
                    reasons.append(f"{factor['name']} +{add}d")

        # 限制范围
        original = days
        days = max(self.min, min(self.max, days))
        if days != original:
            reasons.append(f"限制在 [{self.min}, {self.max}]")

        reason = " → ".join(reasons) if len(reasons) > 1 else reasons[0]
        return days, reason

    @staticmethod
    def _evaluate_condition(condition: str, context: dict) -> bool:
        """
        简单的条件求值器

        支持:
          - key == value / key != value
          - key >= number / key <= number
          - key in [...] / key not in [...]
          - key contains 'str'
          - and / or 组合
        """
        if not condition:
            return True

        try:
            condition = condition.strip()

            # 处理 and / or
            if " or " in condition:
                parts = condition.split(" or ")
                return any(GapFormula._evaluate_condition(p, context) for p in parts)
            if " and " in condition:
                parts = condition.split(" and ")
                return all(GapFormula._evaluate_condition(p, context) for p in parts)

            # key in [...]  (List 成员检查)
            if " in [" in condition:
                key_part, list_part = condition.split(" in [", 1)
                key = key_part.strip()
                items_str = list_part.rstrip("]")
                items = [i.strip().strip("'\"") for i in items_str.split(",")]
                return context.get(key) in items

            # key not in [...]
            if " not in [" in condition:
                key_part, list_part = condition.split(" not in [", 1)
                key = key_part.strip()
                items_str = list_part.rstrip("]")
                items = [i.strip().strip("'\"") for i in items_str.split(",")]
                return context.get(key) not in items

            # key contains 'str'
            if " contains " in condition:
                key_part, value_part = condition.split(" contains ", 1)
                key = key_part.strip()
                value = value_part.strip().strip("'\"")
                context_val = context.get(key, "")
                if isinstance(context_val, list):
                    return value in context_val
                return value in str(context_val)

            # key >= number
            if " >= " in condition:
                key, val = condition.split(" >= ")
                return float(context.get(key.strip(), 0)) >= float(val.strip())

            # key <= number
            if " <= " in condition:
                key, val = condition.split(" <= ")
                return float(context.get(key.strip(), 0)) <= float(val.strip())

            # key == value
            if " == " in condition:
                key, val = condition.split(" == ")
                return str(context.get(key.strip(), "")) == val.strip().strip("'\"")

            # key != value
            if " != " in condition:
                key, val = condition.split(" != ")
                return str(context.get(key.strip(), "")) != val.strip().strip("'\"")

            # 简单布尔键
            return bool(context.get(condition, False))

        except Exception:
            return False


class GapInjector:
    """条件化间隙注入器"""

    def __init__(self, rules_dir: Optional[Path] = None):
        if rules_dir is None:
            rules_dir = Path(__file__).parent.parent / "rules"
        self.rules_dir = Path(rules_dir)
        self.formulas: dict[str, GapFormula] = {}
        self._load_formulas()

    def _load_formulas(self):
        """加载间隙公式文件"""
        formula_file = self.rules_dir / "gap_formulas.yaml"
        if not formula_file.exists():
            raise FileNotFoundError(f"间隙公式文件不存在: {formula_file}")

        with open(formula_file, encoding="utf-8") as f:
            rules = yaml.safe_load(f)

        for gap_type, data in rules.get("gaps", {}).items():
            self.formulas[gap_type] = GapFormula(gap_type, data)

    def inject(self, activity: Activity, context: Optional[dict] = None) -> list[GapSpec]:
        """
        为活动计算并注入工艺间隙

        遍历活动的 process_tags，找到匹配的间隙类型，
        计算实际天数，在依赖关系中添加间隙。

        Args:
            activity: 需要计算间隙的活动
            context: 活动上下文（施工条件），
              如未提供则从 activity 的属性自动提取

        Returns:
            生成的 GapSpec 列表
        """
        if context is None:
            context = self._extract_context(activity)

        gaps = []
        for tag in activity.process_tags:
            if tag in self.formulas:
                formula = self.formulas[tag]
                days, reason = formula.compute(context)
                if days > 0:
                    gap = GapSpec(
                        gap_type=tag,
                        computed_days=days,
                        description=reason,
                    )
                    gaps.append(gap)

        return gaps

    def inject_all(self, activities: list[Activity]) -> dict[str, list[GapSpec]]:
        """
        批量为所有活动注入间隙

        Returns:
            {activity.wbs_code: [GapSpec, ...]}
        """
        results = {}
        for activity in activities:
            if not activity.is_summary and not activity.is_milestone:
                gaps = self.inject(activity)
                if gaps:
                    results[activity.wbs_code] = gaps
        return results

    def _extract_context(self, activity: Activity) -> dict:
        """
        从活动属性中提取上下文参数
        供间隙公式条件求值使用
        """
        ctx = {
            # 从 process_tags 提取
            "process_tags": activity.process_tags,

            # 从 division 推断
            "division": activity.division,
            "is_underground": "地基与基础" in activity.division,

            # 从 zone 推断
            "zone_type": self._infer_zone_type(activity.zone, activity.division),

            # 从 notes 提取关键词
            "volume_per_pour": self._extract_number(activity.notes, r"(\d+)\s*m[³3]"),
            "thickness": self._extract_number(activity.notes, r"厚\s*(\d+)\s*[毫m厘]"),
            "area": 0,  # 默认，需要外部提供
            "total_tonnage": 0,

            # 季节（需要外部提供，默认非冬季）
            "season": "summer",
            "avg_temp": 20,
            "has_waterproof_requirement": "防水" in activity.notes,

            # 混凝土强度等级
            "grade": self._extract_grade(activity.notes),

            # 钢结构检测方法
            "ndt_method": "UT",
            "is_third_party_inspection": False,
            "weld_count": 0,

            # 砌体相关
            "is_top_course": False,
            "mortar_type": "水泥砂浆",
            "floor_height": 3.0,

            # 模板相关
            "formwork_type": "木模",

            # 钢结构
            "has_complex_details": False,
            "is_overseas_project": False,
        }
        return ctx

    @staticmethod
    def _infer_zone_type(zone: Optional[str], division: str) -> str:
        if not zone:
            return "地下室" if "基础" in division else "标准层"
        zone_lower = zone.lower()
        if any(w in zone_lower for w in ["屋面", "屋顶", "roof"]):
            return "屋面"
        if any(w in zone_lower for w in ["卫生间", "厨房", "阳台", "浴"]):
            return "卫生间"
        if any(w in zone_lower for w in ["地下室", "地下", "basement"]):
            return "地下室"
        return "标准层"

    @staticmethod
    def _extract_number(text: str, pattern: str) -> float:
        import re
        match = re.search(pattern, text)
        return float(match.group(1)) if match else 0

    @staticmethod
    def _extract_grade(text: str) -> str:
        import re
        match = re.search(r"C(\d{2})", text)
        return f"C{match.group(1)}" if match else "C30"

    @property
    def formula_count(self) -> int:
        return len(self.formulas)
