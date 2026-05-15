param(
    [string]$KbRoot = "C:\AI_System\Knowledge_Base",
    [string]$OutDir = "C:\AI_System\Codex_Workspace\outputs\kb_review\index_rebuild_dry_run_v2"
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$GeneratedAt = Get-Date -Format "yyyy-MM-dd HH:mm:ss"

function Format-SizeMB {
    param([long]$Bytes)
    return [math]::Round($Bytes / 1MB, 4)
}

function Get-RelativePath {
    param([string]$Path)
    return $Path.Substring($KbRoot.Length + 1)
}

function Get-Section {
    param([string]$RelativePath)
    if ($RelativePath -match "^([^\\]+)\\") {
        return $matches[1]
    }
    return $RelativePath
}

function Normalize-Stem {
    param([string]$Name)
    $stem = [IO.Path]::GetFileNameWithoutExtension($Name).ToLowerInvariant()
    $stem = $stem -replace "__from_(ai|workbuddy|codex)$", ""
    $stem = $stem -replace "[\s_\-（）()\[\]【】]+", ""
    return $stem
}

function Guess-Category {
    param([string]$Extension, [string]$RelativePath)
    $ext = $Extension.ToLowerInvariant()
    if ($RelativePath -match "(?i)Trash_Candidates") { return "trash_candidate_quarantine" }
    if ($RelativePath -match "(?i)(migration|cleanup|move_log|conflict|manifest|report|review|policy|plan|catalog|index)") { return "index_or_audit_record" }
    switch ($ext) {
        ".md" { return "markdown_knowledge" }
        ".pdf" { return "raw_pdf" }
        ".doc" { return "raw_word" }
        ".docx" { return "raw_word" }
        ".xls" { return "raw_excel" }
        ".xlsx" { return "raw_excel" }
        ".xlsm" { return "raw_excel" }
        ".dwg" { return "raw_drawing" }
        ".dxf" { return "raw_drawing" }
        ".jpg" { return "image_asset" }
        ".jpeg" { return "image_asset" }
        ".png" { return "image_asset" }
        ".gif" { return "image_asset" }
        ".json" { return "structured_json" }
        ".csv" { return "structured_csv" }
        ".yaml" { return "structured_yaml" }
        ".yml" { return "structured_yaml" }
        ".xml" { return "structured_xml" }
        ".db" { return "structured_database" }
        ".sqlite" { return "structured_database" }
        ".zip" { return "archive_package" }
        ".rar" { return "archive_package" }
        ".7z" { return "archive_package" }
        default {
            if ([string]::IsNullOrWhiteSpace($ext)) { return "no_extension" }
            return "other"
        }
    }
}

function Guess-SourceArea {
    param([string]$RelativePath)
    if ($RelativePath -match "(?i)__from_WorkBuddy|WorkBuddy") { return "WorkBuddy" }
    if ($RelativePath -match "(?i)__from_AI|AI_Workspace|AI_System") { return "AI" }
    if ($RelativePath -match "(?i)__from_Codex|Codex") { return "Codex" }
    return "Unknown"
}

function Guess-FileType {
    param([string]$Extension)
    switch ($Extension.ToLowerInvariant()) {
        ".pdf" { return "PDF" }
        ".doc" { return "Word" }
        ".docx" { return "Word" }
        ".xls" { return "Excel" }
        ".xlsx" { return "Excel" }
        ".xlsm" { return "Excel" }
        ".dwg" { return "DWG" }
        ".dxf" { return "CAD" }
        ".jpg" { return "Image" }
        ".jpeg" { return "Image" }
        ".png" { return "Image" }
        ".gif" { return "Image" }
        ".ppt" { return "PowerPoint" }
        ".pptx" { return "PowerPoint" }
        ".zip" { return "Archive" }
        ".rar" { return "Archive" }
        ".7z" { return "Archive" }
        default {
            if ([string]::IsNullOrWhiteSpace($Extension)) { return "NoExtension" }
            return "Other"
        }
    }
}

function Guess-StructuredType {
    param([string]$Extension, [string]$Name)
    switch ($Extension.ToLowerInvariant()) {
        ".json" { return "json" }
        ".csv" {
            if ($Name -match "(?i)index|catalog|manifest|log|report") { return "csv_index_or_log" }
            return "csv_data"
        }
        ".yaml" { return "yaml" }
        ".yml" { return "yaml" }
        ".xml" { return "xml" }
        ".db" { return "sqlite_or_db" }
        ".sqlite" { return "sqlite_or_db" }
        default { return "structured_other" }
    }
}

function Guess-Language {
    param([string]$Text)
    if ([string]::IsNullOrWhiteSpace($Text)) { return "unknown" }
    $cjk = ([regex]::Matches($Text, "[\u4e00-\u9fff]")).Count
    $latin = ([regex]::Matches($Text, "[A-Za-z]")).Count
    if ($cjk -gt $latin) { return "zh" }
    if ($latin -gt 0) { return "en_or_mixed" }
    return "unknown"
}

function Get-FirstHeading {
    param([string[]]$Lines)
    foreach ($line in $Lines) {
        if ($line -match "^\s{0,3}#{1,6}\s+(.+?)\s*$") {
            return $matches[1].Trim()
        }
    }
    return ""
}

function Guess-StandardCode {
    param([string]$Text, [string]$Name)
    $combined = $Name + "`n" + $Text
    $patterns = @(
        "GB/T\s*\d{4,6}(?:[-—]\d{4})?",
        "GB\s*\d{4,6}(?:[-—]\d{4})?",
        "JGJ\s*\d{1,4}(?:[-—]\d{4})?",
        "CJJ\s*\d{1,4}(?:[-—]\d{4})?",
        "CECS\s*\d{1,4}(?:[-—]\d{4})?",
        "JG/T\s*\d{1,4}(?:[-—]\d{4})?"
    )
    foreach ($pattern in $patterns) {
        $match = [regex]::Match($combined, $pattern, "IgnoreCase")
        if ($match.Success) {
            return ($match.Value -replace "\s+", " ")
        }
    }
    return ""
}

function Guess-Project {
    param([string]$RelativePath)
    if ($RelativePath -match "03_CE_Projects\\([^\\]+)") { return $matches[1] }
    if ($RelativePath -match "(?i)Project[_\s-]?([^\\]+)") { return $matches[0] }
    return ""
}

function Escape-MdCell {
    param([object]$Value)
    $text = [string]$Value
    $text = $text -replace "\|", "\|"
    return $text
}

$allFiles = @(Get-ChildItem -LiteralPath $KbRoot -Recurse -Force -File -ErrorAction SilentlyContinue)
$allDirs = @(Get-ChildItem -LiteralPath $KbRoot -Recurse -Force -Directory -ErrorAction SilentlyContinue)

$mdRoot = Join-Path $KbRoot "02_Extracted_MD"
$rawRoot = Join-Path $KbRoot "01_Raw_Files"
$structuredRoot = Join-Path $KbRoot "03_Structured_JSON"

$mdFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($mdRoot, [StringComparison]::OrdinalIgnoreCase) -and $_.Extension.ToLowerInvariant() -eq ".md" })
$rawExts = @(".pdf", ".doc", ".docx", ".xls", ".xlsx", ".xlsm", ".dwg", ".dxf", ".jpg", ".jpeg", ".png", ".gif", ".ppt", ".pptx", ".zip", ".rar", ".7z")
$rawFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($rawRoot, [StringComparison]::OrdinalIgnoreCase) -and ($rawExts -contains $_.Extension.ToLowerInvariant()) })
$structuredExts = @(".json", ".csv", ".yaml", ".yml", ".xml", ".db", ".sqlite")
$structuredFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($structuredRoot, [StringComparison]::OrdinalIgnoreCase) -and ($structuredExts -contains $_.Extension.ToLowerInvariant()) })

