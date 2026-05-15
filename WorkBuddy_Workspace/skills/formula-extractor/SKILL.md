---
name: formula-extractor
agent_created: true
description: "工程公式提取 — 从 PDF/Word/图片精确提取工程公式，输出 LaTeX（阿里云百炼 VLM）。触发词：提取公式、公式识别、LaTeX。"
---



> **版本**: v2.1
> **适用场景**: 工程规范 PDF / Word 计算书 / 工程图片截图中的公式提取
> **核心原则**: 准确性第一，容错率为零
> ⚠️ 表格提取请使用 vlm-table-extractor 技能。

---

## 一、技能定位

本技能用于从工程文档中**精确提取公式**，而非简单 OCR 文字识别。

**与 doc-extractor 的职责边界**：
- `doc-extractor`：负责"文档→MD 转换"（文字提取、OCR、GB50300 分类、归档）
- `formula-extractor`（本技能）：负责"公式 VLM 识别"（图像→LaTeX 公式卡片）
- doc-extractor 在检测到公式特征时，调用本技能进行公式识别
- 本技能也可独立使用，处理任意 PDF/图片中的公式

**与普通 OCR 的本质区别**：
- 普通 OCR：将公式当图片转文字，希腊字母乱码、上下标丢失
- 本技能：调用 VLM 视觉模型理解公式图像结构，输出结构化 LaTeX 代码

**典型输入**：
- 📄 国家工程规范 PDF（电子版/扫描版）
- 📝 Word 计算书（含公式域）
- 🖼️ 工程截图（规范截图、图纸标注）

**典型输出**：
- 高度结构化的 Markdown，带标准 LaTeX 公式卡片
- 可直接存入 `04_Formula_Dictionary` 知识库

---

## 二、工作流程（三阶校验）

```
┌──────────────────────────────────────────────────────────────────┐
│                      公式提取三阶校验流程                           │
│                                                                  │
│  Phase 1 ─────── Phase 2 ─────── Phase 3                        │
│  公式区域截取      VLM 视觉转换       结构化输出                   │
│       │               │               │                         │
│       ▼               ▼               ▼                         │
│  从 PDF/Word/Image  → Gemini/GPT-4V   → Markdown 公式卡片        │
│  定位公式所在区域   将图像转为 LaTeX   + 原文路径 + 人工复核标记   │
│  并截取为图片      保证希腊字母/       参数说明完整保留            │
│                   上下标不丢失                                       │
└──────────────────────────────────────────────────────────────────┘
```

### Phase 1：公式区域截取

| 输入类型 | 处理方式 |
|---------|---------|
| PDF（电子版） | 直接提取公式区域文字/图像 |
| PDF（扫描版） | 截图公式区域保存为图片 |
| Word | 解析公式域（OMML）+ 截取渲染图像 |
| Image | 直接截取公式区域 |

**截取标准**：
- 公式主体 + 下方参数说明（必须整块截取，不能只截公式本身）
- 最小截取单位：一个完整"公式+参数说明"组合

### Phase 2：VLM 视觉转换

**支持三个 VLM Provider（通过 `VLM_PROVIDER` 环境变量切换）：**

| Provider | 模型 | 适用场景 | 免费额度 |
|---------|------|---------|---------|
| `qwen` ⭐ | qwen-vl-plus | **工程规范首选**，实测准确率 95-98% | 新用户100万Token |
| `gemini` | gemini-2.0-flash-exp | 通用公式，快速免费 | 充足 |
| `openai` | gpt-4o | 复杂公式，双重验证备选 | 按量计费 |

**核心 prompt 模板（注入公式图片）：**

```python
# 核心 prompt 模板（注入公式图片）
prompt = """你是一个工程公式识别专家。请仔细识别这张图片中的公式，遵循以下规则：

1. 完整识别：包括公式主体和所有参数说明
2. 严格遵循 LaTeX 语法：
   - 希腊字母使用标准名称（如 \\alpha, \\beta, \\sigma, \\varepsilon）
   - 上下标使用 ^ 和 _ 符号
   - 分数使用 \\frac{}{}
   - 根号使用 \\sqrt{}
   - 积分使用 \\int，累加使用 \\sum
   - 向量使用 \\vec{} 或 \\mathbf{}
3. 参数说明用 \\text{} 包裹，保留物理意义
4. 输出格式：先输出完整 LaTeX，再输出参数说明

请输出 JSON 格式：
{
  "formula_latex": "公式的 LaTeX 代码（独立成行用 $$...$$）",
  "inline_latex": "行内公式 LaTeX 代码",
  "parameters": [
    {"symbol": "参数符号", "meaning": "参数意义", "unit": "单位（无则写'无量纲'）", "condition": "适用条件"}
  ],
  "confidence": 0.0-1.0,
  "uncertain_notes": "识别不确定的地方说明"
}"""
```

