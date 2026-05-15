# WorkBuddy 自动化工作区目录说明书

> **版本**：v2.7
> **更新日期**：2026-05-13
> **更新说明**：+ 三层架构定位（系统运行层/项目会话层/正式资产层）
> **核心理念**：动静分离、工具集中、以项目为单元

---

## 一、三层架构定位

```
┌─────────────────────────────────────────────────────────────────┐
│                    WorkBuddy 目录三层架构                         │
│                                                                 │
│  系统运行层  ──▶  C:\Users\duzhenhua\.workbuddy               │
│                  存放：用户级技能/模型配置/数据库/插件            │
│                  作用域：所有会话共享                              │
│                                                                 │
│  项目会话层  ──▶  C:\Users\duzhenhua\WorkBuddy\*              │
│                  存放：会话临时文件/项目级技能草稿                 │
│                  作用域：单个项目或会话                            │
│                                                                 │
│  正式资产层  ──▶  C:\AI_Workspace\                     │
│                  存放：规范库/知识库/正式技能权威源/测试集         │
│                  作用域：长期维护的工程体系                         │
└─────────────────────────────────────────────────────────────────┘
```

| 层级 | 定位 | 路径 | 作用域 |
|------|------|------|--------|
| **系统运行层** | 用户级运行目录 | `C:\Users\duzhenhua\.workbuddy` | 所有会话共享，技能运行加载 |
| **项目会话层** | 项目/会话工作区 | `C:\Users\duzhenhua\WorkBuddy\*` | 单个项目或会话，临时输出 |
| **正式资产层** | 正式工程资产中心 | `C:\AI_Workspace\` | 长期维护，权威知识源 |

### 职责约定

| 目录 | 职责 | 能放什么 |
|------|------|----------|
| `.workbuddy` | 运行加载目录 | 用户级技能/模型配置/数据库 |
| `WorkBuddy/*` | 会话目录 | 临时输出/项目级技能草稿 |
| `WorkBuddy_Workspace/` | 正式资产中心 | 规范库/知识库/正式技能/测试集 |

### 技能流转规则

```
Claw 项目级技能（WorkBuddy/Claw/.workbuddy/skills/）
        ↓ 发现有长期价值
提升到正式权威源（WorkBuddy_Workspace/01_System/Skills/）
        ↓ 通过 skill-sync 同步
用户级运行目录（.workbuddy/skills/）
```

### 资料流转规则

```
外部资料 / PDF / 图纸 / 清单
        ↓
C:\AI_Workspace\00_Inbox\
        ↓
WorkBuddy 技能处理
        ↓
确认后归档：
  → C:\AI_Workspace\02_Domains\   （正式知识库）
  → C:\AI_Workspace\03_Temp\       （临时报告/测试结果）
```

### 固定规则

1. `.workbuddy` 是运行目录，不堆业务资料
2. `WorkBuddy/*` 是会话目录，不做长期归档
3. `WorkBuddy_Workspace/` 是正式资产中心
4. 项目级技能确认有价值后，提升到 `WorkBuddy_Workspace/01_System/Skills/`
5. 用户级 `.workbuddy/skills/` 只作为运行加载目录，由 skill-sync 同步
6. 所有规范、测试集、质量门槛、正式技能清单，以 `WorkBuddy_Workspace` 为准

---

## 二、顶层架构总览

```
C:\AI_Workspace\
│
├── 00_Inbox/                    ← 📥 全局收件箱
├── 01_System/                   ← 🔧 系统工具箱（公共设备）
├── 02_Domains/                  ← 🏢 领域层（按行业划分）
│   └── Civil_Engineering/       ← 当前唯一领域：土木工程
└── 03_Temp/                     ← 📤 成品产出区（AI 生成的方案存这里）
```

---

## 二、各目录详细说明

### 📥 00_Inbox（全局收件箱）

| 属性 | 说明 |
|------|------|
| **作用** | 全系统的唯一入口。杂乱文件、待分类资料、跨领域的学习材料，统统先扔这里 |
| **去向** | 等待 AI 自动分拣到对应领域的知识库或项目目录 |
| **当前状态** | 空 |
| **存放规则** | 不分类、不限格式，但不要长期堆积——处理完即清走 |

---

### 🔧 01_System（系统工具箱）

| 属性 | 说明 |
|------|------|
| **作用** | 全公司的"公共设备"，跨领域复用的底层能力 |
| **🚫 禁止** | 绝不能放任何项目资料或行业规范！ |
| **当前文件数** | 34 个（Workspace Skills）＋ 4 个（Experts）|
| **与用户级同步** | 已同步（2026-05-13）：双向同步完成，Workspace 34 个 ≈ User AI 技能全量；User 独有 5 个平台插件（find-skills / github / skill-creator / multi-search-engine / pdf）不参与同步 |

```
01_System/
├── Experts/                     ← AI 角色专家（4 个，见下方列表）
└── Skills/                      ← 专家技能包（34 个，见下方清单）
    ├── construction-calc/        ← 结构计算（配筋/应力/挠度/截面特性）
    ├── doc-extractor/           ← 文档提取（PDF/Word/PPT → Markdown）
    ├── excel-xlsx/               ← Excel 读写处理
    ├── file-detector/            ← PDF 预检（扫描件识别+处理时间估算）
    ├── formula-extractor/        ← 公式提取（阿里云百炼 VLM）
    ├── markdown-converter/        ← 各格式转 Markdown
    ├── md-compare/               ← MD 提取质量对比工具
    ├── md-ingester/              ← MD 文件快速入库（YAML 头部 → KB）
    ├── obsidian/                 ← Obsidian 笔记库操作
    ├── pptx-generator/           ← PPT 生成与编辑（PptxGenJS）
    ├── schedule-planner/         ← 工期计划编排 + MSPDI XML 输出
    ├── section-generator/        ← 施工方案章节 RAG 生成
    ├── skill-sync/               ← Workspace ↔ User 技能双向同步工具
    ├── standard-auditor/         ← 规范库审计（⚠️ 已废弃，功能并入 file-detector）
    ├── standard-autopilot/       ← 规范库全链路自动驾驶
    ├── standard-cleaner/         ← 规范库去重清理
    ├── standard-namer/           ← 规范文件统一命名
    ├── standard-ops/             ← 规范库运营官（统一调度工具链）
    ├── standard-qc/              ← 规范质控双模型交叉验证
    ├── standard-reconciler/      ← 规范库对账
    ├── standard-scraper/         ← 规范自动检索与下载
    ├── standard-updater/         ← 规范版本更新管理器
    ├── text-extractor/           ← 纯文字提取（pdfplumber，无 OCR）
    ├── vlm-table-extractor/     ← 扫描件表格 VLM 提取（阿里云百炼）
    ├── word-docx/                ← Word 文档生成与编辑
    ├── word-style-cleaner/       ← Word 样式清理脚本
    ├── worktime-estimate/        ← 工时估算工具
    ├── 施工方案编制/              ← 施工方案编制总入口（三专家协作编排）
    ├── 施工方案编制专家/          ← 施工方案编制总工程师（统筹全流程）
    ├── 施工计算专家/              ← 施工结构计算（立杆/地基/扣件）
    ├── 百度网盘/                  ← 百度网盘文件管理
    ├── 规范审核专家/              ← 施工方案规范符合性审核
    └── 规范库运营专家/            ← 规范库全生命周期运营（入库/质检/提取/对标）
```

**AI 角色专家（Experts）**：

| 专家名称 | 说明 |
|---------|------|
| `施工方案编制专家` | 施工方案编制总工程师，统筹全流程 |
| `施工计算专家` | 施工结构计算（立杆稳定/地基承载/扣件抗滑） |
| `规范审核专家` | 施工方案规范符合性审核 |
| `规范库运营专家` | 规范库全生命周期运营（入库/质检/提取/对标） |

**不纳入 Workspace 管理的技能**（平台插件，仅存在于 User 级）：

| 技能 | 类型 | 说明 |
|------|------|------|
| `find-skills` | 平台插件 | 技能检索与安装助手 |
| `github` | 平台插件 | GitHub 操作（issue/PR/CI） |
| `skill-creator` | 平台插件 | 技能创建指南 |
| `multi-search-engine` | 平台插件 | 16 引擎搜索集成 |
| `pdf` | 平台插件 | 综合 PDF 工具包 |

> 以上平台插件技能由 WorkBuddy 平台提供，不带 `agent_created: true` 标记，skill-sync 不会反推也不会覆盖。

---

### 🏢 02_Domains/Civil_Engineering（土木工程领域）

当前唯一启用的业务领域，包含**知识库、业务流水线、项目现场**三层：

```
02_Domains/Civil_Engineering/
│
├── 01_CE_Knowledge_Base/       ← 📚 图书馆（静态通用知识）
├── 02_CE_Workflows/            ← 🏭 业务流水线（AI 加工厂）
└── 03_CE_Projects/             ← 📋 项目资料档案室（项目专属输入）
```

---

#### 📚 01_CE_Knowledge_Base（图书馆）

| 属性 | 说明 |
|------|------|
| **作用** | 存放"静态的、通用的、跨项目复用"的知识 |
| **装什么** | 国标规范、通用图集、公司级技术标准、已完工项目的脱敏优秀方案 |
| **不装什么** | ❌ 当前在编项目的地勘报告、设计说明等特异性资料 |
| **当前文件数** | 413 个（197 Archive + 216 AI_KB） |

```
01_CE_Knowledge_Base/
│
├── 01_Archive/                  ← 原始文件存档（197 files）
│   ├── Construction_Method/     ← 施工方案（97 files）
│   │   ├── 01_Foundation/       ←   地基与基础
│   │   ├── 02_Structure/        ←   主体结构
│   │   ├── 11_Scaffolding/      ←   脚手架（自定义分部）
│   │   ├── 12_Machinery/        ←   大型机械（自定义分部）
│   │   └── 99_General/          ←   通用方案
│   ├── Technical_Standards/     ← 技术规范（76 files）
│   │   ├── CN_Standards/        ←   中国国家标准
│   │   │   ├── 01_Foundation ~ 11_Scaffolding（按分部）
│   │   │   └── Company_Regulations/  ← 公司内部规定
│   │   ├── EU_Standards/        ←   欧洲标准（预留，空）
│   │   ├── ID_Standards/        ←   印尼标准（预留，空）
│   │   └── US_Standards/        ←   美国标准（预留，空）
│   ├── Construction_Organization/ ← 施工组织设计（4 files）
│   ├── Quality_Management/       ← 质量管理策划（3 files）
│   ├── Technical_Management/     ← 技术管理策划（5 files）
│   ├── Calculation_Sheets/       ← 计算书（8 files）
│   ├── Equipment_Manuals/        ← 机械设备说明书（3 files）
│   └── Standard_Drawings/        ← 标准图集（1 file）
│
├── 02_AI_KB/                    ← AI 可读 Markdown 知识库（216+ files）
│   ├── .obsidian/               ←   Obsidian 配置（Dataview 插件）
│   ├── AI_KB_Markdown_Templates/←   Markdown 转换模板（中/英/印尼语）
│   ├── Construction_Method/     ←   施工方案 MD（94 files）
│   ├── Technical_Standards/     ←   技术规范 MD（79 files，含国家标准、地方标准）
│   ├── Construction_Organization/←  施工组织设计 MD（4 files）
│   ├── Quality_Management/       ←   质量管理 MD（3 files）
│   ├── Technical_Management/     ←   技术管理 MD（5 files）
│   ├── Calculation_Sheets/       ←   计算书 MD（8 files）
│   ├── Equipment_Manuals/        ←   机械设备 MD（3 files）
│   └── Standard_Drawings/        ←   图集 MD（1 file）
│
├── 04_Formula_Dictionary/        ← 📐 结构计算公式库（开源工程库提取）
│   ├── JGJ94-2008/              ←   规范专项公式
│   ├── formula_manifest.json    ←   公式清单索引
│   ├── [pypi_pystra]/           ←   概率可靠度分析
│   ├── [pypi_sectionproperties]/←   截面特性分析
│   ├── [pypi_PyniteFEA]/        ←   有限元分析
│   └── [GitHub_*]/              ←   各开源工程库源码
│
└── 03_Index/                    ← 索引目录（预留）
```

**分部分类体系（GB50300 + 3 自定义）**：

| 编号 | 分部名称 | 说明 |
|------|----------|------|
| 01 | Foundation | 地基与基础 |
| 02 | Structure | 主体结构 |
| 03 | Architecture | 建筑装饰装修 |
| 04 | Roofing | 屋面工程 |
| 05 | Electrical | 建筑电气 |
| 06 | HVAC | 建筑给排水及采暖 |
| 07 | Plumbing | 智能建筑 |
| 08 | Intelligent | 通风与空调 |
| 09 | Elevator | 电梯工程 |
| 10 | Energy / Outdoor | 节能 / 室外工程 |
| **11** | **Scaffolding** | **脚手架工程（自定义）** |
| **12** | **Machinery** | **大型机械（自定义）** |
| 99 | General | 通用 / 跨分部 |

---

#### 🏭 02_CE_Workflows（业务流水线）

| 属性 | 说明 |
|------|------|
| **作用** | AI 生产加工的"模具"——把图书馆的原材料变成具体项目方案的流水线 |
| **装什么** | SOP 操作手册（Prompt）、格式排版模板、专属工具配置 |
| **不装什么** | ❌ 知识本身（在图书馆）、❌ 项目原始资料（在项目现场） |
| **当前文件数** | 0 个（空框架） |

```
02_CE_Workflows/
│
├── Construction_Method/         ← 施工方案编制流水线
│   ├── Construction_Method_Prompts/    ← SOP 操作手册（指挥 AI 写方案的标准 Prompt）
│   └── Construction_Method_Templates/  ← 空白 Word/Excel 排版模板
│
└── Duration_Calculation/        ← 工时估算流水线
    └── （待建 Prompts / Templates 等子目录）
```

---

#### 📋 03_CE_Projects（项目资料档案室）

| 属性 | 说明 |
|------|------|
| **作用** | 存放当前在编项目的专属输入资料——AI 编方案的"原材料" |
| **装什么** | 项目信息、设计说明、地勘报告、图纸主要参数、合同文件、工程量清单（BOQ）、业主特殊要求 |
| **不装什么** | ❌ AI 生成的方案成品（→ `03_Temp`）、❌ 已完工归档文件、❌ 通用规范（在图书馆） |
| **当前文件数** | 0 个（空框架） |

```
03_CE_Projects/
│
├── Project_Borine Phase 2/      ← 博菱二期
│   ├── 01_SPEC/                 ←   技术规范（业主提供）
│   ├── 02_Contract/             ←   合同文件
│   ├── 03_BOQ/                  ←   工程量清单
│   └── Output/                  ←   项目相关产出（非方案成品）
│
└── Project_Polygroup/           ← 保利高（待补充子目录结构）
```

> **💡 补充说明**：
> - 此目录**只存输入**——项目相关的原始资料、约束条件、设计参数，是 AI 编方案时的"上下文来源"
> - **方案成品不放在这里**，统一输出到 `C:\AI_Workspace\03_Temp\`
> - 新建项目时，按项目名独立建文件夹，子目录按需设置（SPEC / Contract / BOQ / 设计说明 / 地勘等）

---

## 三、核心工作流

```
┌────────────────────────────────────────────────────────────────┐
│                    方案自动生成工作流                             │
│                                                                │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐  │
│  │ 00_Inbox │ →  │ 📋项目资料│ →  │ 📚图书馆  │ →  │ 📤 产出  │  │
│  │ 投入原始  │    │ 提取项目   │    │ 检索规范   │    │ 成品方案  │  │
│  │ 文件      │    │ 约束参数   │    │ +通用工法  │    │          │  │
│  └──────────┘    └──────────┘    └──────────┘    └──────────┘  │
│                                                                │
│  路径对应：                                                      │
│  00_Inbox → 03_CE_Projects/[项目名] → 01_CE_KB → 03_Temp       │
│                                                                │
│  流水线在哪里？                                                   │
│  02_CE_Workflows 提供标准化的 Prompt 和 Template，                │
│  确保 AI 每次都按同样的 SOP 和格式输出。                           │
└────────────────────────────────────────────────────────────────┘
```

**Step 1**：原始文件投入 `00_Inbox`
**Step 2**：AI 提取项目特异性资料，放入 `03_CE_Projects/[项目名]/`
**Step 3**：AI 调用 `02_CE_Workflows/Construction_Method/Construction_Method_Prompts/` 中的 SOP 操作手册
**Step 4**：AI 转身查阅 `01_CE_Knowledge_Base/`（图书馆），检索匹配的规范条文和通用工法
**Step 5**：结合项目约束 + 通用工法，生成方案到 `C:\AI_Workspace\03_Temp\`

---

## 四、目录权限与禁忌速查表

| 目录 | 能放什么 | 不能放什么 |
|------|----------|-----------|
| `00_Inbox` | 任何待分类文件 | 已分类文件 |
| `01_System` | 工具脚本、角色提示词 | 项目资料、行业规范 |
| `01_CE_Knowledge_Base` | 通用规范、已完工方案、公司标准 | 当前项目地勘/设计说明 |
| `02_CE_Workflows` | SOP手册、排版模板、工具配置 | 知识本身、项目原始资料 |
| `03_CE_Projects` | 在编项目的输入资料（地勘、设计说明、合同、BOQ、图纸参数） | ❌ AI生成的方案成品（→03_Temp）、通用规范 |
| `03_Temp` | **AI 生成的方案成品**、临时草稿 | 任何需要长期保留的文件（项目资料→03_CE_Projects，通用知识→01_CE_KB） |

---

## 五、完整目录树（当前快照 v2.4）

```
C:\AI_Workspace\
│
├── 00_Inbox/                                    (空)
│
├── 01_System/                                   (33 skills + 4 experts)
│   ├── Experts/                                 (4 个专家角色)
│   │   ├── 施工方案编制专家/
│   │   ├── 施工计算专家/
│   │   ├── 规范审核专家/
│   │   └── 规范库运营专家/
│   └── Skills/                                  (34 个技能，详见上方清单)
│       ├── _shared/
│       ├── construction-calc/
│       ├── doc-extractor/
│       ├── excel-xlsx/
│       ├── file-detector/
│       ├── formula-extractor/
│       ├── markdown-converter/
│       ├── md-compare/
│       ├── md-ingester/              ← 🆕 MD 文件快速入库
│       ├── obsidian/
│       ├── skill-sync/
│       ├── standard-auditor/     (⚠️ 已废弃)
│       ├── standard-cleaner/
│       ├── standard-namer/
│       ├── standard-ops/
│       ├── standard-reconciler/
│       ├── standard-scraper/
│       ├── standard-updater/
│       ├── text-extractor/
│       ├── vlm-table-extractor/
│       ├── word-docx/
│       ├── word-style-cleaner/
│       └── worktime-estimate/
│           ├── assets/
│           ├── references/
│           └── scripts/
│
├── 02_Domains/
│   └── Civil_Engineering/
│       │
│       ├── 01_CE_Knowledge_Base/                (413+ files)
│       │   ├── 01_Archive/                      (197 files)
│       │   │   ├── Calculation_Sheets/
│       │   │   ├── Construction_Method/
│       │   │   ├── Construction_Organization/
│       │   │   ├── Equipment_Manuals/
│       │   │   ├── Quality_Management/
│       │   │   ├── Standard_Drawings/
│       │   │   ├── Technical_Management/
│       │   │   └── Technical_Standards/
│       │   │       ├── CN_Standards/
│       │   │       ├── EU_Standards/             (空，预留)
│       │   │       ├── ID_Standards/             (空，预留)
│       │   │       └── US_Standards/             (空，预留)
│       │   ├── 02_AI_KB/                        (216+ files)
│       │   │   ├── .obsidian/
│       │   │   ├── AI_KB_Markdown_Templates/
│       │   │   ├── Calculation_Sheets/
│       │   │   ├── Construction_Method/
│       │   │   ├── Construction_Organization/
│       │   │   ├── Equipment_Manuals/
│       │   │   ├── Quality_Management/
│       │   │   ├── Standard_Drawings/
│       │   │   ├── Technical_Management/
│       │   │   └── Technical_Standards/
│       │   │       ├── CN_Standards/
│       │   │       ├── EU_Standards/             (空，预留)
│       │   │       ├── ID_Standards/             (空，预留)
│       │   │       └── US_Standards/             (空，预留)
│       │   ├── 04_Formula_Dictionary/           (115 files，开源公式库)
│       │   └── 03_Index/                        (空，预留)
│       │
│       ├── 02_CE_Workflows/                     (0 files)
│       │   ├── Construction_Method/
│       │   │   ├── Construction_Method_Prompts/  (空，待填充 SOP)
│       │   │   └── Construction_Method_Templates/(空，待填充模板)
│       │   └── Duration_Calculation/             (空，待建子目录)
│       │
│       └── 03_CE_Projects/                      (0 files)
│           ├── Project_Borine Phase 2/
│           │   ├── 01_SPEC/
│           │   ├── 02_Contract/
│           │   ├── 03_BOQ/
│           │   └── Output/
│           └── Project_Polygroup/
│
└── 03_Temp/                                    ← 📤 方案成品输出区（可定期整理归档）
```