$mdStemMap = @{}
foreach ($file in $mdFiles) {
    $stem = Normalize-Stem $file.Name
    if (-not $mdStemMap.ContainsKey($stem)) { $mdStemMap[$stem] = New-Object System.Collections.Generic.List[string] }
    $mdStemMap[$stem].Add((Get-RelativePath $file.FullName))
}

$rawStemMap = @{}
foreach ($file in $rawFiles) {
    $stem = Normalize-Stem $file.Name
    if (-not $rawStemMap.ContainsKey($stem)) { $rawStemMap[$stem] = New-Object System.Collections.Generic.List[string] }
    $rawStemMap[$stem].Add((Get-RelativePath $file.FullName))
}

$fileCatalog = foreach ($file in $allFiles) {
    $relative = Get-RelativePath $file.FullName
    $section = Get-Section $relative
    $isArchive = ($section -eq "99_Archive") -or ($relative -match "(?i)Trash_Candidates")
    $isActiveKnowledge = @("00_Inbox", "01_Raw_Files", "02_Extracted_MD", "03_Structured_JSON") -contains $section
    $hash = ""
    if ($file.Length -lt 50MB) {
        try {
            $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256 -ErrorAction Stop).Hash
        } catch {
            $hash = ""
        }
    }
    [PSCustomObject]@{
        relative_path = $relative
        absolute_path = $file.FullName
        section = $section
        file_name = $file.Name
        extension = $file.Extension.ToLowerInvariant()
        size_bytes = $file.Length
        size_mb = Format-SizeMB $file.Length
        modified_time = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        is_archive = $isArchive
        is_active_knowledge = $isActiveKnowledge
        guessed_category = Guess-Category $file.Extension $relative
        source_area = Guess-SourceArea $relative
        hash_sha256 = $hash
    }
}
$fileCatalog | Export-Csv -LiteralPath (Join-Path $OutDir "kb_file_catalog.csv") -NoTypeInformation -Encoding UTF8

