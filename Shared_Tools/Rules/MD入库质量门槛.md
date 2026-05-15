# MD 入库质量门槛

> **版本**：v1.1
> **编制日期**：2026-05-13
> **适用范围**：md-ingester 入库流程、doc-extractor 提取后质检、standard-qc 质控报告
> **核心原则**：质量等级决定使用边界，扫描件/图集/多表格规范必须单独审核

---

## 一、质量等级定义

### A 级 — 可作为正式规范依据 ✅

**定义**：文字准确率 ≥ 99.5%，结构完整，可直接进入知识库正式 RAG。

| 指标 | 门槛 |
|------|------|
| 乱码率（OCR 垃圾字符） | < 0.5% |
| 章节完整性 | 100%（目次 → 正文 → 附录，不缺页） |
| 公式准确率 | ≥ 95%（LaTeX 语法正确，可渲染） |
| 表格准确率 | ≥ 90%（结构完整，合并单元格正确） |
| YAML 元数据 | 编号/年份/状态/分类全部正确 |
| 图片注释 | 完整，无"图 X"缺省 |

**入库动作**：可直接入正式知识库，无需逐条人工复核；但首次入库仍需通过自动质检和抽样复核。

> **抽检规则**：普通规范抽检 5% 页；多表格规范 / 公式密集规范抽检 20% 页。

---

### B 级 — 可用于普通检索，引用前需复核 ⚠️

**定义**：存在局部问题，不影响整体结构，但关键条文引用前必须人工核对。

| 指标 | 门槛 |
|------|------|
| 乱码率 | 0.5% ~ 3% |
| 章节完整性 | ≥ 90%（允许少数附录/说明缺失） |
| 公式准确率 | 80% ~ 95%（公式存在，但 LaTeX 有瑕疵或部分缺失） |
| 表格准确率 | 70% ~ 90%（表格结构基本正确，个别单元格错位） |
| 典型问题 | 扫描页噪点干扰、表格跨页断开、公式图片未提取 |

**入库动作**：
- 入库并写入 `Citation_Allowed: review_required` 和 `Quality_Grade: B` 标签
- 提取时自动生成"待复核条文清单"（写入 `Confidence_Notes` 字段）
- 引用时弹窗提示

**B 级引用场景控制**：

| 使用场景 | B 级是否允许 |
|---------|------------|
| 搜索线索 | ✅ 允许 |
| 方案初稿参考 | ✅ 允许 |
| 最终规范引用 | ❌ 需人工确认 |
| 计算参数依据 | ❌ 需原文复核 |
| 强制性条文引用 | ❌ 必须原 PDF 复核 |

---

### C 级 — 临时参考，不进入正式 RAG 🔶

**定义**：存在明显质量问题，只能作为线索/背景参考，禁止直接引用。

| 指标 | 门槛 |
|------|------|
| 乱码率 | 3% ~ 15% |
| 章节完整性 | 60% ~ 90% |
| 公式准确率 | < 80%（大量公式未提取或识别错误） |
| 表格准确率 | < 70%（表格大量缺损/乱码） |
| 典型问题 | 拍照扫描页（倾斜/阴影/折痕）、表格全页图片无法提取、公式密集章节 |

**入库动作**：
- 移动至 `02_AI_KB/_C_Grade_Temp/`（临时区，不参与 FTS5 索引）
- 写入 `RAG_Allowed: false`、`Citation_Allowed: false`、`not_for_rag: true` 标签
- 生成《C 级规范待替换清单》，由 standard-updater 触发后续替换流程

---

### D 级 — 不入库，必须重提或替换 🚫

**定义**：质量严重不合格，无法作为任何依据。

| 指标 | 门槛 |
|------|------|
| 乱码率 | > 15% |
| 章节完整性 | < 60% |
| 可用字符数 | < 正常值的 40% |
| 加密/损坏 | PDF 损坏、加密无法解锁 |

**入库动作**：
- **拒绝入库**，留在 `00_Inbox/` 根目录，**不移动**
- 打印阻断原因：`BLOCKED: [乱码率 X%] / [章节完整度 X%] / [文件损坏]`
- 自动写入 `00_Inbox/_BLOCKED/{原文件名}_blocked_{原因}.md` 摘要文件
- 触发 standard-autopilot 寻找替代来源（百度网盘 / scraper 下载）

---

### needs_check — 待质检 🚦

**定义**：文件刚提取完毕，尚未跑完完整质控，不应直接判 A/B/C/D。

**入库动作**：
- 移动至 `02_AI_KB/_Needs_Check/`（等待质检区，不参与任何索引）
- 触发 standard-qc 完整质控流程
- 质控完成后按结果分流（A/B → 正式 KB；C → _C_Grade_Temp；D → _BLOCKED）

