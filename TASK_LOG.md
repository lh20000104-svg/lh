# TASK_LOG.md

## 2026-05-16 账号切换保护

### 已完成

- 已创建备份目录：`C:\AI_System_Backup\Codex_Backup`。
- 已执行 Codex 本地历史备份：`%USERPROFILE%\.codex` -> `C:\AI_System_Backup\Codex_Backup\.codex`。
- `xcopy` 结果：8956 个文件已复制。
- 已读取 `C:\AI_System` 根目录结构、现有 README、WorkBuddy runbook、WorkBuddy memory、Codex AGENTS、WorkBuddy rules、Pilot_01 关键报告、md-ingester dry-run 报告、MinerU 图片 SOP 报告。
- 已建立根目录 7 个上下文恢复文件。

### 本次限制执行情况

- 未删除文件。
- 未移动文件。
- 未重命名文件。
- 未覆盖原始资料。
- 未执行 `git add .`。
- 只新增或更新根目录 7 个 Markdown 文件。

## 2026-05-14 至 2026-05-15 已完成主线

### AI_System 迁移与边界

- 建立 `C:\AI_System` 统一根目录。
- 确立 `Knowledge_Base` 为唯一正式知识库。
- 确立 `Codex_Workspace`、`WorkBuddy_Workspace`、`Shared_Tools` 的职责边界。
- 确立 copy-only 迁移规则和冲突后缀规则。
- 确立 Git 只跟踪轻量资产，大型知识库资料不直接进 Git。

### WorkBuddy 运行规则

- 固化 `WorkBuddy_Runbook.md`。
- 明确 WorkBuddy 只运行稳定流程，不在运行现场修脚本。
- 明确异常暂停规则、Current_State_Report 模板、执行报告模板、最小合规检查清单。

### MinerU Pilot_01

- Pilot_01 目标：25 个规范 PDF。
- 已完成：20 个 MinerU Markdown 成功产出。
- 已记录：成功、失败、未处理状态写入 progress/failed_tasks/report。
- 已修复：17 个缺失 YAML 的 Markdown 已补齐 YAML。
- 已验证：20/20 YAML 完整、source_pdf 可追溯、standard_id 无重复。
- 已执行：postprocess dry-run 与 md-ingester dry-run。
- 结论：20 个成功 Markdown 可正式 md-ingester 入库，但需要用户确认。

### 图片保存 SOP

- 发现旧版图片保存路径过长和引用未改写问题。
- 修复 `extract_single.py` 图片保存逻辑。
- 多样本 dry-run 验证通过：GB、JGJ、CECS 样本。
- 固化图片资产路径和 postprocess 图片检查项。

### 页面超限 PDF 拆分

- 对 4 个超过 MinerU 200 页限制的 PDF 执行拆分。
- 产出 8 个 part，全部不超过 180 页。
- 未调用 MinerU，未移动/删除/覆盖原始 PDF，未更新 Index。

## 待处理任务

| 优先级 | 任务 | 当前建议负责人 | 前置条件 |
|---|---|---|---|
| P0 | 用户确认是否执行 Pilot_01 20 个 Markdown 正式 md-ingester 入库 | 用户 / WorkBuddy | 已通过 dry-run |
| P1 | Pilot_01 正式文件图片回填，约 274 个图片引用 | Codex 修复/WorkBuddy 执行 | 先确认回填策略和 dry-run |
| P1 | 页面超限拆分 part 的 MinerU 提取 | WorkBuddy | 按单 PDF 子进程 SOP 执行 |
| P2 | GB50666 解析失败重试或替代策略 | Codex 判断后 WorkBuddy 执行 | 先确认失败原因和重试方案 |
| P2 | 临时脚本治理和废弃登记 | Codex | 不直接删除，先清单和归档 |
| P2 | 正式 Index / manifest 更新流程固化 | Codex | 必须基于入库 dry-run 和用户确认 |

## 下次继续时先做

1. 读 `CODEX_START_HERE.md`。
2. 读 `SOP_INDEX.md` 判断流程。
3. 读 `TASK_LOG.md` 的待处理任务。
4. 检查 `git -C C:\AI_System status --short`，不要误碰用户已有改动。
5. 根据用户选择执行下一步。