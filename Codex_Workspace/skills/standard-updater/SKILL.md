---
name: "standard-updater"
agent_created: true
description: "规范版本更新管理器 - 根据reconciler对标结果，批量下载新版规范、标记旧版废止、替换知识库条目。触发词：更新规范、版本更新、替换旧版、规范升级、废止旧版。"
---

# standard-updater — 规范版本更新管理器

根据 reconciler 对标结果中的「待更新」清单，自动化整套版本替换流程。

## 三步流程

```
reconciler Excel「待更新」标签页
        │
    ┌───▼──────────────────────────────────┐
    │  Step 1: scraper 下载新版 PDF        │
    │  对每部待更新规范搜索最新文字版      │
    │  → 落入 00_Inbox                     │
    ├──────────────────────────────────────┤
    │  Step 2: doc-extractor 提取新版      │
    │  新 PDF → MD + YAML 标签             │
    │  YAML 自动标注: Status: 现行         │
    ├──────────────────────────────────────┤
    │  Step 3: 标记旧版废止               │
    │  旧 MD YAML 追加:                    │
    │    Status: 已废止                    │
    │    Replaced_By: GB50010-2010         │
    │  旧 PDF 移至 Archive/_obsolete/      │
    └──────────────────────────────────────┘
        │
        ▼
  更新 FTS5 索引（搜索时自动排除废止版）
```

## 使用方法

```bash
# 基于 reconciler Excel 报告批量更新
python scripts/update_standards.py \
  --reconciler-report "规范库缺漏与更新明细表.xlsx" \
  --execute

# 预览模式（只显示更新计划，不执行）
python scripts/update_standards.py \
  --reconciler-report "规范库缺漏与更新明细表.xlsx" \
  --dry-run

# 单部规范更新
python scripts/update_standards.py \
  --code "GB50010-2010" \
  --execute
```

## YAML 标记规范

新版 MD：
```yaml
Status: 现行
Standard_Type: 国标
GB50300_Code: 02_Structure
```

旧版 MD（自动标记）：
```yaml
Status: 已废止
Replaced_By: GB50010-2010(2015版)
Deprecated_Date: 2026-04-30
```

## 注意事项

- 执行前自动备份旧版文件
- 默认只标记不删除旧版
- 支持回滚（从 _obsolete 恢复）
