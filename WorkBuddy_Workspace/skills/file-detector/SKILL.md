---
name: file-detector
agent_created: true
description: "PDF 文件快速预检 — 判定文件类型，估算处理时间，决定进入哪条处理路由。触发词：PDF预检、文件判定、扫描件识别。"
---



> PDF 文件快速预检技能。判定文件类型，估算处理时间，决定进入哪条处理路由。
>
> **典型场景：** Inbox 批量预扫，三路分流：矢量版 → OCR、扫描件大文件 → VLM 全文、旧版/重复 → 归档。

---

## 核心能力

| 能力 | 说明 |
|------|------|
| 快速类型判定 | PyMuPDF 采样 4 页，毫秒级判断矢量版/扫描件/损坏 |
| 时间估算 | 独立估算 OCR 和 VLM 两种路径的处理时间 |
| 三路分流 | 矢量版→OCR、扫描件大文件→VLM全文、不可处理→归档 |
| 公式特征检测 | 采样阶段检测公式关键词，预估公式数量 |

---

## 类型判定逻辑

```
PDF 文件
    ↓
PyMuPDF 读取前 3 页 + 末页（共 4 页采样）
    ↓
┌────────────────────────────────────────────┐
│ avg_chars_per_page < 50                     │
│ AND img_ratio ≥ 60%                        │
│  → 判定为【扫描件】                        │
│                                            │
│ avg_chars_per_page ≥ 50                     │
│ AND img_ratio < 60%                        │
│  → 判定为【矢量版】                        │
│                                            │
│ avg_chars_per_page < 10（几乎无文字）        │
│  → 判定为【扫描件】（高置信度）             │
│                                            │
│ 无法读取                                    │
│  → 判定为【损坏】                          │
└────────────────────────────────────────────┘
```

### 判定参数

| 参数 | 值 | 说明 |
|------|-----|------|
| `SCAN_TEXT_THRESHOLD` | 50 字符/页 | 低于此值结合图片判定为扫描件 |
| `SCAN_IMAGE_MIN_RATIO` | 60% | 图片面积/页面面积超过此值辅助判定 |

---

## 时间估算模型

### 文字型 PDF

```
估算时间 = pdfplumber 提取文字（极快）
         + 公式识别（如检测到公式特征）
```

### 扫描型 PDF（两条路径分别估算）

```
路径 A — OCR（pytesseract）
估算时间 = 0.2 分钟/页 × 总页数
         + 1.5 分钟/个 × 估算公式数
公式数量 ≈ 每100页 × 8个 × 图片覆盖率修正

路径 B — VLM 全文（qwen-vl-max，逐页识别）
估算时间 = 0.25 分钟/页 × 总页数（≈ 15 秒/页）
```

### 示例

| 页数 | 类型 | 公式密度 | OCR 估算 | VLM 估算 | 路由 |
|------|------|---------|---------|---------|------|
| 50 页 | 矢量版 | 无公式 | ~0.1 分钟 | — | ✅ 矢量版进入提取 |
| 80 页 | 扫描件 | 低 | ~16 分钟 | ~20 分钟 | ✅ 扫描件进入 OCR |
| 120 页 | 扫描件 | 中 | ~22 分钟 | ~30 分钟 | 🤖 VLM 全文提取 |
| 300 页 | 扫描件 | 高 | ~65 分钟 | ~75 分钟 | 🤖 VLM 全文提取 |
| 600 页 | 扫描件 | 高 | ~130 分钟 | ~150 分钟 | ⏭️ 跳过归档，补文字版 |

---

## 三路分流决策

| 条件 | 决策 | 说明 |
|------|------|------|
| 矢量版 | **process** | 进入 doc-extractor（pdfplumber 提取） |
| 扫描件 + OCR ≤ 20 分钟 | **process** | 进入 doc-extractor（pytesseract OCR） |
| 扫描件 + OCR > 20 分钟 + VLM ≤ 120 分钟 | **vlm_fulltext** | 进入 vlm-table-extractor `--full-text` |
| 扫描件 + VLM > 120 分钟 | **skip** | 跳过归档，提醒补文字版 |
| 损坏文件 | **skip** | 需人工处理 |

> **阈值均可调**：OCR 阈值 `--threshold`，VLM 阈值 `VLM_TIME_THRESHOLD_MIN=120` 分钟。

---

## 分流后的后续处理

### 路由 1：矢量版 / OCR 可行文件 → doc-extractor

```
进入 doc-extractor → 提取 Markdown → 输出到 02_AI_KB/
```

### 路由 2：VLM 全文文件 → vlm-table-extractor

```
检测结果: vlm_fulltext
    ↓
① 生成 vlm_fulltext_{timestamp}.json 清单
    ↓
② 调用: python vlm_extract.py <file> --full-text
    ↓
③ 输出: <规范名>_vlm_fulltext.md
    ↓
④ 移动到 02_AI_KB/ 目录归档入库
```