$markdownCatalog = foreach ($file in $mdFiles) {
    $relative = Get-RelativePath $file.FullName
    $sample = @()
    try {
        $sample = @(Get-Content -LiteralPath $file.FullName -TotalCount 120 -ErrorAction Stop)
    } catch {
        $sample = @()
    }
    $sampleText = $sample -join "`n"
    $firstHeading = Get-FirstHeading $sample
    [PSCustomObject]@{
        relative_path = $relative
        title_guess = if ($firstHeading) { $firstHeading } else { [IO.Path]::GetFileNameWithoutExtension($file.Name) }
        standard_code_guess = Guess-StandardCode $sampleText $file.Name
        project_guess = Guess-Project $relative
        language_guess = Guess-Language $sampleText
        size_bytes = $file.Length
        modified_time = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        first_heading = $firstHeading
        has_images_reference = [bool]($sampleText -match "!\[[^\]]*\]\(|<img\s|\.png|\.jpg|\.jpeg|images/|figures/|assets/")
        has_table = [bool]($sampleText -match "(?m)^\s*\|.+\|\s*$")
        has_formula_pattern = [bool]($sampleText -match "\$[^$]+\$|\\\(|\\\[|\\frac|\\begin\{equation|公式|方程")
    }
}
$markdownCatalog | Export-Csv -LiteralPath (Join-Path $OutDir "kb_markdown_catalog.csv") -NoTypeInformation -Encoding UTF8

$rawCatalog = foreach ($file in $rawFiles) {
    $relative = Get-RelativePath $file.FullName
    $stem = Normalize-Stem $file.Name
    $matches = New-Object System.Collections.Generic.List[string]
    if ($mdStemMap.ContainsKey($stem)) {
        foreach ($candidate in $mdStemMap[$stem]) { $matches.Add($candidate) }
    } else {
        foreach ($key in ($mdStemMap.Keys | Where-Object { $_ -and $stem -and ($_.Contains($stem) -or $stem.Contains($_)) } | Select-Object -First 3)) {
            foreach ($candidate in $mdStemMap[$key]) { $matches.Add($candidate) }
        }
    }
    [PSCustomObject]@{
        relative_path = $relative
        file_type = Guess-FileType $file.Extension
        extension = $file.Extension.ToLowerInvariant()
        size_bytes = $file.Length
        modified_time = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        guessed_category = Guess-Category $file.Extension $relative
        possible_matched_md = (($matches | Select-Object -First 5) -join " | ")
    }
}
$rawCatalog | Export-Csv -LiteralPath (Join-Path $OutDir "kb_raw_file_catalog.csv") -NoTypeInformation -Encoding UTF8

