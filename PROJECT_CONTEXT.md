# PROJECT_CONTEXT.md

## 项目背景

`C:\AI_System` 是统一 AI 工作系统，用于维护土建工程知识库、规范库、施工方案生成体系、文档提取流程、MinerU 提取流水线、md-ingester 入库流程、WorkBuddy 自动执行流程和 Codex 技能体系。

本项目的核心目标不是单次抽取，而是建立可恢复、可审计、可分工的本地 AI 工程系统：资料进入 `Knowledge_Base`，稳定执行交给 WorkBuddy，结构性修复和流程固化交给 Codex，重要判断由 GPT 辅助。

## 当前目录结构

根目录：

- `.git\`: Git 仓库元数据。
- `.workbuddy\`: WorkBuddy 本地记忆与运行上下文。
- `Codex_Workspace\`: Codex 工作区，保存技能、脚本、工具、测试、输出、临时文件。
- `Knowledge_Base\`: 唯一正式知识库。
- `Shared_Tools\`: 双方确认可复用的稳定工具、规则、文档、manifest。
- `WorkBuddy_Workspace\`: WorkBuddy 工作区，保存工作流、技能、脚本、工具、日志、输出、临时文件。
- `README.md`: 统一工作区说明。
- `WorkBuddy_Runbook.md`: WorkBuddy 标准运行规则与异常处理机制。

`Knowledge_Base` 关键子目录：

- `00_Inbox\`: 唯一新文件入口。
- `01_Raw_Files\`: 原始资料区，含 `Split_For_MinerU\Pilot_01\`。
- `02_Extracted_MD\`: 抽取 Markdown 与相关资产。
- `03_Structured_JSON\`: 结构化 JSON。
- `04_Index\`: 索引、manifest、迁移和审查报告。
- `99_Archive\`: 归档、重复备份、结构瘦身审查、脚本废弃审查、隔离候选。

`Codex_Workspace` 关键子目录：

- `skills\`: Codex 技能体系，包括规范库、文档提取、md-ingester、MinerU、施工方案等技能。
- `scripts\`: 可复用自动化和维护脚本。
- `tests\`: 回归测试与验证测试。
- `outputs\`: 产出报告，含 `kb_review\`。
- `temp\`: 临时工作区。

`WorkBuddy_Workspace` 关键子目录：

- `skills\`: WorkBuddy 技能副本。
- `scripts\`: WorkBuddy 执行脚本。
- `workflows\`: 工作流。
- `extraction_logs\`: MinerU 和提取日志。
- `outputs\`: 输出文件。
- `temp\`: 临时工作区。

## 当前工作背景

### AI_System

已经完成统一根目录迁移，形成 Knowledge_Base、Codex_Workspace、WorkBuddy_Workspace、Shared_Tools 四块边界。迁移采用 copy-only，不删除旧来源，不覆盖冲突文件。

### Knowledge_Base

当前是唯一正式知识库。新文件只进 `00_Inbox`。历史迁移产生的旧 Inbox 和提取资产受保护，不直接移动、删除、重命名或覆盖。

### WorkBuddy

WorkBuddy 负责执行稳定流程，不负责运行现场修脚本。批量任务必须先环境自检，再小批量试点、阶段报告、扩大批量、报告、不入库、postprocess dry-run、抽查、用户确认后入库。

### Codex

Codex 负责修复和固化系统能力：脚本修复、执行器重构、路径和命名规则、报告一致性、技能更新、SOP 固化、审查报告。默认不直接修改正式 Knowledge_Base 文件。

### MinerU

MinerU 用于规范 PDF 转 Markdown。当前稳定原则是单 PDF 独立子进程、最多重试 2 次、立即写进度、失败写 failed_tasks、跳过已有非空 Markdown、不更新正式 Index。

### md-ingester

md-ingester 用于将带完整 YAML 的 Markdown 入库。Pilot_01 的 20 个成功 Markdown 已通过 dry-run，结论为可正式入库，但正式入库需要用户确认。

## 当前已知状态

- Codex 本地历史已备份到 `C:\AI_System_Backup\Codex_Backup\.codex`。
- 根目录上下文恢复机制已建立。
- `WorkBuddy_Runbook.md` 是 WorkBuddy 执行约束源。
- `.workbuddy\memory\MEMORY.md` 已记录 MinerU 环境和图片保存 SOP。
- Pilot_01: 20/25 MinerU 成功，20/20 YAML 完整，20/20 md-ingester dry-run 可入库。
- Pilot_01: 4 个页面超限文件已拆分为 8 个 part。
- Pilot_01: 1 个 GB50666 仍需后续处理。

## 当前限制

- 本恢复机制只总结上下文，不执行正式入库。
- 不更新正式 Index。
- 不移动、删除、重命名、覆盖任何资料。
- 不执行 `git add .`。