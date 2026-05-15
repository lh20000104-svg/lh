---
name: doc-extractor
agent_created: true
description: "工程文档一站式提取 — PDF/Word/PPT → 结构化 Markdown，支持 GB50300 分类。触发词：提取规范、PDF转MD、文档提取。"
---



> PDF/Word/PPT → 结构化 Markdown（支持 GB50300 分类）
> 扫描版 PDF → 本地 OCR + Qwen-VL 公式识别（由 formula-extractor 技能提供）

## 核心能力

| 能力 | 技术方案 | 说明 |
|------|---------|------|
| PDF 文字提取 | pdfminer/pdfplumber | 保留原有格式 |
| 扫描件 OCR | pytesseract | 本地运行，无需 API |
| 公式识别 | **formula-extractor 技能** | 通义千问 Qwen-VL + Gemini + GPT-4o 三合一 |
| 规范分类 | GB50300 体系 | 地基/结构/建筑/通用等 |
| 公式库管理 | JSON Manifest | 集中存储公式元数据 |

## 工作流程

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

## 与 formula-extractor 的关系

**公式识别能力已迁移至独立的 `formula-extractor` 技能：**
- `batch_ocr.py` 不再包含 Qwen-VL API 代码，改从 `formula-extractor` 技能导入
- `formula-extractor` 支持三个 VLM Provider：**Qwen-VL**（推荐）、Gemini、GPT-4o
- 两者共享公式检测规则引擎（工程规范专用三层规则）
- 可独立使用 `formula-extractor` 处理任意 PDF/图片中的公式提取

## 文件结构（v5.0 架构重构）

```
doc-extractor/
├── SKILL.md                    # 本文档
├── scripts/
│   ├── _skill_config.py        # 集中路径管理（跨技能导入 + 工作区常量）
│   │
│   ├── doc_miner.py            # 提取引擎（PDF/Word/PPT/图片/OCR/VLM）
│   ├── doc_classifier.py       # 分类规则库（GB50300/类型/国家/语言/危大工程）
│   ├── doc_formatter.py        # 输出格式化（路径生成/YAML header/标准检测）
│   ├── doc_converter.py        # 格式转换（.doc → .docx）
│   ├── doc_extractor.py        # CLI 委托入口（向后兼容，~239行）
│   │
│   ├── batch_archiver.py       # 归档层（文件移动 + 去重 + 内容后处理）
│   ├── batch_process.py        # 批量处理编排入口（向后兼容，~710行）
│   ├── batch_ocr.py            # OCR 引擎（pytesseract + formula-extractor）
│   │
│   └── __init__.py             # 向后兼容导出
```

### 各模块职责

| 模块 | 职责 | 行数 |
|------|------|------|
| `_skill_config.py` | 集中管理跨技能 Python 导入路径 + 工作区常量 | ~180 |
| `doc_miner.py` | PDF/Word/PPT/图片 文字提取 + OCR/VLM | ~775 |
| `doc_classifier.py` | GB50300/文档类型/国家/语言/危大工程分类 | ~1190 |
| `doc_formatter.py` | 输出路径生成 + YAML header + 标准类型检测 | ~304 |
| `doc_converter.py` | .doc → .docx 格式转换 | ~108 |
| `doc_extractor.py` | CLI 委托入口，调用以上模块（向后兼容） | ~239 |
| `batch_archiver.py` | 文件安全移动 + 3级去重 + 内容降噪/批注提取 | ~400 |
| `batch_process.py` | 批量处理编排入口，集成 file-detector 预检 | ~710 |
| `batch_ocr.py` | pytesseract OCR + formula-extractor 公式识别 | ~558 |

### 与 file-detector 的关系

- `batch_process.py` 通过 `_skill_config.py` 导入 `file_detector.detect_pdf_type` 做 PDF 预检
- file-detector 负责：Inbox 扫描 → PDF 类型判定 → 处理时间估算 → 三路分流决策
- batch_process 不再自行实现扫描和分发逻辑，直接复用 file-detector