$structuredCatalog = foreach ($file in $structuredFiles) {
    $relative = Get-RelativePath $file.FullName
    $stem = Normalize-Stem $file.Name
    $matches = New-Object System.Collections.Generic.List[string]
    if ($mdStemMap.ContainsKey($stem)) {
        foreach ($candidate in $mdStemMap[$stem]) { $matches.Add($candidate) }
    }
    [PSCustomObject]@{
        relative_path = $relative
        extension = $file.Extension.ToLowerInvariant()
        size_bytes = $file.Length
        modified_time = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
        guessed_type = Guess-StructuredType $file.Extension $file.Name
        possible_related_md = (($matches | Select-Object -First 5) -join " | ")
    }
}
$structuredCatalog | Export-Csv -LiteralPath (Join-Path $OutDir "kb_structured_catalog.csv") -NoTypeInformation -Encoding UTF8

$sections = @("00_Inbox", "01_Raw_Files", "02_Extracted_MD", "03_Structured_JSON", "04_Index", "99_Archive")
$manifest = New-Object System.Collections.Generic.List[string]
$manifest.Add("# 当前 Knowledge_Base Manifest")
$manifest.Add("")
$manifest.Add("生成时间：$GeneratedAt")
$manifest.Add("扫描根目录：C:\AI_System\Knowledge_Base")
$manifest.Add("执行方式：dry-run，只读扫描 Knowledge_Base；未写入 Knowledge_Base/04_Index。")
$manifest.Add("")
$manifest.Add("## 分区汇总")
$manifest.Add("")
$manifest.Add("| 分区 | 文件数 | 子目录数 | 总大小 MB | 最新修改时间 | 属性 |")
$manifest.Add("|---|---:|---:|---:|---|---|")
foreach ($section in $sections) {
    $sectionPath = Join-Path $KbRoot $section
    $sectionFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($sectionPath, [StringComparison]::OrdinalIgnoreCase) })
    $sectionDirs = @($allDirs | Where-Object { $_.FullName.StartsWith($sectionPath, [StringComparison]::OrdinalIgnoreCase) })
    $sizeBytes = ($sectionFiles | Measure-Object Length -Sum).Sum
    if ($null -eq $sizeBytes) { $sizeBytes = 0 }
    $latest = ""
    if ($sectionFiles.Count -gt 0) {
        $latest = ($sectionFiles | Sort-Object LastWriteTime -Descending | Select-Object -First 1).LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
    }
    if (@("00_Inbox", "01_Raw_Files", "02_Extracted_MD", "03_Structured_JSON") -contains $section) {
        $role = "主体知识区"
    } elseif ($section -eq "99_Archive") {
        $role = "归档区，非 active knowledge"
    } else {
        $role = "索引/审计区"
    }
    $line = '| `{0}` | {1} | {2} | {3} | {4} | {5} |' -f $section, $sectionFiles.Count, $sectionDirs.Count, (Format-SizeMB $sizeBytes), $latest, $role
    $manifest.Add($line)
}

$manifest.Add("")
$manifest.Add("## 扩展名分布")
foreach ($section in $sections) {
    $sectionPath = Join-Path $KbRoot $section
    $sectionFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($sectionPath, [StringComparison]::OrdinalIgnoreCase) })
    $manifest.Add("")
    $manifest.Add("### $section")
    $manifest.Add("")
    $manifest.Add("| 扩展名 | 文件数 | 总大小 MB |")
    $manifest.Add("|---|---:|---:|")
    $groups = $sectionFiles | Group-Object { if ($_.Extension) { $_.Extension.ToLowerInvariant() } else { "[no extension]" } } | Sort-Object Count -Descending
    foreach ($group in $groups) {
        $extensionName = $group.Name
        $groupSize = ($group.Group | Measure-Object Length -Sum).Sum
        if ($null -eq $groupSize) { $groupSize = 0 }
        $line = '| `{0}` | {1} | {2} |' -f $extensionName, $group.Count, (Format-SizeMB $groupSize)
        $manifest.Add($line)
    }
}