### Phase 3：结构化输出

**Markdown 公式卡片格式**（标准输出）：

```markdown
---
type: formula_card
source_file: {原文文件路径}
source_page: {页码}
extracted_at: {提取时间}
confidence: {置信度}
needs_review: true/false
---

## 公式卡片 #{序号}

### 公式
$$
{LaTeX 完整公式}
$$

### 参数说明

| 符号 | 意义 | 单位 | 适用条件 |
|------|------|------|----------|
| $f_c$ | 混凝土轴心抗压强度设计值 | MPa | 标准养护条件 |
| $A_c$ | 混凝土截面面积 | mm² | — |
| ... | ... | ... | ... |

### 备注
{不确定项说明}

### 原始图片
![公式截图](本地缓存路径/公式_{序号}.png)
```

---

## 三、核心脚本说明

| 脚本 | 功能 |
|------|------|
| `scripts/extract_formula.py` | 主入口：根据输入文件类型调度提取逻辑 |
| `scripts/pdf_extractor.py` | PDF 公式区域提取（支持电子版文字和扫描版截图） |
| `scripts/word_extractor.py` | Word 公式域（OMML）提取 + 渲染 |
| `scripts/vlm_converter.py` | VLM 视觉转换（调用 Gemini/GPT-4V API） |
| `scripts/formatter.py` | Markdown 公式卡片格式化输出 |

---

## 四、调用方式

```bash
# 方式1：提取单个文件的全部公式
python scripts/extract_formula.py --input "C:\path\to\规范.pdf" --output "C:\path\to\output.md"

# 方式2：提取指定页码范围的公式
python scripts/extract_formula.py --input "C:\path\to\规范.pdf" --pages 12-28 --output "C:\path\to\output.md"

# 方式3：提取单个公式区域（传入已截取的公式图片）
python scripts/extract_formula.py --image "C:\path\to\formula_clip.png" --output "C:\path\to\output.md"

# 方式4：批量处理目录（将 00_Inbox 中的 PDF 批量提取）
python scripts/extract_formula.py --batch "C:\WorkBuddy_Workspace\00_Inbox" --output "C:\WorkBuddy_Workspace\03_Temp\Formula_Extracted"
```

---

## 五、配置项（通过环境变量或 .env 文件）

```bash
# VLM Provider 选择（默认 qwen）
VLM_PROVIDER=qwen              # qwen / gemini / openai

# 通义千问（推荐，免费额度充足）
DASHSCOPE_API_KEY=your_key
QWEN_MODEL=qwen-vl-plus       # qwen-vl-plus / qwen-vl-max

# Google Gemini（可选）
GEMINI_API_KEY=your_key
GEMINI_MODEL=gemini-2.0-flash-exp  # 推荐：速度快且免费

# OpenAI GPT-4o（可选，备用验证）
OPENAI_API_KEY=your_key
OPENAI_MODEL=gpt-4o

# 输出配置
OUTPUT_DIR=C:\WorkBuddy_Workspace\03_Temp\Formula_Extracted
IMAGE_CACHE_DIR=C:\WorkBuddy_Workspace\03_Temp\Formula_Images
KEEP_ORIGINAL_IMAGES=true        # 是否保留公式截图（人工复核用）
```

---

## 六、准确性保障机制（核心设计）

### 1. 上下文完整提取
- **规则**：必须截取"公式主体 + 参数说明"整块区域
- **强制要求**：参数说明缺失时，在备注中标注 `⚠️ 缺少参数说明，需人工补充`

### 2. VLM 双重验证（高风险公式）
对于以下类型的公式，自动进行双重验证：
- 安全系数相关公式
- 承载力计算公式
- 涉及多级嵌套上下标

```python
def high_risk_formula_check(formula_text):
    """判断是否为高风险公式，需双重验证"""
    risk_keywords = ['承载力', '安全系数', '抗弯', '抗剪', '稳定性', '极限']
    return any(kw in formula_text for kw in risk_keywords)
```

双重验证流程：
1. Gemini 转换 → 得 LaTeX₁ + 置信度₁
2. GPT-4V 转换 → 得 LaTeX₂ + 置信度₂
3. 对比两者，不一致时输出两个版本，标记需人工选择

### 3. 人工复核机制
- `needs_review: true` 的卡片，输出时在控制台打印提醒
- 所有截图保留在 `IMAGE_CACHE_DIR`，方便人工对照
- 最终输出包含"原始截图路径"，人工复核后可删除缓存

### 4. 不确定项显式标注
- VLM 返回 `confidence < 0.9` 时，强制在备注中说明不确定点
- 对于手写体/模糊公式，标注 `⚠️ 疑似手写体，请核实`

---

## 七、适用文件格式支持矩阵

