---
name: "skill-sync"
description: "技能双向同步工具 - 保持 Workspace 与 Codex 技能目录一致。支持 Workspace→Codex 正向同步和 Codex→Workspace 反推（仅 agent_created: true 的技能）。触发词：同步技能、技能同步、sync skills、更新技能。"
---

# Skill Sync — 技能双向同步

## 概述

维护 `Workspace`（`01_System/Skills/`）和 `Codex`（`~/.codex/skills/`）两套技能目录的一致性。
支持双向同步：正向（Workspace→Codex）和反推（Codex→Workspace）。

## 同步策略

### 方向一：Workspace → Codex（正向）

| 场景 | 动作 |
|------|------|
| Workspace 有、Codex 无 | **新建** → 复制到 Codex |
| Workspace 比 Codex 新 | **覆盖** → 更新 Codex |
| 两边一致 | **跳过** |

### 方向二：Codex → Workspace（反推）

| 场景 | 动作 |
|------|------|
| Codex 独有 且 `agent_created: true` | **反推新建** → 复制到 Workspace |
| 两边都有，内容不同（冲突） | **跳过 + 报告** → 人工决策 |
| 非 `agent_created` 的技能（插件） | **跳过** → 不反推 |
| 两边内容相同 | **跳过** |

> **注意**：平台插件技能（如 find-skills、github、pdf 等）不带 `agent_created: true`，不会被反推。

## 使用方法

### 预览模式（推荐先执行）

```bash
python scripts/sync_skills.py
```

输出所有待同步的技能和原因，不实际修改文件。

### 执行模式

```bash
python scripts/sync_skills.py --execute
```

实际执行双向同步操作。

## 触发条件

当用户说以下内容时，激活本技能：
- 「同步技能」
- 「技能同步」
- 「sync skills」
- 「更新技能到 Codex 目录」
- 「检查技能是否一致」

## 执行流程

1. 运行 `python scripts/sync_skills.py`（Dry-Run 预览）
2. 向用户展示待同步的技能列表（含方向一和方向二）
3. 用户确认后，运行 `python scripts/sync_skills.py --execute`
4. 汇报同步结果

## 目录约定

| 路径 | 角色 |
|------|------|
| `C:\AI_Workspace\01_System\Skills\` | 权威源（Workspace 版） |
| `C:\Users\duzhenhua\.codex\skills\` | 运行时加载（Codex 版） |

## agent_created 标记规范

AI 创建/维护的技能应在 frontmatter 中添加：

```yaml
---
name: "技能名"
description: "描述"
agent_created: true
---
```

这是 skill-sync 反推的判断依据。平台插件技能不应添加此标记。

## 注意事项

- 本技能自身（skill-sync）不会被同步
- 同步时自动跳过 `__pycache__` 和 `*.pyc` 文件
- 修改时间比较有 1 秒容差，避免浮点误差导致误判
- 建议每次修改技能后立即执行一次同步
- 冲突（两边内容不同）需要人工对比决定保留哪个版本
