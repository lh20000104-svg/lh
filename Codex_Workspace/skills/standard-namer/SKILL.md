---
name: "standard-namer"
agent_created: true
description: "规范文件统一命名工具 - 从文件名提取标准编号/年份/名称，输出统一命名格式。支持 PDF 和 MD 文件。触发词：统一命名、规范重命名、标准化文件名、文件名整理、命名规则。"
---

# standard-namer — 规范文件统一命名

从混乱的原始文件名中精确提取规范编号、年份、标准名称，输出统一格式。

## 统一命名格式

```
{系列}{编号}-{年份}_{标准名称}.{扩展名}

示例:
GB50010-2010_混凝土结构设计规范.pdf
JGJ120-2012_建筑基坑支护技术规程.md
DB33_T1123-2016_装配整体式混凝土结构工程施工质量验收规范.pdf
```

## 核心能力

### 1. 智能解析

从各种混乱格式中提取：
- `GB50010-2010 GB50010-2010 混凝土结构设计规范(2015年版).pdf` → GB50010-2010
- `GB T 8478-2020   铝合金门窗.pdf` → GB/T8478-2020
- `《城市桥梁工程施工与质量验收规范》（CJJ2-2008）.pdf` → CJJ2-2008
- `DB33T1123-2016装配整体式...` → DB33/T1123-2016

### 2. 两种模式

| 模式 | 命令 | 作用 |
|------|------|------|
| **预览** | `--dry-run` | 只显示新旧对照，不实际改名 |
| **执行** | `--execute` | 实际重命名文件 |

### 3. 冲突保护

- 目标文件名已存在 → 加 `_dup{N}` 后缀
- 移动失败 → 跳过并报告

## 使用方法

```bash
# 预览模式（安全）
python scripts/standard_namer.py --dir "01_Archive/Technical_Standards" --dry-run

# 执行重命名
python scripts/standard_namer.py --dir "01_Archive/Technical_Standards" --execute

# 仅处理 PDF
python scripts/standard_namer.py --dir "01_Archive" --ext .pdf --execute

# 输出对照表
python scripts/standard_namer.py --dir "01_Archive" --dry-run --output report.csv
```

## 适用文件

- 01_Archive / Technical_Standards 下的原始 PDF
- 02_AI_KB / Technical_Standards 下的 MD 文件
- 00_Inbox / 临时区的 PDF
