r"""
Shared Path Configuration — AI Workspace
所有技能脚本统一引用此文件，禁止在其他脚本中硬编码路径。

【导入说明】
各脚本使用以下方式加载（假设脚本位于 <SKILL>/scripts/ 下）：
    import sys, os
    from pathlib import Path
    _SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
    sys.path.insert(0, str(_SKILL_SHARED))
    from config import WORKSPACE_ROOT, INBOX_DIR, KB_ROOT, ARCHIVE_DIR, AI_KB_DIR, TEMP_DIR

路径层级关系：
    C:/AI_Workspace/
    ├── 00_Inbox/
    ├── 02_Domains/
    │   └── Civil_Engineering/
    │       └── 01_CE_Knowledge_Base/
    │           ├── 01_Archive_PDF/
    │           └── 02_AI_KB/
    ├── 03_Temp/
    └── 01_System/
        └── Skills/
            ├── _shared/          ← config.py 所在
            ├── doc-extractor/
            ├── standard-ops/
            └── ...
"""

import os
import sys
from pathlib import Path

# ============================================================
# 第 0 步：从 _shared/config.py 向外找到工作区根目录
# ============================================================
# _shared 的父级 = Skills 目录，Skills 的父级 = 工作区根目录
_CONFIG_FILE = Path(__file__).resolve()
SKILLS_DIR   = _CONFIG_FILE.parent.parent          # → 01_System/Skills/
WORKSPACE_ROOT = SKILLS_DIR.parent.parent           # → C:\AI_Workspace

# 兼容处理：如果当前在 Codex 运行技能目录（~/.codex/skills/）下运行，
# WORKSPACE_ROOT 会错误解析为用户目录，自动回退到实际工作区
_ACTUAL_WORKSPACE = Path("C:/AI_Workspace")
if WORKSPACE_ROOT != _ACTUAL_WORKSPACE and not (WORKSPACE_ROOT / "00_Inbox").exists():
    WORKSPACE_ROOT = _ACTUAL_WORKSPACE

# ============================================================
# 第 1 步：工作区一级目录
# ============================================================
INBOX_DIR   = WORKSPACE_ROOT / "00_Inbox"
TEMP_DIR    = WORKSPACE_ROOT / "03_Temp"
KB_ROOT     = WORKSPACE_ROOT / "02_Domains" / "Civil_Engineering" / "01_CE_Knowledge_Base"
ARCHIVE_DIR = KB_ROOT / "01_Archive_PDF"
AI_KB_DIR   = KB_ROOT / "02_AI_KB"

# ============================================================
# 第 2 步：Inbox 子目录
# ============================================================
CONVERTED_DIR = INBOX_DIR / "_converted"   # 文档转 PDF 后的存放位置
BATCH_REPORT  = INBOX_DIR / "_batch_report.json"

# ============================================================
# 第 3 步：跨 Skill 脚本路径（供 standard-ops/workflow_engine 调度用）
# ============================================================
def _skill_script(skill_name: str, script_name: str) -> Path:
    """解析 <SKILL>/scripts/<script_name> 的绝对路径。"""
    return SKILLS_DIR / skill_name / "scripts" / script_name

FILE_DETECTOR_SCRIPT  = _skill_script("file-detector",        "file_detector.py")
BATCH_PROCESS_SCRIPT  = _skill_script("doc-extractor",        "batch_process.py")
AUDITOR_CORE_SCRIPT   = _skill_script("standard-auditor",     "auditor_core.py")
CLEANER_CLI_SCRIPT    = _skill_script("standard-cleaner",      "cleaner_cli.py")
RECONCILER_CORE_SCRIPT = _skill_script("standard-reconciler",  "reconciler_core.py")
SCRAPER_UTILS_SCRIPT  = _skill_script("standard-scraper",     "utils.py")

# ============================================================
# 第 4 步：standard-autopilot 运行路径
# ============================================================
AUTOPILOT_CACHE = TEMP_DIR / "autopilot"
GAP_REPORT_PATH = AUTOPILOT_CACHE / "gap_report.json"
BD_INDEX_CACHE = AUTOPILOT_CACHE / "bdpan_index.json"
DOWNLOAD_MANIFEST = AUTOPILOT_CACHE / "download_manifest.json"
PIPELINE_LOG = AUTOPILOT_CACHE / "pipeline.log"

CN_STANDARDS_ARCHIVE = ARCHIVE_DIR / "Technical_Standards" / "CN_Standards"
CN_STANDARDS_KB = AI_KB_DIR / "Technical_Standards" / "CN_Standards"

# ============================================================
# 快捷字符串形式（供 subprocess / argparse 使用）
# ============================================================
INBOX_DIR_STR   = str(INBOX_DIR)
ARCHIVE_DIR_STR = str(ARCHIVE_DIR)
TEMP_DIR_STR    = str(TEMP_DIR)
KB_ROOT_STR     = str(KB_ROOT)
