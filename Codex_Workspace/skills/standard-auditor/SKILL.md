---
name: "standard-auditor"
agent_created: true
description: "⚠️ 已废弃 - 规范审计员。扫描PDF检测扫描件、提取编号、生成体检报告。功能已被 file-detector + standard-namer + standard-reconciler 替代。"
status: "deprecated"
deprecated_date: "2026-04-30"
---

# standard-auditor — ⚠️ 已废弃

**此技能于 2026-04-30 废弃，不再维护。**

## 功能替代对照

| 原功能 | 替代方案 |
|--------|----------|
| 扫描件/矢量版检测 | **file-detector**（更精准：4页采样 + 公式检测） |
| 规范编号提取 | **doc-extractor** YAML 标签 + **standard-namer** 统一命名 |
| 对标分析 | **standard-reconciler** 直接模式 (`-k`) |
| 体检报告 CSV | **standard-reconciler** 直接输出 Excel 三标签页 |

## 保留原因

脚本代码保留在 `scripts/` 目录，供参考或独立使用。不再作为流水线环节。
