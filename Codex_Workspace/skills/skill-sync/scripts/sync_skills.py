#!/usr/bin/env python3
"""
技能同步工具 - 双向同步 Workspace ↔ Codex
==========================================

方向一：Workspace → Codex（原有逻辑）
  - Workspace 有、Codex 无 → 复制到 Codex
  - Workspace 比 Codex 新  → 覆盖 Codex
  - Codex 有、Workspace 无 → 保留不动（不删除）

方向二：Codex → Workspace（新增反推逻辑）
  - Codex 独有 且 agent_created: true → 复制到 Workspace
  - 两边都有且内容不同（冲突）       → 跳过 + 报告（人工决策）
  - 插件安装的技能（无 agent_created）→ 不反推

冲突判定：同一技能名，双方 SKILL.md 内容不同，且 Codex 修改时间 > Workspace 修改时间
跳过：skill-sync 本身不同步（避免自覆盖）
"""

import os
import sys
import io
import shutil
import hashlib
import re
from pathlib import Path
from datetime import datetime

# Windows 控制台 UTF-8 编码
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ============ 配置 ============
_SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SKILL_SHARED))
try:
    from config import WORKSPACE_ROOT as _WS_ROOT
    SYSTEM_SKILLS = _WS_ROOT / "01_System" / "Skills"
except ImportError:
    SYSTEM_SKILLS = Path(r"C:\AI_Workspace\01_System\Skills")  # fallback

USER_SKILLS = Path.home() / ".codex" / "skills"
SKIP_SKILLS = {"skill-sync"}  # 不同步自身


# ============ 工具函数 ============
def get_skill_dirs(base: Path) -> dict[str, Path]:
    """获取 base 下所有技能目录（有 SKILL.md 的才算）"""
    skills = {}
    if not base.exists():
        return skills
    for d in base.iterdir():
        if d.is_dir() and (d / "SKILL.md").exists():
            skills[d.name] = d
    return skills