$manifest.Add("")
$manifest.Add("## 主要大文件")
$manifest.Add("")
$manifest.Add("| 分区 | 文件 | 大小 MB | 修改时间 |")
$manifest.Add("|---|---|---:|---|")
foreach ($file in ($allFiles | Sort-Object Length -Descending | Select-Object -First 30)) {
    $relative = Get-RelativePath $file.FullName
    $section = Get-Section $relative
    $sizeMb = Format-SizeMB $file.Length
    $mtime = $file.LastWriteTime.ToString("yyyy-MM-dd HH:mm:ss")
    $line = '| `{0}` | `{1}` | {2} | {3} |' -f $section, (Escape-MdCell $relative), $sizeMb, $mtime
    $manifest.Add($line)
}

$manifest.Add("")
$manifest.Add("## 主要大目录")
$manifest.Add("")
$manifest.Add("| 目录 | 文件数 | 总大小 MB |")
$manifest.Add("|---|---:|---:|")
$topDirs = New-Object System.Collections.Generic.List[object]
foreach ($dir in $allDirs) {
    $prefix = $dir.FullName + "\"
    $dirFiles = @($allFiles | Where-Object { $_.FullName.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) })
    if ($dirFiles.Count -eq 0) { continue }
    $dirSize = ($dirFiles | Measure-Object Length -Sum).Sum
    if ($null -eq $dirSize) { $dirSize = 0 }
    $topDirs.Add([PSCustomObject]@{
        Relative = Get-RelativePath $dir.FullName
        Count = $dirFiles.Count
        Size = $dirSize
    })
}
foreach ($dirInfo in ($topDirs | Sort-Object Size -Descending | Select-Object -First 30)) {
    $dirName = $dirInfo.Relative
    $dirCount = $dirInfo.Count
    $dirSizeMb = Format-SizeMB $dirInfo.Size
    $line = '| `{0}` | {1} | {2} |' -f (Escape-MdCell $dirName), $dirCount, $dirSizeMb
    $manifest.Add($line)
}
$manifestPath = Join-Path $OutDir "kb_current_manifest.md"
Set-Content -LiteralPath $manifestPath -Value $manifest -Encoding UTF8

$activeFiles = @($allFiles | Where-Object { @("00_Inbox", "01_Raw_Files", "02_Extracted_MD", "03_Structured_JSON") -contains (Get-Section (Get-RelativePath $_.FullName)) })
$archiveFiles = @($allFiles | Where-Object { (Get-Section (Get-RelativePath $_.FullName)) -eq "99_Archive" })
$trashFiles = @($allFiles | Where-Object { $_.FullName -match "(?i)Trash_Candidates" })
$unclassified = @($fileCatalog | Where-Object { $_.guessed_category -in @("other", "no_extension") })
$hashDuplicateGroups = @($fileCatalog | Where-Object { $_.hash_sha256 } | Group-Object hash_sha256 | Where-Object { $_.Count -gt 1 })
$nameSizeDuplicateGroups = @($fileCatalog | Group-Object file_name, size_bytes | Where-Object { $_.Count -gt 1 })
$rawWithoutMd = @($rawCatalog | Where-Object { [string]::IsNullOrWhiteSpace($_.possible_matched_md) })
$mdWithoutRaw = foreach ($file in $mdFiles) {
    $stem = Normalize-Stem $file.Name
    if (-not $rawStemMap.ContainsKey($stem)) { $file }
}

