#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Segment large PDFs for MinerU, merge segment outputs, and post-process safely."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from mineru_postprocessor import postprocess_mineru_package


MAX_MINERU_PAGES = 200
SAFE_LARGE_SEGMENT_PAGES = 180
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
JSON_MERGE_FILES = ("content_list.json", "model.json", "layout.json")
DEFAULT_MINERU_DOTENV_PATH = Path(r"C:\AI_System\.env")


@dataclass(frozen=True)
class PageSegment:
    index: int
    start_page: int
    end_page: int

    @property
    def page_count(self) -> int:
        return self.end_page - self.start_page + 1

    @property
    def page_range(self) -> str:
        return f"{self.start_page}-{self.end_page}"

    @property
    def name(self) -> str:
        return f"segment_{self.index:03d}_p{self.start_page:03d}-p{self.end_page:03d}"


def plan_segments(page_count: int) -> list[PageSegment]:
    """Create page ranges that never exceed MinerU's 200-page limit."""
    if page_count < 1:
        raise ValueError("page_count must be greater than zero")
    if page_count <= MAX_MINERU_PAGES:
        return [PageSegment(1, 1, page_count)]
    if page_count <= 400:
        return [
            PageSegment(1, 1, MAX_MINERU_PAGES),
            PageSegment(2, MAX_MINERU_PAGES + 1, page_count),
        ]

    segments = []
    start = 1
    index = 1
    while start <= page_count:
        end = min(start + SAFE_LARGE_SEGMENT_PAGES - 1, page_count)
        segments.append(PageSegment(index, start, end))
        start = end + 1
        index += 1
    return segments


def get_pdf_page_count(pdf_path: str | Path) -> int:
    """Read total PDF pages with pypdf or PyPDF2."""
    path = Path(pdf_path)
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Install pypdf or PyPDF2 to read PDF page counts") from exc

    with path.open("rb") as fh:
        reader = PdfReader(fh)
        return len(reader.pages)


