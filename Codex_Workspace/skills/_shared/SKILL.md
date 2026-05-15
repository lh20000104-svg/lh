---
name: _shared
description: "AI Workspace shared path configuration. Use when skill scripts need canonical workspace paths, cross-skill script locations, or Codex/Workspace path compatibility."
agent_created: true
---

# path-config · 路径集中配置技能

## 职责

维护 `_shared/config.py`，是 AI 工作区内所有技能脚本的**唯一路径权威源**。

## 核心文件

```
01_System/Skills/
└── _shared/
    ├── config.py          ← 路径配置（System 权威源）
    └── SKILL.md           ← 本文件
```

## config.py 提供的内容

| 常量 | 路径 |
|------|------|
| `WORKSPACE_ROOT` | `C:\AI_Workspace` |
| `INBOX_DIR` | `...\00_Inbox` |
| `TEMP_DIR` | `...\03_Temp` |
| `KB_ROOT` | `...\02_Domains\Civil_Engineering\01_CE_Knowledge_Base` |
| `ARCHIVE_DIR` | `KB_ROOT\01_Archive_PDF` |
| `AI_KB_DIR` | `KB_ROOT\02_AI_KB` |
| `CONVERTED_DIR` | `INBOX_DIR\_converted` |
| `BATCH_REPORT` | `INBOX_DIR\_batch_report.json` |
| `FILE_DETECTOR_SCRIPT` | `file-detector/scripts/file_detector.py` |
| `BATCH_PROCESS_SCRIPT` | `doc-extractor/scripts/batch_process.py` |
| `AUDITOR_CORE_SCRIPT` | `standard-auditor/scripts/auditor_core.py` |
| `CLEANER_CLI_SCRIPT` | `standard-cleaner/scripts/cleaner_cli.py` |
| `RECONCILER_CORE_SCRIPT` | `standard-reconciler/scripts/reconciler_core.py` |
| `SCRAPER_UTILS_SCRIPT` | `standard-scraper/scripts/utils.py` |

## 如何使用

在任何技能脚本的 import 区添加：

```python
from pathlib import Path

# 加载共享路径配置（假设脚本位于 <SKILL>/scripts/ 下）
_SHARED_DIR = Path(__file__).resolve().parents[2] / "_shared"
import sys
sys.path.insert(0, str(_SHARED_DIR))
from config import WORKSPACE_ROOT, INBOX_DIR, ARCHIVE_DIR, KB_ROOT, TEMP_DIR
```

## 规则

1. **禁止硬编码**：所有技能脚本不得自己 `os.path.join` 拼接工作区路径，必须从 config 导入
2. **修改流程**：改完 `config.py` → 运行 `skill-sync` 同步到 Codex 运行目录
3. **别名兼容**：旧变量名（如 `KNOWLEDGE_BASE_ROOT`、`ARCHIVE_ROOT`）在引用它的脚本中做别名映射，不在 config 中重复定义
4. **外部工具路径**（如 `tesseract.exe`、`soffice.exe`）保持硬编码，不进 config（因机器环境不同）

## 涉及脚本（当前已接入）

| 脚本 | 导入内容 |
|------|---------|
| `doc-extractor/scripts/doc_extractor.py` | 所有 KB/Archive/Inbox 路径 |
| `doc-extractor/scripts/batch_process.py` | `BATCH_REPORT` |
| `doc-extractor/scripts/scan_inbox.py` | `WORKSPACE_ROOT`, `INBOX_DIR` |
| `doc-extractor/scripts/batch_ocr.py` | 所有路径 |
| `standard-ops/scripts/workflow_engine.py` | 全部常量 + 跨 Skill 脚本路径 |
| `standard-reconciler/scripts/reconciler_cli.py` | `ARCHIVE_DIR` |
| `formula-extractor/scripts/pdf_formula_extractor.py` | `TEMP_DIR` |
| `standard-scraper/scripts/utils.py` | `INBOX_DIR` |
| `skill-sync/scripts/sync_skills.py` | `WORKSPACE_ROOT` |

## 更新日志

- **2026-04-29**：创建 path-config 技能，将分散在 9 个脚本中的硬编码路径统一到 `_shared/config.py`
