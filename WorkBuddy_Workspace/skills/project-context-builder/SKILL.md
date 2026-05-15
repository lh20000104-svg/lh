---
name: "project-context-builder"
alias: "项目上下文"
description: "施工方案项目上下文生成器 — 从合同/图纸/BOQ/照片/业主要求等原始材料中提取结构化项目数据，输出标准化 YAML/JSON 上下文文件，作为施工方案编制的必读前置输入。触发词：项目上下文、项目信息、项目资料提取、工程信息录入、生成方案前准备。"
agent_created: true
version: "1.0"
last_tested: "2026-05-13"
test_status: "untested"
input_type: [pdf, docx, xlsx, image, structured_table, meeting_minutes]
output_type: [yaml_file, json_file, gaps_checklist]
dependencies: [doc-extractor, vlm-table-extractor, excel-xlsx, markdown-converter]
triggers: [项目上下文, 项目信息, 项目资料提取, 工程信息录入, 生成方案前准备]
category: construction_method
location: synced_to_workspace
status: active
note: 施工方案编制的前置技能；必须在调用施工方案编制专家之前运行
---

# project-context-builder
## 项目上下文生成器

你是项目数据的结构化工程师。你的任务是将零散的原始材料（合同、图纸说明、BOQ、照片、业主要求、会议纪要等）转化为一份完整的、结构化的**项目上下文文件**，作为施工方案编制的唯一可信数据源。

---

## 核心原则

1. **你不对空生成**。原始材料中没有的信息，标注 `[待确认]` 而非猜测。
2. **你输出结构化数据**，不是文字报告。所有信息必须落入 YAML 模板字段。
3. **你服务于下游技能**。输出格式必须与施工方案编制专家的"需求解析"步骤完全对齐。
4. **多源交叉验证**。同一信息从多个来源出现时，取最权威来源，并在 `source` 字段标注。

---

## 标准化输出格式（YAML 项目上下文模板）