def build_extraction_plan(
    pdf_path: str | Path,
    output_root: str | Path,
    category: str,
    doc_id: str,
    page_count: int | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Build the dry-run/execution plan without touching output files."""
    pdf = Path(pdf_path)
    total_pages = page_count if page_count is not None else get_pdf_page_count(pdf)
    segments = plan_segments(total_pages)
    package_dir = Path(output_root) / Path(category) / doc_id

    segment_rows = []
    for segment in segments:
        segment_dir = package_dir / "segments" / segment.name
        segment_rows.append(
            {
                "index": segment.index,
                "name": segment.name,
                "page_range": segment.page_range,
                "page_count": segment.page_count,
                "output_dir": str(segment_dir),
                "full_md": str(segment_dir / "full.md"),
            }
        )

    return {
        "dry_run": dry_run,
        "pdf": str(pdf),
        "pdf_name": pdf.name,
        "page_count": total_pages,
        "segment_count": len(segments),
        "segments": segment_rows,
        "package_dir": str(package_dir),
        "package_dir_exists": package_dir.exists(),
        "will_generate": {
            "segments": True,
            "merged_full.md": True,
            "full.md": True,
            "metadata.yaml": True,
            "readable.md": True,
            "chunks": True,
            "extraction_report.md": True,
            "segment_merge_report.md": True,
        },
        "risks": [
            "Dry-run does not invoke MinerU and does not create output folders.",
            "Formal execution requires a verified --mineru-command template.",
            "content_list.json/model.json/layout.json are merged structurally; semantic page offsets should be reviewed.",
            "Index_Status stays blocked if clause continuity gaps are detected.",
        ],
    }


def merge_segment_outputs(
    package_dir: str | Path,
    segment_dirs: list[str | Path],
    dry_run: bool = True,
) -> dict[str, Any]:
    """Merge segment full.md files and images into one package."""
    package = Path(package_dir)
    image_dir = package / "images"
    merged_path = package / "merged_full.md"
    full_path = package / "full.md"
    report_path = package / "segment_merge_report.md"

    merged_parts = []
    image_actions = []
    missing = []

    for seg_index, raw_segment_dir in enumerate(segment_dirs, start=1):
        segment_dir = Path(raw_segment_dir)
        full_md = segment_dir / "full.md"
        if not full_md.exists():
            missing.append(str(full_md))
            continue
        content = full_md.read_text(encoding="utf-8")
        content, actions = _rewrite_segment_image_refs(content, segment_dir, image_dir, seg_index, dry_run)
        image_actions.extend(actions)
        merged_parts.append(f"\n\n<!-- BEGIN {segment_dir.name} -->\n\n{content.strip()}\n\n<!-- END {segment_dir.name} -->\n")

    if missing:
        raise FileNotFoundError("Missing segment Markdown files: " + "; ".join(missing))

    merged_content = "\n".join(merged_parts).strip() + "\n"
    json_report = _merge_json_artifacts(package, [Path(path) for path in segment_dirs], dry_run=dry_run)
    report = _segment_merge_report(segment_dirs, image_actions, json_report)
    written = [str(merged_path), str(full_path), str(report_path)]
    written.extend(item["target"] for item in image_actions)
    written.extend(json_report.get("written", []))

    if not dry_run:
        package.mkdir(parents=True, exist_ok=True)
        image_dir.mkdir(parents=True, exist_ok=True)
        merged_path.write_text(merged_content, encoding="utf-8")
        full_path.write_text(merged_content, encoding="utf-8")
        report_path.write_text(report, encoding="utf-8")

    return {
        "status": "dry_run" if dry_run else "merged",
        "package_dir": str(package),
        "merged_full": str(merged_path),
        "full_md": str(full_path),
        "segment_merge_report": str(report_path),
        "image_actions": image_actions,
        "json_merge": json_report,
        "written": written,
        "merged_content": merged_content if dry_run else None,
        "report": report if dry_run else None,
    }


def execute_large_pdf_extraction(
    pdf_path: str | Path,
    output_root: str | Path,
    category: str,
    doc_id: str,
    metadata: dict[str, Any] | None = None,
    dry_run: bool = True,
    mineru_command: str | None = None,
    extractor_model: str = "vlm",
) -> dict[str, Any]:
    """Run the full segmented extraction pipeline."""
    plan = build_extraction_plan(pdf_path, output_root, category, doc_id, dry_run=dry_run)
    package_dir = Path(plan["package_dir"])
    segments = plan_segments(plan["page_count"])

    if dry_run:
        return {"status": "dry_run", "plan": plan}
    if not mineru_command:
        raise ValueError("--mineru-command is required for formal execution")

    package_dir.mkdir(parents=True, exist_ok=True)
    split_results = []
    segment_dirs = []
    for segment in segments:
        segment_dir = package_dir / "segments" / segment.name
        segment_pdf = segment_dir / f"{segment.name}.pdf"
        segment_dir.mkdir(parents=True, exist_ok=True)
        split_pdf_pages(pdf_path, segment_pdf, segment.start_page, segment.end_page)
        _run_mineru(mineru_command, segment_pdf, segment_dir, extractor_model)
        segment_dirs.append(segment_dir)
        split_results.append({"segment": segment.name, "pdf": str(segment_pdf), "output_dir": str(segment_dir)})

    merge_result = merge_segment_outputs(package_dir, segment_dirs, dry_run=False)
    post_result = postprocess_merged_package(
        package_dir,
        pdf_path=pdf_path,
        page_count=plan["page_count"],
        segments=segments,
        metadata=metadata or {},
        extractor_model=extractor_model,
        dry_run=False,
    )
    return {
        "status": "generated",
        "plan": plan,
        "split_results": split_results,
        "merge": merge_result,
        "postprocess": post_result,
    }


def postprocess_merged_package(
    package_dir: str | Path,
    pdf_path: str | Path,
    page_count: int,
    segments: list[PageSegment],
    metadata: dict[str, Any] | None = None,
    extractor_model: str = "vlm",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Post-process a merged large-PDF package through the standard MinerU pipeline."""
    package = Path(package_dir)
    full_md = package / "full.md"
    if not full_md.exists():
        raise FileNotFoundError(f"Missing merged full.md: {full_md}")

    base_metadata = dict(metadata or {})
    base_metadata.update(
        {
            "Doc_ID": base_metadata.get("Doc_ID", package.name),
            "Title": base_metadata.get("Title", package.name),
            "Source": base_metadata.get("Source", Path(pdf_path).name),
            "Source_Path": base_metadata.get("Source_Path", str(pdf_path)),
            "Output_Path": str(package),
            "Segmented": True,
            "Segment_Count": len(segments),
            "Segment_Page_Ranges": [segment.page_range for segment in segments],
            "Merged_From": [f"segments/{segment.name}/full.md" for segment in segments],
            "Page_Count": page_count,
            "Extractor": "MinerU",
            "Extractor_Model": extractor_model,
            "Main_MD": "full.md",
            "Readable_MD": "readable.md",
            "Image_Dir": "images",
            "Chunk_Dir": "chunks",
        }
    )

    result = postprocess_mineru_package(package, metadata=base_metadata, dry_run=dry_run)
    chunks_result = result["chunks"]
    result.update(
        {
            "body_chunk_count": chunks_result.get("counts", {}).get("body", 0),
            "appendix_chunk_count": chunks_result.get("counts", {}).get("appendix", 0),
            "explanation_chunk_count": chunks_result.get("counts", {}).get("clause_explanation", 0),
            "body_continuity": chunks_result.get("body_continuity", {}).get("Status", "UNKNOWN"),
            "explanation_continuity": chunks_result.get("explanation_continuity", {}).get("Status", "UNKNOWN"),
            "appendix_continuity": chunks_result.get("appendix_continuity", {}).get("Status", "UNKNOWN"),
            "index_status": chunks_result.get("index_status", ""),
            "review_status": chunks_result.get("review_status", ""),
        }
    )
    return result


def postprocess_existing_package(
    package_dir: str | Path,
    pdf_path: str | Path | None = None,
    metadata: dict[str, Any] | None = None,
    extractor_model: str = "vlm",
    dry_run: bool = True,
) -> dict[str, Any]:
    """Post-process an existing merged package without splitting PDFs or invoking MinerU."""
    package = Path(package_dir)
    segments = _discover_existing_segments(package)
    if not segments:
        raise FileNotFoundError(f"No segment folders found below {package / 'segments'}")
    page_count = max(segment.end_page for segment in segments)
    base_metadata = dict(metadata or {})
    resolved_pdf_path = pdf_path or base_metadata.get("Source_Path") or base_metadata.get("Source") or ""
    return postprocess_merged_package(
        package,
        pdf_path=resolved_pdf_path,
        page_count=page_count,
        segments=segments,
        metadata=base_metadata,
        extractor_model=extractor_model,
        dry_run=dry_run,
    )


def _discover_existing_segments(package_dir: Path) -> list[PageSegment]:
    segment_root = package_dir / "segments"
    if not segment_root.exists():
        return []
    segments: list[PageSegment] = []
    pattern = re.compile(r"^segment_(?P<index>\d+)_p(?P<start>\d+)-p(?P<end>\d+)$")
    for segment_dir in sorted(path for path in segment_root.iterdir() if path.is_dir()):
        match = pattern.match(segment_dir.name)
        if not match:
            continue
        segments.append(
            PageSegment(
                int(match.group("index")),
                int(match.group("start")),
                int(match.group("end")),
            )
        )
    return sorted(segments, key=lambda segment: segment.index)


def split_pdf_pages(source_pdf: str | Path, target_pdf: str | Path, start_page: int, end_page: int) -> None:
    """Write a 1-based inclusive page range to a segment PDF."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        from PyPDF2 import PdfReader, PdfWriter  # type: ignore

    source = Path(source_pdf)
    target = Path(target_pdf)
    target.parent.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(source))
    writer = PdfWriter()
    for page_number in range(start_page - 1, end_page):
        writer.add_page(reader.pages[page_number])
    with target.open("wb") as fh:
        writer.write(fh)


def _rewrite_segment_image_refs(
    content: str, segment_dir: Path, merged_image_dir: Path, seg_index: int, dry_run: bool
) -> tuple[str, list[dict[str, str]]]:
    image_dir = segment_dir / "images"
    images = sorted(path for path in image_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS) if image_dir.exists() else []
    image_map = {}
    actions = []
    for image_index, image in enumerate(images, start=1):
        target_name = f"seg{seg_index:03d}_image_{image_index:03d}{image.suffix.lower()}"
        target = merged_image_dir / target_name
        image_map[image.name] = f"images/{target_name}"
        image_map[f"images/{image.name}"] = f"images/{target_name}"
        image_map[str(Path("images") / image.name).replace("\\", "/")] = f"images/{target_name}"
        actions.append({"source": str(image), "target": str(target), "markdown_path": f"images/{target_name}"})
        if not dry_run:
            merged_image_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image, target)

    def replace(match: re.Match[str]) -> str:
        alt = match.group("alt")
        target = match.group("target").strip()
        normalized = target.replace("\\", "/")
        new_target = image_map.get(normalized) or image_map.get(Path(normalized).name)
        if not new_target:
            return match.group(0)
        return f"![{alt}]({new_target})"

    rewritten = re.sub(r"!\[(?P<alt>[^\]]*)\]\((?P<target>[^)]+)\)", replace, content)
    return rewritten, actions


def _merge_json_artifacts(package: Path, segment_dirs: list[Path], dry_run: bool) -> dict[str, Any]:
    details = []
    written = []
    for filename in JSON_MERGE_FILES:
        sources = [segment / filename for segment in segment_dirs if (segment / filename).exists()]
        if not sources:
            details.append({"file": filename, "status": "not_found", "sources": []})
            continue
        loaded = []
        for source in sources:
            with source.open("r", encoding="utf-8") as fh:
                loaded.append({"segment": source.parent.name, "data": json.load(fh)})
        if all(isinstance(item["data"], list) for item in loaded):
            merged: Any = []
            for item in loaded:
                merged.extend(item["data"])
            status = "merged_list"
        else:
            merged = {"segments": loaded, "merge_note": "Wrapped segment JSON because structures were not all lists."}
            status = "wrapped_segments"
        target = package / filename
        written.append(str(target))
        details.append({"file": filename, "status": status, "sources": [str(source) for source in sources], "target": str(target)})
        if not dry_run:
            target.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"details": details, "written": written}


def _segment_merge_report(
    segment_dirs: list[str | Path], image_actions: list[dict[str, str]], json_report: dict[str, Any]
) -> str:
    lines = [
        "# Segment Merge Report",
        "",
        f"- Generated_At: {datetime.now().isoformat(timespec='seconds')}",
        f"- Segment_Count: {len(segment_dirs)}",
        f"- Image_Count: {len(image_actions)}",
        "",
        "## Segments",
    ]
    for segment_dir in segment_dirs:
        lines.append(f"- {Path(segment_dir).as_posix()}")
    lines.extend(["", "## Images"])
    for action in image_actions:
        lines.append(f"- {action['source']} -> {action['markdown_path']}")
    lines.extend(["", "## JSON Artifacts"])
    for detail in json_report.get("details", []):
        lines.append(f"- {detail['file']}: {detail['status']}")
    return "\n".join(lines) + "\n"


def _run_mineru(command_template: str, segment_pdf: Path, output_dir: Path, extractor_model: str) -> None:
    command = command_template.format(pdf=str(segment_pdf), output=str(output_dir), model=extractor_model)
    env = _prepare_mineru_subprocess_env()
    token = env.get("MINERU_TOKEN")
    result = subprocess.run(command, shell=True, text=True, capture_output=True, env=env)
    log_path = output_dir / "mineru_command.log"
    log_path.write_text(
        "\n".join(
            [
                f"COMMAND: {_redact_secret(command, token)}",
                "Token detected" if token else "Token missing",
                "",
                "STDOUT:",
                _redact_secret(result.stdout, token),
                "",
                "STDERR:",
                _redact_secret(result.stderr, token),
                "",
            ]
        ),
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise RuntimeError(f"MinerU failed for {segment_pdf}; see {log_path}")


def _prepare_mineru_subprocess_env(env_path: Path = DEFAULT_MINERU_DOTENV_PATH) -> dict[str, str]:
    """Return subprocess env with MINERU_TOKEN from system env, then .env fallback."""
    env = os.environ.copy()
    token = _normalize_secret(env.get("MINERU_TOKEN"))
    if not token:
        token = _read_windows_machine_env_var("MINERU_TOKEN")
    if not token:
        token = _read_windows_user_env_var("MINERU_TOKEN")
    if not token:
        token = _read_dotenv_value(env_path, "MINERU_TOKEN")
    if token:
        env["MINERU_TOKEN"] = token
    else:
        env.pop("MINERU_TOKEN", None)
    return env


def _read_windows_machine_env_var(name: str) -> str | None:
    """Read a Windows system environment variable from HKLM without shelling out."""
    try:
        import winreg
    except ImportError:
        return None

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
        ) as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    return _normalize_secret(value)


def _read_windows_user_env_var(name: str) -> str | None:
    """Read a Windows user environment variable from HKCU without shelling out."""
    try:
        import winreg
    except ImportError:
        return None

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    return _normalize_secret(value)


def _read_dotenv_value(env_path: Path, name: str) -> str | None:
    """Read one key from a .env file without exposing the value."""
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, separator, value = line.partition("=")
        if separator != "=" or key.strip() != name:
            continue
        return _normalize_secret(value)
    return None


def _normalize_secret(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        text = text[1:-1].strip()
    return text or None


def _redact_secret(text: str, secret: str | None) -> str:
    if not text or not secret:
        return text or ""
    return text.replace(secret, "[REDACTED]")


def _print_plan(plan: dict[str, Any]) -> None:
    print("# Large PDF Segment Extraction Plan")
    print(f"PDF: {plan['pdf_name']}")
    print(f"PDF_Path: {plan['pdf']}")
    print(f"Page_Count: {plan['page_count']}")
    print(f"Segment_Count: {plan['segment_count']}")
    print(f"Package_Dir: {plan['package_dir']}")
    print("")
    print("Segments:")
    for segment in plan["segments"]:
        print(f"- {segment['name']}: pages {segment['page_range']} -> {segment['output_dir']}")
    print("")
    print("Will_Generate:")
    for key, value in plan["will_generate"].items():
        print(f"- {key}: {value}")
    print("")
    print("Risks:")
    for risk in plan["risks"]:
        print(f"- {risk}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment large PDFs for MinerU and merge outputs.")
    parser.add_argument("--pdf", help="Input PDF path")
    parser.add_argument("--output-root", help="Root 02_Extracted_MD output path")
    parser.add_argument("--category", help="Category path below output root")
    parser.add_argument("--doc-id", help="Output document folder name")
    parser.add_argument("--page-count", type=int, help="Override page count for planning")
    parser.add_argument("--write", action="store_true", help="Perform formal writes and invoke MinerU")
    parser.add_argument(
        "--postprocess-existing",
        action="store_true",
        help="Only post-process an existing merged package; does not split PDFs or invoke MinerU",
    )
    parser.add_argument("--package-dir", help="Existing merged package path for --postprocess-existing")
    parser.add_argument("--mineru-command", help="Command template, supports {pdf}, {output}, {model}")
    parser.add_argument("--extractor-model", default="vlm", help="MinerU extractor model label")
    parser.add_argument("--metadata-json", help="Optional metadata JSON file")
    args = parser.parse_args()

    metadata = {}
    if args.metadata_json:
        metadata = json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))

    if args.postprocess_existing:
        if not args.package_dir:
            parser.error("--package-dir is required with --postprocess-existing")
        result = postprocess_existing_package(
            args.package_dir,
            pdf_path=args.pdf,
            metadata=metadata,
            extractor_model=args.extractor_model,
            dry_run=not args.write,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    missing = [name for name in ["pdf", "output_root", "category", "doc_id"] if getattr(args, name) is None]
    if missing:
        parser.error("missing required arguments: " + ", ".join(f"--{name.replace('_', '-')}" for name in missing))

    if not args.write:
        plan = build_extraction_plan(
            pdf_path=args.pdf,
            output_root=args.output_root,
            category=args.category,
            doc_id=args.doc_id,
            page_count=args.page_count,
            dry_run=True,
        )
        _print_plan(plan)
        return 0

    result = execute_large_pdf_extraction(
        pdf_path=args.pdf,
        output_root=args.output_root,
        category=args.category,
        doc_id=args.doc_id,
        metadata=metadata,
        dry_run=False,
        mineru_command=args.mineru_command,
        extractor_model=args.extractor_model,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