def get_latest_mtime(skill_dir: Path) -> float:
    """获取技能目录下所有文件的最新修改时间"""
    latest = 0.0
    for root, dirs, files in os.walk(skill_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            fp = Path(root) / f
            mtime = fp.stat().st_mtime
            if mtime > latest:
                latest = mtime
    return latest


def file_hash(path: Path) -> str:
    """计算文件内容 MD5（用于冲突检测）"""
    try:
        return hashlib.md5(path.read_bytes()).hexdigest()
    except Exception:
        return ""


def is_agent_created(skill_dir: Path) -> bool:
    """检查 SKILL.md frontmatter 中是否有 agent_created: true"""
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.exists():
        return False
    content = skill_md.read_text(encoding="utf-8", errors="ignore")
    # 匹配 frontmatter 区域（--- ... ---）
    fm_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not fm_match:
        return False
    frontmatter = fm_match.group(1)
    return bool(re.search(r"agent_created\s*:\s*true", frontmatter, re.IGNORECASE))


def dirs_are_identical(dir_a: Path, dir_b: Path) -> bool:
    """比较两个目录的 SKILL.md 内容是否相同"""
    hash_a = file_hash(dir_a / "SKILL.md")
    hash_b = file_hash(dir_b / "SKILL.md")
    return hash_a == hash_b and hash_a != ""


# ============ 同步逻辑 ============
def sync_ws_to_user(name: str, ws_dir: Path, user_dir: Path, dry_run: bool) -> dict:
    """方向一：Workspace → Codex"""
    result = {"name": name, "direction": "ws→codex", "action": "skip", "reason": ""}

    ws_latest = get_latest_mtime(ws_dir)
    user_latest = get_latest_mtime(user_dir) if user_dir.exists() else 0.0

    if not user_dir.exists():
        if not dry_run:
            shutil.copytree(ws_dir, user_dir, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        result["action"] = "created"
        result["reason"] = "Codex 目录缺失，从 Workspace 新建"
    elif ws_latest > user_latest + 1:  # 1 秒容差
        if not dry_run:
            shutil.rmtree(user_dir, ignore_errors=True)
            shutil.copytree(ws_dir, user_dir, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        ws_time = datetime.fromtimestamp(ws_latest).strftime("%m-%d %H:%M")
        usr_time = datetime.fromtimestamp(user_latest).strftime("%m-%d %H:%M")
        result["action"] = "updated"
        result["reason"] = f"Workspace({ws_time}) > Codex({usr_time})"
    else:
        result["reason"] = "已是最新"

    return result


def sync_user_to_ws(name: str, user_dir: Path, ws_dir: Path, dry_run: bool) -> dict:
    """方向二：Codex → Workspace（仅 agent_created: true 的技能）"""
    result = {"name": name, "direction": "codex→ws", "action": "skip", "reason": ""}

    # 不是 AI 创建的，跳过反推
    if not is_agent_created(user_dir):
        result["reason"] = "非 agent_created，跳过反推"
        return result

    if not ws_dir.exists():
        # Workspace 无此技能 → 直接复制
        if not dry_run:
            shutil.copytree(user_dir, ws_dir, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        result["action"] = "created"
        result["reason"] = "Workspace 缺失，从 User 反推新建"
    else:
        # 两边都有 → 检查是否冲突
        if dirs_are_identical(user_dir, ws_dir):
            result["reason"] = "内容相同，无需操作"
        else:
            # 冲突：跳过 + 报告
            user_latest = get_latest_mtime(user_dir)
            ws_latest = get_latest_mtime(ws_dir)
            u_time = datetime.fromtimestamp(user_latest).strftime("%m-%d %H:%M")
            w_time = datetime.fromtimestamp(ws_latest).strftime("%m-%d %H:%M")
            result["action"] = "conflict"
            result["reason"] = f"SKILL.md 内容不同 — Codex({u_time}) vs Workspace({w_time})，请人工决策"

    return result


# ============ 主流程 ============
def main():
    dry_run = "--execute" not in sys.argv

    if dry_run:
        print("=" * 60)
        print("  Skill Sync - Dry Run 模式（预览，不实际修改）")
        print("  加 --execute 参数执行实际同步")
        print("=" * 60)
    else:
        print("=" * 60)
        print("  Skill Sync - 执行模式（实际双向同步）")
        print("=" * 60)

    ws_skills = get_skill_dirs(SYSTEM_SKILLS)
    user_skills = get_skill_dirs(USER_SKILLS)

    print(f"\nWorkspace 目录: {SYSTEM_SKILLS}")
    print(f"  技能数: {len(ws_skills)}")
    print(f"Codex 目录: {USER_SKILLS}")
    print(f"  技能数: {len(user_skills)}")

    results = []

    # ── 方向一：Workspace → Codex ──
    print(f"\n{'─' * 60}")
    print("【方向一】Workspace → Codex")
    for name in sorted(ws_skills):
        if name in SKIP_SKILLS:
            continue
        ws_dir = ws_skills[name]
        usr_dir = user_skills.get(name, USER_SKILLS / name)
        r = sync_ws_to_user(name, ws_dir, usr_dir, dry_run)
        results.append(r)

    ws_created = [r for r in results if r["direction"] == "ws→codex" and r["action"] == "created"]
    ws_updated = [r for r in results if r["direction"] == "ws→codex" and r["action"] == "updated"]
    ws_skipped = [r for r in results if r["direction"] == "ws→codex" and r["action"] == "skip"]

    print(f"  新建: {len(ws_created)} 个")
    for r in ws_created:
        print(f"    + {r['name']} — {r['reason']}")
    print(f"  更新: {len(ws_updated)} 个")
    for r in ws_updated:
        print(f"    ↑ {r['name']} — {r['reason']}")
    print(f"  跳过: {len(ws_skipped)} 个（已是最新）")

    # ── 方向二：Codex → Workspace（仅 agent_created）──
    print(f"\n{'─' * 60}")
    print("【方向二】Codex → Workspace（仅 agent_created: true）")
    user_only = {n: p for n, p in user_skills.items() if n not in SKIP_SKILLS}
    for name in sorted(user_only):
        user_dir = user_only[name]
        ws_dir = ws_skills.get(name, SYSTEM_SKILLS / name)
        r = sync_user_to_ws(name, user_dir, ws_dir, dry_run)
        # 过滤掉"非 agent_created，跳过"的噪音（不在结果里显示）
        if r["action"] != "skip" or "agent_created" not in r["reason"]:
            results.append(r)

    u2ws_results = [r for r in results if r.get("direction") == "codex→ws"]
    u_created = [r for r in u2ws_results if r["action"] == "created"]
    u_conflict = [r for r in u2ws_results if r["action"] == "conflict"]
    u_same = [r for r in u2ws_results if r["action"] == "skip"]

    print(f"  反推新建: {len(u_created)} 个")
    for r in u_created:
        print(f"    + {r['name']} — {r['reason']}")
    print(f"  内容相同: {len(u_same)} 个（无需操作）")
    print(f"  ⚠️  冲突跳过: {len(u_conflict)} 个（需人工决策）")
    for r in u_conflict:
        print(f"    ✗ {r['name']} — {r['reason']}")

    # ── 总结 ──
    print(f"\n{'=' * 60}")
    total_action = len(ws_created) + len(ws_updated) + len(u_created)
    print(f"总计变更: {total_action} 个 | 冲突: {len(u_conflict)} 个")

    if dry_run:
        print(f"\n⚠️  这是 Dry-Run 预览，未实际修改文件。")
        print(f"   确认无误后执行: python scripts/sync_skills.py --execute")
    else:
        print(f"\n✅ 双向同步完成。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
