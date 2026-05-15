---
name: schedule-planner
description: >-
  工期计划自动编排与 Project XML 输出。将工时估算结果编排为完整工期计划，
  输出可直接导入 Microsoft Project 的 MSPDI XML 文件。
  支持: WBS 多级层级、FS/SS/FF/SF 多类型依赖+偏移量、流水段识别、
  条件化工艺间隙、资源分配、日历例外、甘特图。
  触发词: 工期计划、编排工期、生成project、导出project、进度计划、横道图、甘特图。
agent_created: true
---

# schedule-planner — 工期计划编排 + Project XML 输出

将工时估算结果自动编排为完整工期计划，输出 MSPDI XML 可直接用 Microsoft Project 打开。

## 核心能力

| 能力 | 状态 | 说明 |
|------|------|------|
| 依赖推断 | ✅ 已实现 | 22条工艺链规则 + 关键词匹配 + 链内FS/跨链FS·SS·FF·SF依赖自动生成 |
| 多类型依赖 | ✅ 已实现 | FS/SS/FF/SF 四类型 + 正负lag + 条件间隙合并 |
| 条件间隙注入 | ✅ 已实现 | 7种间隙公式，条件函数求值（养护/闭水/探伤/沉降/模板周转/钢结构加工/锚栓验收） |
| CPM 关键路径 | ✅ 已实现 | Kahn 拓扑排序 + 正向(ES/EF) + 反向(LS/LF) + 关键路径标记 |
| Project XML 输出 | ✅ 已实现 | 完整 MSPDI 映射（依赖/间隙/资源/日历/里程碑） |
| Excel 预览 | ✅ 已实现 | 3 Sheet（计划明细/关键路径/使用说明） |
| 流水分段 | ✅ 已实现 | A方案(显式zone) + B方案(启发推断) + 流水步距计算 |
| 交互式甘特图 | ✅ 已实现 | HTML Chart.js 交互看板（分部着色 + 关键路径标红） |
| 工期估算调整 | ✅ 已实现 | 地区效率/季节/假期/材料前置期修正 |
| BOQ 解析 | ✅ 已实现 | 印尼 RAB 格式解析 → Activity 转换 |
| 多单体编排 | ✅ 已实现 | 按建筑分组独立排程 + UID合并 |
| 资源均衡 | 🔲 规划中 | 资源受限调度 |
| 外部约束校验 | 🔲 规划中 | 里程碑/季节窗口/假期/材料周期检查 |

## 工作流程

```
工时估算结果（Activity 列表，含工期/分部/工艺标签）
  ↓
EstimationAdjuster  →  地区效率/季节/材料前置期修正
  ↓
DependencyBuilder   →  关键词匹配工艺链 → 链内FS → 跨链FS/SS/FF/SF + lag
  ↓
FlowRecognizer      →  流水段识别(A/B) → 段间FS依赖注入
  ↓
GapInjector         →  条件函数求值 → 间隙注入到前驱依赖的 LinkLag
  ↓
CPMSolver           →  拓扑排序 → 正向ES/EF(含四类型) → 反向LS/LF → 关键路径
  ↓
ScheduleResult      →  完整排程（每项活动含 start/finish/critical）
  ↓
ProjectXMLGenerator →  project.xml（MS Project File→Open 直接打开）
ExcelPreviewGenerator →  schedule_preview.xlsx
render_gantt        →  gantt.html（交互式甘特图）
```

## 使用方式

### 全流程编排

```python
from src.planner import SchedulePlanner
from src.models import Activity, ResourceDef, ProjectCalendar
from src.estimator import ProjectContext

# 工时估算结果（来自 工时估算 技能的产出）
activities = [
    Activity(uid=1, task_id=1, wbs_code="01-01", name="土方开挖",
             division="地基与基础", duration_days=14, process_tags=["excavation"]),
    Activity(uid=2, task_id=2, wbs_code="01-02", name="垫层施工",
             division="地基与基础", duration_days=5, process_tags=["concrete"]),
    # ... 更多
]

# 可选: 海外项目上下文
context = ProjectContext(
    region="indonesia",
    season="dry",
    is_overseas=True,
)

planner = SchedulePlanner()
result = planner.plan(
    activities=activities,
    project_start="2026-05-15",
    project_name="某高层住宅",
    resources=[ResourceDef(uid=0, name="塔吊", max_units=2)],
    calendar=ProjectCalendar(),
    context=context,  # 可选
)

# 导出
planner.export_xml(result, "output/project.xml")
planner.export_excel(result, "output/preview.xlsx")
planner.export_gantt(result, "output/gantt.html")
```

### 跳过编排，直接生成 XML

```python
from src.models import ScheduleResult, Activity, Dependency, RelationType
from src.project_xml import ProjectXMLGenerator

result = ScheduleResult(
    project_name="手动排程",
    project_start=date(2026, 5, 15),
    tasks=[...],  # 含 start_date/finish_date/predecessors
)
ProjectXMLGenerator().write_file(result, "output/project.xml")
```

## 规则文件

| 文件 | 内容 |
|------|------|
| `rules/process_chains.yaml` | 23条工艺链 + 16条跨链规则(FS/SS/FF/SF+lag) + 6条并行规则 |
| `rules/gap_formulas.yaml` | 7种间隙类型的条件化计算公式 |
| `rules/estimation_params.yaml` | 地区效率/季节/假期/材料前置期参数 |
| `rules/productivity_rates.yaml` | 定额生产率数据库(含印尼PUPR参考) |

