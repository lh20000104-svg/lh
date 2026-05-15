---
name: "standard-ops"
agent_created: true
description: "规范库运营官 - 统筹索引/质检/结构化/生成全链路。20组件：8基础+3索引质检+2生成+3专家+4辅助。"
---

# 规范库运营官 (Standard-Ops) — v2.0

## 技能体系总表（2026-05-08）

### 基础运营 (Building Blocks)

| 技能 | 作用 |
|------|------|
| **file-detector** | PDF预检：矢量/扫描判定、公式检测 |
| **doc-extractor** | PDF→MD 提取引擎 |
| **standard-namer** | 统一命名格式 |
| **standard-scraper** | 规范搜索下载 |
| **standard-cleaner** | 以编号主键去重 |
| **standard-reconciler** | 对标分析 |
| **standard-updater** | 版本更新替换 |
| **knowledge_index** | 文件级FTS全文索引 |

### 索引与质检 (New: 5/7-5/8)

| 工具 | 作用 | 指标 |
|------|------|------|
| **chapter_index** | 章节级精确索引 | 1295文件/69790章节/48.6%覆盖 |
| **quality_scorer** | 四维质量评分A-D | 2663文件分级 |
| **restructure_standards** | 标题自动注入 | +112,392标题/580文件 |

### 方案生成 (New: 5/7-5/8)

| 组件 | 作用 |
|------|------|
| **section-generator** | RAG章节生成引擎 |
| **plan_template** | 9种数据驱动模板(基于170方案统计) |
| **rag_retrieve** | 检索→LLM上下文构建 |

### Expert 专家 (New: 5/7)

| 专家 | 角色 |
|------|------|
| **施工方案编制** | 三专家编排入口 |
| **施工方案编制专家** | 总工程师(v2深度规则) |
| **施工计算专家** | 结构计算书 |
| **规范审核专家** | 逐章规范符合性审查 |

## 标准工作流

### 入库链
```
PDF → file-detector → doc-extractor → restructure_standards → 
standard-namer → quality_scorer → chapter_index rebuild
```

### 生成链
```
需求 → 施工方案编制专家
  → plan_template匹配 → rag_retrieve → 逐章生成(按深度规则)
  → 施工计算专家(派发) → 规范审核专家(派发) → 组装DOCX
```

### 质量链
```
monthly: quality_scoder stats
per入库: chapter_index build --force
per生成: vs归档方案逐章对比
```
