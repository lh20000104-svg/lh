"""
CPM (关键路径法) 求解器

从依赖图和工时估算结果出发，计算每个活动的：
  - ES (最早开始) / EF (最早结束)
  - LS (最晚开始) / LF (最晚结束)
  - Total Float (总时差)
  - 关键路径（Float = 0 的活动链）

算法:
  正向传递：依赖图拓扑排序 → 计算 ES/EF
  反向传递：从终点反推 → 计算 LS/LF
  关键路径：收集 Float = 0 的活动
"""

from datetime import date, timedelta
from collections import defaultdict, deque
from typing import Optional

from .models import Activity, Dependency, RelationType


class CPMSolver:
    """
    关键路径法求解器

    输入: 活动列表 + 依赖关系 + 项目开始日期
    输出: 完整的排程结果
    """

    HOURS_PER_DAY = 8

    def __init__(self):
        self.activities: list[Activity] = []
        self.deps: dict[str, list[Dependency]] = {}  # wbs_code → 该活动的依赖列表
        self.reverse_deps: dict[str, list[str]] = {}  # wbs_code → 依赖于该活动的后继列表
        self.start_date: date | None = None

    def solve(
        self,
        activities: list[Activity],
        project_start: date,
    ) -> list[Activity]:
        """
        主入口：执行完整的 CPM 计算

        Args:
            activities: 叶子活动列表（不含汇总节点和里程碑）
            project_start: 项目开始日期

        Returns:
            更新后的活动列表（含 ES/EF/LS/LF/start_date/finish_date/is_critical）
        """
        self.activities = [a for a in activities if not a.is_summary]
        self.start_date = project_start

        # Step 1: 建立依赖索引
        self._build_dependency_index()

        # Step 2: 拓扑排序
        sorted_order = self._topological_sort()
        if sorted_order is None:
            raise ValueError("依赖图中存在环路，无法进行 CPM 计算")

        # Step 3: 正向传递 → 计算 ES/EF
        self._forward_pass(sorted_order)

        # Step 4: 反向传递 → 计算 LS/LF
        self._backward_pass(sorted_order)

        # Step 5: 标记关键路径
        self._mark_critical()

        # Step 6: 同步日期
        self._sync_dates()

        return self.activities

    def get_critical_path(self) -> list[str]:
        """返回关键路径上的 wbs_code 列表"""
        return [a.wbs_code for a in self.activities if a.is_critical]

    def _build_dependency_index(self):
        """建立依赖关系的正向和反向索引"""
        self.deps = {}
        self.reverse_deps = defaultdict(list)

        for activity in self.activities:
            self.deps[activity.wbs_code] = activity.predecessors
            for dep in activity.predecessors:
                self.reverse_deps[dep.predecessor_id].append(activity.wbs_code)

    def _topological_sort(self) -> Optional[list[str]]:
        """
        Kahn 算法拓扑排序

        Returns:
            按拓扑顺序排列的 wbs_code 列表，或 None（有环）
        """
        in_degree = defaultdict(int)
        for wbs_code, deps in self.deps.items():
            if wbs_code not in in_degree:
                in_degree[wbs_code] = 0
            for dep in deps:
                in_degree[wbs_code] += 1
                if dep.predecessor_id not in in_degree:
                    in_degree[dep.predecessor_id] = 0

        # 入度为 0 的节点入队
        queue = deque([wbs for wbs, deg in in_degree.items() if deg == 0])
        sorted_list = []

        while queue:
            current = queue.popleft()
            sorted_list.append(current)
            for successor in self.reverse_deps.get(current, []):
                in_degree[successor] -= 1
                if in_degree[successor] == 0:
                    queue.append(successor)

        # 如果排序结果不全，说明有环
        if len(sorted_list) != len(self.activities):
            return None

        return sorted_list

    def _forward_pass(self, sorted_order: list[str]):
        """
        正向传递：计算每个活动的最早开始(ES)和最早结束(EF)

        ES = max(所有前置活动的 EF + 依赖偏移)
        EF = ES + 自身工期

        使用占位符属性存储中间值，最终同步到 start_date/finish_date
        """
        # 建立 wbs_code → activity 的快速查找
        activity_map = {a.wbs_code: a for a in self.activities}

        # ES/EF 存储为天数偏移（相对项目起点）
        es_days = {}   # wbs_code → float (days from project start)
        ef_days = {}

        for wbs_code in sorted_order:
            activity = activity_map[wbs_code]

            # 计算 ES：所有前置活动 EF + 偏移量的最大值
            preds = self.deps.get(wbs_code, [])
            if not preds:
                es = 0.0  # 无前置，从项目起点开始
            else:
                max_pred_ef = 0.0
                for dep in preds:
                    pred_ef = ef_days.get(dep.predecessor_id, 0)
                    # 根据依赖类型计算
                    if dep.relation == RelationType.FS:
                        # FS: 前置结束后 + lag + gap 才能开始
                        candidate = pred_ef + dep.effective_lag
                    elif dep.relation == RelationType.SS:
                        # SS: 前置开始后 + lag 即可开始
                        pred_es = es_days.get(dep.predecessor_id, 0)
                        candidate = pred_es + dep.effective_lag
                    elif dep.relation == RelationType.FF:
                        # FF: 自身结束 = 前置结束 + lag
                        # ES = FF结局 - 自身工期
                        candidate = pred_ef + dep.effective_lag - activity.duration_days
                    elif dep.relation == RelationType.SF:
                        # SF: 自身结束 = 前置开始 + lag
                        pred_es = es_days.get(dep.predecessor_id, 0)
                        candidate = pred_es + dep.effective_lag - activity.duration_days
                    else:
                        candidate = pred_ef + dep.effective_lag

                    max_pred_ef = max(max_pred_ef, candidate)

                es = max_pred_ef

            es_days[wbs_code] = es
            ef_days[wbs_code] = es + activity.duration_days

        self._es_days = es_days
        self._ef_days = ef_days

    def _backward_pass(self, sorted_order: list[str]):
        """
        反向传递：从终点反推最晚开始(LS)和最晚结束(LF)

        LF = min(所有后继活动的 LS - 依赖偏移)
        LS = LF - 自身工期
        """
        activity_map = {a.wbs_code: a for a in self.activities}

        # 项目总工期 = 所有活动的最晚 EF
        project_duration = max(self._ef_days.values()) if self._ef_days else 0

        ls_days = {}
        lf_days = {}

        # 反向遍历排序列表
        for wbs_code in reversed(sorted_order):
            activity = activity_map[wbs_code]

            successors = self.reverse_deps.get(wbs_code, [])
            if not successors:
                # 终端活动：LF = 项目总工期
                lf = project_duration
            else:
                # 找所有后继活动中最严格的约束
                min_lf_constraint = float("inf")
                for succ_wbs in successors:
                    # 找到该后继对当前活动的依赖
                    succ_activity = activity_map[succ_wbs]
                    succ_ls = ls_days.get(succ_wbs, project_duration)
                    succ_lf = lf_days.get(succ_wbs, project_duration)
                    for dep in succ_activity.predecessors:
                        if dep.predecessor_id == wbs_code:
                            # 反向传递公式推导:
                            #   FS: succ_ES ≥ pred_EF + lag → pred_LF ≤ succ_LS - lag
                            #   SS: succ_ES ≥ pred_ES + lag → pred_LS ≤ succ_LS - lag → pred_LF = pred_LS + dur
                            #   FF: succ_EF ≥ pred_EF + lag → pred_LF ≤ succ_LF - lag
                            #   SF: succ_EF ≥ pred_ES + lag → pred_LS ≤ succ_LF - lag → pred_LF = pred_LS + dur
                            if dep.relation == RelationType.FS:
                                candidate = succ_ls - dep.effective_lag
                            elif dep.relation == RelationType.SS:
                                candidate = succ_ls - dep.effective_lag + activity.duration_days
                            elif dep.relation == RelationType.FF:
                                candidate = succ_lf - dep.effective_lag
                            elif dep.relation == RelationType.SF:
                                candidate = succ_lf - dep.effective_lag + activity.duration_days
                            else:
                                candidate = succ_ls - dep.effective_lag
                            min_lf_constraint = min(min_lf_constraint, candidate)

                lf = min_lf_constraint

            lf_days[wbs_code] = lf
            ls_days[wbs_code] = lf - activity.duration_days

        self._ls_days = ls_days
        self._lf_days = lf_days

    def _mark_critical(self):
        """标记关键路径上的活动（Float = 0）"""
        for wbs_code in self._es_days:
            es = self._es_days[wbs_code]
            ls = self._ls_days.get(wbs_code, es)
            float_days = ls - es

            # 找到对应活动并标记
            for activity in self.activities:
                if activity.wbs_code == wbs_code:
                    activity.is_critical = abs(float_days) < 0.01  # 浮点容差

    def _sync_dates(self):
        """将 ES/EF 天数偏移转换为实际日期（跳过周末）"""
        if not self.start_date:
            return

        for activity in self.activities:
            es = self._es_days.get(activity.wbs_code, 0)
            ef = self._ef_days.get(activity.wbs_code, activity.duration_days)

            activity.start_date = self._workdays_to_date(es)
            activity.finish_date = self._workdays_to_date(ef)

    def _workdays_to_date(self, workdays: float) -> date:
        """
        工作日偏移 → 实际日期（跳过周六日）

        Args:
            workdays: 从项目起点开始的工作日偏移（可为小数，如 2.5）

        Returns:
            对应的实际日历日期
        """
        # 先确保起始日是工作日（跳过可能落在周末的 start_date）
        current = self.start_date
        while current.weekday() >= 5:  # Sat=5, Sun=6
            current += timedelta(days=1)

        if workdays <= 0:
            return current

        # 整数部分逐日推进
        remaining = int(workdays)
        while remaining > 0:
            current += timedelta(days=1)
            if current.weekday() < 5:  # 只在工作日计数
                remaining -= 1

        # 小数部分：不额外推进日期，仅记录在时间精度中
        # （0.5天 ≈ 4小时，在日期粒度上不体现）
        return current

    def _days_to_date(self, days: float) -> date:
        """天数偏移 → 实际日期"""
        return self.start_date + timedelta(days=int(days))

    @property
    def project_duration(self) -> float:
        """项目总工期（天）"""
        return max(self._ef_days.values()) if self._ef_days else 0
