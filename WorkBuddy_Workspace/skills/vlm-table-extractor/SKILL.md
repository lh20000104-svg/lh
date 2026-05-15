---
name: "vlm-table-extractor"
description: "qwen-vl-max 扫描件 VLM 增强提取。支持两种模式：仅提取表格（默认）或提取全文（用于无文字型 PDF 的大扫描件）。触发：表格提取、VLM增强、增强规范、全文提取、扫描件转文字。⚠️ 公式识别请使用 formula-extractor 技能。"
agent_created: true
---

# VLM 扫描件增强提取器

用 qwen-vl-max 从扫描件中提取内容，支持**表格提取**和**全文提取**两种模式，输出结构化 Markdown。

## 两种模式对比

| 模式 | 用途 | 速度 | 典型场景 |
|------|------|------|---------|
| `--tables`（默认） | 仅提取表格 | ~15 秒/页 | OCR 表格丢失，补强已有文字 |
| `--full-text` | 提取全文 | ~15 秒/页 | 无文字型 PDF，大扫描件全量提取 |

## 模式一：表格提取（默认）

**适用于**：扫描件已有 OCR 文字但表格乱码，只补提表格。

```
输入：规范扫描件（含 OCR 文字，已提取文字）
     ↓
VLM 逐页检测表格 → Markdown table
     ↓
输出：<规范名>_vlm_tables.md（含表格 + YAML header）
```

## 模式二：全文提取（新增）

**适用于**：找不到文字型 PDF，只能用扫描件直接全文识别。

```
输入：规范扫描件（无文字型版本）
     ↓
qwen-vl-max 逐页识别（文字 + 表格 + 公式）
     ↓
输出：<规范名>_vlm_fulltext.md（含全文 + YAML header）
     ↓
移动到 02_AI_KB/ 入库
```

## 使用方法

### 表格提取（默认，快）

```bash
python vlm_extract.py "规范.pdf"

# 指定输出目录
python vlm_extract.py "规范.pdf" -o "./output/"

# 仅处理前 20 页（测试用）
python vlm_extract.py "规范.pdf" --tables -n 20
```

### 全文提取（大扫描件）

```bash
# 单文件全文提取
python vlm_extract.py "规范.pdf" --full-text

# 限制处理页数（超时控制）
python vlm_extract.py "规范.pdf" --full-text -n 100

# 指定输出目录
python vlm_extract.py "规范.pdf" --full-text -o "C:\WorkBuddy_Workspace\03_Temp\VLM_Fulltext\"
```

### 批量处理 VLM 全文清单

`file-detector` 扫描后会生成 `vlm_fulltext_{timestamp}.json`，包含所有需 VLM 全文提取的文件路径。可用简单脚本循环处理：

```bash
# 从 file_detector 的输出清单批量提取
cat vlm_fulltext_20260509.json | jq -r '.vlm_files[].filepath' | while read f; do
    python vlm_extract.py "$f" --full-text -n 200
done
```

## 输出格式

### YAML Header

每个输出 MD 文件都含 YAML frontmatter，便于后续处理识别：

```markdown
---
source: GB50010-2010.pdf
mode: full-text
method: Qwen-VL-Max full text extraction
pages: 100/320
extraction_time_sec: 1560
Characters: 45200
extracted_at: 2026-05-09T10:30:00
---

# 全文内容
...
```

### 表格输出

```markdown
## 第 5 页

| 混凝土强度等级 | f_c (MPa) | f_t (MPa) |
|--------------|-----------|-----------|
| C15          | 7.2       | 0.91      |
...
```

## 与 file-detector 的配合

`file-detector` 扫描 Inbox 后，对路由为 `vlm_fulltext` 的文件：

```bash
# 1. 先看决策
python file_detector.py "GB50010.pdf"
# 决策: VLM_FULLTEXT | VLM 估算: 30 分钟

# 2. 直接提取全文
python vlm_extract.py "GB50010.pdf" --full-text -n 200

# 3. 移动入库
mv "GB50010_vlm_fulltext.md" "C:\WorkBuddy_Workspace\02_AI_KB\"
```

## 配置 API Key

```bash
# 方式一：环境变量（推荐）
$env:DASHSCOPE_API_KEY = "sk-your-key"

# 方式二：配置文件
# 文件: ~/.workbuddy/config/qwen.env
DASHSCOPE_API_KEY=sk-your-key
```

## 速度参考

| 场景 | 页数 | 预计时间 |
|------|------|---------|
| 表格提取 | 50 页 | ~12 分钟 |
| 表格提取 | 100 页 | ~25 分钟 |
| 全文提取 | 100 页 | ~25 分钟 |
| 全文提取 | 200 页 | ~50 分钟 |
| 全文提取 | 500 页 | ~125 分钟 |

## 依赖

```bash
pip install pytesseract pdf2image dashscope Pillow
# 需要安装 Tesseract OCR（Windows）：
# https://github.com/UB-Mannheim/tesseract/wiki
```

## 与 formula-extractor 的互补关系

> ⚠️ **重要区分**：两者**不是重叠**，而是互补。

### 核心差异

| 维度 | vlm-table-extractor | formula-extractor |
|------|--------------------|--------------------|
| **核心任务** | 表格 + 全文识别（全页） | 公式识别（专用） |
| **VLM 模型** | qwen-vl-max（固定） | qwen-vl-plus（推荐）/ gemini / gpt-4o |
| **输出粒度** | 完整 Markdown 页面 | 公式卡片（LaTeX + 参数表） |
| **触发条件** | 扫描件无文字型版本 | 规则引擎检测到公式特征 |

### 场景决策树

```
输入 PDF
  ├── 有文字层（电子版）
  │     ├── 表格乱码
  │     │     └── → vlm-table-extractor --tables（补提表格）
  │     └── 公式质量不高（乱码/缺失）
  │           └── → formula-extractor（精提公式）
  └── 无文字层（扫描件）
        ├── 需要全文理解
        │     └── → vlm-table-extractor --full-text
        └── 已知内容以公式为主，规范文本质量尚可
              └── → batch_ocr.py（OCR + formula-extractor 精提公式）
```

### 协作示例

**场景：扫描件，有文字但表格完全乱码**

```
vlm-table-extractor --tables → 逐页检测表格 → Markdown 表格补强
                                       ↓
                          公式仍用 formula-extractor 精提
```

**场景：纯扫描件，需要全量提取（文字+表格+公式）**

```
vlm-table-extractor --full-text → 全文 Markdown（含表格）
                                       ↓
                          公式 LaTeX 后处理 → formula-extractor
```

> **成本提示**：`vlm-table-extractor` 使用 qwen-vl-max（成本较高）；`formula-extractor` 默认 qwen-vl-plus，成本更低。优先用 formula-extractor 处理公式，vlm-table-extractor 仅用于全页理解场景。
