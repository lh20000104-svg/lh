Created: 2026-05-14 16:22:58

# AI_System

This directory is the unified AI workspace root.

## Structure

- `Knowledge_Base/` is the single knowledge base. Files from the previous WorkBuddy and AI workspaces were copied here by type while preserving old relative paths.
- `WorkBuddy_Workspace/` keeps WorkBuddy workflows, skills, scripts, extraction logs, outputs, and temporary working files.
- `Codex_Workspace/` is the renamed successor of `AI_Workspace` for Codex skills, scripts, tools, tests, outputs, and temp files.
- `Shared_Tools/` stores shared rules, docs, manifests, and reusable support files.

## Migration Rules Applied

- Copy only; no old files were deleted or moved.
- Existing names were not overwritten.
- When the same destination path existed, both versions were preserved with source suffixes: `__from_WorkBuddy` and `__from_AI`.
- Unknown file types were placed under `Knowledge_Base/99_Archive/Unsorted/`.

See `Knowledge_Base/99_Archive/migration_report.md` for the full migration report.