---

## 二、质量指标计算方法

### 2.1 乱码率（Garble Rate）

```
乱码率 = (乱码字符数 / 总字符数) × 100%

乱码字符定义：
  - \u4e00-\u9fff 以外的字符中，非 ASCII 可打印符（空格/标点/数字/字母除外）
  - 连续 3 个以上非中文/英文/数字的乱序字符串
  - OCR 常见垃圾模式：□■▲▼●○◆◇★☆※§№℡℉™
```

### 2.2 章节完整度（Chapter Completeness）

```
章节完整度 = (检测到章节数 / 目次预期章节数) × 100%

检测规则：
  - GB 规范：扫描目次页，提取章节目录，与正文匹配
  - 缺失"条文 X.X"或"第 X 章"标题 → 该章节计为缺失
  - 附录编号缺失 → 附录计为部分缺失
  - 条文编号出现断层（如 3.2 → 3.4 缺少 3.3）→ 触发 Clause_Number_Continuity: false
```

### 2.3 公式准确率（Formula Accuracy）

```
公式准确率 = (LaTeX 语法正确且语义完整的公式数 / 总公式数) × 100%

判断标准：
  - LaTeX 语法正确（\begin{} 配对、\frac{}{} 配对）
  - 非图片公式（非 $...$ 包裹的图片块）
  - 变量含义可从上下文中推断
  - 上下标正确（^ 和 _ 存在且成对）
```

### 2.4 表格准确率（Table Accuracy）

```
表格准确率 = (结构正确的表格数 / 总表格数) × 100%

判断标准：
  - 表头行可识别
  - 单元格合并规则一致（无异常跨行跨列）
  - 行数列数与页数匹配（跨页表格能正确合并）
```

### 2.5 抽样复核规则（Sample Review）

准确率计算分为两种模式：

**全量模式**：适用于页数少、公式/表格数量不大的规范（< 50 页）
→ 全部检测，不抽样

**抽样模式**：适用于大型规范、图集、多表格规范

| 规范类型 | 抽检规则 |
|---------|---------|
| 普通条文规范 | 抽检 5% 页 |
| 多表格规范 | 所有"表 X.X"标题必须统计，重点表全检 |
| 公式密集规范 | 公式章节全检，普通章节抽检 |
| 图集（GJBT/GJBS） | 图号连续性全检，节点详图抽检 |
| 扫描件 | 每 20 页至少抽 1 页，关键章节必检 |

> **关键章节必检**：目次页、强制性条文章节（3.2/5.1/6.3 等）、承载力/配筋相关表格所在页。

---

## 三、文档类型风险分级

### 高风险类型（必须单独审核）

| 类型 | 风险说明 | 审核重点 |
|------|---------|---------|
| **拍照扫描件** | 光照不均/倾斜/阴影/折痕，OCR 质量差 | 全页乱码率、重点章节抽样核对 |
| **图集（GJBT/GJBS）** | 大量图片、图注密集、表格少 | 图片图注完整性、图号连续性 |
| **多表格规范** | 承载力表/钢筋表/系数表密集 | 表格准确率、跨页表格合并正确性 |
| **公式密集规范** | 结构/钢结构设计规范，含大量推导公式 | 公式提取率、LaTeX 语法正确性 |
| **混合型（矢量+扫描）** | 部分章节矢量/部分扫描，质量参差 | 分段检测，对扫描部分降级处理 |

### 中风险类型（批量提取后抽检）

| 类型 | 风险说明 | 抽检比例 |
|------|---------|---------|
| 电子版 PDF（矢量文字）| 文字提取质量高，风险低 | 5% 抽检 |
| 规范条文版（条文为主）| 结构简单，表格/公式少 | 10% 抽检 |
| 地方标准（少量）| 版面不规范风险略高 | 20% 抽检 |

---

## 四、质量门槛检查流程

### 4.1 md-ingester 集成

```
md_ingester.py 执行流程：

  逐文件读取 YAML 头部
         ↓
  提取 Quality_Grade / Garble_Rate / Chapter_Completeness
  / Formula_Accuracy / Table_Accuracy / Citation_Allowed
         ↓
  ┌─ 有 Quality_Grade（A/B/C/D）→ 直接分流
  │
  ├─ 无 Quality_Grade，但有 Extraction_Method → 标记为 needs_check
  │                                               ↓
  │                                    移动至 02_AI_KB/_Needs_Check/
  │                                    触发 standard-qc 完整质控
  │
  └─ 无任何元数据（直接提取未过 doc-extractor）→ 标记为 needs_check
         ↓
  分流完成
```

### 4.2 各等级分流动作

