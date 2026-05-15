"""
依赖图构建器

根据工艺链规则文件，将工时估算结果中的每个工作项匹配到对应工艺链步骤，
自动推断工序间的依赖关系（FS/SS/FF/SF + 偏移量）。

使用规则文件: rules/process_chains.yaml

工作流程:
  1. 加载工艺链规则
  2. 按分部工程分组工作项
  3. 关键词匹配：将工作项名称匹配到工艺链步骤
  4. 链内编排：同一工艺链内按步骤顺序生成 FS 依赖
  5. 跨链编排：根据 cross_chain_rules 生成链间依赖
  6. 未匹配项标注，提示用户手动补充
"""

import yaml
from pathlib import Path
from typing import Optional
from collections import defaultdict

from .models import Activity, Dependency, RelationType


class ProcessChain:
    """工艺链中的单个步骤"""
    def __init__(self, data: dict):
        self.id: str = data["id"]
        self.name: str = data["name"]
        self.keywords: list[str] = data.get("keywords", [])
        self.tags: list[str] = data.get("tags", [])
        self.gap_after: Optional[str] = data.get("gap_after")
        self.resources: list[str] = data.get("resources", [])
        self.optional: bool = data.get("optional", False)


class Chain:
    """完整的工艺链"""
    def __init__(self, data: dict):
        self.name: str = data["name"]
        self.division: str = data["division"]
        self.steps: list[ProcessChain] = [ProcessChain(s) for s in data.get("steps", [])]
        self.repeat_per_floor: bool = data.get("repeat_per_floor", False)
        self.depends_on_chains: list[str] = data.get("depends_on_chains", [])
        self.depends_on: list[str] = data.get("depends_on", [])

    def match(self, work_name: str) -> Optional[ProcessChain]:
        """关键词匹配：将工作项名称匹配到最合适的工艺步骤"""
        best_step = None
        best_score = 0
        for step in self.steps:
            score = sum(1 for kw in step.keywords if kw in work_name)
            if score > best_score:
                best_score = score
                best_step = step
        return best_step if best_score > 0 else None


