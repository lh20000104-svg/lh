---
name: md-compare
description: >
  Compare two MD extraction versions of the same standard or method statement.
  Outputs quality metrics, coverage, OCR garbage, YAML metadata diff, and replacement recommendation.
  Trigger: compare MD files, check extraction quality, OCR vs VLM comparison, old vs new version diff.
agent_created: true
---

# MD 文件对比技能

对比知识库中同一规范的两个 MD 提取版本（如 OCR 版 vs VLM 版、旧版 vs 新版）。

## 使用方法

```bash
python scripts/md_compare.py <旧版.md> <新版.md>
```

## 对比维度

| 维度 | 说明 |
|------|------|
| 基本信息 | 文件大小、字符数、乱码数 |
| 内容覆盖 | 章节数、条文数、覆盖度 % |
| YAML 元数据 | confidence、sub_division、building_type 等差异 |
| 质量评分 | 0-100，基于内容量、乱码率、结构完整性 |
| 综合建议 | 保留/替换/继续提取 |

## 典型场景

1. OCR pdfplumber 提取 vs Gemini/ChatGPT VLM 提取
2. 去重时快速验证两个文件是否内容相同
3. 规范更新后新旧版本质量对比

## 输出示例

```
文件大小:  337KB  4.8KB
中文字符:  199002  2314
乱码:      0  0
章节数:    24  2
覆盖度:    1.2%
质量分:    60  95

综合建议: 新版质量高但仅覆盖前2章，需继续提取
新版亮点: 无乱码, 含条文说明(PENJELASAN)
```
