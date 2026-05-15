---
name: "md-ingester"
description: "MD 快速入库 — 扫描 Inbox 中已有 YAML 头部的 MD 文件，按 GB50300 分类入库到 02_AI_KB。适用于 ChatGPT 手动提取后的一键归档。触发词：MD入库、md入库、markdown入库、归档MD。"
agent_created: true
---

# md-ingester — MD 文件快速入库

> 质量门槛：入库前按 [[MD入库质量门槛]] 四级判定（A/B/C/D），
> 扫描件/图集/多表格规范必须单独审核，D 级阻断入库。

## 与 doc-extractor 的区别

| 维度 | doc-extractor | md-ingester |
|------|-------------|-------------|
| 输入 | PDF/Word/PPT | 已有 YAML 头部的 .md |
| 处理 | 提取文字 + 分类 + 写 MD | 读 YAML → 质检 → 路由 |
| 适用 | 自动化管线 | ChatGPT 手动提取后归档 |

## 核心能力

| 能力 | 说明 |
|------|------|
| YAML 解析 | 从 MD 头部提取 Type / GB50300_Code / Standard_System |
| 路径生成 | 自动拼接 02_AI_KB 目标路径 |
| **质量判定** | 四级质检（A/B/C/D），详见入库质量门槛 |
| 去重检测 | 文件名 / Source 字段双重去重 |
| Dry-run | 仅显示入库计划，不执行 |

## 质量等级分流

| 等级 | 乱码率 | 章节完整度 | RAG 可用 | 入库路径 |
|------|--------|-----------|---------|---------|
| A | < 0.5% | 100% | ✅ 直接引用 | `02_AI_KB/{Type}/...` |
| B | 0.5~3% | ≥ 90% | ⚠️ 引用前复核 | `02_AI_KB/{Type}/...` |
| C | 3~15% | 60~90% | ❌ 禁止引用 | `02_AI_KB/_C_Grade_Temp/` |
| D | > 15% | < 60% | 🚫 不入库 | 留在 Inbox + 阻断日志 |

**高风险类型**（必须单独审核）：拍照扫描件、图集（GJBT/GJBS）、多表格规范、公式密集规范

详细判定规则见：`C:\WorkBuddy_Workspace\01_System\MD入库质量门槛.md`

## 工作流程

```
00_Inbox/*.md
    ↓
逐文件读取 YAML header + Quality_Grade 字段
    ↓
┌─ 有 Quality_Grade → 直接按等级路由
└─ 无 Quality_Grade → 提示「未检测，请先运行 doc-extractor」
    ↓
等级判定（A/B/C/D）+ 去重检查
    ↓
A → 02_AI_KB/{Type}/... + FTS5 索引
B → 02_AI_KB/{Type}/... + FTS5 + confidence:B 标签 + 待复核清单
C → 02_AI_KB/_C_Grade_Temp/ + not_for_rag:true + 替换清单
D → 留在 Inbox + _BLOCKED/ 日志 + 触发 autopilot 寻找替代源
```

## 目标路径规则

| Type | Standard_System | 路径模版 |
|------|----------------|---------|
| 技术规范 | CN_Standards | `Technical_Standards/CN_Standards/{Code}/` |
| 技术规范 | ID_Standards | `Technical_Standards/ID_Standards/{Code}/` |
| 技术规范 | US/EU | `Technical_Standards/{System}/{Code}/` |
| 施工方案 | — | `Construction_Method/{Code}/` |
| 施工组织设计 | — | `Construction_Organization/{Code}/` |
| 公司管理规定 | — | `Company_Regulations/{Code}/` |
| 计算书 | — | `Calculation_Sheets/{Code}/` |
| 其他 | — | `{Type}/{Code}/` |

## 使用方法

```bash
# 预览模式（安全）
python scripts/md_ingester.py --dry-run

# 执行入库（含质量门槛检测）
python scripts/md_ingester.py

# 指定 Inbox 目录
python scripts/md_ingester.py --inbox "C:\Custom_Inbox"

# 仅检测质量，不入库
python scripts/md_ingester.py --quality-check-only
```

## 依赖

- Python 3.10+
- PyYAML（解析 YAML front matter）

```bash
pip install pyyaml
```

## 输出

- A/B 级文件移至 `02_AI_KB/` 对应路径，FTS5 索引
- C 级文件移至 `02_AI_KB/_C_Grade_Temp/`，不建立索引
- D 级文件留在 Inbox 根目录，生成 `_BLOCKED/{文件名}_blocked_{原因}.md` 摘要
- 终端输出逐条入库日志（含等级判定）
