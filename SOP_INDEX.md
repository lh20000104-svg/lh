# SOP_INDEX.md

本文件是 `C:\AI_System` 已固化流程索引。新会话先通过本文件判断该读哪个 SOP、谁负责、哪些动作禁止。

## SOP-01: 新会话 / 新账号恢复

来源文件：

- `CODEX_START_HERE.md`
- `AGENTS.md`
- `MEMORY.md`
- `PROJECT_CONTEXT.md`
- `TASK_LOG.md`
- `DECISIONS.md`

流程：

1. 读取根目录 7 个恢复文件。
2. 读取 `README.md`、`WorkBuddy_Runbook.md`、`.workbuddy\memory\MEMORY.md`。
3. 检查 `git status --short`。
4. 根据任务类型决定 WorkBuddy / Codex / GPT 分工。
5. 未确认前不执行批量写入、入库、清理或 git staging。

## SOP-02: WorkBuddy 批量任务标准流程

来源文件：

- `WorkBuddy_Runbook.md`
- `WorkBuddy_Workspace\WORKBUDDY_RULES.md`
- `.workbuddy\memory\MEMORY.md`

流程：

1. 环境自检。
2. 小批量试点 3-5 个。
3. 阶段报告。
4. 扩大到 10-25 个。
5. 只生成报告，不入库。
6. postprocess dry-run。
7. 抽查 3-5 个。
8. 用户确认后入库。

禁止：边跑边修脚本、覆盖旧 Markdown、打印 Token、更新正式 Index、把旧报告当作当前唯一状态。

## SOP-03: MinerU 批量提取

来源文件：

- `WorkBuddy_Runbook.md`
- `.workbuddy\memory\MEMORY.md`
- `Knowledge_Base\Pilot_01_MinerU_Report.md`

核心规则：

- 固定 WorkBuddy managed Python。
- 一个 PDF 一个独立子进程。
- 每文件最多重试 2 次。
- 成功写 `progress.json`。
- 失败写 `failed_tasks.jsonl`。
- 目标 MD 已存在且非空时跳过。
- 输出文件名带 `_MinerU`。
- 不移动/删除原始 PDF。
- 不移动/删除旧 Markdown。
- 不更新正式 Index。

暂停条件：SSL timeout、connection reset、remote host reset、Python process exited、连续失败超过 2、空输出、目录异常、路径过长、清单数量不对、进度文件异常、报告异常、旧报告误读、脚本逻辑不确定。

## SOP-04: Current_State_Report 暂停机制

来源文件：

- `WorkBuddy_Runbook.md`

触发后必须：

1. 停止外部 API 调用。
2. 不继续新建多个临时脚本。
3. 不删除、移动、覆盖文件。
4. 不更新正式 Index。
5. 生成 `Current_State_Report.md`。
6. 等待用户、GPT 或 Codex 判断下一步。

## SOP-05: Postprocess Dry-Run

来源文件：

- `Knowledge_Base\Pilot_01_Postprocess_Dry_Run_Report.md`
- `Knowledge_Base\Pilot_01_Postprocess_Dry_Run_Report_After_YAML_Fix.md`
- `Knowledge_Base\MinerU_Image_Save_SOP_Update_Report.md`

检查项：

- YAML 完整性。
- source_pdf 可追溯。
- standard_id 是否重复。
- 乱码、正文截断、表格、公式。
- 图片 refs count、relative refs、missing refs、img_refs_only、actual files count。

结论写报告，不直接入库。

## SOP-06: md-ingester Dry-Run 与正式入库

来源文件：

- `Knowledge_Base\Pilot_01_MD_Ingester_Dry_Run_Report.md`

Pilot_01 当前 dry-run 结论：

- 20 个 Markdown 均可正式入库。
- YAML 解析 20/20。
- source_pdf 可追溯 20/20。
- standard_id 重复 0。
- blocking 风险 0。
- non-blocking warning 274 个图片引用无效。
- 未写正式 Index，未更新 manifest。

正式入库前置条件：用户明确确认入库范围和目标 Index / manifest 写入策略。

## SOP-07: MinerU 图片保存与回填

来源文件：

- `Knowledge_Base\MinerU_Image_Save_SOP_Update_Report.md`
- `Knowledge_Base\Image_Save_Logic_Fix_Report.md`
- `Knowledge_Base\Pilot_01_Image_Save_Dry_Run_Verification_Report.md`
- `Knowledge_Base\Pilot_01_Image_Save_Dry_Run_Verification_Report_Round2.md`

固化规则：

- 图片资产目录：`Knowledge_Base\02_Extracted_MD\_assets\<batch_name>\<standard_id>\`。
- standard_id 从 Markdown 文件名 `_MinerU` 前缀推导。
- 图片名 sanitize + hash 截断。
- Markdown 图片引用改写为相对路径。
- 写入后验证文件存在且字节数大于 0。
- `img_refs_only` 标记为需复核，不作为保存失败。

## SOP-08: 页面超限 PDF 拆分

来源文件：

- `Knowledge_Base\PDF_Split_Plan.md`
- `Knowledge_Base\PDF_Split_Execution_Report.md`

当前结果：

- JGJ3、GB50243、GB50086、GB50077 已拆分。
- 输出：`Knowledge_Base\01_Raw_Files\Split_For_MinerU\Pilot_01\`。
- 8 个 part 均不超过 180 页。
- 拆分未调用 MinerU，未移动/删除/覆盖原始 PDF，未更新 Index。

## SOP-09: 临时脚本治理

来源文件：

- `WorkBuddy_Runbook.md`
- `Knowledge_Base\Pilot_01_Current_State_Report.md`

规则：

- 不无限创建临时脚本版本。
- 新脚本必须说明用途和是否主入口。
- 废弃脚本不得直接删除。
- 废弃脚本应移动或登记到 `Knowledge_Base\99_Archive\Scripts_Deprecated_Review\`。
- 最终只保留一个主执行入口。
- 脚本治理、重构、合并由 Codex 负责。

## SOP-10: 清理、移动、删除、重命名

来源文件：

- `AGENTS.md`
- `Codex_Workspace\AGENTS.md`
- `WorkBuddy_Workspace\WORKBUDDY_RULES.md`

规则：

- 先生成候选清单和 dry-run 报告。
- 检查 Markdown/JSON 引用路径。
- 需要更新引用时必须同批处理。
- 等用户明确确认后再执行。
- `Trash_Candidates` 只是隔离区，不是删除许可。

## SOP-11: Git 操作

规则：

- 不执行 `git add .`。
- 不用 Git 操作覆盖用户未提交改动。
- 每次工作前后用 `git -C C:\AI_System status --short` 检查。
- 大型资料和密钥不进 Git。
- 提交前只 stage 明确范围内的文件。