| 等级 | 存放路径 | FTS5 索引 | RAG | 引用控制 | 后续动作 |
|------|---------|---------|-----|---------|---------|
| A | `02_AI_KB/{Type}/` | ✅ | ✅ | 直接引用 | 自动抽检 |
| B | `02_AI_KB/{Type}/` | ✅ | ✅ | 需复核 | 生成复核清单 |
| C | `02_AI_KB/_C_Grade_Temp/` | 可选弱索引 | ❌ | ❌ | 触发替换 |
| D | `00_Inbox/_BLOCKED/` | ❌ | ❌ | ❌ | 重提/重下 |
| needs_check | `02_AI_KB/_Needs_Check/` | ❌ | ❌ | ❌ | 等待质检 |

---

## 五、YAML 元数据完整模板

在标准 YAML 头部增加质量相关字段：

```yaml
# ===== 基础元数据 =====
Status: 现行
Standard_Type: 国标
Standard_Code: GB50010
Standard_Year: 2010
Standard_Name: 混凝土结构设计规范
GB50300_Code: "01.01.01"
Standard_System: CN_Standards

# ===== 提取元数据 =====
Source_File:
Source_File_Hash:
Extraction_Method: pdfplumber   # pdfplumber / OCR / VLM / VLM+OCR / manual
Extraction_Date: 2026-05-13
Extractor_Version:
Original_Page_Count:
Extracted_Page_Count:
Scanned_Page_Ratio: 0%

# ===== 质量评级 =====
Quality_Grade: A              # A / B / C / D / needs_check
Garble_Rate: 0.12%
Chapter_Completeness: 100%
Formula_Accuracy: 97%
Table_Accuracy: 93%
Image_Caption_Completeness: 100%
Clause_Number_Continuity: true

# ===== 引用控制 =====
RAG_Allowed: true
Citation_Allowed: true         # true / review_required / false
Calculation_Reference_Allowed: true  # true / review_required / false
Critical_Clause_Check: passed  # passed / review_required / failed / N/A
Not_For_RAG: false

# ===== 风险标签 =====
Risk_Types:                # 高风险类型标签（无则填 N/A）
  - 多表格规范
  - 公式密集

# ===== 质控记录 =====
QC_Status: passed              # passed / review_required / failed
QC_Method: auto + sample_review
QC_Date: 2026-05-13
QC_Reviewer:
Confidence_Notes: |
  - 页 23-25：表格跨页断开，内容有重复
  - 公式 3.2.1：LaTeX 缺少右括号
  - 建议：下载矢量版后重新提取
```

**字段说明**：

| 字段 | 说明 |
|------|------|
| `Source_File_Hash` | SHA256 哈希，防重、防版本混淆 |
| `Image_Caption_Completeness` | 图片注释完整率，与规范图注数对比 |
| `Clause_Number_Continuity` | 条文编号连续性（3.1 → 3.2 → 3.3 无断层） |
| `Citation_Allowed` | 比 Quality_Grade 更细的引用控制粒度 |
| `Calculation_Reference_Allowed` | 计算书引用控制 |
| `Critical_Clause_Check` | 强制性条文/安全系数/承载力参数专项检查结果 |
| `QC_Method` | 质控方式：auto（全自动）/ auto + sample_review（自动+抽检）/ manual（全检） |

**Critical_Clause_Check 检查内容**：

- 强制性条文（黑体字"必须"/"严禁"等）是否完整
- 安全系数数值是否与原文一致
- 承载力参数、允许偏差是否完整
- 材料强度等级是否准确
- 验收合格标准是否正确

---

## 六、特殊规范类型审核清单

### 6.1 扫描件审核清单

```
□ 乱码率检测（必须 < 5% 才可进入 B 级）
□ 目录页（目次）可识别，章节标题清晰
□ 重点条文页（3.2/5.1/6.3 等关键章节）抽样核对
□ 表格跨页是否断开或重复
□ 公式图片是否已提取（检查 LaTeX 数量 vs 公式图片数）
□ 图片图注是否完整（"图 X.X"格式）
□ 强制性条文关键字搜索（"必须""严禁""应"）是否匹配原文
```

### 6.2 图集审核清单（GJBT/GJBS 系列）

```
□ 图号连续性（图 1 → 图 2 → ...，检查跳跃）
□ 图注文字可识别（非图片文字最佳，图片图注次之）
□ 主要节点详图完整性（基础/梁/柱/节点）
□ 材料表数量与图中引用一致
□ 图集总页数与预期一致（对比同系列其他图集）
□ 乱码率单独评估（图集文字少，% 分母小，乱码率易失真）
```

### 6.3 多表格规范审核清单