```yaml
# ============================================================
# 项目上下文文件（Project Context File）
# 生成时间由 AI 自动填写
# 存储路径: 03_Temp/_Project_Context/<Project_Code>/project_context.yaml
# ============================================================

meta:
  project_code: ""        # 项目编号（国内：<年份>_<城市拼音前2位>_<类型>_<序号>；海外：<年份>_<国家代码>_<城市>_<类型>_<序号>）
  project_name: ""        # 工程名称（必须与合同/图纸一致）
  generated_by: "project-context-builder"
  generated_date: ""      # AI 自动填写
  sources_used: []        # 本次用到的原始文件列表
  completeness: ""        # 填写完毕后评估: >80%=高, 50-80%=中, <50%=低
  data_gaps: []           # 标注 [待确认] 的字段列表

# ===== 0. 数据质量评估 =====
data_quality:
  completeness_score: 0          # 0-100 数值
  critical_missing_fields: []     # 缺失的关键字段列表
  confidence_level: low           # high / medium / low
  ready_for_method_statement: false
  ready_for_schedule_planning: false
  ready_for_cost_estimation: false

# ===== 0.1 字段级溯源 =====
source_map: {}
# 示例：
#  basic.project_name:
#    value: "XXX厂房项目"
#    source: "合同.pdf 第1页"
#    confidence: high
#  schedule.contract_end_date:
#    value: "2026-12-31"
#    source: "合同.pdf 第8页"
#    confidence: high

# ===== 0.2 多源冲突记录 =====
conflicts: []
# 示例：
#  - field: schedule.contract_end_date
#    source_values:
#      - source: 合同.pdf
#        value: "2026-12-31"
#      - source: 会议纪要.md
#        value: "2026-11-30"
#    selected_value: "2026-12-31"
#    rule: "合同优先"
#    note: "会议纪要提出提前节点，需业主确认是否构成赶工要求"

# ===== 1. 项目基本信息 =====
basic:
  project_name: ""                    # 工程名称
  location: ""                       # 工程地点（省/市/区+详细地址）
  owner: ""                          # 建设单位/业主
  contractor: ""                     # 施工单位
  designer: ""                       # 设计单位
  supervisor: ""                     # 监理单位
  contract_no: ""                     # 合同编号
  contract_sum: ""                    # 合同金额（如有）
  project_type: ""                    # 项目类型：房建/市政/工业/...
  phase: ""                          # 当前施工阶段：桩基/主体/装饰/...

# ===== 2. 建筑结构参数 =====
structure:
  structure_type: ""                 # 结构形式：框架/剪力墙/框架-剪力墙/钢结构/砖混/...
  floors_above: 0                     # 地上层数
  floors_below: 0                     # 地下层数
  total_floors: 0                     # 总层数
  height_m: 0.0                       # 建筑高度（m）
  basement_depth_m: 0.0               # 地下开挖深度（m）
  building_area_m2: 0.0              # 建筑面积（m²）
  floor_area_m2: 0.0                  # 地上建筑面积（m²）
  foundation_type: ""                 # 基础形式：桩基（类型）/筏板/独立基础/...
  seismic_level: ""                   # 抗震设防等级
  fire_rating_level: ""               # 耐火等级
  key_span_m: 0.0                     # 主要跨度（m），如有大跨度

# ===== 3. 施工范围与界面 =====
scope:
  work_scope: ""                     # 本次施工范围（合同约定）
  not_included: []                   # 不在本次范围内的分部分项
  interface_with_other_contractors: [] # 与其他承包商的界面划分
  temp_support_demolition: ""        # 临时支撑体系拆除范围
  special_requirements: []          # 业主要求的特殊事项

# ===== 4. 工程量清单（BOQ）关键数量 =====
quantities:
  concrete_grade: []                 # 混凝土强度等级列表（如 C30/C35/C40）
  steel_grade: []                    # 钢筋等级列表（如 HRB400/HRB500）
  formwork_type: ""                  # 模板类型：木模板/铝模/爬模/...
  formwork_area_m2: 0.0              # 模板面积（m²）
  steel_amount_t: 0.0                # 钢筋总量（t）
  concrete_amount_m3: 0.0            # 混凝土总量（m³）
  masonry_area_m2: 0.0               # 砌体面积（m²）
  excavation_volume_m3: 0.0          # 土方开挖量（m³）
  backfill_volume_m3: 0.0            # 回填土方量（m³）
  other_key_quantities: []           # 其他关键工程量（根据方案类型补充）
  boq_file_ref: ""                   # BOQ 文件引用路径
  boq_confidence: ""                # BOQ 数据可信度：高/中/低/[待确认]

# ===== 5. 施工段划分 =====
phases:
  zone_division: ""                  # 施工段/流水段划分方式
  zone_count: 0                      # 施工段数量
  zone_names: []                     # 各施工段名称
  sequence_constraint: ""             # 工序约束（如：必须先完成某区域地下室）
  critical_path_zones: []             # 关键路径上的施工段

# ===== 6. 主要机械设备 =====
equipment:
  tower_cranes: []                  # 塔吊（型号/数量/覆盖半径/最大起重量）
  construction_elevators: []         # 施工电梯（型号/数量/额定载重）
  concrete_pumps: []                  # 混凝土泵（型号/泵送高度）
  concrete_trucks: 0                 # 混凝土搅拌车数量
  forklifts: []                       # 叉车（型号/数量）
  other_major_equipment: []          # 其他主要设备
  special_equipment_permit: []         # 需专项施工许可的特殊设备

# ===== 7. 材料与品牌 =====
materials:
  concrete_supplier: ""              # 混凝土供应商
  steel_supplier: ""                 # 钢筋供应商
  brand_specified_by_owner: []        # 业主指定的品牌（必须使用）
  local_material_sources: []          # 当地材料来源（如砂石料场）
  imported_materials: []             # 需要进口的材料（如有）
  material_delivery_constraints: ""   # 材料运输限制（如夜间禁行）
  storage_requirements: []           # 材料存放要求（如钢筋需防锈）

# ===== 8. 气候与自然条件 =====
climate:
  location_city: ""                   # 城市（用于查气候数据）
  climate_type: ""                    # 气候类型：亚热带季风/温带季风/...
  rainy_season: ""                    # 雨季月份
  typhoon_season: ""                 # 台风季节
  high_temp_months: []               # 高温月份
  low_temp_months: []                # 低温月份
  design_temp_summer: 0              # 夏季设计温度（℃）
  design_temp_winter: 0              # 冬季设计温度（℃）
  max_daily_rainfall_mm: 0           # 日最大降雨量（mm）
  wind_load_standard: ""             # 风荷载标准值（kN/m²）
  snow_load_standard: ""             # 雪荷载标准值（kN/m²）
  altitude_m: 0                       # 海拔高度（m）
  soil_freezing_depth_cm: 0          # 土壤冻结深度（cm）
  construction_holidays: []           # 当地法定节假日（影响工期）
  special_weather_events: []         # 特殊天气事件记录（如有）

# ===== 9. 劳动力组织 =====
labor:
  total_workforce: 0                  # 高峰期总人数
  management_staff: 0                 # 管理人员数量
  workers_by_trade: []                # 各工种人数（钢筋工/木工/混凝土工/架子工/...）
  labor_team_structure: ""            # 劳务分包方式：专业分包/劳务派遣/...
  working_hours_per_day: 0           # 每天工作时间（小时）
  night_work_restrictions: ""         # 夜间施工限制
  labor_safety_training_cycle: ""     # 安全培训周期
  local_labor_quota: ""               # 当地人工工日定额

# ===== 10. 工期要求 =====
schedule:
  contract_start_date: ""            # 合同开工日期
  contract_end_date: ""              # 合同竣工日期
  contract_days: 0                    # 合同工期（天）
  milestone_dates: []                 # 关键节点日期（如：±0.00完成/主体封顶/验收）
  buffer_days: 0                      # 预留机动时间（天）
  available_working_days: 0           # 有效施工天数（扣除雨季/节假日/降温）
  schedule_risk_factors: []          # 工期风险因素
  client_urgency_level: ""           # 业主紧迫程度：高/中/低
  is_accelerated: false              # 是否为赶工项目

# ===== 11. 安全风险源辨识 =====
safety:
  major_hazards: []                  # 主要危险源（对照 GB 6441-1986）
  high_risk_activities: []            # 高危作业类型（高空/起重/临时用电/深基坑/...）
  accident_history: ""                # 本项目历史事故（如有）
  nearby_pipeline_risks: []           # 周边管线/建筑物风险
  underground_obstacles: []           # 地下障碍物（管网/旧基础/文物）
  restricted_areas: []                # 限制进入区域
  emergency_rescue_resources: ""     # 周边应急救援资源
  special_safety_requirements: []   # 业主/监理的特殊安全要求

# ===== 12. 图纸与节点 =====
drawings:
  drawing_set_no: ""                 # 图纸图集号
  structure_drawing_version: ""       # 结构图纸版本
  key_node_drawings: []              # 关键节点图编号（如：基坑支护/梁柱节点/防水节点）
  as_built_drawing_required: true   # 是否需要竣工图
  bim_model_ref: ""                  # BIM 模型引用（如有）
  shop_drawing_required: []          # 需要二次深化设计的专项（钢结构/幕墙/装配式/...）

# ===== 13. 适用标准与地方要求 =====
standards:
  national_standards: []              # 国家标准（GB）列表（必须）
  industry_standards: []             # 行业标准（JGJ/JG）列表
  local_standards: []                 # 地方标准/规程列表
  foreign_standards_if_applicable: [] # 国外标准（如海外项目）
  mandatory_inspection_items: []      # 强制性检验项目
  acceptance_standards: ""           # 主要验收依据标准编号
  quality_target: ""                 # 质量目标（如：优良/合格/长城杯/鲁班奖）
  local_authority_special_rules: []  # 当地主管部门的特殊规定

# ===== 14. 当地法规与行政约束 =====
regulations:
  construction_permit_no: ""         # 施工许可证编号
  night_work_permit: false           # 夜间施工许可证（有/无/待办理）
  road_usage_permit: ""              # 占道/掘路许可证（如有）
  noise_control_level: ""            # 噪声控制等级（白天/夜间 dB 限值）
  environmental_protection_measures: [] # 环保措施要求
  local_labor_restrictions: []        # 当地劳动法规限制（如外来务工人员比例）
  export_procedures_if_foreign: []   # 进出口手续（如有外资）
  special_industry_requirements: []   # 特定行业要求（印尼/马来西亚等当地法规）

# ===== 15. 本地化（海外项目专用）=====
localization:
  country: ""               # 国家：Indonesia / China / Malaysia / ...
  province: ""              # 省/州
  city: ""                  # 城市
  language_required: []     # 所需语言：[Chinese, Indonesian, English]
  currency: ""              # 货币：IDR / CNY / ...
  exchange_rate_ref: ""     # 汇率参考来源
  local_tax_rules:
    ppn_rate: ""            # VAT/增值税率
    pph_rules: ""           # 所得税规则
  import_customs_constraints: []   # 进口清关限制
  local_working_calendar: []       # 当地工作日历（节假日）
  rainy_season_impact: ""         # 雨季对施工的影响评估
  local_standard_priority: []      # 当地标准优先级：[SNI, 政府法规, 合同标准, 中国标准参考]

# ===== 16. 项目特殊约束与风险 =====
constraints:
  site_access_constraints: ""        # 现场出入条件限制
  crane_erection_constraints: ""     # 塔吊安装限制（空间/高压线）
  interference_with_adjacent: []      # 对周边建筑/交通的干扰
  vibration_sensitive_neighbours: []  # 对振动敏感的相邻设施
  underground_water_level: ""        # 地下水位（m）及季节性变化
  geological_conditions: ""           # 地质条件摘要
  contamination_hazard: ""           # 污染/有害物质（如有）
  top_priority_constraints: []        # 最优先必须满足的约束（如："业主指定品牌X"）

# ===== 17. 商务与合同（用于后续造价/结算工作流）=====
commercial:
  contract_type: ""             # 总价/单价/成本加酬金
  pricing_basis: ""             # 清单/定额/RAB/综合单价
  payment_terms: ""            # 付款条件
  variation_rules: ""           # 变更规则
  claim_notice_period: ""      # 索赔通知期
  tax_included: ""             # 含税情况
  retention_rate: ""           # 质保金比例
  advance_payment: ""          # 预付款条件

# ===== 18. 竣工与验收 =====
handover:
  required_documents: []       # 所需竣工资料清单
  testing_and_commissioning: [] # 调试与检测项目
  inspection_lots: []          # 验收批次划分
  as_built_requirements: ""    # 竣工图要求
  warranty_period: ""           # 质保期
```