## 配置通义千问 API（formula-extractor 技能）

### 方式一：环境变量（推荐）

```bash
# Windows PowerShell
$env:DASHSCOPE_API_KEY = "sk-your-api-key"

# 或在脚本中设置
os.environ["DASHSCOPE_API_KEY"] = "sk-your-api-key"
```

### 方式二：命令行参数

```bash
python scripts/batch_ocr.py --file "规范.pdf" --api-key "sk-your-api-key"
```

## 使用方法

### 批量处理（扫描 inbox 目录）

```bash
python scripts/batch_ocr.py
```

### 处理指定文件

```bash
python scripts/batch_ocr.py --file "C:\WorkBuddy_Workspace\KnowledgeBase\inbox\GB50010.pdf"
```

### 仅 OCR（跳过公式识别）

```bash
python scripts/batch_ocr.py --mode ocr-only
```

### 仅公式识别

```bash
python scripts/batch_ocr.py --mode formula-only
```

## 公式检测规则

本地规则快速筛查，无需 API 调用（三层规则引擎）：

- **强信号**（1个即触发）：`$, \frac, 公式, ∑∫√∞∂∇ 等`
- **中信号**（2个触发）：希腊字母、上下标、工程关键词
- **弱信号**（3个触发）：常见运算符、工程符号

## 输出结构

### 规范 Markdown

```markdown
---
spec_code: GB50010
processed: 2026-04-28T15:30:00
has_formula_images: true
formula_count: 12
---

# GB50010

## 规范正文

## 第 3 页

（OCR 识别的文字内容）

## 规范公式

### 公式 1

**LaTeX:** $\sigma = N/A_s$

**说明:** 截面应力计算公式

| 参数 | 含义 | 单位 |
|------|------|------|
| σ | 应力 | MPa |
| N | 轴力 | kN |
```

### 公式清单

```
KnowledgeBase/04_Formula_Dictionary/
├── formula_manifest.json     # 全局公式清单
└── GB50010/
    └── images/
        ├── formula_p003_2.png
        └── formula_p012_1.png
```

## 依赖安装

```bash
pip install pytesseract pillow pdf2image
# formula-extractor 技能依赖（自动处理）
pip install dashscope
```

### Tesseract OCR（Windows）

下载安装：https://github.com/UB-Mannheim/tesseract/wiki

安装后设置环境变量：
```bash
$env:PATH += ";C:\Program Files\Tesseract-OCR"
```

## 常见问题

### Q: API 调用失败？
A: 检查 `DASHSCOPE_API_KEY` 是否正确，确认网络连接。也可切换为 Gemini（免费）：`$env:VLM_PROVIDER = "gemini"`

### Q: OCR 识别乱码？
A: 安装中文语言包：tesseract-ocr-setup-5.x.x.exe（选择 chi_sim）

### Q: 公式识别不准？
A: 尝试切换 VLM Provider：`$env:VLM_PROVIDER = "gemini"` 或 `"openai"`

## 更新日志

- **v5.0** (2026-05-09): 架构重构——doc_extractor.py 从 2495 行拆分为 5 个模块（miner/classifier/formatter/converter/entry），batch_process.py 从 1054 行拆分为 batch_archiver + 精简编排。新增 _skill_config.py 集中管理跨技能路径。删除 scan_inbox.py（被 file-detector 覆盖）。
- **v4.0** (2026-04-28): Qwen-VL 引擎迁移至 formula-extractor 技能，消除代码重复，支持三 Provider 切换
- **v3.0** (2026-04-28): 整合通义千问 Qwen-VL，支持视觉公式识别
- **v2.0** (2026-04-28): 混合 OCR + 规则检测，减少 API 调用
- **v1.0** (2026-04-27): 初始版本，纯 Gemini API
