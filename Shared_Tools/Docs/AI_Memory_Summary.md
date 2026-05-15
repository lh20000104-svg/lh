# AI 助手工作记忆汇总

> 生成时间：2026-05-14  
> 来源：WorkBuddy session 2026-05-09-task-4  
> 工作空间：`C:/AI_Workspace/`

---

## 一、项目关键路径

| 目录 | 作用 |
|------|------|
| `C:/AI_Workspace/00_Inbox/` | 待处理文件收件箱 |
| `C:/AI_Workspace/00_Inbox/00_New/` | 新建收件 |
| `C:/AI_Workspace/02_Domains/Civil_Engineering/01_CE_Knowledge_Base/` | 知识库根目录（简称 KB） |
| `KB/01_Archive_PDF/` | PDF 归档区（主归档，含 cleaner_reports） |
| `KB/02_AI_KB/` | Markdown 知识库（AI 可检索） |
| `KB/04_Cleaner_Reports/` | cleaner 报告（历史） |
| `KB/99_Archive_Cold/` | 冷归档（superseded/低质量旧版） |
| `C:/AI_Workspace/99_Archive_Cold/` | 旧目录结构冷归档（迁移遗留） |
| `C:/Users/duzhenhua/.workbuddy/skills/` | 用户级技能目录 |
| `C:/AI_Workspace/01_System/Skills/` | 工作区级技能目录（与用户级镜像） |

---

## 二、已完成的重要工作

### 2026-05-09 — doc-extractor 架构重构（v5.0）✅

**背景**：`doc_extractor.py`（2495行）和 `batch_process.py`（1054行）职责过重，需拆分。

**拆分结果**：

| 文件 | 说明 |
|------|------|
| `doc_extractor.py` | 委托入口（239行） |
| `batch_process.py` | 委托入口（710行） |
| `_skill_config.py` | 集中跨技能路径管理（183行）— 消除 sys.path 硬编码 |
| `doc_miner.py` | 提取引擎（~775行） |
| `doc_classifier.py` | 分类规则库（~1190行，GB50300 体系） |
| `doc_converter.py` | .doc→.docx 转换（~108行） |
| `doc_formatter.py` | 输出格式化（~304行） |
| `batch_archiver.py` | 归档+去重+后处理（~400行） |
| `scan_inbox.py` | ❌ 已删除（被 file-detector 覆盖） |

**关键决策**：
- `_skill_config.py` 集中管理 sys.path，不再散落在各脚本
- `batch_dispatcher` 不新建：复用 `file-detector` 作为预检分发层
- 备份保留：`doc_extractor.py.v2495.bak`、`batch_process.py.v1054.bak`

**修复的 3 个 import bug**：
1. `doc_formatter.py` 缺少 `DOC_TYPE_RULES` 导入
2. `doc_formatter.py` 缺少 `AI_KB_ROOT/ARCHIVE_ROOT` 导入
3. `doc_miner.py` 缺少 `convert_doc_to_docx` 导入

**Inbox 批量处理结果**（81个公司文件）：
- ✅ 78个成功提取，按 GB50300 分类归档到 `02_AI_KB/`
- ⏭️ 2个跳过（Inbox 内重复）
- ❌ 1个失败（综合办公管理手册.pdf，加密/扫描件）

---

### 2026-05-13 — doc-extractor 批量处理增强 ✅

- `batch_process.py` 新增 `--force` 参数：跳过 KB 去重检测，强制重新提取
- `batch_process.py` 新增 `--recursive / -r` 参数：递归扫描 Inbox 子目录
- `process_single_file` 写入 KB 前自动备份旧文件为 `.bak_YYYYMMDDHHMMSS`

**诊断发现**（Inbox 状态）：
- Inbox 有 254 PDFs（含 `02_To_Extract/inbox_scanned/` 248个，现已清理）
- `01_Archive/` 为空（历史遗留），实际 PDF 归档在 `01_Archive_PDF/`（1420个）
- KB 有 2567 MDs
- 上次 41 个被跳过：`_check_already_in_kb` 以标准编号匹配 KB 导致无差别跳过
- 4个扫描件：OCR 乱码率超标被 `scan_quality_poor` 拦截

---

### 2026-05-13 — standard-cleaner 质量感知替换体系（v3.0）✅

**新建文件**：
- `standard-cleaner/scripts/replacement_cli.py`（~900行）
  - `PDFQualityAssessor`：PyMuPDF 质量评估，A/B/C/D 定级
  - `ReplacementDecisionEngine`：质量对比决策矩阵（15种场景）
  - `ReplacementExecutor`：受控替换（旧→冷归档，新→归档区）
  - `ReplacementListManager`：low_quality_replacement_list.xlsx 台账管理
  - `ReplacementReportGenerator`：replacement_candidates.xlsx 报告生成

**质量等级决策矩阵**：

| 归档区质量 | 新文件质量 | 决策 |
|-----------|-----------|------|
| D | A/B/C/D | 替换候选 |
| C | A/B | 替换候选 |
| B | A | 替换候选 |
| 其他 | — | 保留/复核 |

**新建台账**：
- `KB/04_Cleaner_Reports/low_quality_replacement_list.xlsx`：初始登记 10 个 D 级 superseded 文件

