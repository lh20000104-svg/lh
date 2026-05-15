---
name: standard-autopilot
description: "规范库全链路自动驾驶 — 深度分析→百度网盘下载→自动提取 三阶段管线。TRIGGER: 规范库分析、批量下载规范、自动补全规范库、规范库体检、自动入库。"
version: 1.0.0
allowed-tools: Bash, Read, Write
agent_created: true
---

# standard-autopilot — 规范库全链路自动驾驶

## 核心能力

三阶段自动化管线：

```
阶段1: 深度分析 (analyzer.py)
  扫描 01_Archive_PDF/ + 02_AI_KB/ → PyMuPDF 质量体检 → 生成 gap_report.json
  检测: 水印 / 拍照扫描件 / 低DPI / 页数残缺 / 文字乱码 / 加密

阶段2: 网盘匹配 (bdpan_indexer.py)
  递归索引百度网盘标准库 → standard-namer 解析编号 → 交叉匹配 → download_manifest.json

阶段3: 下载+提取 (pipeline_orchestrator.py)
  逐文件下载到 00_Inbox/ → 批量触发 batch_process.py → 自动入库
```

## 使用方法

```bash
# 完整三阶段运行
cd C:/AI_Workspace/01_System/Skills/standard-autopilot/scripts
python autopilot_cli.py --full

# 仅分析（不下载）
python autopilot_cli.py --analyze-only

# 分析 + 匹配（不下载）
python autopilot_cli.py --analyze --match

# 试运行（仅展示匹配结果）
python autopilot_cli.py --analyze --match --dry-run

# 从已有分析报告继续
python autopilot_cli.py --from-report gap_report.json --download
```

## 输出文件

| 文件 | 路径 | 说明 |
|------|------|------|
| gap_report.json | 03_Temp/autopilot/ | 深度分析报告 |
| bdpan_index.json | 03_Temp/autopilot/ | 网盘索引缓存 |
| download_manifest.json | 03_Temp/autopilot/ | 下载清单 |
| pipeline.log | 03_Temp/autopilot/ | 运行日志 |
| Excel 报告 | KB_ROOT/autopilot_reports/ | 人类可读报告 |

## 质量评级体系

| 评级 | 条件 | 处理策略 |
|------|------|---------|
| A — 优质 | 无任何质量问题 | 保持现状 |
| B — 可用 | 仅含水印/低DPI | 搜索网盘高质量版，有则替换 |
| C — 待替换 | 拍照件/文字脏 | 必须替换 |
| D — 不可用 | 页数残缺/加密 | 不入库，紧急替换 |

## 依赖

- `fitz` (PyMuPDF) — PDF 质量体检
- `bdpan` — 百度网盘 CLI
- `standard-namer` — 文件名解析
- `batch_process.py` — 文档提取管线
- `openpyxl` — Excel 输出