### 工艺链覆盖

```
地基：土方→支护→垫层→防水→保护层  ‖  钢筋→模板→混凝土→拆模
围护：围护墙砌筑→构造柱→面层
主体：钢筋→模板→混凝土→拆模（可循环）
钢结构：柱安装→梁安装→高强螺栓→焊接→探伤
砌体：砌筑 → 构造柱/圈梁
屋面：找坡→防水→保温→保护层
机电(5条)：给排水 ‖ 电气 ‖ 暖通 ‖ 消防 ‖ 智能化
装饰(6条)：砌体隔墙 ‖ 地坪 ‖ 涂饰 ‖ 防水 ‖ 吊顶 ‖ 细部
合规：PBG→SLF→SLO→消防取证→竣工验收
```

### 依赖类型速查

| 类型 | 含义 | 典型施工场景 | 典型 lag |
|------|------|-------------|---------|
| FS | 前序完成→后序开始 | 混凝土→拆模，内墙→门窗 | 0d |
| SS | 前序开始→后序开始 | 主体→砌体(N-7)，钢构→MEP | +3~7d |
| FF | 前序完成→后序完成 | 钢柱→钢梁(穿插)，MEP→调试 | +5~14d |
| SF | 前序开始→后序完成 | 土方回填限时，围护启动限时 | +7~14d |

> 选择法则（Primavera）：后继更快→FF，后继更慢→SS，物理约束→FS，时间盒→SF

### 间隙公式

| 类型 | 基础值 | 叠加条件 | 范围 |
|------|--------|---------|------|
| concrete_cure | 3d | 大体积+4d, 防水+4d, 冬季+3d, 高强+2d | 3~14d |
| waterproof_test | 0d | 屋面+2d, 湿区+1d, 地下室+2d | 1~3d |
| ndt_report | 1d | RT+1d, 第三方+3d, 大批量+2d | 1~7d |
| masonry_settle | 5d | 顶砖+2d, 水泥砂浆+1d, 高层高+1d | 5~10d |
| formwork_turnover | 0d | 标准+2d, 冬季+2d | 0~4d |
| steel_fabrication | 30d | 复杂+15d, 大批量+15d, 海外+30d | 15~90d |
| anchor_inspection | 2d | 三方检测+1d, 高精度+1d | 2~4d |

## 映射规则

| 内部概念 | MSPDI XML |
|---------|-----------|
| Activity.duration_days | Duration = PT{天数×8}H0M0S, DurationFormat=7 |
| Dependency(FS) | PredecessorLink.Type=1 |
| Dependency(SS, lag=7d) | Type=2, LinkLag=33600 (7×4800) |
| Dependency(FF, lag=5d) | Type=3, LinkLag=24000 (5×4800) |
| Dependency(SF, lag=14d) | Type=4, LinkLag=67200 (14×4800) |
| GapSpec(computed_days) | 合入对应依赖的 LinkLag |
| WBS 层级 | OutlineLevel + OutlineNumber |
| is_milestone | Milestone=1, Duration=PT0H0M0S |
| is_critical | Critical=1 |
| negative lag (FS-10d) | LinkLag = -48000 |

## 文件结构

```
schedule-planner/
├── skill.md
├── docs/
│   └── dependency_types_guide.md  # FS/SS/FF/SF 依赖类型使用指南
├── rules/
│   ├── process_chains.yaml        # 工艺链规则(23链+跨链+并行)
│   ├── gap_formulas.yaml          # 条件化间隙公式(7种)
│   ├── estimation_params.yaml     # 地区/季节/假期参数
│   └── productivity_rates.yaml    # 定额生产率数据库
├── src/
│   ├── __init__.py
│   ├── models.py                  # 数据模型(Activity/Dependency/GapSpec等)
│   ├── planner.py                 # 编排主入口(6步串联)
│   ├── dependency_builder.py      # 依赖图构建器(关键词匹配+链内/跨链)
│   ├── gap_injector.py            # 间隙注入器(条件函数求值)
│   ├── cpm_solver.py             # CPM求解器(含FS/SS/FF/SF四类型)
│   ├── project_xml.py            # Project XML 生成器(MSPDI)
│   ├── excel_preview.py          # Excel 预览生成器(3 Sheet)
│   ├── flow_recognizer.py        # 流水分段识别器(A+B方案)
│   ├── estimator.py              # 工期估算调整器(海外/季节)
│   ├── gantt_renderer.py         # HTML 甘特图渲染器(Chart.js)
│   ├── boq_parser.py             # BOQ 解析器(印尼 RAB)
│   └── multi_building.py         # 多单体编排器
├── tests/
│   └── test_generator.py         # 端到端测试
└── output/
    └── (生成的 .xml / .xlsx / .html)
```

## 依赖

- Python ≥ 3.10
- `pyyaml` — 规则文件解析
- `openpyxl` — Excel 预览生成（可选，缺失时跳过）

## 限制

- 资源均衡器尚未实现（无资源冲突检测）
- 外部约束校验尚未实现（里程碑/季节/假期未自动检查）
- 多建筑间无交叉依赖（各栋独立排程）
- 日期计算使用简化跳周末方法（不考虑自定义日历的工作日映射）
