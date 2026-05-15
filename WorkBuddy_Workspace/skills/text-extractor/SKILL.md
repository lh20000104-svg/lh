---
name: "text-extractor"
description: "纯文字提取技能 — 使用 pdfplumber 从 PDF/Word/PPT 中提取文本内容，不含 OCR、公式识别或文件分类。触发词：提取文字、PDF转文字、文本提取、纯文字提取。"
agent_created: true
---

# text-extractor · 纯文字提取技能

> **版本**: v1.0
> **适用场景**: 电子版 PDF / Word / PPT 的纯文本提取
> **核心原则**: 单职责，只做文字提取一件事

---

## 一、技能定位

本技能专注于**从电子版文档中提取文字内容**，不涉及：

| ❌ 不做的事 | 说明 |
|------------|------|
| OCR | 无文字层 PDF（扫描件）请用 `doc-extractor` |
| 公式识别 | 请用 `formula-extractor` |
| 表格提取 | 表格属于结构化数据，请用 `vlm-table-extractor` |
| 文件分类 | 请用 `doc-extractor` 或 `file-detector` |
| VLM 增强 | 需要 VLM 视觉理解请用 `vlm-table-extractor` |

**典型场景**：
- 提取电子版规范的正文文字（已知是文字型 PDF）
- 快速预览 PDF 文本内容（不涉及表格/公式）
- 提取 Word/PPT 中的文字（批量）

**典型输入**：
- 电子版规范 PDF（有文字层）
- Word 文档 (.docx)
- PPT 文件 (.pptx)

**典型输出**：
- 纯文本（UTF-8），按页/按段组织

---

## 二、技术方案

### PDF 文字提取（pdfplumber）

```python
import pdfplumber

def extract_pdf_text(filepath: str) -> str:
    pages_text = []
    with pdfplumber.open(filepath) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text and text.strip():
                pages_text.append(text.strip())
    return "\n\n".join(pages_text)
```

### Word 文字提取（python-docx）

```python
from docx import Document

def extract_doc_text(filepath: str) -> str:
    doc = Document(filepath)
    return "\n\n".join([p.text for p in doc.paragraphs if p.text.strip()])
```

### PPT 文字提取（python-pptx）

```python
from pptx import Presentation

def extract_ppt_text(filepath: str) -> str:
    prs = Presentation(filepath)
    return "\n\n".join([
        shape.text for slide in prs.slides
        for shape in slide.shapes if shape.has_text_frame
    ])
```

---

## 三、与 doc-extractor 的关系

| 维度 | text-extractor | doc-extractor |
|------|---------------|---------------|
| **职责** | 纯文字提取 | 全功能提取（含 OCR/公式/分类） |
| **技术** | pdfplumber/python-docx | pdfplumber + pytesseract + VLM |
| **速度** | 快（无 API 调用） | 慢（可能涉及 OCR/VLM） |
| **输出** | 纯文本 | 结构化 Markdown |
| **适用** | 已知电子版，快速预览 | 扫描件/需 OCR/需公式 |

**选择建议**：
- 已知是**电子版 PDF**，不需要表格/公式 → `text-extractor`（更快）
- 需要**全功能处理**（OCR + 公式 + 分类） → `doc-extractor`

---

## 四、使用方法

### 命令行

```bash
# 提取 PDF 文字
python scripts/extract_text.py "规范.pdf"

# 提取 Word 文字
python scripts/extract_text.py "计算书.docx"

# 提取 PPT 文字
python scripts/extract_text.py "汇报.pptx"

# 批量提取目录
python scripts/extract_text.py --batch "C:\WorkBuddy_Workspace\00_Inbox"
```

### Python API

```python
from text_extractor import extract_text

text = extract_text("规范.pdf")
print(text[:500])
```

---

## 五、核心脚本

| 脚本 | 功能 |
|------|------|
| `scripts/extract_text.py` | 主入口，支持 PDF/Word/PPT |
| `scripts/pdf_text.py` | pdfplumber 纯文字提取 |
| `scripts/doc_text.py` | python-docx 文字提取 |
| `scripts/ppt_text.py` | python-pptx 文字提取 |

---

## 六、依赖

```bash
pip install pdfplumber python-docx python-pptx
```

---

## 七、已知限制

1. **扫描版 PDF**：无文字层时返回空字符串，请改用 `doc-extractor`（含 OCR）
2. **加密 PDF**：需要解密后才能提取文字
3. **图片型 PDF**：返回空字符串，扫描版请用 `doc-extractor`
4. **公式**：公式作为文字提取（如"LaTeX 代码"），不渲染，如需公式请用 `formula-extractor`
5. **表格**：表格仅提取为分隔符文本，结构化表格请用 `vlm-table-extractor`

---

## 八、与其他技能的关系

| 技能 | 输入类型 | 核心输出 |
|------|---------|---------|
| **text-extractor** | 电子版 PDF/Word/PPT | 纯文本 |
| **doc-extractor** | 扫描件/电子版 | 结构化 Markdown |
| **vlm-table-extractor** | 扫描件 | 表格 Markdown / 全文 |
| **formula-extractor** | 任意 PDF/图片 | LaTeX 公式卡片 |
| **file-detector** | 任意 PDF | 文件类型判定 |

> **链路示例**：先 `file-detector` 判断类型 → 确认是电子版 → `text-extractor` 快速提取文字。