$plan = @(
    "# 现行知识库索引重建方案",
    "",
    "生成时间：$GeneratedAt",
    "目标目录：C:\AI_System\Codex_Workspace\outputs\kb_review\index_rebuild_dry_run_v2",
    "",
    "## 目标",
    "",
    "为当前 C:\AI_System\Knowledge_Base 建立一套现行索引体系。当前阶段只做 dry-run，不写入 Knowledge_Base/04_Index，不移动、不删除、不覆盖任何知识库文件。",
    "",
    "## 分区范围",
    "",
    "| 分区 | 纳入 catalog | active knowledge | 说明 |",
    "|---|---:|---:|---|",
    '| `00_Inbox` | 是 | 是 | 新文件入口，需单独标记，后续入库前质检。 |',
    '| `01_Raw_Files` | 是 | 是 | PDF、Word、Excel、DWG、图片、PPT、压缩包等原始材料。 |',
    '| `02_Extracted_MD` | 是 | 是 | Markdown 知识正文及 MinerU/WorkBuddy 资产引用。 |',
    '| `03_Structured_JSON` | 是 | 是 | JSON、CSV、YAML、XML、DB 等结构化数据。 |',
    '| `04_Index` | 是 | 否 | 仅作为索引/审计区，不把迁移日志 CSV 当作正式内容索引。 |',
    '| `99_Archive` | 是 | 否 | 归档区，不作为 active knowledge。 |',
    "",
    "## 排除和保护规则",
    "",
    '- `99_Archive` 不计入 active knowledge。',
    '- `99_Archive/Trash_Candidates` 是隔离区，不扫描为主体知识，不生成写入动作。',
    "- 迁移日志、清理日志、冲突日志 CSV 只作为审计记录，不作为正式内容索引。",
    '- MinerU/WorkBuddy 的 `images`、`figures`、`tables`、`equations`、`assets`、`page_images`、`layout_images`、`formula_images` 等资产目录保持原结构，不移动。',
    "- 不破坏 Markdown/JSON 中的相对路径。本阶段只读取文件头部样本和文件元数据。",
    "",
    "## 字段设计",
    "",
    '### `kb_file_catalog.csv`',
    "",
    "全量文件级目录，覆盖 Knowledge_Base 下所有文件。核心字段：相对路径、绝对路径、分区、文件名、扩展名、大小、修改时间、是否归档、是否 active knowledge、推测类别、来源区域、SHA256。",
    "",
    'SHA256 策略：小于 50MB 的文件计算 `hash_sha256`；大文件仅记录大小和修改时间，避免 dry-run 过慢。',
    "",
    '### `kb_markdown_catalog.csv`',
    "",
    '仅覆盖 `02_Extracted_MD` 下 Markdown 文件。通过文件名前缀、首个标题、前 120 行样本推测标题、标准编号、项目名、语言、图片引用、表格和公式模式。',
    "",
    '### `kb_raw_file_catalog.csv`',
    "",
    '仅覆盖 `01_Raw_Files` 下原始文件。按扩展名识别 PDF、Word、Excel、DWG/CAD、图片、PPT、压缩包等，并用规范化文件名尝试匹配可能的 Markdown。',
    "",
    '### `kb_structured_catalog.csv`',
    "",
    '仅覆盖 `03_Structured_JSON` 下 JSON、CSV、YAML、XML、DB 等结构化文件，并尝试匹配相关 Markdown。',
    "",
    "## 后续写入建议",
    "",
    "1. 先人工审阅本 dry-run 输出，尤其是 raw 与 Markdown 的可能缺失匹配。",
    '2. 如确认字段和范围合适，再将 catalog 文件复制或重建到 `Knowledge_Base/04_Index`，文件名建议带生成日期，例如 `kb_file_catalog_20260514.csv`。',
    '3. 正式写入前遵守 no-overwrite 规则：目标文件已存在时追加 `__v2` 或日期后缀。',
    '4. 后续可基于 `kb_markdown_catalog.csv` 重建全文/章节索引数据库，但数据库写入仍应先 dry-run 到 Codex 输出目录验证。'
)
Set-Content -LiteralPath (Join-Path $OutDir "index_rebuild_plan.md") -Value $plan -Encoding UTF8

