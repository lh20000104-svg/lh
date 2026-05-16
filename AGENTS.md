# AGENTS.md

本文件是 `C:\AI_System` 根目录级协作规则。账号切换、新会话或新 Codex 实例进入本项目时，先读本文件，再读 `CODEX_START_HERE.md`。

## 角色边界

- `C:\AI_System\Knowledge_Base\` 是唯一正式知识库。默认把它当作受保护资料库。
- `C:\AI_System\Codex_Workspace\` 是 Codex 工作区，负责技能、脚本、工具、测试、维护、知识库检查、流程固化和结构性修复。
- `C:\AI_System\WorkBuddy_Workspace\` 是 WorkBuddy 工作区，负责已验证流程的本地执行、MinerU 调用、提取日志、输出和临时工作文件。
- `C:\AI_System\Shared_Tools\` 只放用户确认可被 Codex 与 WorkBuddy 共用的稳定工具、规则、文档和 manifest。
- `.workbuddy\memory\` 保存 WorkBuddy 长期记忆与日记，恢复上下文时必须读取。

## 根目录恢复文件

本次建立的恢复层只包括以下 7 个根目录文件：

- `AGENTS.md`: 协作规则与边界。
- `CODEX_START_HERE.md`: 新账号或新会话启动顺序。
- `MEMORY.md`: 跨会话长期记忆摘要。
- `PROJECT_CONTEXT.md`: 项目背景、目录结构、当前状态。
- `TASK_LOG.md`: 已完成与待处理任务日志。
- `DECISIONS.md`: 重要决策记录。
- `SOP_INDEX.md`: 已固化流程索引。

## 默认工作规则

- 不删除文件。
- 不移动文件。
- 不重命名文件。
- 不覆盖原始资料。
- 不执行 `git add .`。
- 不把 `WorkBuddy_Workspace` 或 `Codex_Workspace` 当作新的正式知识库。
- 不在未确认前更新正式 Index、正式 manifest 或正式向量库。
- 不打印任何 Token、密钥、认证文件明文。
- 修改知识库前，优先在 `Codex_Workspace\outputs\kb_review\` 产出审查报告，除非用户明确要求直接修改。

## Knowledge_Base 保护规则

- `Knowledge_Base/00_Inbox` 是唯一新文件入口。
- 以下旧入口已废弃，不用于新文件入口，但其中历史资产受保护：
  - `Knowledge_Base/01_Raw_Files/00_Inbox`
  - `Knowledge_Base/02_Extracted_MD/00_Inbox`
  - `Knowledge_Base/03_Structured_JSON/00_Inbox`
- 不直接覆盖 `Knowledge_Base` 内已有文件。目标名冲突时使用 `__from_WorkBuddy`、`__from_AI`、`__from_Codex`、`__v2`、`__v3` 等后缀。
- `Knowledge_Base/99_Archive/Trash_Candidates/` 是隔离区，不是删除许可。删除必须再次获得用户确认。
- MinerU/WorkBuddy 产生的 `images`、`figures`、`tables`、`equations`、`assets`、`page_images`、`layout_images`、`formula_images` 等目录是知识库资产，不视为污染，不得随意移动或删除。

## WorkBuddy 与 Codex 分工

WorkBuddy 只运行已固化、已验证、可断点恢复的流程：环境自检、单 PDF 独立子进程、MinerU 提取、Markdown/报告生成、progress/failed_tasks 落盘、postprocess dry-run。

Codex 负责结构性修复：脚本修复、执行器重构、清单解析、路径/命名/去重规则、报告状态修复、技能更新、SOP 固化、临时脚本治理。

GPT 负责策略判断：根据报告判断是否继续、重试、交给 Codex 或等待用户。

## 本文件维护规则

新账号恢复时可以更新本文件，但只能追加或修正与协作规则有关的信息。不要把执行日志、详细报告全文或临时清单塞入本文件。