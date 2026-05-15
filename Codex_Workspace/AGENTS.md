# AGENTS.md

## Workspace Role

`AI_System/Codex_Workspace` is the Codex working area migrated from the former `AI_Workspace`.

## Directory Conventions

- `skills/`: Codex skills and skill-related support files.
- `scripts/`: reusable automation and maintenance scripts.
- `tools/`: command-line or helper tools.
- `tests/`: validation and regression tests.
- `outputs/`: generated deliverables.
- `temp/`: disposable working files.

## Knowledge Base

Use `../Knowledge_Base/` as the only knowledge base. Do not create separate knowledge-base copies inside `Codex_Workspace`.

### Repository Boundaries

`C:\AI_System\Knowledge_Base\` is the only official knowledge-base repository.

`C:\AI_System\WorkBuddy_Workspace\` is the WorkBuddy workspace. It owns MinerU invocation flows, document extraction workflows, WorkBuddy skills, WorkBuddy scripts, WorkBuddy tools, `extraction_logs`, `outputs`, and `temp`.

`C:\AI_System\Codex_Workspace\` is the Codex workspace. It owns Codex skills, scripts, tools, tests, outputs, temp files, knowledge-base check scripts, BOQ checking tools, contract risk detection tools, price-library cleanup tools, and automated maintenance tools.

`C:\AI_System\Shared_Tools\` is the shared tools area. It stores only stable tools that the user has confirmed are reusable by both WorkBuddy and Codex.

Do not create an official knowledge-base copy inside `WorkBuddy_Workspace` or `Codex_Workspace`.

### Knowledge_Base Write Boundary

Codex treats `../Knowledge_Base/` as read-only by default.

When Codex finds a Knowledge_Base issue, write review reports first to `C:\AI_System\Codex_Workspace\outputs\kb_review\`.

Unless the user explicitly asks for a direct edit, Codex must not modify official Knowledge_Base files.

### Intake Directory Rule

`Knowledge_Base/00_Inbox` is the only official intake directory for new files.

The following legacy Inbox paths are deprecated and must not be used for new intake:

- `Knowledge_Base/01_Raw_Files/00_Inbox`
- `Knowledge_Base/02_Extracted_MD/00_Inbox`
- `Knowledge_Base/03_Structured_JSON/00_Inbox`

Current remaining contents under these legacy Inbox paths are protected MinerU/WorkBuddy extraction assets from historical migration.

Do not move, delete, rename, or reorganize these remaining asset files unless:

1. the user explicitly approves the operation;
2. Markdown/JSON reference paths are checked;
3. any required reference updates are performed in the same change.

For future WorkBuddy extraction tasks, always read new files only from `Knowledge_Base/00_Inbox`.

### No-Overwrite Rule

No system may directly overwrite an existing file in Knowledge_Base.

For any migration, cleanup, archive, or update operation, if a target filename already exists, automatically add a source or version suffix such as `__from_WorkBuddy`, `__from_AI`, `__from_Codex`, `__v2`, or `__v3`.

Silent overwrite is not allowed.

### Trash_Candidates Rule

`C:\AI_System\Knowledge_Base\99_Archive\Trash_Candidates\` is a quarantine staging area, not deletion approval.

Do not delete files from Trash_Candidates at the current stage.

Only delete Trash_Candidates content after explicit user confirmation.

### MinerU / WorkBuddy Assets

MinerU / WorkBuddy extraction asset directories are valid knowledge-base assets. This includes folders named `images`, `figures`, `tables`, `equations`, `assets`, `page_images`, `layout_images`, `formula_images`, and equivalent extraction-output asset folders.

These directories are not pollution when they appear under `../Knowledge_Base/02_Extracted_MD/`.

Do not move these image, figure, table, equation, page image, layout image, or formula image resources to `../Knowledge_Base/99_Archive/Trash_Candidates`.

Do not delete these resources.

If Markdown or JSON references these resources, keep the relative paths valid. The current policy is to preserve the original MinerU output structure.

If a later migration moves assets into `../Knowledge_Base/05_Assets/`, update all Markdown and JSON reference paths in the same change.

## Migration Safety

The migration was copy-only. Original `C:\AI_Workspace` and `C:\WorkBuddy_Workspace` were left intact.