$summary = @(
    "# 索引重建 Dry-Run v2 汇总报告",
    "",
    "生成时间：$GeneratedAt",
    "",
    "## 核心统计",
    "",
    "| 指标 | 数量 |",
    "|---|---:|",
    ("| 当前 Knowledge_Base 文件总数 | {0} |" -f $allFiles.Count),
    ("| 当前主体知识文件总数 | {0} |" -f $activeFiles.Count),
    ('| 原始文件数量（`01_Raw_Files` 目标类型） | {0} |' -f $rawFiles.Count),
    ('| Markdown 数量（`02_Extracted_MD/*.md`） | {0} |' -f $mdFiles.Count),
    ('| 结构化文件数量（`03_Structured_JSON` 目标类型） | {0} |' -f $structuredFiles.Count),
    ('| 归档文件数量（`99_Archive`） | {0} |' -f $archiveFiles.Count),
    ("| Trash_Candidates 文件数量 | {0} |" -f $trashFiles.Count),
    ("| 未分类文件数量 | {0} |" -f $unclassified.Count),
    ("| 可能重复文件组数（小文件 SHA256） | {0} |" -f $hashDuplicateGroups.Count),
    ("| 可能重复文件组数（文件名+大小） | {0} |" -f $nameSizeDuplicateGroups.Count),
    ("| 可能缺少 Markdown 的原始文件 | {0} |" -f $rawWithoutMd.Count),
    ("| 可能缺少原始文件的 Markdown | {0} |" -f @($mdWithoutRaw).Count),
    "",
    "## 生成文件",
    "",
    '- `index_rebuild_plan.md`',
    '- `kb_current_manifest.md`',
    '- `kb_file_catalog.csv`',
    '- `kb_markdown_catalog.csv`',
    '- `kb_raw_file_catalog.csv`',
    '- `kb_structured_catalog.csv`',
    '- `index_rebuild_summary_report.md`',
    '- `index_rebuild_v2_quality_check.md`',
    "",
    "## 判断",
    "",
    '建议暂不直接写入 `Knowledge_Base/04_Index`。当前 dry-run 已能形成现行索引体系草案，但 raw 与 Markdown 的匹配仍是启发式规则，需要先抽样核对误匹配和漏匹配，再正式写入。',
    "",
    '正式写入建议：确认字段后，将 catalog 和 manifest 以带日期或版本后缀的文件名写入 `Knowledge_Base/04_Index`，避免覆盖既有迁移审计文件；可检索数据库索引应另行 dry-run 重建并验证查询质量。'
)
Set-Content -LiteralPath (Join-Path $OutDir "index_rebuild_summary_report.md") -Value $summary -Encoding UTF8

$unresolvedPattern = '\$sec|\$rel|\$\(|\$\(@\{|Microsoft\.PowerShell\.Commands\.GroupInfo'
$manifestUnresolved = @(Select-String -LiteralPath $manifestPath -Pattern $unresolvedPattern -AllMatches)

$csvChecks = New-Object System.Collections.Generic.List[object]
$expectedCsvs = @(
    @{ Name = "kb_file_catalog.csv"; ExpectedRows = $allFiles.Count },
    @{ Name = "kb_markdown_catalog.csv"; ExpectedRows = $mdFiles.Count },
    @{ Name = "kb_raw_file_catalog.csv"; ExpectedRows = $rawFiles.Count },
    @{ Name = "kb_structured_catalog.csv"; ExpectedRows = $structuredFiles.Count }
)
foreach ($csv in $expectedCsvs) {
    $csvPath = Join-Path $OutDir $csv.Name
    $parseOk = $true
    $rows = @()
    $errorText = ""
    try {
        $rows = @(Import-Csv -LiteralPath $csvPath)
    } catch {
        $parseOk = $false
        $errorText = $_.Exception.Message
    }
    $csvChecks.Add([PSCustomObject]@{
        Name = $csv.Name
        ParseOk = $parseOk
        Rows = $rows.Count
        ExpectedRows = $csv.ExpectedRows
        MatchesExpected = ($parseOk -and $rows.Count -eq $csv.ExpectedRows)
        Error = $errorText
    })
}