### 路由 3：跳过文件 → 归档待补

```
检测结果: skip
    ↓
① 直接移入 01_Archive/（不提取内容）
    ↓
② standard-auditor 读取 skip_tags.json
    对文件打上【扫描型-大文件】标签
    ↓
③ 运营官提醒用户：
    "发现 N 份大文件，建议调用 standard-scraper
    搜索并下载其文字型版本"
    ↓
④ standard-scraper 下载文字版 → 存 00_Inbox/ → 重新入库
```

---

## 使用方法

### 批量扫描 Inbox

```bash
python "C:\WorkBuddy_Workspace\skills\file-detector\scripts\file_detector.py" \
  "C:\WorkBuddy_Workspace\02_Domains\Civil_Engineering\01_CE_Knowledge_Base\00_Inbox" \
  -o "C:\WorkBuddy_Workspace\02_Domains\Civil_Engineering\01_CE_Knowledge_Base\00_Inbox\detection_reports"

# 调整跳过阈值（如设为 30 分钟）
python ... --threshold 30
```

### 单文件检测

```bash
python "C:\WorkBuddy_Workspace\skills\file-detector\scripts\file_detector.py" \
  "E:\01 工作目录\06规范图集\GB50010-2010.pdf"
```

### Dry-Run（仅显示结果，不写文件）

```bash
python "C:\WorkBuddy_Workspace\skills\file-detector\scripts\file_detector.py" <目录> --dry-run
```

---

## 输出文件

### 1. VLM 全文清单（JSON）

路径：`{output_dir}/vlm_fulltext_{timestamp}.json`

路由 2 文件的清单，可直接作为 vlm-table-extractor 批量输入：

```json
{
  "timestamp": "2026-05-09T10:00:00",
  "mode": "vlm_fulltext",
  "tool": "vlm-table-extractor --full-text",
  "vlm_count": 3,
  "vlm_files": [
    {
      "filename": "GB50010-2010.pdf",
      "filepath": "E:\\...\\GB50010-2010.pdf",
      "page_count": 320,
      "file_type": "扫描件",
      "estimated_vlm_mins": 80.0,
      "reason": "OCR 估算 67.2 分钟 > 20 分钟阈值，VLM 全文估算 80 分钟"
    }
  ]
}
```

### 2. 跳过文件清单（JSON）

路径：`{output_dir}/skip_tags_{timestamp}.json`

```json
{
  "timestamp": "2026-04-28T22:30:00",
  "target_dir": "E:\\01 工作目录\\06规范图集",
  "skip_threshold_min": 20,
  "total_files": 45,
  "skipped_count": 2,
  "skipped_files": [
    {
      "filename": "GB50010-2010.pdf",
      "page_count": 800,
      "file_type": "扫描件",
      "estimated_total_mins": 175.0,
      "reason": "扫描件，OCR 估算 175 分钟 > 20 分钟阈值，VLM 估算 200 分钟 > 120 分钟，跳过归档"
    }
  ]
}
```

### 2. 详细报告（JSON）

路径：`{output_dir}/file_detection_report_{timestamp}.json`

包含所有文件的完整检测结果，可导入 Excel 分析。

---

## 与 doc-extractor 的整合方式

**推荐流程：三路分流 + 分别处理**

```
Step 1 → file_detector.py 扫描 00_Inbox/
         ↓
         生成: process_list + vlm_list + skip_list
         ↓
Step 2 → process_list → doc-extractor (OCR)
         ↓
Step 3 → vlm_list    → vlm_extract.py --full-text
         ↓
Step 4 → skip_list   → 01_Archive/ + standard-scraper 补文字版
```

**单文件处理时直接看决策**：

```bash
python file_detector.py "GB50010.pdf"
# 输出示例：
# 决策: VLM_FULLTEXT
# 原因: OCR 估算 45 分钟 > 20 分钟，VLM 估算 30 分钟 ≤ 120 分钟，推荐 VLM 全文提取
# → python vlm_extract.py "GB50010.pdf" --full-text
```

---

## 依赖

- **PyMuPDF** (`fitz`) — 核心 PDF 读取，无需 OCR 引擎，速度极快
- Python 3.10+

```bash
pip install pymupdf
```

---

## 注意事项

1. **采样是近似判定**：仅读 4 页，对超长文档有一定误差
2. **VLM 估算基于 0.25 分钟/页**：实际速度受 API 限流和网络影响
3. **跳过 ≠ 放弃**：被跳过的文件只是暂不提取，可通过 scraper 补文字版后重新入库
4. **VLM 全文章节**：使用 qwen-vl-max 逐页识别，~15秒/页，输出纯文本 + Markdown 表格 + LaTeX 公式，适合对精度要求高的场景