---

### 2026-05-13 — standard-cleaner 正则引擎修复（v3.2）✅

**测试对象**：`C:/AI_Workspace/00_Inbox/02_To_Extract/inbox_scanned/`（247个PDF，现已清理）

#### 修复的 8 个 Bug

| # | 问题 | 根因 | 修复方案 |
|---|------|------|----------|
| 1 | CECS 66个文件不匹配 | 只有 TCECS 模式，无 CECS | 合并 `(?:TCECS\|CECS)\s*` |
| 2 | JGJT/JGJ/T 96个文件不匹配 | `JGJ\s*\d+` 不允许中间字母 | `JGJ/?[A-Z]*\s*` 支持任意中间字母 |
| 3 | GBT 169个文件不匹配 | `GB\s*T\s*\d+` 要求空格分隔 | `_pfx(r'GB[-_]?T')` + `_pfx(r'GB\s*T')` |
| 4 | 年份在末尾无法提取 | `YEAR_PATTERN` 的 `[^\d]*` 要求年份后有非数字字符 | 改用 `(?<![0-9])(19\d{2}\|20\d{2})(?![0-9])` 负向前顾/后顾 |
| 5 | 多段数字只取前两段 | `\d+[-\s.]?\d*` 只支持2段 | `_NUM_SEQ = r'\d+(?:[-\s./：:_]\d+)*'` |
| 6 | 全角冒号 `：` 无法识别 | 分隔符集不含 U+FF1A | 在 `_NUM_SEQ` 分隔符集加入 `：` |
| 7 | DLT 电力标准不识别 | 不在模式列表 | 新增 `_pfx(r'DL')` 模式 |
| 8 | 年份前分隔符被全部规范化 | `re.sub(r'[._-]+', '-', code)` 把子编号 `.` 也改成 `-` | 先找年份位置，分段规范化：prefix 替换，suffix 保留 |

#### 修复效果

| 指标 | 修复前 | v3.2 后 | 变化 |
|------|--------|---------|------|
| 归档区规范文件 | 652 | **1001** | +349 |
| 归档区错误 | 781 | **432** | -349 |
| 临时区规范文件 | 160 | **247** | +87 |
| 临时区错误 | 91 | **4** | -87 ✅ |
| 重复项 | 28 | **41** | +13 |
| 新文件 | 132 | **206** | +74 |

#### 剩余 4 个真错误（合理，无法识别）
- `SNI-07-0663-1995`：印尼标准（非中国标准体系）
- `YHX-construction-hoists-LR.pdf`：无规范编号
- `回弹法检测混凝土抗压强度技术规程(1).pdf`：无规范编号
- `混凝土结构通用规范 2021.pdf`：无规范编号

---

## 三、关键技能清单（用户级）

| 技能 | 路径 | 说明 |
|------|------|------|
| `doc-extractor` | `~/.workbuddy/skills/doc-extractor/` | PDF/Word 提取+归档，v5.0 模块化 |
| `standard-cleaner` | `~/.workbuddy/skills/standard-cleaner/` | 规范去重+质量替换，v3.2 正则引擎 |
| `standard-namer` | `~/.workbuddy/skills/standard-namer/` | 规范文件统一命名 |
| `file-detector` | `~/.workbuddy/skills/file-detector/` | PDF 预检分发 |
| `vlm-table-extractor` | `~/.workbuddy/skills/vlm-table-extractor/` | 扫描件 VLM 增强提取（qwen-vl-max） |
| `standard-autopilot` | `~/.workbuddy/skills/standard-autopilot/` | 规范库全链路自动驾驶 |
| `standard-reconciler` | `~/.workbuddy/skills/standard-reconciler/` | 规范库对标分析 |
| `baidu-drive` | `~/.workbuddy/skills/baidu-drive/` | 百度网盘文件管理 |

---

## 四、重要报告文件

| 文件 | 位置 |
|------|------|
| `拟清理重复规范清单_20260513_173231.xlsx`（最终版） | `KB/01_Archive_PDF/cleaner_reports/` |
| `拟清理重复规范清单_20260513_172704.xlsx` | `KB/01_Archive_PDF/cleaner_reports/` |
| `拟清理重复规范清单_20260513_171342.xlsx` | `KB/01_Archive_PDF/cleaner_reports/` |
| `low_quality_replacement_list.xlsx` | `KB/04_Cleaner_Reports/` |
| `规范库深度分析报告_20260511_173754.xlsx` | `KB/autopilot_reports/` |

---

## 五、待办 / 后续建议

1. **inbox_scanned 247个PDF** 已清理——如需重新去重，可直接对 `01_Archive_PDF/` 运行 cleaner（这 247 个文件应已入库）
2. **cleaner 最终报告（20260513_173231）**中有 41 个重复项待确认删除，206 个新文件待归档
3. **replacement_cli.py** 质量替换体系已就绪，可对 `04_Cleaner_Reports/low_quality_replacement_list.xlsx` 中 10 个 D 级文件执行替换
4. **正则引擎 v3.2** 已修复，归档区仍有 432 个无法识别文件——可进一步分析剩余错误模式

---

*本文件由 AI 助手（小虾 🦐）自动生成，汇总自 WorkBuddy session 记忆文件。*
