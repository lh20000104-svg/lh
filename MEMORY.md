# MEMORY.md

本文件保存 `C:\AI_System` 的跨账号、跨会话长期记忆摘要。更细的 WorkBuddy 记忆在 `.workbuddy\memory\MEMORY.md` 与日期日志中。

## 2026-05-14 至 2026-05-15 已确定事实

### 统一根目录

- `C:\AI_System` 是统一 AI 工作根目录。
- 迁移原则是 copy-only：旧 `C:\AI_Workspace` 与旧 `C:\WorkBuddy_Workspace` 原始内容不删除、不移动。
- 同名冲突使用来源后缀保留，例如 `__from_WorkBuddy`、`__from_AI`。
- Git 只跟踪轻量资产：技能、脚本、模板、规则、README、项目文档等。
- 大型知识库 payload、PDF、图纸、规范、合同、BOQ、抽取 Markdown/JSON、归档、缓存、日志、密钥不应直接进 Git。

### MinerU 环境

- WorkBuddy 固定使用 Python：`C:\Users\duzhenhua\.workbuddy\binaries\python\versions\3.13.12\python.exe`。
- MinerU SDK 为 `mineru-open-sdk v0.2.5`，位于 WorkBuddy managed Python 的 site-packages。
- 不寻找 venv，不使用系统 Python，不重新安装 mineru-open-sdk。
- 检查 `MINERU_TOKEN` 时只判断是否 detected，不打印明文。

### MinerU 批量提取 SOP

- 一个 PDF 一个独立子进程。
- 每个文件最多重试 2 次。
- 单个失败不中断批次，除非触发暂停规则。
- 成功立即写 `progress.json`。
- 失败立即写 `failed_tasks.jsonl`。
- 目标 MD 已存在且非空时跳过。
- 不覆盖旧 Markdown。
- 输出文件名带 `_MinerU` 后缀。
- 不移动、删除原始 PDF。
- 不移动、删除旧 Markdown。
- 不更新正式 Index。
- 完成后生成报告。

### Pilot_01 当前状态

- Pilot_01 目标共 25 个规范 PDF。
- 截至 2026-05-15 16:46，成功产出 20 个 MinerU Markdown。
- 页面超限 4 个：JGJ3、GB50243、GB50086、GB50077。
- 解析失败 1 个：GB50666。
- 20 个成功文件后续已完成 YAML 修复，字段完整，`source_pdf` 可追溯。
- md-ingester dry-run 结论：20/20 可正式入库，未写正式 Index，未更新 manifest。
- non-blocking warning：274 个图片引用无效，不影响文本入库。

### 图片保存 SOP

- 旧问题：图片路径过长，图片未落盘，Markdown 图片引用未改写。
- 已修复脚本位置：`Knowledge_Base\99_Archive\Scripts_Deprecated_Review\Pilot_01_MinerU\extract_single.py`。
- 固化图片目录：`Knowledge_Base\02_Extracted_MD\_assets\<batch_name>\<standard_id>\`。
- Markdown 图片引用必须改写为从 Markdown 文件出发的相对路径。
- 新增 postprocess 图片检查项：refs count、relative refs、missing refs、img_refs_only、actual files count。
- `img_refs_only` 不等于脚本保存失败，应标记为需复核或重新提取。

### 页面超限拆分

- 4 个超过 MinerU 200 页限制的 PDF 已拆分。
- 输出目录：`Knowledge_Base\01_Raw_Files\Split_For_MinerU\Pilot_01\`。
- 共 8 个 part，均不超过 180 页。
- 拆分过程未调用 MinerU，未移动/删除/覆盖原始 PDF，未更新 Index。

## 当前遗留事项

- Pilot_01 20 个成功 Markdown 可进入正式 md-ingester 入库，但必须由用户明确确认。
- Pilot_01 正式文件图片回填仍待执行，预计涉及约 274 个图片引用。
- 4 个页面超限 PDF 拆分后待 MinerU 提取。
- GB50666 解析失败待重试或另行处理。
- GB50168 的网络问题曾出现 TLS timeout，重提取需注意网络可达性。
- 临时脚本治理需保持登记或归档，不直接删除。

## 账号切换记忆

- 2026-05-16 已先执行 Codex 本地历史备份：`C:\AI_System_Backup\Codex_Backup\.codex`。
- 本 7 个根目录 Markdown 是新账号和新会话恢复上下文的主入口。