# DECISIONS.md

## D-2026-05-14-01: `C:\AI_System` 为统一根目录

决定：使用 `C:\AI_System` 作为统一 AI 工作根目录。

理由：集中管理 Knowledge_Base、Codex_Workspace、WorkBuddy_Workspace、Shared_Tools，避免旧工作区分散和重复。

影响：后续上下文恢复、规则、SOP、报告路径均以 `C:\AI_System` 为根。

## D-2026-05-14-02: `Knowledge_Base` 是唯一正式知识库

决定：`C:\AI_System\Knowledge_Base\` 是唯一正式知识库。

理由：避免 Codex 和 WorkBuddy 各自复制知识库导致状态分裂。

影响：`Codex_Workspace` 和 `WorkBuddy_Workspace` 不得创建官方知识库副本。

## D-2026-05-14-03: 新文件入口统一为 `Knowledge_Base\00_Inbox`

决定：`Knowledge_Base/00_Inbox` 是唯一新文件入口。

理由：旧 Inbox 路径包含历史迁移资产，继续混用会污染流程。

影响：旧 Inbox 不用于新文件入口，但其历史资产受保护。

## D-2026-05-14-04: 迁移采用 copy-only 和冲突后缀

决定：迁移时只复制，不删除、不移动旧来源；目标冲突时加来源或版本后缀。

理由：保护原始资料，避免不可逆损失。

影响：任何整理、去重、清理都必须先 dry-run 和用户确认。

## D-2026-05-15-01: WorkBuddy 只执行稳定流程

决定：WorkBuddy 不在运行现场修脚本或重构逻辑。

理由：批量执行需要稳定、可恢复、可审计。现场修脚本会造成状态不可解释。

影响：清单解析、路径规则、进度/报告异常、脚本修改交给 Codex。

## D-2026-05-15-02: MinerU 批量提取采用单 PDF 独立子进程

决定：不得用一个 Python 进程连续处理大量 PDF；一个 PDF 一个子进程。

理由：MinerU SDK / 网络错误可能导致进程退出，独立子进程可隔离失败。

影响：批量提取必须支持 progress/failed_tasks 断点恢复和每文件最多 2 次重试。

## D-2026-05-15-03: 已存在且非空 Markdown 不覆盖

决定：目标 Markdown 已存在且非空时跳过，标记 `skipped_existing`。

理由：防止重复提取或失败重试覆盖已有成果。

影响：重跑前必须检查目标文件状态。

## D-2026-05-15-04: 正式 Index 更新必须延后到 dry-run 和用户确认后

决定：MinerU 提取、postprocess dry-run、md-ingester dry-run 均不得直接更新正式 Index。

理由：正式索引是知识库消费入口，必须保证 YAML、source_pdf、重复 ID、图片引用、乱码等检查通过。

影响：Pilot_01 的 20 个成功 Markdown 虽然 dry-run 可入库，但正式入库仍需用户确认。

## D-2026-05-15-05: 图片资产是知识库资产，不是污染

决定：MinerU / WorkBuddy 产生的图片、表格、公式、页面图等资产目录应保留。

理由：这些资产可能被 Markdown/JSON 引用，是抽取结果的一部分。

影响：不得把这些资产随意移动到 Trash_Candidates，不得删除；若未来迁移到 `05_Assets`，必须同步更新引用路径。

## D-2026-05-15-06: `img_refs_only` 不判定为脚本失败

决定：Markdown 有图片引用但 MinerU 未返回 image payload 时，标记 `img_refs_only`，不判定为保存失败。

理由：这是 MinerU 返回内容状态，不等同于本地图片保存逻辑错误。

影响：postprocess 中作为需复核或重提取项，不阻塞文本入库。

## D-2026-05-16-01: 账号切换前先建立上下文恢复层

决定：先备份 `%USERPROFILE%\.codex`，再在 `C:\AI_System` 根目录建立 7 个恢复 Markdown 文件。

理由：即使旧对话记录不可见，新账号或新会话仍可通过文件恢复项目背景、边界、SOP、决策和待办。

影响：新账号进入后先读 `CODEX_START_HERE.md`，不要凭聊天记忆直接操作。