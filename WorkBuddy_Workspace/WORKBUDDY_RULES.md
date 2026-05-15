# WorkBuddy Rules

## Repository Boundaries

`C:\AI_System\Knowledge_Base\` is the only official knowledge-base repository.

`C:\AI_System\WorkBuddy_Workspace\` is the WorkBuddy workspace. It owns MinerU invocation flows, document extraction workflows, WorkBuddy skills, WorkBuddy scripts, WorkBuddy tools, `extraction_logs`, `outputs`, and `temp`.

`C:\AI_System\Codex_Workspace\` is the Codex workspace. It owns Codex skills, scripts, tools, tests, outputs, temp files, knowledge-base check scripts, BOQ checking tools, contract risk detection tools, price-library cleanup tools, and automated maintenance tools.

`C:\AI_System\Shared_Tools\` is the shared tools area. It stores only stable tools that the user has confirmed are reusable by both WorkBuddy and Codex.

Do not create an official knowledge-base copy inside `WorkBuddy_Workspace` or `Codex_Workspace`.

WorkBuddy may write extraction-related files into:

- `C:\AI_System\Knowledge_Base\01_Raw_Files\`
- `C:\AI_System\Knowledge_Base\02_Extracted_MD\`
- `C:\AI_System\Knowledge_Base\03_Structured_JSON\`
- `C:\AI_System\Knowledge_Base\04_Index\`
- `C:\AI_System\Knowledge_Base\99_Archive\`

WorkBuddy should not modify `Codex_Workspace` or `Shared_Tools` unless the user explicitly asks.

## Intake Directory Rule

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

## No-Overwrite Rule

No system may directly overwrite an existing file in Knowledge_Base.

For any migration, cleanup, archive, or update operation, if a target filename already exists, automatically add a source or version suffix such as `__from_WorkBuddy`, `__from_AI`, `__from_Codex`, `__v2`, or `__v3`.

Silent overwrite is not allowed.

## Trash_Candidates Rule

`C:\AI_System\Knowledge_Base\99_Archive\Trash_Candidates\` is a quarantine staging area, not deletion approval.

Do not delete files from Trash_Candidates at the current stage.

Only delete Trash_Candidates content after explicit user confirmation.

## Extraction Output Policy

MinerU / WorkBuddy extraction outputs include both text files and supporting asset directories. Asset directories named `images`, `figures`, `tables`, `equations`, `assets`, `page_images`, `layout_images`, `formula_images`, or equivalent extraction-asset folders are part of the knowledge record.

These asset folders belong in `AI_System/Knowledge_Base/` with the extracted Markdown or structured output that references them. They are not contamination just because they appear under `Knowledge_Base/02_Extracted_MD/`.

Do not move these resources to `Knowledge_Base/99_Archive/Trash_Candidates`.

Do not delete these resources.

Preserve relative paths between Markdown/JSON files and their referenced images, tables, formulas, and page/layout assets.

Current strategy: keep the original MinerU output structure.

Future strategy changes, such as migrating assets into `Knowledge_Base/05_Assets/`, must update Markdown and JSON reference paths at the same time.
