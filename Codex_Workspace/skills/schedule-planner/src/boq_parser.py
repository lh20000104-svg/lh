"""
BOQ 解析器 — Excel → Activity 列表

支持的格式: 印尼结构工程清单 (Rab Str Pabrik)
结构: Section(A/B/C) → Sub-section(1/2/3) → Items(名称/规格/单位/工程量)

输出: schedule-planner 可直接消费的 Activity 列表
"""

import re
from pathlib import Path
from typing import Optional
from collections import defaultdict

try:
    import openpyxl
except ImportError:
    openpyxl = None


class BOQItem:
    """BOQ 中的单个工作项"""
    def __init__(self, name: str, spec: str, unit: str, volume: float):
        self.name = name
        self.spec = spec
        self.unit = unit
        self.volume = volume


class BOQSection:
    """BOQ 分节"""
    def __init__(self, code: str, name: str, items: list[BOQItem] = None):
        self.code = code
        self.name = name
        self.items = items or []

    @property
    def total_volume(self) -> float:
        return sum(i.volume for i in self.items)


class BOQDocument:
    """单个建筑的 BOQ 文档"""
    def __init__(self, building_name: str):
        self.building_name = building_name
        self.sections: list[BOQSection] = []


class BOQParser:
    """
    BOQ 解析器

    用法:
        parser = BOQParser()
        activities = parser.parse_file('path/to/BOQ.xlsx', building='WS3', region='indonesia')
    """

    def __init__(self, rules_dir: Optional[Path] = None):
        if rules_dir is None:
            rules_dir = Path(__file__).parent.parent / "rules"
        self.rules_dir = Path(rules_dir)
        self.productivity_rates = {}
        self.default_resources = {}
        self._load_productivity()

    # 工艺标签 → 定额库键的映射
    PROCESS_TO_PRODUCTIVITY = {
        "excavation": "excavation",
        "pile": "prestressed_pile",
        "concrete": "concrete_foundation",
        "rebar": "rebar",
        "formwork": "formwork",
        "lean_concrete": "lean_concrete",
        "steel_column": "steel_columns",
        "steel_beam": "steel_beams",
        "roofing": "roof_panel",
        "wall": "masonry",
        "masonry": "masonry",
        "floor": "flooring_epoxy",
    }
    PROCESS_MAP = {
        # 基础工程
        'excavation': {
            'keywords': ['excavation', 'soil', 'excav', '开挖', '挖土', '土方'],
            'tag': 'excavation',
            'rate': {'m3': 0.005},  # 天/m³
        },
        'concrete': {
            'keywords': ['concrete', 'beton', '混凝土', 'fc'],
            'tag': 'concrete',
            'rate': {'m3': 0.08},   # 天/m³
        },
        'rebar': {
            'keywords': ['reinforced', 'rebar', '钢筋', 'besi', 'D16', 'D19', 'D13', 'D10'],
            'tag': 'rebar',
            'rate': {'kg': 0.0003},  # 天/kg
        },
        'formwork': {
            'keywords': ['formwork', 'bekisting', '模板', 'brick batako'],
            'tag': 'formwork',
            'rate': {'m2': 0.02},
        },
        'pile': {
            'keywords': ['pile', 'tiang', '桩', 'prestressed', 'spun pile'],
            'tag': 'excavation',
            'rate': {'m1': 0.002, 'pcs': 0.05},
        },
        # 钢结构
        'steel_column': {
            'keywords': ['column', 'kolom', '柱', 'pedestal'],
            'tag': 'steel',
            'rate': {'kg': 0.00015, 'ton': 0.15},
        },
        'steel_beam': {
            'keywords': ['beam', 'balok', '梁', 'rafter', 'truss'],
            'tag': 'steel',
            'rate': {'kg': 0.00015, 'ton': 0.15},
        },
        # 屋面
        'roofing': {
            'keywords': ['roof', 'atap', '屋面', 'purlin', 'gutter', 'sagrod', 'bracing'],
            'tag': 'roofing',
            'rate': {'m2': 0.01},
        },
        # 砌体/墙体
        'wall': {
            'keywords': ['wall', 'dinding', '墙', 'brick', 'bata', '砖'],
            'tag': 'masonry',
            'rate': {'m2': 0.015},
        },
        # 地面
        'floor': {
            'keywords': ['floor', 'slab', 'lantai', '地面', '楼板', 'leveling'],
            'tag': 'concrete',
            'rate': {'m2': 0.01},
        },
        'lean_concrete': {
            'keywords': ['lean concrete', 'lantai kerja', '垫层'],
            'tag': 'concrete',
            'rate': {'m3': 0.06},
        },
    }

    # 分节→分部映射
    SECTION_DIVISION_MAP = {
        'A': '地基与基础',
        'B': '主体结构',
        'C': '建筑装饰装修',
        'D': '建筑屋面',
        'E': '建筑屋面',
    }

    def parse_file(
        self,
        filepath: str,
        building: str = "",
        sheet_name: str = "Rab Str Pabrik",
        region: str = "domestic",
    ) -> list[dict]:
        """
        解析单个 BOQ 文件

        Returns:
            [{section_code, section_name, division, process_tag, total_qty, unit, estimated_days}]
        """
        if openpyxl is None:
            raise ImportError("openpyxl 未安装，请运行: pip install openpyxl")
        wb = openpyxl.load_workbook(filepath, data_only=True)

        if sheet_name not in wb.sheetnames:
            wb.close()
            return []

        ws = wb[sheet_name]

        # 查找表头行
        header_row = self._find_header_row(ws)
        if not header_row:
            wb.close()
            return []

        # 解析分节
        sections = self._parse_sections(ws, header_row)
        wb.close()

        # 汇总每节的工程量并按工艺分类
        return self._classify_sections(sections, building, region)

    def parse_multiple(
        self,
        filepaths: dict[str, str],  # {building_code: filepath}
        sheet_name: str = "Rab Str Pabrik",
    ) -> dict[str, list[dict]]:
        """批处理多个 BOQ 文件"""
        results = {}
        for bldg, fpath in filepaths.items():
            results[bldg] = self.parse_file(fpath, bldg, sheet_name)
        return results

    def to_activities(
        self,
        classified: list[dict],
        building: str = "",
        region: str = "domestic",
    ) -> list:
        """
        将解析结果转为 Activity 对象列表

        Args:
            classified: parse_file() 的输出
            building: 建筑代码
            region: 地区 (domestic/indonesia/...)
        """
        from .models import Activity
        from .estimator import EstimationAdjuster, ProjectContext

        adjuster = EstimationAdjuster()
        factor = adjuster.compute_overseas_factor(region) if region != "domestic" else 1.0

        activities = []
        uid = 0
        tid = 0

        # 按 (division, process_tag) 分组
        groups = defaultdict(list)
        for item in classified:
            key = (item.get("division", ""), item.get("process_tag", ""))
            groups[key].append(item)

        for (division, tag), items in groups.items():
            uid += 1
            tid += 1

            # 合并同类项
            total_days = sum(i.get("estimated_days", 5) for i in items)
            names = [i.get("section_name", "") for i in items]
            name = f'{building}-{"/".join(names[:2])}' if building else "/".join(names[:2])

            # 海外修正
            if factor < 1.0:
                total_days = round(total_days / factor)

            # 保证合理下限
            total_days = max(3, min(total_days, 120))

            activities.append(Activity(
                uid=uid, task_id=tid,
                wbs_code=f'{building}-{tag}' if building else tag,
                name=name,
                division=f'{division}-{building}' if building else division,
                duration_days=total_days,
                process_tags=[tag] if isinstance(tag, str) else tag,
            ))

        return activities

    # ---- 内部 ----

    def _find_header_row(self, ws) -> Optional[int]:
        """查找表头行"""
        for row in range(1, min(30, ws.max_row + 1)):
            vals = [str(ws.cell(row=row, column=c).value or "").upper()
                    for c in range(1, 8)]
            if "TYPE" in vals[1] or "ITEM" in vals[2] or "VOLUME" in vals[5]:
                return row
        return None

    def _parse_sections(self, ws, header_row: int) -> list[BOQSection]:
        """解析所有分节"""
        sections = []
        current = None

        for row_idx in range(header_row + 1, ws.max_row + 1):
            c1 = ws.cell(row=row_idx, column=1).value
            c2 = ws.cell(row=row_idx, column=2).value
            c3 = ws.cell(row=row_idx, column=3).value
            c4 = ws.cell(row=row_idx, column=4).value
            c5 = ws.cell(row=row_idx, column=5).value
            c6 = ws.cell(row=row_idx, column=6).value

            # 章节标题 (单字母)
            if c1 and isinstance(c1, str) and len(c1.strip()) <= 2 and c1.strip().isalpha():
                code = c1.strip()
                name = str(c3 or c2 or "").strip()
                current = BOQSection(code, name)
                sections.append(current)
                continue

            # 子章节 (数字)
            if c2 and isinstance(c2, (int, float)):
                name = str(c3 or "").strip()
                current = BOQSection(str(int(c2)), name)
                sections.append(current)
                continue

            # 工作项
            if c3 and isinstance(c3, str) and c3.strip():
                name = c3.strip()
                spec = str(c4 or "").strip()
                unit = str(c5 or "").strip()
                try:
                    volume = float(c6 or 0)
                except (ValueError, TypeError):
                    volume = 0

                if volume > 0 and current:
                    current.items.append(BOQItem(name, spec, unit, volume))

        return sections

    def _classify_sections(self, sections: list[BOQSection], building: str, region: str = "domestic") -> list[dict]:
        """将分节归类为工艺类型"""
        results = []

        for section in sections:
            # 跳过标题行
            if section.code in ("A", "B", "C", "D", "E"):
                continue

            # 确定分部
            division = "主体结构"
            # 查找父章节
            # (简化：根据 code 范围推断)

            # 匹配工艺类型
            process_tag = self._match_process(section)
            estimated_days = self._estimate_duration(section, process_tag, region)

            results.append({
                "section_code": section.code,
                "section_name": section.name,
                "building": building,
                "division": "主体结构",  # 默认，实际应从父章节推断
                "process_tag": process_tag,
                "items": len(section.items),
                "total_volume": section.total_volume,
                "unit": section.items[0].unit if section.items else "",
                "estimated_days": estimated_days,
            })

        return results

    def _match_process(self, section: BOQSection) -> str:
        """匹配分节到工艺标签"""
        name_lower = section.name.lower()
        best_tag = "general"
        best_score = 0

        for tag, info in self.PROCESS_MAP.items():
            score = sum(1 for kw in info['keywords'] if kw.lower() in name_lower)
            if score > best_score:
                best_score = score
                best_tag = tag

        return best_tag

    # ---- 工效定额 ----

    def _load_productivity(self):
        """加载工效定额库"""
        import yaml
        rates_file = self.rules_dir / "productivity_rates.yaml"
        if not rates_file.exists():
            return

        with open(rates_file, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        # 扁平化: process_name → {unit: rate, ...}
        for category, processes in data.items():
            if category in ("default_resources", "parallel_estimation"):
                continue
            for proc_name, proc_data in processes.items():
                if isinstance(proc_data, dict):
                    rates = proc_data.get("unit_rates", {})
                    if rates:
                        self.productivity_rates[proc_name] = {
                            "rates": rates,
                            "overseas": proc_data.get("overseas_adjust", 1.0),
                            "fixed": proc_data.get("fixed_days", None),
                        }

        # 加载默认资源
        self.default_resources = data.get("default_resources", {})

    def _estimate_duration(
        self,
        section: BOQSection,
        process_tag: str,
        region: str = "domestic",
    ) -> float:
        """
        根据工程量 + 工效定额估算工期

        Args:
            section: BOQ分节
            process_tag: 工艺标签
            region: 地区 (domestic/indonesia/...)

        Returns:
            估算工期(天)
        """
        # 1. 尝试用 productivity_rates 计算 (通过映射表查找)
        prod_key = self.PROCESS_TO_PRODUCTIVITY.get(process_tag, process_tag)
        rates_info = self.productivity_rates.get(prod_key)
        if rates_info:
            fixed = rates_info.get("fixed")
            if fixed:
                return float(fixed)

            rates = rates_info.get("rates", {})
            total_days = 0.0

            for item in section.items:
                unit = item.unit.lower().strip()
                rate = self._match_rate(rates, unit)
                if rate and item.volume > 0:
                    total_days += item.volume * rate

            if total_days > 0:
                # 海外修正
                if region != "domestic":
                    adj = rates_info.get("overseas", 1.0)
                    total_days = total_days / adj

                # 考虑资源并行度
                parallel = self._estimate_parallelism(process_tag)
                total_days = total_days / parallel

                return max(3, round(total_days))

        # 2. 回退到旧 PROCESS_MAP 硬编码
        proc = self.PROCESS_MAP.get(process_tag)
        if proc and section.items:
            total = 0
            for item in section.items:
                unit = item.unit.lower()
                rate = proc.get('rate', {}).get(unit, 0.002)
                total += item.volume * rate
            return max(2, round(total))

        return 5

    @staticmethod
    def _match_rate(rates: dict, unit: str) -> float:
        """匹配工效定额单位（m/m1/m3/kg/pcs/m2）"""
        for key, val in rates.items():
            if key in unit or unit in key:
                return val
        # 模糊匹配
        unit_map = {"m1": "m", "m2": "m2", "m3": "m3", "kg": "kg", "pcs": "pcs", "unit": "unit"}
        mapped = unit_map.get(unit, unit)
        for key, val in rates.items():
            if key == mapped or unit_map.get(key, key) == mapped:
                return val
        return 0.0

    def _estimate_parallelism(self, process_tag: str) -> int:
        """
        根据工艺类型估计并行工作面数量

        核心逻辑: 不是所有工作都可以无限并行——
        打桩机只有N台、塔吊只有M台、班组只有K个
        """
        # 按工艺返回可并行的工作面数
        parallel_map = {
            # 基础工程
            "excavation": self.default_resources.get("piling_rig", 2),
            "pile": self.default_resources.get("piling_rig", 2),
            "concrete": self.default_resources.get("concrete_blocks", 4),
            "rebar": self.default_resources.get("rebar_crew", 1),
            "formwork": self.default_resources.get("formwork_crew", 1),
            "prestressed_pile": self.default_resources.get("piling_rig", 2),
            # 钢结构
            "steel": self.default_resources.get("steel_crew", 1),
            "steel_column": self.default_resources.get("steel_zones", 2),
            "steel_beam": self.default_resources.get("steel_zones", 2),
            # 屋面/围护
            "roofing": self.default_resources.get("roof_zones", 2),
            "wall": self.default_resources.get("concrete_blocks", 4),
            "masonry": self.default_resources.get("concrete_blocks", 4),
        }
        return parallel_map.get(process_tag, 1)
