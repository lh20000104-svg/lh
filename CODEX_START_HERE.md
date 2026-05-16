# CODEX_START_HERE.md

这是账号切换、新 Codex Desktop、新会话恢复 `C:\AI_System` 上下文的第一入口。

## 快速恢复顺序

1. 先读根目录 7 个恢复文件：
   - `AGENTS.md`
   - `CODEX_START_HERE.md`
   - `MEMORY.md`
   - `PROJECT_CONTEXT.md`
   - `TASK_LOG.md`
   - `DECISIONS.md`
   - `SOP_INDEX.md`
2. 再读核心项目文档：
   - `README.md`
   - `WorkBuddy_Runbook.md`
   - `.workbuddy\memory\MEMORY.md`
   - `.workbuddy\memory\2026-05-15.md`
   - `Codex_Workspace\AGENTS.md`
   - `WorkBuddy_Workspace\WORKBUDDY_RULES.md`
3. 需要判断 MinerU / md-ingester 当前状态时，再读：
   - `Knowledge_Base\Pilot_01_MinerU_Report.md`
   - `Knowledge_Base\Pilot_01_MD_Ingester_Dry_Run_Report.md`
   - `Knowledge_Base\MinerU_Image_Save_SOP_Update_Report.md`
   - `Knowledge_Base\PDF_Split_Execution_Report.md`
4. 任何继续执行前，先跑只读检查：目录存在、任务清单数量、progress/failed_tasks、目标 Markdown 是否已存在且非空、旧报告是否过期。
5. 若不确定，先生成或更新报告，不直接改正式知识库。

## 项目一句话

`C:\AI_System` 是统一 AI 工作根目录：把 Knowledge_Base、Codex_Workspace、WorkBuddy_Workspace、Shared_Tools 和 WorkBuddy 记忆集中管理，用于土建工程规范库、施工方案、文档提取、MinerU 提取、md-ingester 入库和技能体系维护。

## 当前重点状态

- Codex 本地历史已备份到 `C:\AI_System_Backup\Codex_Backup\.codex`。
- 根目录恢复机制已建立在本 7 个 Markdown 文件中。
- `Knowledge_Base` 是唯一正式知识库。
- Pilot_01 已完成 25 个目标中的 20 个 MinerU Markdown 成功产出。
- Pilot_01 的 20 个成功 Markdown 已完成 YAML 修复，并通过 md-ingester dry-run，结论是 20/20 可正式入库。
- md-ingester dry-run 仍未写正式 Index、未更新 manifest。
- 图片引用问题已被判定为 non-blocking，但 Pilot_01 正式图片回填仍是遗留事项。
- 页面超限 PDF 已拆分，拆分文件位于 `Knowledge_Base\01_Raw_Files\Split_For_MinerU\Pilot_01\`。

## 新会话第一组命令建议

只读检查：

```powershell
Get-ChildItem -LiteralPath 'C:\AI_System' -Force
Get-Content -LiteralPath 'C:\AI_System\AGENTS.md' -Encoding UTF8
Get-Content -LiteralPath 'C:\AI_System\PROJECT_CONTEXT.md' -Encoding UTF8
git -C 'C:\AI_System' status --short
```

不要直接运行批量提取、入库、清理或 git staging。先根据本文件和 `SOP_INDEX.md` 判断该交给 WorkBuddy 还是 Codex。

## 恢复后常见任务路由

- 要继续稳定批量 MinerU 或 md-ingester：交给 WorkBuddy，但必须按 SOP 执行。
- 要修脚本、修报告、修路径、修图片保存逻辑、固化技能：交给 Codex。
- 要判断下一步是否继续、重试、暂停：GPT 根据 Current_State_Report 或执行报告给策略建议。
- 要清理、移动、删除、重命名资料：必须先产出清单和 dry-run 报告，等待用户确认。

## 绝对不要做

- 不要切账号后凭记忆直接操作。
- 不要把旧报告当作当前真实状态唯一依据。
- 不要覆盖已有 Markdown 或原始 PDF。
- 不要更新正式 Index，除非用户明确要求且 dry-run 已通过。
- 不要执行 `git add .`。