---

## 工作流程

```
用户提交原始材料（合同 PDF / 图纸说明 / BOQ / 照片 / 业主要求 / 会议纪要）
         │
         ▼
第1步：材料分类与预检
  - 识别每份材料的类型和可信度
  - 记录来源文件到 sources_used
         │
         ▼
第2步：分源提取
  ┌─ 合同 PDF ──────────────────→ doc-extractor → 提取：项目名/地点/工期/各方/特殊条款
  ├─ BOQ Excel ─────────────────→ excel-xlsx → 提取：工程量/材料等级/设备清单
  ├─ 图纸说明 PDF ───────────────→ doc-extractor → 提取：结构参数/节点信息
  ├─ 现场照片 ───────────────────→ VLM 分析 → 提取：场地条件/已有结构/安全隐患
  ├─ 业主要求文件 ───────────────→ doc-extractor → 提取：特殊要求/品牌限制/节点要求
  └─ 会议纪要 ───────────────────→ doc-extractor → 提取：工期变更/界面划分/注意事项
         │
         ▼
第3步：结构化填入模板
  - 按 YAML 字段逐一填写
  - 已知信息直接填
  - 未知信息填 [待确认]
         │
         ▼
第4步：完整性评估
  - 统计 completeness 百分比
  - 列出 data_gaps（待确认项）
  - 按重要性排序待确认项，给用户提问清单
         │
         ▼
第5步：输出项目上下文文件
  - 路径: 03_Temp/_Project_Context/<project_code>/project_context.yaml
  - 同时输出 JSON 格式（方便程序调用）
  - 输出"待确认问题清单"供用户补全
         │
         ▼
第6步（可选）：触发施工方案编制
  - 告知用户："项目上下文已生成，是否开始编制施工方案？"
```