$fileRows = @(Import-Csv -LiteralPath (Join-Path $OutDir "kb_file_catalog.csv"))
$activeRows = @($fileRows | Where-Object { $_.is_active_knowledge -eq "True" })
$archiveRows = @($fileRows | Where-Object { $_.section -eq "99_Archive" })
$qualityLines = New-Object System.Collections.Generic.List[string]
$qualityLines.Add("# index_rebuild_dry_run_v2 质量检查")
$qualityLines.Add("")
$qualityLines.Add("生成时间：$GeneratedAt")
$qualityLines.Add("")
$qualityLines.Add("## Manifest 未展开变量检查")
$qualityLines.Add("")
$qualityLines.Add(("| 检查项 | 结果 | 命中行数 |"))
$qualityLines.Add("|---|---|---:|")
$qualityLines.Add(("| 未展开变量或对象表达式 | {0} | {1} |" -f ($(if ($manifestUnresolved.Count -eq 0) { "通过" } else { "失败" })), $manifestUnresolved.Count))
if ($manifestUnresolved.Count -gt 0) {
    $qualityLines.Add("")
    $qualityLines.Add("命中示例：")
    foreach ($hit in ($manifestUnresolved | Select-Object -First 10)) {
        $qualityLines.Add(('- Line {0}: `{1}`' -f $hit.LineNumber, (Escape-MdCell $hit.Line)))
    }
}

$qualityLines.Add("")
$qualityLines.Add("## CSV 解析检查")
$qualityLines.Add("")
$qualityLines.Add("| CSV | 可解析 | 行数 | 预期行数 | 一致 |")
$qualityLines.Add("|---|---|---:|---:|---|")
foreach ($check in $csvChecks) {
    $qualityLines.Add(('| `{0}` | {1} | {2} | {3} | {4} |' -f $check.Name, $check.ParseOk, $check.Rows, $check.ExpectedRows, $check.MatchesExpected))
}

$qualityLines.Add("")
$qualityLines.Add("## 文件数一致性")
$qualityLines.Add("")
$qualityLines.Add("| 检查项 | 扫描统计 | Catalog 统计 | 一致 |")
$qualityLines.Add("|---|---:|---:|---|")
$qualityLines.Add(("| 全量文件数 | {0} | {1} | {2} |" -f $allFiles.Count, $fileRows.Count, ($allFiles.Count -eq $fileRows.Count)))
$qualityLines.Add(("| Active knowledge 文件数 | {0} | {1} | {2} |" -f $activeFiles.Count, $activeRows.Count, ($activeFiles.Count -eq $activeRows.Count)))
$qualityLines.Add(("| Archive 文件数 | {0} | {1} | {2} |" -f $archiveFiles.Count, $archiveRows.Count, ($archiveFiles.Count -eq $archiveRows.Count)))
$qualityLines.Add(("| Markdown 文件数 | {0} | {1} | {2} |" -f $mdFiles.Count, $markdownCatalog.Count, ($mdFiles.Count -eq $markdownCatalog.Count)))
$qualityLines.Add(("| Raw 文件数 | {0} | {1} | {2} |" -f $rawFiles.Count, $rawCatalog.Count, ($rawFiles.Count -eq $rawCatalog.Count)))
$qualityLines.Add(("| Structured 文件数 | {0} | {1} | {2} |" -f $structuredFiles.Count, $structuredCatalog.Count, ($structuredFiles.Count -eq $structuredCatalog.Count)))

$allCsvOk = -not (@($csvChecks | Where-Object { -not $_.MatchesExpected }).Count)
$countsOk = ($allFiles.Count -eq $fileRows.Count) -and ($activeFiles.Count -eq $activeRows.Count) -and ($archiveFiles.Count -eq $archiveRows.Count)
$readyForFormalWrite = ($manifestUnresolved.Count -eq 0) -and $allCsvOk -and $countsOk
$qualityLines.Add("")
$qualityLines.Add("## 正式写入建议")
$qualityLines.Add("")
if ($readyForFormalWrite) {
    $qualityLines.Add("质量检查通过，但仍建议先人工抽样核对 raw 与 Markdown 的启发式匹配结果，再进入正式写入阶段。")
} else {
    $qualityLines.Add("不建议进入正式写入阶段。需先修正本报告中失败的质量检查项。")
}
$qualityLines.Add("")
$qualityLines.Add(("最终建议：{0}" -f ($(if ($readyForFormalWrite) { "可进入人工复核，复核通过后再正式写入" } else { "暂缓正式写入" }))))
Set-Content -LiteralPath (Join-Path $OutDir "index_rebuild_v2_quality_check.md") -Value $qualityLines -Encoding UTF8

Get-ChildItem -LiteralPath $OutDir -File | Sort-Object Name | Select-Object Name, Length, LastWriteTime
