---
name: standard-qc
description: >-
  规范质控工具 — 调用 DeepSeek + GLM 双大模型交叉验证知识库 MD 文件的准确性。
  按章节拆分规范，分别询问两个模型该章节应包含的内容，再对比本地 OCR 提取结果，
  生成 Markdown + Excel 纠错报告。
  触发词：规范质控、质量检查、交叉验证、核对规范、AI校验、QC规范、纠错报告、
  规范质检、规范校对、规范核查
agent_created: true
---

# 规范质控 (Standard-QC)

## 概述

对 `02_AI_KB` 中的 MD 规范文件进行双模型交叉验证，发现 OCR 错误、内容缺失、公式问题。

## 工作流程

1. **扫描文件** — 默认扫描所有 MD，可指定单文件
2. **章节检测** — 从目录页解析章节列表和页码范围
3. **双路质控** — 每章两轮 API 调用：
   - 知识回忆：模型凭自身知识回答"该章应该有什么"
   - 内容校验：传入本地 MD 让模型纠错
4. **交叉对比** — 两个模型的共识 vs 本地 MD → 找差异
5. **生成报告** — Markdown + Excel 纠错报告

## 使用方式

```bash
# 运行所有规范文件
python scripts/qc_runner.py

# 只运行单个文件
python scripts/qc_runner.py -f "GB50017-2017"

# 只运行特定模型
python scripts/qc_runner.py -m deepseek    # 只用 DeepSeek
python scripts/qc_runner.py -m glm         # 只用 GLM
python scripts/qc_runner.py -m both        # 双模型 (默认)

# 只运行特定章节
python scripts/qc_runner.py -f "GB50017-2017" --chapters "1,2,3,6"
```

## 输出

- `C:/AI_Workspace/03_Temp/qc_reports/` — 报告目录
- `{日期}_{规范编号}_质控报告.md` — 人类可读的纠错报告
- `{日期}_{规范编号}_质控详情.xlsx` — 结构化数据（逐条问题）

## API 配置

DeepSeek 和 GLM API key 优先从 `C:\Users\duzhenhua\.codex\models.json` 读取，并兼容旧的 `.workbuddy\models.json`。

## 依赖

- Python 3.13+ with `requests`, `openpyxl`
- 网络连接（调用外部 API）
