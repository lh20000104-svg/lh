# WorkBuddy 技能与工作流全景手册

> **版本**：v1.1
> **编制日期**：2026-05-13
> **更新日期**：2026-05-13（+md-ingester）
> **覆盖范围**：Workspace 34 个技能 + 5 个平台插件
> **维护方式**：AI 自动同步（skill-sync 双向同步）

---

## 目录

- [一、整体架构](#一整体架构)
- [二、规范库运营体系](#二规范库运营体系)
- [三、文档提取体系](#三文档提取体系)
- [四、施工方案编制体系](#四施工方案编制体系)
- [五、施工计算与进度计划](#五施工计算与进度计划)
- [六、文档处理工具](#六文档处理工具)
- [七、系统工具](#七系统工具)
- [八、平台插件（不纳入 Workspace 管理）](#八平台插件不纳入-workspace-管理)
- [九、工作流交叉索引](#九工作流交叉索引)

---

## 一、整体架构

### 1.1 技能分类总览

| 类别 | 数量 | 定位 |
|------|------|------|
| 规范库运营体系 | 8 个 | 土建规范从获取到入库到可搜索的全生命周期管理 |
| 文档提取体系 | 5 个 | PDF/Word/图片 → 结构化 Markdown 的提取管线 |
| 施工方案编制体系 | 3 个 | 方案 RAG 生成 → 结构计算 → 规范审核的完整链路 |
| 施工计算与进度计划 | 3 个 | 截面/配筋/挠度计算 + 工时估算 + 工期编排 |
| 文档处理工具 | 4 个 | Excel/Word/PPT/样式清理 |
| 系统工具 | 3 个 | 技能同步、Obsidian 笔记、知识库索引 |
| 平台插件 | 5 个 | WorkBuddy 内置，不纳入 Workspace 管理 |

### 1.2 核心数据流

```
                        ┌─ 百度网盘 ──┐
                        └──────────────┘
                                │
                                ▼
原始 PDF ──→ 00_Inbox ──→ [规范库运营专家] ──→ 01_Archive/
                                              │
                                              ▼
                                    file-detector 预检
                                    ┌──────────┴──────────┐
                                    ▼                      ▼
                               矢量版 PDF              扫描件 PDF
                               (pdfplumber)           (OCR + VLM)
                                    │                      │
                                    ▼                      ▼
                               doc-extractor          doc-extractor
                               (→ MD)                  (→ MD)
                                    │                      │
                                    └──────────┬───────────┘
                                               ▼
                                    standard-namer 统一命名
                                               │
                                               ▼
                                    02_AI_KB/ 知识库 MD
                                               │
                                               ▼
                                    knowledge_index (FTS5 索引)
                                               │
                                               ▼
                              ┌─────────┬───────┴───────┐
                              ▼         ▼               ▼
                        施工方案     施工计算          规范审核
                        编制专家     专家              专家
                              │         │               │
                              └─────────┴─────► 交付成果
```

### 1.3 技能同步机制

```
Workspace（权威源） ←→ User（运行时加载）
      │                    │
      ├──→ 新建/更新 ───────┤
      │                    │
      └── ←─ 反推（仅 agent_created: true）──┤
```

- **平台插件**（find-skills / github / pdf 等）：不带 `agent_created: true`，不参与同步
- **冲突处理**：两边内容不同 → 跳过并报告，人工决策
- **自同步**：skill-sync 自身禁止同步（避免覆盖）

---

## 二、规范库运营体系

### 2.1 standard-ops · 规范库运营官

**触发词**：`规范库运营`、`入库`、`自动入库`、`启动流水线`

**定位**：统一调度七大工具的总入口，面向运营官角色的指挥台。

**调度工具链**：

| 工具 | 状态 | 职责 |
|------|------|------|
| file-detector | ✅ 活跃 | PDF 预检：矢量/扫描判定 + 耗时估算 |
| doc-extractor | ✅ 活跃 | PDF→MD 提取，含 YAML 标签 + FTS5 索引 |
| standard-namer | ✅ 活跃 | 统一命名 |
| standard-reconciler | ✅ 活跃 | 对标分析：KB vs 国家标准体系 |
| standard-scraper | ✅ 活跃 | 搜索下载缺失规范 |
| standard-cleaner | ✅ 活跃 | 以编号为主键去重 |
| standard-updater | ✅ 就绪 | 版本更新：下载新版→标记旧版→替换索引 |

**两条核心流水线**：

```
场景A：入库（新 PDF）
────────────────────────────────────
PDF → file-detector 预检
      ├─ 矢量版 → doc-extractor → MD → standard-namer 统一命名
      └─ 扫描件 → 标记 → standard-scraper 下载 → 入库

场景B：体检对标（查缺补漏）
────────────────────────────────────
reconciler (直接模式 -k) → Excel 报告
    ├─ 缺漏 → scraper 下载 → 入库
    └─ 过时 → standard-updater 版本替换
```

**知识库查询**：
```bash
python knowledge_index.py search "混凝土 AND 强度"    # 全文搜索
python knowledge_index.py stats                        # 统计
```

---

### 2.2 standard-scraper · 规范智能检索下载

**触发词**：`下载规范`、`搜索标准`、`找规范`、`获取规范`、`GB 50010`

**定位**：AI 搜索定位 → 针对性下载，替代失效的多通道爬虫。

**工作流**：

```
用户: "下载 GB 50010-2010"
        ↓
Step 1: WebSearch 搜索 "GB 50010-2010 PDF 下载"
        ↓
Step 2: WebFetch 访问 2-3 个最有希望的搜索结果
        ↓
Step 3: 从页面提取实际下载链接
        ↓
Step 4: httpx / Playwright 直接下载 PDF
        ↓
Step 5: 重命名为标准格式 → 存入 00_Inbox
```

**已知资源站点**：

| 站点 | 优先级 | 说明 |
|------|--------|------|
| github.com | ⭐⭐⭐ | 程序员整理的规范 PDF，质量高 |
| openstd.samr.gov.cn | ⭐⭐ | 国标在线阅览（部分） |
| jianbiaoku.com | ⭐ | 建标库（部分需付费） |

**工程 GB（GB 50204、GB 50010 等）**：通常不在国家标准公开平台，优先 GitHub 和网盘。

**失败处理**：自动生成「待人工获取规范清单」，包含搜索到的候选链接和提取码。

---

### 2.3 standard-reconciler · 规范对标分析

**触发词**：`对标规范`、`缺漏分析`、`查缺补漏`、`规范库体检`

**定位**：建立行业主目录，与本地规范库全量碰撞，生成 Excel 三标签页报告。

**内置主目录覆盖**（六大领域）：

| 领域 | 规范数量 | 典型规范 |
|------|---------|---------|
| 通用建筑 | 30+ | GB 50300, GB 55032, GB 55036 |
| 地基基础 | 15+ | GB 50007, JGJ 120, GB 50202 |
| 混凝土结构 | 20+ | GB 50010, GB 50204, GB/T 50476 |
| 钢结构 | 15+ | GB 50017, GB 50205, GB 50661 |
| 电力工程(150kV变电站) | 10+ | GB 50260, DL/T 5218, GB 50229 |
| 数据中心 | 5+ | GB 50174, GB 50462 |

**核心命令**：
```bash
# 推荐方式：内置主目录 + 直接模式（无需 auditor CSV）
python scripts/reconciler_cli.py -k 02_AI_KB/ --scan-archive -o 对标报告.xlsx
```

**Excel 三标签页**：

| 标签页 | 内容 |
|--------|------|
| 待采集 | 主目录有、本地完全缺失的现行规范 |
| 待更新 | 本地有、但主目录已发布更新版本 |
| 已对齐 | 本地版本与主目录一致且质量良好 |

---

### 2.4 standard-cleaner · 规范库去重清理

**触发词**：`去重规范`、`清理重复规范`、`删除重复PDF`

**定位**：以规范编号为唯一主键，识别归档区与临时区的冗余件。

**智能冲突处理**：

| 场景 | 判定 | 动作 |
|------|------|------|
| 归档区无，临时区有 | 新文件 | 保留 |
| 完全重复（同编号同年）| 冗余 | 建议删除 |
| 归档区旧版，临时区新版 | 版本更新 | 标记提醒，不自动删除 |
| 归档区新版，临时区旧版 | 旧版重复 | 建议删除 |

**Dry-Run 强制**：执行删除前必须先生成 Excel 报告，用户确认后才执行实际删除。

**安全边界**：
- 仅删除临时区文件，归档区文件永不触碰
- 默认移动到 `_trash_*` 目录，不永久删除

---

### 2.5 standard-updater · 规范版本更新

**触发词**：`更新规范`、`版本更新`、`废止旧版`、`规范升级`

**定位**：根据 reconciler「待更新」清单，自动化版本替换三步流程。

**三步流程**：

```
reconciler Excel「待更新」
        │
        ▼
Step 1: scraper 下载新版 PDF → 落入 00_Inbox
        │
        ▼
Step 2: doc-extractor 提取新版 → MD + YAML (Status: 现行)
        │
        ▼
Step 3: 旧版 YAML 追加 Status: 已废止 / Replaced_By → 旧 PDF 移至 _obsolete/
        │
        ▼
更新 FTS5 索引（自动排除废止版）
```

**YAML 标记规范**：
```yaml
# 新版
Status: 现行
Standard_Type: 国标

# 旧版（自动标记）
Status: 已废止
Replaced_By: GB50010-2010(2015版)
Deprecated_Date: 2026-04-30
```

---

### 2.6 standard-autopilot · 全链路自动驾驶

**触发词**：`规范库分析`、`批量下载规范`、`自动补全规范库`、`自动入库`

**定位**：深度分析 → 百度网盘匹配 → 自动下载提取，三阶段自动化管线。

**三阶段**：

```
阶段1: analyzer.py — 深度分析
  01_Archive/ + 02_AI_KB/
  → PyMuPDF 质量体检 → gap_report.json
  检测: 水印/拍照扫描件/低DPI/页数残缺/文字乱码/加密

阶段2: bdpan_indexer.py — 网盘匹配
  递归索引百度网盘 → standard-namer 解析编号
  → 交叉匹配 → download_manifest.json

阶段3: pipeline_orchestrator.py — 下载+提取
  逐文件下载到 00_Inbox/ → 批量触发 batch_process.py → 自动入库
```

**质量评级体系**：

| 评级 | 条件 | 处理策略 |
|------|------|---------|
| A — 优质 | 无任何质量问题 | 保持现状 |
| B — 可用 | 仅含水印/低DPI | 搜索网盘高质量版，有则替换 |
| C — 待替换 | 拍照件/文字脏 | 必须替换 |
| D — 不可用 | 页数残缺/加密 | 不入库，紧急替换 |

**使用方式**：
```bash
python autopilot_cli.py --full          # 完整三阶段
python autopilot_cli.py --analyze-only  # 仅分析
python autopilot_cli.py --from-report gap_report.json --download  # 从报告继续
```

---

### 2.7 standard-qc · 规范质控

**触发词**：`规范质控`、`质量检查`、`交叉验证`、`AI校验`、`纠错报告`

**定位**：调用 DeepSeek + GLM 双大模型交叉验证知识库 MD 文件的准确性。

**工作流**：
1. 扫描文件 → 解析章节列表和页码范围
2. 双路质控：每章两轮 API 调用（知识回忆 + 内容校验）
3. 交叉对比：两个模型的共识 vs 本地 MD → 找差异
4. 生成 Markdown + Excel 纠错报告

```bash
python scripts/qc_runner.py              # 运行所有规范文件
python scripts/qc_runner.py -f "GB50017-2017"  # 单文件
python scripts/qc_runner.py -m deepseek  # 仅 DeepSeek
python scripts/qc_runner.py -m both      # 双模型（默认）
```

---

### 2.8 md-ingester · MD 文件快速入库

**触发词**：`MD入库`、`md入库`、`markdown入库`、`归档MD`

**定位**：扫描 Inbox 中已有 YAML 头部的 MD 文件，一键入库到知识库（ChatGPT 手动提取后的一键归档）。

**与 doc-extractor 的分工**：

| 维度 | doc-extractor | md-ingester |
|------|---------------|-------------|
| 输入 | PDF/Word/PPT | 已有 YAML 头部的 .md |
| 处理 | 提取文字 + 分类 + 写 MD | 读 YAML → 拼路径 → 移动 |
| 适用 | 自动化管线 | ChatGPT 手动提取后归档 |

**核心能力**：

| 能力 | 说明 |
|------|------|
| YAML 解析 | 从 MD 头部提取 Type / GB50300_Code / Standard_System |
| 路径生成 | 自动拼接 02_AI_KB 目标路径 |
| 去重检测 | 文件名 / Source 字段双重校验 |
| Dry-run | 仅显示入库计划，不执行 |

**工作流**：
```
00_Inbox/*.md
    ↓
逐文件读取 YAML header
    ↓
提取: Type, GB50300_Code, Standard_System
    ↓
拼接目标路径: 02_AI_KB/{Type}/[{System}/]{Code}/
    ↓
去重检查: filename + Source 双重校验
    ↓
移动文件 + 生成报告
```

**目标路径规则**：

| Type | Standard_System | 路径模版 |
|------|----------------|---------|
| 技术规范 | CN_Standards | `Technical_Standards/CN_Standards/{Code}/` |
| 技术规范 | ID_Standards | `Technical_Standards/ID_Standards/{Code}/` |
| 技术规范 | US/EU | `Technical_Standards/{System}/{Code}/` |
| 施工方案 | — | `Construction_Method/{Code}/` |
| 施工组织设计 | — | `Construction_Organization/{Code}/` |
| 公司管理规定 | — | `Company_Regulations/{Code}/` |
| 计算书 | — | `Calculation_Sheets/{Code}/` |
| 其他 | — | `{Type}/{Code}/` |

**使用方式**：
```bash
# 预览模式（安全）
python scripts/md_ingester.py --dry-run

# 执行入库
python scripts/md_ingester.py

# 指定 Inbox 目录
python scripts/md_ingester.py --inbox "C:\Custom_Inbox"
```

**依赖**：Python 3.10+、PyYAML

---

## 三、文档提取体系

### 3.1 doc-extractor · 工程文档一站式提取

**触发词**：`提取规范`、`PDF转MD`、`文档提取`

**定位**：PDF/Word/PPT → 结构化 Markdown，含 OCR、公式识别、GB50300 分类。

**技术方案**：

| 能力 | 技术 | 说明 |
|------|------|------|
| PDF 文字提取 | pdfminer/pdfplumber | 保留原有格式 |
| 扫描件 OCR | pytesseract | 本地运行，无需 API |
| 公式识别 | **formula-extractor 技能** | Qwen-VL + Gemini + GPT-4o 三合一 |
| 规范分类 | GB50300 体系 | 地基/结构/建筑/通用等 |

**工作流**：

```
扫描 PDF → 采样页（最多15页）
     ↓
Phase 1: 本地 pytesseract OCR（所有页）
     ↓
规则引擎检测公式特征
     ↓
  ├─ 有公式 → formula-extractor（Qwen-VL）识别
  └─ 无公式 → 直接保存
     ↓
更新 MD 文件 + 公式清单
```

**注意**：公式识别能力已迁移至独立的 `formula-extractor` 技能，本技能不再包含 VLM API 代码。

---

### 3.2 formula-extractor · 工程公式提取

**触发词**：`提取公式`、`公式识别`、`LaTeX`

**定位**：从 PDF/Word/图片中精确提取公式，输出结构化 LaTeX 代码。

**核心能力**：调用 VLM 视觉模型理解公式图像结构，与普通 OCR 的本质区别：
- **普通 OCR**：公式当图片转文字，希腊字母乱码、上下标丢失
- **本技能**：VLM 理解结构，输出结构化 LaTeX

**三 Provider 选择**：

| Provider | 模型 | 推荐场景 | 免费额度 |
|----------|------|---------|---------|
| `qwen` ⭐ | qwen-vl-plus | 工程规范首选，准确率 95-98% | 新用户 100 万 Token |
| `gemini` | gemini-2.0-flash-exp | 通用公式，快速免费 | 充足 |
| `openai` | gpt-4o | 复杂公式，双重验证 | 按量计费 |

**准确性保障**：
- 高风险公式（承载力/安全系数/稳定性）自动双重验证（qwen + gemini）
- `needs_review: true` 卡片自动标注，截图保留供人工复核
- VLM 返回 `confidence < 0.9` 时强制在备注中说明不确定点

**使用方式**：
```bash
python scripts/extract_formula.py --input "规范.pdf" --output "output.md"
python scripts/extract_formula.py --batch "00_Inbox" --output "Formula_Extracted/"
```

---

### 3.3 vlm-table-extractor · VLM 扫描件增强提取

**触发词**：`表格提取`、`VLM增强`、`全文提取`、`扫描件转文字`

**定位**：qwen-vl-max 扫描件全页理解，支持表格提取和全文提取两种模式。

**两种模式对比**：

| 模式 | 用途 | 速度 | 典型场景 |
|------|------|------|---------|
| `--tables`（默认）| 仅提取表格 | ~15秒/页 | OCR 文字已有，表格乱码补强 |
| `--full-text` | 提取全文 | ~15秒/页 | 无文字型 PDF，大扫描件全量提取 |

**场景决策树**：

```
输入 PDF
  ├── 有文字层（电子版）
  │     ├── 表格乱码 → vlm-table-extractor --tables（补提表格）
  │     └── 公式质量不高 → formula-extractor（精提公式）
  └── 无文字层（扫描件）
        ├── 需要全文理解 → vlm-table-extractor --full-text
        └── 已知内容以公式为主 → batch_ocr.py（OCR + formula-extractor）
```

**成本提示**：`vlm-table-extractor` 使用 qwen-vl-max（成本较高）；`formula-extractor` 默认 qwen-vl-plus，成本更低。优先用 formula-extractor 处理公式。

---

### 3.4 text-extractor · 纯文字提取

**触发词**：`提取文字`、`PDF转文字`、`文本提取`

**定位**：使用 pdfplumber 纯文字提取，单职责，不含 OCR/公式/分类。

**与 doc-extractor 的分工**：

| 维度 | text-extractor | doc-extractor |
|------|---------------|---------------|
| 职责 | 纯文字提取 | 全功能（含 OCR/公式/分类）|
| 技术 | pdfplumber | pdfplumber + pytesseract + VLM |
| 速度 | 快（无 API） | 慢（可能涉及 OCR/VLM）|
| 适用 | 已知电子版，快速预览 | 扫描件/需 OCR/需公式 |

**决策**：已知是**电子版 PDF**，不需要表格/公式 → `text-extractor`（更快）。

---

### 3.5 file-detector · PDF 文件预检

**触发词**：`PDF预检`、`文件判定`、`扫描件识别`

**定位**：批量提取前先判定文件类型并估算处理时间，决定是否进入提取流程。

**类型判定逻辑**：

```
avg_chars_per_page < 50 AND img_ratio ≥ 60%  → 【扫描件】
avg_chars_per_page ≥ 50 AND img_ratio < 60%  → 【矢量版】
avg_chars_per_page < 10                      → 【扫描件】（高置信度）
无法读取                                      → 【损坏】
```

**分流决策**：

| 条件 | 决策 | 动作 |
|------|------|------|
| 矢量版 | 进入提取 | batch_process.py 正常处理 |
| 扫描件 + 估算 ≤ 20 分钟 | 进入提取 | batch_process.py 执行 OCR |
| 扫描件 + 估算 > 20 分钟 | **跳过** | 直接归档 + auditor 标记 |
| 损坏文件 | 跳过 | 需人工处理 |

**与 standard-autopilot 的衔接**：被跳过的文件 → 存入归档 → standard-auditor 打标签 → 提醒用户搜索矢量版 → scraper 下载 → 重新入库。

---

## 四、施工方案编制体系

### 4.1 施工方案编制 · 总入口

**触发词**：`写施工方案`、`编制方案`、`生成专项方案`、`施工组织设计`

**定位**：编排三专家协作的总入口，从需求到交付全流程。

**三位专家协作**：

```
用户说 "编制一个高支模方案"
         │
         ▼
┌─────────────────────────────┐
│  施工方案编制专家（总工程师）  │
│  • 识别方案类型              │
│  • 加载模板 → 逐章RAG生成    │
│  • 发现需计算 → 派发计算     │──→ 施工计算专家 ──→ 返回计算书
│  • 初稿完成 → 派发审核       │──→ 规范审核专家 ──→ 返回审核报告
│  • 修改定稿 → 组装交付       │
└─────────────────────────────┘
         │
         ▼
     交付：完整施工方案 + 计算书 + 审核报告
```

**文件产出结构**：
```
03_Temp/<方案名称>/
  ├── 01_编制依据.md
  ├── 02_工程概况.md
  ├── ...（按模板章节）
  ├── 09_计算书及图纸.md
  ├── 计算书.md          ← 施工计算专家产出
  └── 审核报告.md        ← 规范审核专家产出
```

---

### 4.2 section-generator · 施工方案章节 RAG 生成

**触发词**：`生成章节`、`写施工方案`、`施工工艺`

**定位**：基于 chapter_index 检索规范条文和已有方案片段，RAG 增强生成施工方案各章节。

**方案模板体系**（8种）：

| 方案类型 | 章数 | 触发词 |
|----------|------|--------|
| 高支模 | 9 | 高支模、高大模板、支模架 |
| 深基坑 | 9 | 深基坑、基坑支护、基坑开挖 |
| 脚手架 | 9 | 脚手架、外脚手架、落地脚手架 |
| 塔吊安拆 | 8 | 塔吊、塔式起重机、塔机安装 |
| 施工电梯 | 8 | 施工电梯、施工升降机 |
| 钢结构吊装 | 9 | 钢结构吊装、钢结构安装 |
| 移动式操作平台 | 7 | 移动式操作平台、操作平台 |
| 群塔防碰撞 | 7 | 群塔、防碰撞 |

**关键设计原则**：
- **检索优先**：生成前必须通过 chapter_index 检索，不允许纯 LLM 生成
- **事实锚定**：规范引用必须能在检索结果中找到依据
- **自校验**：自动比对生成内容中的规范编号与检索结果

---

### 4.3 施工计算专家 · 结构计算师

**触发词**：`施工计算`、`结构验算`、`承载力计算`、`稳定性验算`

**定位**：承接施工方案编制专家派发的计算任务，进行数值验算。

**覆盖计算类型**：

| 类型 | 内容 |
|------|------|
| 截面特性 | 面积、惯性矩、抵抗矩（矩形/圆形）|
| 应力验算 | 弯曲应力、剪切应力、轴向应力 |
| 挠度计算 | 简支梁/悬臂梁均布荷载、集中荷载 |
| 混凝土配筋 | 正截面配筋、斜截面抗剪承载力 |
| 钢结构 | 稳定性、长细比 |
| 施工荷载 | 模板脚手架设计 |

**规范对照**：

| 计算内容 | 规范 |
|----------|------|
| 钢结构设计 | GB 50017-2017 |
| 混凝土结构 | GB 50010-2010(2015版) |
| 可靠度设计 | GB 50153-2008、GB 50068-2018 |
| 模板脚手架 | JGJ 162-2008 |

---

### 4.4 规范审核专家 · 规范符合性审查

**触发词**：`审核方案`、`检查规范`、`合规审核`、`方案审查`

**定位**：承接施工方案编制专家派发的审核任务，逐章核查规范引用准确性。

**审核维度**：
- 规范引用准确性（编号、年份、条文号）
- 技术参数合规性（强度等级、荷载取值等）
- 安全措施完备性

---

### 4.5 md-compare · MD 提取质量对比

**触发词**：`对比提取质量`、`OCR对比VLM`、`版本差异`

**定位**：对比同一规范的两个 MD 提取版本（如 OCR 版 vs VLM 版）。

**对比维度**：

| 维度 | 说明 |
|------|------|
| 基本信息 | 文件大小、字符数、乱码数 |
| 内容覆盖 | 章节数、条文数、覆盖度 |
| YAML 元数据 | confidence、sub_division 等差异 |
| 质量评分 | 0-100，基于乱码率、结构完整性 |
| 综合建议 | 保留/替换/继续提取 |

```bash
python scripts/md_compare.py <旧版.md> <新版.md>
```

---

## 五、施工计算与进度计划

### 5.1 construction-calc · 施工计算技能

**触发词**：`计算配筋`、`验算应力`、`计算挠度`、`截面特性`

**定位**：土木工程结构计算工具，支持截面几何、应力、挠度、配筋等计算。

**与施工计算专家的关系**：
- `construction-calc`：脚本化的计算函数库（calculators.py）
- `施工计算专家`：AI 角色，协调调用计算函数并整合进施工方案

---

### 5.2 worktime-estimate · 工时估算

**触发词**：`工时估算`、`工期估算`、`排进度`、`工程量估算`

**定位**：根据工程量清单估算分部分项工程的持续时间（天）。

**三种计算方式**：

| 方式 | 公式 | 适用场景 |
|------|------|---------|
| 定额法 | `工期 = 工程量 / 平均产量 × 修正系数` | 标准工艺 |
| 经验法 | 定额法 × (1+10~20%) | 非常规工艺 |
| **综合法（推荐）** | `定额×60% + 经验×40%` | 通用场景 |

**修正系数**：
- 标准条件：1.0
- 海外项目（印尼等）：0.5~0.8
- 雨季施工：0.7~0.85
- 高层（>100m）：0.7~0.85

**产出**：对话 Markdown 表格 + Excel 导出（含分部汇总 Sheet）。

---

### 5.3 schedule-planner · 工期计划编排

**触发词**：`工期计划`、`编排工期`、`生成project`、`导出project`、`横道图`、`甘特图`

**定位**：将工时估算结果编排为完整工期计划，输出 MSPDI XML（可直接导入 Microsoft Project）。

**核心能力矩阵**：

| 能力 | 状态 |
|------|------|
| CPM 关键路径（FS/SS/FF/SF 四类型）| ✅ 已实现 |
| 条件化工艺间隙（7种间隙公式）| ✅ 已实现 |
| 工艺链依赖推断（22条规则）| ✅ 已实现 |
| Project XML 输出（MSPDI）| ✅ 已实现 |
| Excel 预览（3 Sheet）| ✅ 已实现 |
| 交互式 HTML 甘特图 | ✅ 已实现 |
| 流水分段识别（A/B 方案）| ✅ 已实现 |
| 地区效率/季节/假期修正 | ✅ 已实现 |
| BOQ 解析（印尼 RAB 格式）| ✅ 已实现 |
| 多单体编排 | ✅ 已实现 |
| 资源均衡 | 🔲 规划中 |

**四类依赖速查**：

| 类型 | 含义 | 典型施工场景 | 典型 lag |
|------|------|-------------|---------|
| FS | 前序完成→后序开始 | 混凝土→拆模 | 0d |
| SS | 前序开始→后序开始 | 主体→砌体(N-7) | +3~7d |
| FF | 前序完成→后序完成 | 钢柱→钢梁 | +5~14d |
| SF | 前序开始→后序完成 | 土方回填限时 | +7~14d |

**工艺链覆盖**：地基/围护/主体/钢结构/砌体/屋面/机电(5条)/装饰(6条)/合规

---

## 六、文档处理工具

### 6.1 excel-xlsx · Excel 读写

**触发词**：`Excel处理`、`读写Excel`、`xlsx`

**定位**：创建、检查、编辑 Excel 工作簿，支持公式、日期、格式化、模板保留。

---

### 6.2 word-docx · Word 文档

**触发词**：`Word处理`、`读写docx`

**定位**：创建、检查、编辑 Word 文档，支持样式、编号、表格、节和兼容性检查。

---

### 6.3 pptx-generator · PPT 生成

**触发词**：`生成PPT`、`PPT制作`、`演示文稿`

**定位**：用 PptxGenJS 从零创建 PPT，含封面/TOC/内容/章节页/总结页；也支持 XML 工作流编辑现有 PPT。

---

### 6.4 word-style-cleaner · Word 样式清理

**触发词**：`样式清理`、`样式统一`、`TOC清理`、`heading替换`

**定位**：深度清理施工工程 Word 文档的样式系统混乱问题。

**核心问题**：多个来源合并文档 → 样式名称不一致（heading 1 / 标题1 / 2024施组1级标题 混用）→ 需要归一

**归一标准**：

| 功能类别 | 归一为 |
|---------|--------|
| 一级标题 | 1级标题 |
| 二级标题 | 2级标题 |
| 三级标题 | 3级标题 |
| 正文 | Normal |
| 图名 | 图名 |
| 表名 | 表名 |

**技术要点**：直接操作 `word/document.xml` + `word/styles.xml`（lxml），**不用 python-docx**（会丢信息）。

---

## 七、系统工具

### 7.1 skill-sync · 技能双向同步

**触发词**：`同步技能`、`技能同步`、`更新技能`

**定位**：保持 Workspace 与 User 技能目录双向一致。

**同步策略**：

| 方向 | 条件 | 动作 |
|------|------|------|
| Workspace → User | Workspace 比 User 新 | 覆盖 User |
| Workspace → User | Workspace 有、User 无 | 新建 |
| User → Workspace | User 独有 且 agent_created: true | 反推新建 |
| User → Workspace | 两边都有但内容不同 | **跳过 + 报告** |
| User → Workspace | 非 agent_created（插件）| 跳过 |

**使用**：
```bash
python scripts/sync_skills.py           # Dry-Run 预览
python scripts/sync_skills.py --execute  # 执行同步
```

---

### 7.2 obsidian · Obsidian 笔记

**触发词**：`Obsidian`、`笔记库`、`双链笔记`

**定位**：通过 obsidian-cli 操作 Obsidian vault（搜索/创建/移动/删除笔记）。

**核心操作**：
```bash
obsidian-cli search "query"             # 搜索笔记名
obsidian-cli search-content "query"     # 搜索内容
obsidian-cli create "Folder/New note" --content "..."  # 创建
obsidian-cli move "old/path" "new/path" # 移动（自动更新 wikilinks）
```

---

### 7.3 knowledge_index · 知识库索引

**触发词**：`知识库搜索`、`全文检索`、`规范查询`

**定位**：SQLite FTS5 全文索引，支持标签过滤和关键词检索。

```bash
python knowledge_index.py search "混凝土强度 验收"  # 全文搜索
python knowledge_index.py search "GB50010" --type 国标  # 按类型
python knowledge_index.py stats            # 统计
python knowledge_index.py build           # 重建索引
```

---

## 八、平台插件（不纳入 Workspace 管理）

以下技能由 WorkBuddy 平台提供，不带 `agent_created: true` 标记，**不参与双向同步**：

| 技能 | 类型 | 说明 |
|------|------|------|
| `find-skills` | 平台插件 | 技能检索与安装助手 |
| `github` | 平台插件 | GitHub 操作（issue/PR/CI）|
| `skill-creator` | 平台插件 | 技能创建指南 |
| `multi-search-engine` | 平台插件 | 16 引擎搜索集成 |
| `pdf` | 平台插件 | 综合 PDF 工具包 |

---

## 九、工作流交叉索引

### 9.1 按场景选择技能

| 场景 | 推荐技能 |
|------|---------|
| 新 PDF 入库全流程 | 规范库运营专家 → standard-autopilot |
| 批量下载缺失规范 | standard-scraper |
| 规范库查缺补漏 | standard-reconciler |
| 规范库去重清理 | standard-cleaner |
| 规范版本更新替换 | standard-updater |
| 规范质控检查 | standard-qc |
| PDF 提取成 MD（通用）| doc-extractor |
| MD 文件快速入库（已有 YAML 头部）| **md-ingester** |
| MD 入库质量门槛判定 | `01_System/MD入库质量门槛.md` |
| 扫描件表格补提 | vlm-table-extractor --tables |
| 大扫描件全文提取 | vlm-table-extractor --full-text |
| 纯文字快速预览 | text-extractor |
| PDF 预检分流 | file-detector |
| 规范公式提取 | formula-extractor |
| 百度网盘文件管理 | 百度网盘 |
| 施工方案全流程 | 施工方案编制 |
| 方案章节 RAG 生成 | section-generator |
| 结构计算验算 | 施工计算专家 / construction-calc |
| 工时估算 | worktime-estimate |
| 工期编排 | schedule-planner |
| Word 样式清理 | word-style-cleaner |
| Excel 处理 | excel-xlsx |
| PPT 生成 | pptx-generator |
| 同步技能 | skill-sync |
| 笔记库操作 | obsidian |
| 规范库搜索 | knowledge_index |

### 9.2 技能→API 依赖矩阵

| 技能 | VLM | PDF | OCR | 百度网盘 | 外部 API |
|------|-----|-----|-----|---------|---------|
| doc-extractor | ✅ | ✅ | ✅ | - | - |
| formula-extractor | ✅ | ✅ | - | - | ✅ |
| vlm-table-extractor | ✅ | ✅ | ✅ | - | ✅ |
| text-extractor | - | ✅ | - | - | - |
| file-detector | - | ✅ | - | - | - |
| standard-scraper | - | - | - | ✅ | ✅ |
| standard-autopilot | - | ✅ | - | ✅ | - |
| standard-qc | - | - | - | - | ✅ (DeepSeek/GLM) |
| 百度网盘 | - | - | - | ✅ | - |
| 施工方案编制 | ✅ | - | - | - | ✅ (DeepSeek) |
| schedule-planner | - | - | - | - | - |

### 9.3 路径约定

| 目录 | 路径 | 说明 |
|------|------|------|
| Inbox | `C:/AI_Workspace/00_Inbox` | 新 PDF 入口 |
| Archive | `C:/AI_Workspace/02_Domains/Civil_Engineering/01_CE_Knowledge_Base/01_Archive` | 原始 PDF 归档 |
| AI_KB | `C:/AI_Workspace/02_Domains/Civil_Engineering/01_CE_Knowledge_Base/02_AI_KB` | MD 知识库 |
| Temp | `C:/AI_Workspace/03_Temp` | 报告、临时文件 |
| Workspace Skills | `C:/AI_Workspace/01_System/Skills/` | 权威源 |
| User Skills | `C:/Users/duzhenhua/.workbuddy/skills/` | 运行时加载 |

---

## 附录

### A. 技能数量统计

| 类别 | Workspace | User 独有（平台插件）| 总计 |
|------|-----------|-------------------|------|
| 规范库运营 | 7 | 0 | 7 |
| 文档提取 | 5 | 0 | 5 |
| 施工方案编制 | 3 | 0 | 3 |
| 施工计算与进度 | 3 | 0 | 3 |
| 文档处理工具 | 4 | 0 | 4 |
| 系统工具 | 3 | 0 | 3 |
| 平台插件 | 0 | 5 | 5 |
| **合计** | **25** | **5** | **30** |

> 注：_shared 不计入技能统计。standard-auditor 已废弃（功能并入 file-detector）。

### B. agent_created 标记规范

AI 创建/维护的技能应在 frontmatter 中添加：
```yaml
---
name: "技能名"
description: "描述"
agent_created: true
---
```
不带此标记的技能不会被 skill-sync 反推到 Workspace。

### C. 规范编号正则支持

支持的规范编号类型：
- `GB 50010-2010` / `GB/T 50001-2010`（国家标准）
- `JGJ 120-2012` / `JG xxx`（建筑工程行标）
- `DBJ xx-xxxx` / `DG xx-xxxx`（地方标准）
- `YB xx-xxxx`（冶金行标）
- `TCECS xxx-xxxx`（协会标准）
- `CJJ xx-xxxx` / `CJ xx-xxxx`（城镇建设行标）
- `DL/T xxx-xxxx`（电力行标）