class DependencyBuilder:
    """依赖图构建器"""

    def __init__(self, rules_dir: Optional[Path] = None):
        if rules_dir is None:
            rules_dir = Path(__file__).parent.parent / "rules"
        self.rules_dir = Path(rules_dir)
        self.chains: list[Chain] = []
        self.cross_chain_rules: list[dict] = []
        self.parallel_rules: list[dict] = []
        self._load_rules()

    def _load_rules(self):
        """加载工艺链规则文件"""
        chain_file = self.rules_dir / "process_chains.yaml"
        if not chain_file.exists():
            raise FileNotFoundError(f"工艺链规则文件不存在: {chain_file}")

        with open(chain_file, encoding="utf-8") as f:
            rules = yaml.safe_load(f)

        self.chains = [Chain(c) for c in rules.get("chains", [])]
        self.cross_chain_rules = rules.get("cross_chain_rules", [])
        self.parallel_rules = rules.get("parallel_rules", [])

    def build(self, activities: list[Activity]) -> dict:
        """
        主入口：为活动列表构建完整的依赖关系图

        返回:
          {
            "matched": {wbs_code: step_info},            # 成功匹配项
            "unmatched": [activity],                      # 未匹配项
            "dependency_map": {successor_wbs: [Dependency]},  # 后继→前置映射
            "chain_order": list[chain_name],              # 工艺链执行顺序
          }
        """
        result = {
            "matched": {},
            "unmatched": [],
            "dependency_map": defaultdict(list),
            "chain_order": [],
        }

        # 保存活动引用供后续 zone 隔离使用
        self._all_activities = activities

        # Step 1: 将活动按分部工程分组
        by_division = self._group_by_division(activities)

        # Step 2: 逐活动匹配到工艺链步骤
        activity_to_step = {}  # {activity.wbs_code: (chain, step)}

        for activity in activities:
            chain, step = self._match_activity(activity)
            if step:
                activity_to_step[activity.wbs_code] = (chain, step)
                result["matched"][activity.wbs_code] = {
                    "chain": chain.name,
                    "step_id": step.id,
                    "step_name": step.name,
                }
                # 填充工艺标签（从步骤继承，同时追加 gap_after 作为间隙标签）
                if not activity.process_tags:
                    activity.process_tags = list(step.tags)
                if step.gap_after and step.gap_after not in activity.process_tags:
                    activity.process_tags.append(step.gap_after)
            else:
                result["unmatched"].append(activity)

        # Step 3: 链内依赖生成
        self._build_intra_chain_deps(activity_to_step, activities, result["dependency_map"])

        # Step 4: 跨链依赖生成
        self._build_cross_chain_deps(activity_to_step, activities, result["dependency_map"])

        # Step 5: 应用依赖到活动（废弃，改为 planner 层处理）
        # self._apply_dependencies(activities, result["dependency_map"])

        return result

    def _group_by_division(self, activities: list[Activity]) -> dict[str, list[Activity]]:
        groups = defaultdict(list)
        for a in activities:
            if not a.is_summary and not a.is_milestone:
                groups[a.division].append(a)
        return dict(groups)

    def _match_activity(self, activity: Activity) -> tuple[Optional[Chain], Optional[ProcessChain]]:
        """将单个活动匹配到工艺链步骤"""
        if activity.is_summary or activity.is_milestone:
            return None, None

        # 先根据分部工程找匹配的链
        candidates = [c for c in self.chains if c.division == activity.division]

        # 如果分部不匹配，尝试所有链（跨部匹配）
        if not candidates:
            candidates = self.chains

        best_chain = None
        best_step = None
        best_score = 0

        for chain in candidates:
            step = chain.match(activity.name)
            if step:
                # 计算匹配得分（关键词命中数加权）
                score = sum(1 for kw in step.keywords if kw in activity.name)
                # 分部匹配加分
                if chain.division == activity.division:
                    score += 2
                if score > best_score:
                    best_score = score
                    best_chain = chain
                    best_step = step

        return best_chain, best_step

    def _build_intra_chain_deps(
        self,
        activity_to_step: dict,
        activities: list[Activity],
        dependency_map: dict,
    ):
        """
        链内依赖：同一工艺链内，按步骤顺序生成 FS 依赖
        
        按 (zone, chain_name) 分组：
        - 同建筑同链内才产生依赖
        - 不同建筑的同一链互不干扰
        """
        # 按 (zone, chain_name) 分组
        chain_zone_activities = defaultdict(list)
        for wbs_code, (chain, step) in activity_to_step.items():
            # 获取活动归属的建筑/区域
            zone = ""
            for a in activities:
                if a.wbs_code == wbs_code:
                    zone = a.zone or ""
                    break
            key = (zone, chain.name)
            chain_zone_activities[key].append((wbs_code, step))

        for (zone, chain_name), items in chain_zone_activities.items():
            chain = next(c for c in self.chains if c.name == chain_name)
            # 按步骤在链中的位置排序
            step_order = {s.id: idx for idx, s in enumerate(chain.steps)}
            items.sort(key=lambda x: step_order.get(x[1].id, 999))

            # 生成链内 FS 依赖（步骤 n → 步骤 n+1）
            for idx in range(len(items) - 1):
                prev_wbs, prev_step = items[idx]
                next_wbs, next_step = items[idx + 1]
                dependency_map[next_wbs].append(Dependency(
                    predecessor_id=prev_wbs,
                    relation=RelationType.FS,
                ))

    def _build_cross_chain_deps(
        self,
        activity_to_step: dict,
        activities: list[Activity],
        dependency_map: dict,
    ):
        """跨链依赖"""
        all_activities = {a.wbs_code: a for a in activities}

        for rule in self.cross_chain_rules:
            if "divisions" in rule:
                divisions = rule["divisions"]
                for idx in range(len(divisions) - 1):
                    self._add_division_deps(
                        divisions[idx], divisions[idx + 1],
                        activity_to_step, dependency_map
                    )
            elif "chains" in rule:
                chain_names = rule["chains"]
                relation = RelationType(rule.get("relation", "FS"))
                lag = rule.get("lag_days", 0)
                self._add_chain_deps(
                    chain_names, relation, lag,
                    activity_to_step, dependency_map
                )

        # 处理链定义的 depends_on_chains 字段
        for chain in self.chains:
            for parent_chain in chain.depends_on_chains:
                if parent_chain in [c.name for c in self.chains]:
                    # FS 跨链：前序链的最后一项 → 后续链的第一项
                    prev_items = sorted(
                        [w for w, (c, s) in activity_to_step.items() if c.name == parent_chain],
                        key=lambda w: w
                    )
                    next_items = sorted(
                        [w for w, (c, s) in activity_to_step.items() if c.name == chain.name],
                        key=lambda w: w
                    )
                    if prev_items and next_items:
                        dependency_map[next_items[0]].append(Dependency(
                            predecessor_id=prev_items[-1],  # 前序链的最后一项
                            relation=RelationType.FS,
                        ))

    def _add_division_deps(
        self, prev_div: str, next_div: str,
        activity_to_step: dict, dependency_map: dict,
    ):
        """分部间：上一分部的出口 → 下一分部的入口，按 zone 隔离"""
        # 收集所有 zone
        zones = set()
        for wbs, (c, s) in activity_to_step.items():
            for a in self._all_activities:
                if a.wbs_code == wbs and a.zone:
                    zones.add(a.zone)
        
        if not zones:
            zones = {""}  # 默认无zone
        
        for zone in zones:
            prev_exits = []
            next_entries = []
            for wbs, (c, s) in activity_to_step.items():
                act_zone = ""
                for a in self._all_activities:
                    if a.wbs_code == wbs:
                        act_zone = a.zone or ""
                        break
                if act_zone != zone:
                    continue
                if c.division == prev_div:
                    prev_exits.append(wbs)
                elif c.division == next_div:
                    next_entries.append(wbs)
            
            if prev_exits and next_entries:
                for entry in next_entries[:1]:
                    dependency_map[entry].append(Dependency(
                        predecessor_id=prev_exits[-1],
                        relation=RelationType.FS,
                    ))

    def _add_chain_deps(
        self, chain_names: list, relation: RelationType, lag: float,
        activity_to_step: dict, dependency_map: dict,
    ):
        """
        链间依赖：前序链的最后一项 → 后继链的第一项

        对于同链引用（如 steel_structure → steel_structure），
        逐项连接：链内第N项 → 链内第N+1项（同链自引用场景）
        """
        for idx in range(len(chain_names) - 1):
            prev_chain_name = chain_names[idx]
            next_chain_name = chain_names[idx + 1]

            prev_items = [w for w, (c, s) in activity_to_step.items() if c.name == prev_chain_name]
            next_items = [w for w, (c, s) in activity_to_step.items() if c.name == next_chain_name]

            if not prev_items or not next_items:
                continue

            if prev_chain_name == next_chain_name:
                # 同链自引用：首项→末项的逐项连接（如钢柱→钢梁→螺栓→焊接→探伤）
                # 这种情况已在链内依赖中处理，此处跳过
                continue

            # 按步骤在链中的位置排序，确保取到首尾
            prev_chain = next((c for c in self.chains if c.name == prev_chain_name), None)
            next_chain = next((c for c in self.chains if c.name == next_chain_name), None)

            if prev_chain and next_chain:
                prev_step_order = {s.id: i for i, s in enumerate(prev_chain.steps)}
                next_step_order = {s.id: i for i, s in enumerate(next_chain.steps)}

                # 将 wbs_code 映射到步骤位置后排序
                prev_sorted = sorted(
                    prev_items,
                    key=lambda w: prev_step_order.get(
                        next((s.id for c2, s in [activity_to_step[w]] if c2.name == prev_chain_name), ""),
                        999
                    )
                )
                next_sorted = sorted(
                    next_items,
                    key=lambda w: next_step_order.get(
                        next((s.id for c2, s in [activity_to_step[w]] if c2.name == next_chain_name), ""),
                        999
                    )
                )

                # 前序链最后一项 → 后继链第一项
                dependency_map[next_sorted[0]].append(Dependency(
                    predecessor_id=prev_sorted[-1],
                    relation=relation,
                    lag_days=lag,
                ))
            else:
                # 回退：使用简单首尾连接
                dependency_map[next_items[0]].append(Dependency(
                    predecessor_id=prev_items[-1],
                    relation=relation,
                    lag_days=lag,
                ))

    @property
    def chain_count(self) -> int:
        return len(self.chains)

    @property
    def loaded_rules(self) -> dict:
        return {
            "chains": self.chain_count,
            "cross_chain_rules": len(self.cross_chain_rules),
            "parallel_rules": len(self.parallel_rules),
        }