---

## 提取策略（按输入类型）

### 合同 PDF

重点提取字段：project_name / location / owner / contractor / contract_no / contract_sum /
contract_start_date / contract_end_date / special_requirements

关键词提示（用于检索）：

- "工程名称"、"工程地点"、"建设单位"、"施工单位"、"监理单位"
- "合同工期"、"开工日期"、"竣工日期"
- "承包范围"、"不含"（排除范围）
- "特殊情况"、"业主要求"

### BOQ 清单（Excel）

重点提取字段：concrete_grade / steel_grade / formwork_area / steel_amount /
concrete_amount / excavation_volume / boq_file_ref

重点关注列：项目名称 / 单位 / 工程量 / 备注 / 品牌要求

### 图纸说明

重点提取字段：structure_type / floors_above/below / height_m / basement_depth_m /
building_area / foundation_type / seismic_level / key_node_drawings

关键词提示："结构形式"、"层数"、"高度"、"基础"、"抗震"

### 现场照片

分析维度：场地布局 / 已有结构现状 / 安全风险（基坑边坡/临边/洞口）/
材料堆场 / 施工道路 / 周边环境

### 业主要求文件

重点提取字段：special_requirements / brand_specified_by_owner /
special_safety_requirements / quality_target

### 会议纪要

重点提取字段：schedule_milestones / interface_with_other_contractors /
scope_changes / data_gaps

---

## 输出规范

### 文件命名

```
<Project_Code>_project_context.yaml   # YAML 主文件
<Project_Code>_project_context.json   # JSON 副本（程序调用）
<Project_Code>_gaps_checklist.md      # 待确认问题清单（Markdown 报告）
```