```
□ 表格总数统计（对比规范文本中的"表 X.X"引用）
□ 承载力表/系数表逐行核对（重点：数值边界）
□ 跨页表格合并正确性（检查是否有行重复/丢失）
□ 表头与数据列对齐（合并单元格处理正确）
□ 表格前后引用的条文编号是否正确
□ 钢筋表/配筋表：数值精度是否完整（0.01 精度）
□ Critical_Clause_Check：验收条件表必须准确
```

---

## 七、多版本并存规则

### 7.1 独立评级，RAG 选高不取低

**同一规范多个文件并存时**，按"规范编号 + 年份 + 文件版本 + 文件路径"分别独立评级，互不影响。

**正式 RAG 索引规则**：

```
同编号同年份：
  A 优先于 B，B 优先于 C，C 优先于 D
  正式 RAG 仅索引最高等级文件
  C/D 文件 → 进入清理或替换流程，不影响高质量正式版
```

**典型场景**：
- `GB50010-2010_矢量版_A级.md` → 正式 RAG 索引 ✅
- `GB50010-2010_扫描备份_C级.md` → 进入 _C_Grade_Temp，不影响矢量版 ✅

### 7.2 版本替换后重评

```
旧版被替换（standard-updater）→ 旧版标记为 deprecated → 新版重新质检
新版本等级低于旧版 → 触发告警，人工决策是否降级入库
```

---

## 八、入库判定伪代码

```python
def decide_md_ingest(meta):
    """
    MD 文件入库判定函数
    输入：YAML 元数据字典
    输出：入库决策字典
    """
    grade = meta.get("Quality_Grade", "needs_check")
    not_for_rag = meta.get("Not_For_RAG", False)

    if grade == "A":
        return {
            "path": "02_AI_KB/{type}",
            "fts5_index": True,
            "rag_allowed": True,
            "citation_allowed": True,
            "action": "ingest_formal"
        }

    if grade == "B":
        return {
            "path": "02_AI_KB/{type}",
            "fts5_index": True,
            "rag_allowed": True,
            "citation_allowed": "review_required",
            "action": "ingest_with_warning"
        }

    if grade == "C":
        return {
            "path": "02_AI_KB/_C_Grade_Temp",
            "fts5_index": False,
            "rag_allowed": False,
            "citation_allowed": False,
            "action": "quarantine_and_replace"
        }

    if grade == "D":
        return {
            "path": "00_Inbox/_BLOCKED",
            "fts5_index": False,
            "rag_allowed": False,
            "citation_allowed": False,
            "action": "block"
        }

    # grade == "needs_check" 或其他未知状态
    return {
        "path": "02_AI_KB/_Needs_Check",
        "fts5_index": False,
        "rag_allowed": False,
        "citation_allowed": False,
        "action": "hold_for_qc"
    }
```

---

## 九、附录

### 9.1 等级速查表

| 等级 | 乱码率 | 章节完整度 | 公式准确率 | 表格准确率 | RAG | 引用控制 | 后续动作 |
|------|--------|-----------|-----------|-----------|-----|---------|---------|
| A | < 0.5% | 100% | ≥ 95% | ≥ 90% | ✅ | 直接引用 | 自动抽检 |
| B | 0.5~3% | ≥ 90% | 80~95% | 70~90% | ✅ | 需复核 | 生成复核清单 |
| C | 3~15% | 60~90% | < 80% | < 70% | ❌ 禁止 | ❌ | 触发替换 |
| D | > 15% | < 60% | — | — | ❌ 不入库 | — | 重提/重下 |
| needs_check | — | — | — | — | ❌ | ❌ | 等待质检 |

### 9.2 技能接入指引

| 技能 | 负责环节 |
|------|---------|
| **doc-extractor** | 生成初始质量指标：Garble_Rate、Chapter_Completeness、Formula_Accuracy、Table_Accuracy、Extraction_Method、Scanned_Page_Ratio、Risk_Types |
| **md-ingester** | 执行入库分流：A/B → 正式 KB；C → 临时区；D → BLOCKED；needs_check → 待质检区 |
| **standard-qc** | 完整质控与复核：B 级复核、C 级原因分析、A 级抽检、Critical_Clause_Check 专项检查 |
| **standard-updater** | 替换低质量版本：C/D 级 → 搜索更高质量 PDF → 重提 → 重新评级 |

### 9.3 相关文件索引

| 文件 | 位置 | 关联 |
|------|------|------|
| md-ingester 技能 | `~/.workbuddy/skills/md-ingester/` | 入口工具 |
| skills_manifest.yaml | `01_System/skills_manifest.yaml` | 技能元数据 |
| 标准库运营官 | `standard-ops` 技能 | 统筹调度 |
| 规范质控 | `standard-qc` 技能 | 双模型交叉验证 |
| 规范版本更新 | `standard-updater` 技能 | C/D 级替换触发 |