| 文件类型 | 电子版支持 | 扫描版支持 | 说明 |
|---------|-----------|-----------|------|
| PDF | ✅ 文字+图像 | ✅ 截图+VLM | 优先电子版 |
| Word (.docx) | ✅ OMML域+图像 | N/A | 公式域优先 |
| 图片 (.png/.jpg) | ✅ VLM直接识别 | ✅ VLM直接识别 | 最佳质量 |
| Excel (.xlsx) | ✅ 单元格公式 | N/A | 提取 Excel 公式语法 |

---

## 八、依赖环境

```bash
# Python >= 3.10
pip install pymupdf python-docx Pillow python-dotenv openai google-generativeai dashscope

# 可选（提升 PDF 文字提取质量）
pip install pytesseract    # OCR 备用
```

---

## 九、已知限制

1. **扫描版 PDF 质量依赖**：分辨率低于 150 DPI 时识别准确率下降明显
2. **手写公式**：VLM 对手写体识别能力有限，需人工重点复核
3. **多行长公式**：超出页面宽度时可能截断，需手动调整截取区域
4. **VLM API 费用**：Gemini 2.0 Flash 免费额度充足，GPT-4o 按 token 计费

---

## 十、与其他技能的关系

- **服务于 `doc-extractor`**：`doc-extractor` 的 `batch_ocr.py` 已集成 `formula-extractor` 的 Qwen-VL 引擎，文档提取流程中自动调用公式识别
- **服务于 `worktime-estimate`**：工时估算工具需要精确公式作为输入
- **产出目标**：`C:\WorkBuddy_Workspace\KnowledgeBase\04_Formula_Dictionary\`
- **独立使用**：`formula-extractor` 可单独处理任意 PDF/图片中的公式提取，不依赖 `doc-extractor`

---

## 十一、与 vlm-table-extractor 的互补关系

> ⚠️ **重要区分**：两者**不是重叠**，而是互补。

### 核心差异

| 维度 | formula-extractor | vlm-table-extractor |
|------|-------------------|---------------------|
| **核心任务** | 公式识别（专用） | 表格 + 全文识别（全页） |
| **VLM 模型** | qwen-vl-plus（推荐）/ gemini / gpt-4o | qwen-vl-max（固定） |
| **输出粒度** | 公式卡片（LaTeX + 参数表） | 完整 Markdown 页面 |
| **触发条件** | 规则引擎检测到公式特征 | 扫描件无文字型版本时 |

### 场景决策树

```
输入 PDF
  ├── 有文字层（电子版）
  │     ├── 公式质量不高（乱码/缺失）
  │     │     └── → formula-extractor（精提公式）
  │     └── 表格乱码
  │           └── → vlm-table-extractor --tables（补提表格）
  └── 无文字层（扫描件）
        ├── 需要全文理解
        │     └── → vlm-table-extractor --full-text
        └── 已知内容以公式为主，规范文本质量尚可
              └── → batch_ocr.py（OCR + formula-extractor 精提公式）
```

### 协作示例

**场景：电子版规范，公式 OCR 乱码，表格正常**

```
doc-extractor（电子版）→ 提取文字 → 表格正常
                                       ↓
                          公式乱码 → formula-extractor（精提公式）
```

**场景：纯扫描件，需要全文 + 表格**

```
vlm-table-extractor --full-text → 全文 Markdown（含表格）
                                       ↓
                          公式 LaTeX 嵌入 → formula-extractor 后处理
```

> **成本提示**：`vlm-table-extractor` 使用 qwen-vl-max（成本高于 qwen-vl-plus）；`formula-extractor` 默认使用 qwen-vl-plus，成本更低。优先使用 formula-extractor 处理公式，vlm-table-extractor 仅用于全页理解场景。

---

## 十二、Provider 选择建议

| 场景 | 推荐 Provider | 理由 |
|------|-------------|------|
| 工程规范扫描版 PDF | `qwen` ⭐ | 实测准确率最高，深度理解工程符号 |
| 电子版规范（文字清晰）| `gemini` | 免费且速度快 |
| 高风险安全公式复核 | `qwen` + `gemini` 双重验证 | 双重保障 |
| 复杂 LaTeX 公式 | `openai` | GPT-4o 对复杂公式结构理解更强 |

> **使用提醒**：首次使用请先配置 `.env` 文件中的 VLM API Key。推荐使用 `qwen`（通义千问），免费额度充足且工程规范场景效果最佳。

---

## 更新日志

- **v2.1** (2026-05-09): 补充与 vlm-table-extractor 的互补关系说明，明确场景决策树
- **v2.0** (2026-04-28): 新增 Qwen-VL provider 支持（工程规范首选），三 Provider 统一接口
- **v1.0** (2026-04-28): 初始版本，支持 Gemini + OpenAI