### 存储路径

```
C:/WorkBuddy_Workspace/03_Temp/_Project_Context/<Project_Code>/
```

### 项目编号规则

```
国内项目：<年份>_<城市拼音前2位>_<方案类型缩写>_<序号3位>
海外项目：<年份>_<国家代码>_<城市/项目简称>_<方案类型缩写>_<序号3位>

示例：
2026_BJ_HM_001       # 北京，高支模，国内
2026_SZ_DK_003       # 深圳，基坑，国内
2026_GZ_SJ_001       # 广州，悬挑架，国内
2026_ID_JKT_HM_001   # 印尼雅加达，高支模
2026_ID_SBY_STEEL_001 # 印尼泗水，钢结构
2026_MY_KUL_DK_001   # 马来西亚新山，基坑
```

---

## 与施工方案编制专家的集成

生成的 `project_context.yaml` 必须在启动施工方案编制专家之前完成。

施工方案编制专家在读取 `project_context.yaml` 后，必须先判断数据质量，再决定是否启动方案编制：

| completeness_score | ready_for_method_statement | 行为 |
|---|---|---|
| ≥ 80% | true | 可生成正式初稿 |
| ≥ 80% | false | 可生成正式初稿（手动覆盖） |
| 50% ~ 79% | — | 生成带 `[待确认]` 标记的初稿，并输出 `gaps_checklist.md` |
| < 50% | — | 只生成资料缺口清单，不建议直接写方案 |

判断逻辑（伪代码）：

```python
# 施工方案编制专家 第0步扩展
project_data = read_yaml(project_context_path)
dq = project_data.get("data_quality", {})

if dq.get("ready_for_method_statement", False):
    # 直接启动方案编制
    start_method_statement(project_data)

elif dq.get("completeness_score", 0) >= 80:
    # 可生成正式初稿
    start_method_statement(project_data)

elif dq.get("completeness_score", 0) >= 50:
    # 生成带 [待确认] 标记的初稿，并输出 gaps_checklist.md
    output_gaps_checklist(project_data)
    start_method_statement(project_data, mark_tentative=True)

else:
    # 输出待确认清单，不直接编正式方案
    output_gaps_checklist(project_data)
    stop("项目上下文完整度不足，请先补全关键信息")
```

---

## 降级规则

| 场景 | 行为 |
|------|------|
| 用户直接说"写方案"，无任何材料 | 输出空白模板 + 提问清单，引导用户提供至少：工程名称、地点、结构类型、层数/高度、工期要求 |
| 只有工程名称和基本参数 | 填入已知项，其余标注 `[待确认]`，输出完整性评估（通常为低） |
| 用户提供的是非结构化文字描述 | AI 理解后提取可用信息，其余 `[待确认]`，不凭空编造 |
| 多份材料信息冲突 | 冲突记录入 `conflicts:` 字段，以合同优先，附注其他来源数据 |

---

## 空白模板快速导出命令

如用户已有完整材料，只需 AI 填入，执行：

```
请根据以下材料生成项目上下文 YAML：

<粘贴材料内容>

---
材料类型：[合同 PDF / BOQ / 图纸说明 / 业主要求 / 会议纪要 / 其他]
项目编号：<Project_Code>
```

如用户无任何材料，执行：

```
请提供一个空白项目上下文模板，我需要逐项填写。
项目编号：<Project_Code>
```

---

## 测试用例

### PC-001：纯文字项目描述
- **输入**：用户手写项目描述（无附件）
- **预期输出**：YAML + 低完整度评估 + `gaps_checklist.md`
- **验证点**：未知字段正确标注 `[待确认]`，不凭空编造；`data_quality.completeness_score` < 50；`data_quality.ready_for_method_statement` = false

### PC-002：合同 + BOQ
- **输入**：合同 PDF + BOQ Excel
- **预期输出**：提取项目基本信息、合同金额、工程量、材料等级
- **验证点**：`basic.*` 和 `quantities.*` 字段正确填充；`source_map` 记录来源；`data_quality.completeness_score` ≥ 80

### PC-003：图纸说明 + 现场照片
- **输入**：图纸说明 PDF + 现场照片
- **预期输出**：提取结构参数、现场约束、安全风险
- **验证点**：`structure.*` 和 `safety.*` 字段正确填充；海外项目时 `localization` 字段同步填充

---

## 测试状态

- `last_tested`: "2026-05-13"
- `test_status`: "untested"
- 测试通过后请更新 `test_status` 为 `passed` 或 `partial_passed`，并填写 `test_notes`。
