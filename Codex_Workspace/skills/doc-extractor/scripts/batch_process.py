#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Batch Process - Mass document extraction, classification, and archival
Scans 00_Inbox, processes all documents, generates AI KB Markdown, archives originals.

Workflow:
1. Scan Inbox for all supported files
2. Skip Standard_Drawings (图集) - per user preference
3. Deduplicate by file size + name similarity
4. Extract text (auto-OCR for scanned PDFs)
5. Classify (doc type, GB50300, country, language)
6. Generate structured Markdown with YAML header
7. Save .md to 02_AI_KB/<type>/[subdir]/
8. Move original to 01_Archive_PDF/<type>/[subdir]/
9. Generate processing report
"""

import os
import sys
import json
import shutil
import time
import argparse
from pathlib import Path
from datetime import datetime
from dataclasses import asdict

# Import the doc_extractor module
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# file-detector 预检（扫描型大文件分流）
# 注意：file_detector.py 在 file-detector 技能目录，不在 doc-extractor 目录
_FILE_DETECTOR_PATH = os.path.join(
    os.path.dirname(SCRIPT_DIR),  # doc-extractor/
    "..",  # skills/
    "file-detector",
    "scripts"
)
sys.path.insert(0, _FILE_DETECTOR_PATH)
try:
    from file_detector import detect_pdf_type, DetectionResult
    _FILE_DETECTOR_AVAILABLE = True
except ImportError:
    _FILE_DETECTOR_AVAILABLE = False
    DetectionResult = object  # type hint fallback

from doc_extractor import (
    extract_text, classify_document_type, classify_gb50300,
    classify_country, detect_language, get_output_paths, match_project,
    generate_yaml_header, classify_project_info, EXTRACTION_PROMPTS,
    WORKSPACE_ROOT, INBOX_DIR, ARCHIVE_ROOT, AI_KB_ROOT
)
from mineru_postprocessor import postprocess_mineru_package
from config import BATCH_REPORT

# Output report path
REPORT_PATH = BATCH_REPORT

# Files to skip (non-document files in Inbox)
SKIP_EXTENSIONS = {'.exe', '.html', '.tmp', '.log', '.ini', '.cfg'}

# Standard Drawings keywords - SKIP these per user preference
STANDARD_DRAWINGS_SKIP = [
    "G101", "G329", "G901", "图集", "详图",
    "03G", "04G", "05G", "06G", "07G", "08G", "09G", "10G",
    "11G", "12G", "13G", "14G", "15G", "16G", "17G", "18G",
    "19G", "20G", "21G", "22G", "23G"
]


def _safe_move(src: str, dst: str, retries: int = 5, delay: float = 0.5):
    """移动文件，处理文件锁和权限问题。失败时重试，最终降级为复制+删除。"""
    for attempt in range(retries):
        try:
            shutil.move(src, dst)
            return
        except (PermissionError, OSError):
            if attempt < retries - 1:
                time.sleep(delay * (attempt + 1))
            else:
                # 最后尝试：复制后删除
                try:
                    shutil.copy2(src, dst)
                    try:
                        os.unlink(src)
                    except OSError:
                        pass  # 删不掉就算了，已复制成功
                except Exception:
                    pass  # 两者都失败，静默跳过


def should_skip_file(filename):
    """Check if a file should be skipped."""
    ext = Path(filename).suffix.lower()
    if ext in SKIP_EXTENSIONS:
        return True, "非文档文件"
    
    # Skip Standard_Drawings per user preference
    for kw in STANDARD_DRAWINGS_SKIP:
        if kw in filename:
            return True, "标准图集（跳过）"
    
    return False, ""


def reclassify_by_content(filename, doc_type_en, doc_type_zh):
    """Override classification based on filename patterns that the keyword
    matcher gets wrong.
    
    Returns:
        tuple: (doc_type_en, doc_type_zh) - possibly corrected
    """
    # These are textbooks/reference materials about structural engineering,
    # not construction methods/schemes
    textbook_patterns = ["大跨度结构", "多高层结构", "钢筋混凝土结构", "木结构",
                         "钢结构计算", "预应力混凝土"]
    for pat in textbook_patterns:
        if pat in filename:
            return "Technical_Standards", "技术规范"
    
    # 《钢规》= GB50017 钢结构设计规范, not 施工方案
    if "钢规" in filename and ("条文说明" in filename or "正文" in filename):
        return "Technical_Standards", "技术规范"
    
    # 技术措施/设计手册 = Technical_Standards
    if "技术措施" in filename or "设计手册" in filename:
        return "Technical_Standards", "技术规范"
    
    # 表示方法标准
    if "表示方法" in filename and "施工" not in filename:
        return "Technical_Standards", "技术规范"
    
    # 工作细则/审查验收 = Technical_Standards
    if "工作细则" in filename or "审查验收" in filename:
        return "Technical_Standards", "技术规范"
    
    return doc_type_en, doc_type_zh


def find_duplicates(files):
    """Find duplicate files by content hash + standard code + filename.
    
    Strategy:
    1. Content hash (first 8KB) → exact same file, keep largest
    2. Standard code match → same standard different editions, keep latest
    3. Filename with copy indicators → skip copies
    
    Returns:
        set: Indices of files to skip (keep the first/best version)
    """
    import hashlib, re
    
    skip_indices = set()
    n = len(files)
    
    # ---- Level 1: Content hash ----
    hash_groups = {}
    for i in range(n):
        try:
            with open(files[i], 'rb') as f:
                h = hashlib.md5(f.read(8192)).hexdigest()
            hash_groups.setdefault(h, []).append(i)
        except:
            continue
    
    for indices in hash_groups.values():
        if len(indices) > 1:
            # Keep the one with largest file size
            best = max(indices, key=lambda x: files[x].stat().st_size)
            for idx in indices:
                if idx != best:
                    skip_indices.add(idx)
    
    # ---- Level 2: Standard code match ----
    for i in range(n):
        if i in skip_indices: continue
        ci = re.search(r'(GB|JGJ|CJJ|CECS|DL|DB|SNI|YB|SH|SL|JC|JT|JTG)\d{4,6}', 
                        files[i].name.upper().replace(' ','').replace('-',''))
        if not ci: continue
        code_i = ci.group(0)
        for j in range(i + 1, n):
            if j in skip_indices: continue
            cj = re.search(r'(GB|JGJ|CJJ|CECS|DL|DB|SNI|YB|SH|SL|JC|JT|JTG)\d{4,6}', 
                            files[j].name.upper().replace(' ','').replace('-',''))
            if cj and cj.group(0) == code_i:
                # Same standard code → keep the one with larger file size
                if files[i].stat().st_size >= files[j].stat().st_size:
                    skip_indices.add(j)
                else:
                    skip_indices.add(i)
    
    # ---- Level 3: Copy indicators ----
    for i in range(n):
        if i in skip_indices: continue
        for j in range(i + 1, n):
            if j in skip_indices: continue
            if files[i].stat().st_size == files[j].stat().st_size:
                name_i = files[i].stem
                name_j = files[j].stem
                if any(x in name_j for x in ["(1)", "（1）", "副本", "Copy"]) and \
                   not any(x in name_i for x in ["(1)", "（1）", "副本", "Copy"]):
                    skip_indices.add(j)
    
    return skip_indices


def _check_already_in_kb(files, already_skipped):
    """Check if files are already in KB (cross-reference against existing MDs).
    
    Returns set of indices to skip.
    """
    import hashlib, re
    from pathlib import Path
    
    kb = AI_KB_ROOT
    skip = set()
    
    # Collect existing standard codes and stems in KB (one pass)
    kb_codes = set()
    kb_stems = set()
    for md in kb.rglob('*.md'):
        m = re.search(r'(GB|JGJ|CJJ|CECS|DL|DB|SNI)\d{4,6}', md.name.upper().replace(' ','').replace('-',''))
        if m: kb_codes.add(m.group(0))
        kb_stems.add(md.stem[:40].replace(' ', '_').replace('\xa0', ' '))
    
    for idx, f in enumerate(files):
        if idx in already_skipped: continue
        
        # Method 1: standard code match
        m = re.search(r'(GB|JGJ|CJJ|CECS|DL|DB|SNI)\d{4,6}', f.name.upper().replace(' ','').replace('-',''))
        if m and m.group(0) in kb_codes:
            skip.add(idx)
            continue
        
        # Method 2: filename stem match (O(1) lookup)
        stem = f.stem[:40].replace(' ', '_').replace('\xa0', ' ')
        if stem in kb_stems:
            skip.add(idx)
    
    return skip


def _archive_already_has(filepath, archive_dir):
    """Check if file content already exists in archive (8KB hash)."""
    import hashlib
    from pathlib import Path
    try:
        with open(filepath, 'rb') as f:
            h = hashlib.md5(f.read(8192)).hexdigest()
    except:
        return False
    for existing in Path(archive_dir).glob('*'):
        if not existing.is_file(): continue
        try:
            if hashlib.md5(open(existing, 'rb').read(8192)).hexdigest() == h:
                return True
        except:
            continue
    return False


# ============================================================
# Construction Method Noise Reduction
# ============================================================

# Sections to SKIP for Construction_Method / Construction_Organization
# These are pure administrative filler that waste tokens
NOISE_SECTION_PATTERNS = [
    # 编制目的 / Purpose of compilation
    r"^#{0,3}\s*编制目的",
    r"^#{0,3}\s*编制说明",
    # 项目地理位置介绍 / Project location intro
    r"^#{0,3}\s*项目地理位置",
    r"^#{0,3}\s*地理位置",
    r"^#{0,3}\s*自然条件",
    r"^#{0,3}\s*气候条件",
    # 组织架构图 / Organization chart
    r"^#{0,3}\s*组织机构",
    r"^#{0,3}\s*组织架构",
    r"^#{0,3}\s*项目管理机构",
    # 领导小组名单 / Leadership team list
    r"^#{0,3}\s*领导小组",
    r"^#{0,3}\s*安全领导小组",
    r"^#{0,3}\s*质量管理小组",
    r"^#{0,3}\s*应急领导小组",
    # 人员名单 / Personnel lists
    r"^#{0,3}\s*人员名单",
    r"^#{0,3}\s*管理人员配置",
    r"^#{0,3}\s*项目人员",
    # 行政性章节 / Administrative sections
    r"^#{0,3}\s*文明施工",
    r"^#{0,3}\s*环境保护措施*$",
]

# Sections that END a noise block (next real section starts)
# If we're in a noise section, stop skipping when we see one of these
NOISE_END_PATTERNS = [
    r"^#{0,3}\s*施工工艺",
    r"^#{0,3}\s*工艺流程",
    r"^#{0,3}\s*施工方法",
    r"^#{0,3}\s*操作工艺",
    r"^#{0,3}\s*技术要求",
    r"^#{0,3}\s*施工准备",
    r"^#{0,3}\s*材料要求",
    r"^#{0,3}\s*质量控制",
    r"^#{0,3}\s*质量标准",
    r"^#{0,3}\s*验收标准",
    r"^#{0,3}\s*安全措施",
    r"^#{0,3}\s*安全技术",
    r"^#{0,3}\s*危险源",
    r"^#{0,3}\s*应急预案",
    r"^#{0,3}\s*编制依据",
    r"^#{0,3}\s*工程概况",
    r"^#{0,3}\s*施工安排",
    r"^#{0,3}\s*施工部署",
    r"^#{0,3}\s*资源配置",
    r"^#{0,3}\s*进度计划",
    r"^#{0,3}\s*重点难点",
]

# For Construction_Organization, additional noise sections
ORG_NOISE_PATTERNS = [
    r"^#{0,3}\s*项目简介",
    r"^#{0,3}\s*建设单位简介",
    r"^#{0,3}\s*公司简介",
    r"^#{0,3}\s*企业业绩",
    r"^#{0,3}\s*承诺书",
]


def denoise_content(content, doc_type_en):
    """Remove noise sections from Construction_Method and Construction_Organization docs.
    
    Strategy: Line-by-line scan. When a noise section header is detected, skip lines
    until a real section header (from NOISE_END_PATTERNS) is found.
    
    Args:
        content: Raw extracted text content
        doc_type_en: Document type (English folder name)
        
    Returns:
        str: Denoised content
    """
    if doc_type_en not in ("Construction_Method", "Construction_Organization"):
        return content
    
    import re
    
    noise_patterns = NOISE_SECTION_PATTERNS.copy()
    if doc_type_en == "Construction_Organization":
        noise_patterns.extend(ORG_NOISE_PATTERNS)
    
    lines = content.split("\n")
    output_lines = []
    skipping = False
    skip_depth = 0  # Track heading depth of the noise section
    skipped_count = 0
    
    for line in lines:
        stripped = line.strip()
        
        # Check if this line is a section header (starts with # or looks like a header)
        is_header = bool(re.match(r"^#{1,5}\s", stripped))
        # Also detect headers without # marks: short lines that could be section titles
        if not is_header and stripped and len(stripped) < 30:
            # Common Chinese section header patterns: "一、xxx" "1.1 xxx" "（一）xxx"
            is_header = bool(re.match(r"^[一二三四五六七八九十]+、|^\d+[\.\、]|^[（\(][一二三四五六七八九十]+[）\)]|第[一二三四五六七八九十]+[章节条]", stripped))
        
        if is_header:
            # Check if this header starts a noise section
            is_noise = False
            for pattern in noise_patterns:
                if re.search(pattern, stripped):
                    is_noise = True
                    break
            
            if is_noise:
                skipping = True
                skipped_count += 1
                continue
            
            # Check if this header ends the noise section
            if skipping:
                is_end = False
                for pattern in NOISE_END_PATTERNS:
                    if re.search(pattern, stripped):
                        is_end = True
                        break
                
                if is_end:
                    skipping = False
                    output_lines.append(line)
                # If not an end pattern, still in noise section - skip
                continue
            else:
                output_lines.append(line)
        elif skipping:
            # We're in a noise section, skip this line
            continue
        else:
            output_lines.append(line)
    
    result = "\n".join(output_lines)
    if skipped_count > 0:
        # Add a note about denoising
        note = f"\n\n<note>\n📊 降噪处理：已跳过 {skipped_count} 个行政类章节（编制目的/组织架构/领导小组等），保留核心技术内容。\n</note>"
        result = result + note
    
    return result


def generate_ai_kb_markdown(result):
    """Generate the full AI KB Markdown content using extraction prompt + raw content.
    
    For Technical_Standards, this creates a structured extraction following the template.
    For now, we use a "raw preservation" approach: YAML header + structured content
    with XML semantic tags wrapping the key sections.
    
    Args:
        result: Process result dict from doc_extractor.process_document()
        
    Returns:
        str: Full Markdown content ready to write
    """
    content = result["content"]
    doc_type = result["doc_type_en"]
    
    # Remove OCR marker from content body
    content = content.replace("[OCR_EXTRACTED]", "").strip()
    
    # Denoise: skip administrative filler for Construction_Method/Organization
    original_length = len(content)
    content = denoise_content(content, doc_type)
    denoised_length = len(content)
    if original_length != denoised_length:
        print(f"  🔇 降噪: {original_length} → {denoised_length} chars (减少 {original_length - denoised_length} chars)")
    
    # For Technical_Standards: structure the content with XML tags
    if doc_type == "Technical_Standards":
        # Try to identify key sections in the content
        lines = content.split("\n")
        structured_lines = []
        
        for line in lines:
            stripped = line.strip()
            # Detect section headers (common patterns in Chinese standards)
            if stripped and (stripped.startswith("第") and "条" in stripped[:10]):
                structured_lines.append(f"\n<rules>\n{line}\n</rules>")
            elif stripped and any(kw in stripped for kw in ["强制性条文", "必须", "严禁", "不得", "不应"]):
                structured_lines.append(f"\n<caution>\n{line}\n</caution>")
            else:
                structured_lines.append(line)
        
        content = "\n".join(structured_lines)
    
    # Build the full Markdown
    md_content = result["yaml_header"] + "\n\n"
    
    # Add OCR warning note if applicable
    if result["ocr_warning"]:
        md_content += "<note>\n⚠️ 本文档通过 OCR 提取，数值可能存在误差，关键参数请以原版规范为准。\n</note>\n\n"
    
    # Add chunking note if needed
    if result["needs_chunking"]:
        md_content += f"<note>\n本文档原文 {result['content_length']} 字符，超过 15,000 字符阈值。建议按章节分块查阅。\n</note>\n\n"
    
    md_content += content
    
    return md_content


def _extract_review_method_name(content, filename):
    """从联审文件内容中提取被评审的方案名称。"""
    import re
    
    head = content[:3000]
    
    # 1. 从内容提取方案名
    for pat in [
        r'《(.{2,40}?(?:方案|施工组织设计|技术策划|交底))》',
        r'对于?\s*(.{2,40}?(?:方案|施工组织设计|技术策划|交底))\s*(?:进行联审|组织评审|审查)',
        r'方案名称[：:]\s*(.{2,40})',
        r'项目名称[：:]\s*(.{2,30})',
    ]:
        m = re.search(pat, head)
        if m:
            name = m.group(1).strip().replace('/', '-').replace(' ', '_')
            if name not in filename:
                return name
    
    # 2. 从文件名提取
    fn_clean = re.sub(r'\.(pdf|docx?|pptx?)$', '', filename, flags=re.IGNORECASE)
    fn_clean = re.sub(r'第[一二三]次', '', fn_clean)
    fn_clean = re.sub(r'附件\d*[：:]?\s*', '', fn_clean)
    fn_clean = re.sub(r'(联审记录|联审意见|联审纪要)', '', fn_clean)
    fn_clean = fn_clean.strip('_-+：: .')
    if fn_clean and fn_clean not in ('印尼公司', '海外公司', '分公司', '公司级'):
        return fn_clean
    
    # 3. 关键词兜底
    for kw in ['吊篮', '塔吊', '脚手架', '模板', '钢结构', '幕墙', '桩基', '土方', '基坑']:
        if kw in head:
            return kw
    
    return None


def _extract_comments(filepath, md_path, output_dir):
    """E���tra��t Word annotations/comments from .docx and save as review notes.
    
    Args:
        filepath: Path to the .docx file
        md_path: Path to the main extracted MD
        output_dir: Output directory for the review notes
    """
    try:
        import zipfile
        import xml.etree.ElementTree as ET
        
        with zipfile.ZipFile(filepath) as z:
            if 'word/comments.xml' not in z.namelist():
                return
            
            comments_xml = z.read('word/comments.xml')
            root = ET.fromstring(comments_xml)
            ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
            
            comments = []
            for c in root.findall('.//w:comment', ns):
                author = c.get('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}author', '未知')
                text = ''.join(t.text or '' for t in c.findall('.//w:t', ns)).strip()
                if text:
                    comments.append({'author': author, 'text': text})
            
            if not comments:
                return
            
            # Build review notes
            md_name = os.path.splitext(os.path.basename(md_path))[0]
            review_path = os.path.join(output_dir, f"{md_name}_审核意见.md")
            
            lines = [
                f"---",
                f"Type: 审核意见",
                f"Source: {os.path.basename(filepath)}",
                f"Review_Count: {len(comments)}",
                f"---",
                f"",
                f"# 审核意见（批注）",
                f"",
                f"> 以下为文档内批注的自动提取，共 {len(comments)} 条。",
                f"",
            ]
            
            for i, c in enumerate(comments, 1):
                lines.append(f"## {i}. {c['author']}")
                lines.append(f"")
                lines.append(f"{c['text']}")
                lines.append(f"")
            
            with open(review_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
            
            print(f"  💬 提取批注: {len(comments)} 条 → {os.path.basename(review_path)}")
    
    except Exception as e:
        pass  # Silently skip comment extraction failures


def process_single_file(filepath, skip_drawings=True, detection_result=None):
    """Process a single file: extract → classify → generate MD → archive.

    Args:
        filepath: Path to the file
        skip_drawings: Whether to skip Standard_Drawings
        detection_result: Optional DetectionResult from file_detector
                          if provided and decision == 'skip': archive without extract

    Returns:
        dict: Processing result with status
    """
    filepath = Path(filepath)
    filename = filepath.name
    
    start_time = time.time()
    
    # Check if should skip
    should_skip, skip_reason = should_skip_file(filename)
    if should_skip:
        return {"status": "skipped", "reason": skip_reason, "filename": filename}
    
    # Skip drawings if requested
    doc_type_en, doc_type_zh = classify_document_type(filename)
    doc_type_en, doc_type_zh = reclassify_by_content(filename, doc_type_en, doc_type_zh)
    if skip_drawings and doc_type_en == "Standard_Drawings":
        return {"status": "skipped", "reason": "标准图集（跳过）", "filename": filename}

    # file-detector 分流判定：扫描型大文件跳过提取
    if detection_result is not None and detection_result.decision == "skip":
        # 直接归档，不提取内容
        doc_type_en, doc_type_zh = classify_document_type(filename)
        doc_type_en, doc_type_zh = reclassify_by_content(filename, doc_type_en, doc_type_zh)
        paths = get_output_paths(doc_type_en, {"division_code": "", "division_zh": "未分类"}, "")
        os.makedirs(paths["archive_path"], exist_ok=True)
        archive_dest = os.path.join(paths["archive_path"], filename)
        _safe_move(str(filepath), archive_dest)
        return {
            "status": "skipped_scan_large",
            "reason": f"扫描型大文件（估算{detection_result.estimated_total_mins}min > 20min阈值），已归档待后续处理",
            "filename": filename,
            "file_type": detection_result.file_type,
            "page_count": detection_result.page_count,
            "estimated_mins": detection_result.estimated_total_mins,
            "archive_path": archive_dest,
        }

    # Extract text
    try:
        content = extract_text(str(filepath))
        if content.startswith("Error"):
            return {"status": "error", "reason": content, "filename": filename}
    except Exception as e:
        return {"status": "error", "reason": str(e), "filename": filename}
    
    # Detect language
    language = detect_language(content, filename)
    
    # Detect OCR
    ocr_warning = "[OCR_EXTRACTED]" in content
    
    # 扫描质量预检：检测OCR乱码（中文单字间有空格 = 扫描件特征）
    if ocr_warning or (len(content) < 5000 and len(content) > 50):
        import re
        # 单汉字+空格模式计数（正常中文无此特征）
        spaced = len(re.findall(r'(?<=\s)[\u4e00-\u9fff](?=\s)', content))
        # 每100字符超过5个空格分字 → 乱码
        score = spaced / max(1, len(content) / 100)
        if score > 5 or (len(content) < 300 and score > 2):
            print(f"  ⚠️ OCR乱码（空格分字密度:{score:.1f}/100字）→ 待VLM处理")
            return {
                "status": "skipped", "reason": "scan_quality_poor",
                "filename": filename, "ocr_warning": True,
                "char_count": len(content),
            }
    
    # Classify GB50300
    gb50300_result = classify_gb50300(content, filename)
    
    # Extract project name and building type
    project_info = classify_project_info(content, filename)
    project_name = project_info["project_name"]
    building_type = project_info["building_type"]
    if project_name:
        print(f"  [项目] {project_name}")
    if building_type != "其他建筑":
        print(f"  [建筑类型] {building_type}")
    
    # Detect country
    country_code = ""
    if doc_type_en == "Technical_Standards":
        country_code = classify_country(filename, content)
    
    # Generate output paths
    paths = get_output_paths(doc_type_en, gb50300_result, country_code)
    
    # 项目文档：匹配项目名称，路由到 03_CE_Projects
    if doc_type_en == "Project_Document":
        proj = match_project(content, filename)
        if proj:
            paths["ai_kb_path"] = os.path.join(str(AI_KB_ROOT.parent), "03_CE_Projects", f"Project_{proj['folder']}")
            print(f"  📂 归属项目: {proj['cn_short']} ({proj['folder']})")
        else:
            paths["ai_kb_path"] = os.path.join(str(AI_KB_ROOT.parent), "03_CE_Projects", "Project_未分配")
    
    # Generate YAML header
    yaml_header = generate_yaml_header(
        doc_type_en, doc_type_zh, filename, gb50300_result,
        country_code=country_code, language=language,
        ocr_warning=ocr_warning, char_count=len(content),
        project_name=project_name, building_type=building_type
    )
    
    # Generate output filename
    timestamp = datetime.now().strftime("%Y%m%d")
    # Clean filename for output
    safe_name = filepath.stem.replace('\xa0', ' ').replace(" ", "_").replace("（", "(").replace("）", ")")
    
    # 联审文件：从内容中提取方案名，补到文件名里
    if any(k in filepath.name for k in ['联审', '评审', '审查意见', '审核']):
        method_name = _extract_review_method_name(content, filepath.name)
        if method_name:
            safe_name = f"{method_name}_{safe_name}"
            print(f"  🔗 补方案名: {method_name}")
    # 截断超长文件名，避免 Windows 260 字符路径限制
    max_path = 240
    base_dir = paths.get("ai_kb_path", AI_KB_ROOT)
    full_path = os.path.join(base_dir, f"{safe_name}_{timestamp}.md")
    if len(full_path) > max_path:
        overhead = len(full_path) - max_path
        safe_name = safe_name[:max(0, len(safe_name) - overhead - 5)]
        print(f"  ⚠️ 文件名过长，已截断为 {len(safe_name)} 字符")
    output_filename = f"{safe_name}_{timestamp}.md"
    
    # Build result
    result = {
        "doc_type_en": doc_type_en,
        "doc_type_zh": doc_type_zh,
        "filename": filename,
        "content": content,
        "content_length": len(content),
        "language": language,
        "ocr_warning": ocr_warning,
        "needs_chunking": len(content) > 15000,
        "yaml_header": yaml_header,
        "gb50300": gb50300_result,
        "country_code": country_code,
        "ai_kb_path": paths["ai_kb_path"],
        "archive_path": paths["archive_path"],
        "output_filename": output_filename
    }
    
    # Generate Markdown
    md_content = generate_ai_kb_markdown(result)
    
    # Write to AI KB
    os.makedirs(paths["ai_kb_path"], exist_ok=True)
    md_path = os.path.join(paths["ai_kb_path"], output_filename)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    
    # 提取 docx 批注，生成联审建议
    if filepath.suffix.lower() == '.docx':
        _extract_comments(filepath, md_path, paths["ai_kb_path"])
    
    # Move original to Archive (skip if already exists by content hash)
    os.makedirs(paths["archive_path"], exist_ok=True)
    archive_dest = os.path.join(paths["archive_path"], filename)
    if _archive_already_has(filepath, paths["archive_path"]):
        print(f"  📦 归档已存在，跳过")
    else:
        _safe_move(str(filepath), archive_dest)
    
    elapsed = time.time() - start_time
    
    return {
        "status": "success",
        "filename": filename,
        "doc_type": doc_type_zh,
        "gb50300": gb50300_result["division_zh"],
        "gb50300_code": gb50300_result["division_code"],
        "sub_division": gb50300_result["sub_division"],
        "confidence": gb50300_result["confidence"],
        "language": language,
        "ocr_warning": ocr_warning,
        "content_length": len(content),
        "country_code": country_code,
        "project_name": project_name,
        "building_type": building_type,
        "md_path": md_path,
        "archive_path": archive_dest,
        "elapsed_seconds": round(elapsed, 1)
    }


class PrecheckResult:
    """轻量预检结果对象，兼容 DetectionResult 的核心字段"""
    def __init__(self, data: dict):
        self.filepath = data.get("filepath", "")
        self.file_type = data.get("file_type", "未知")
        self.page_count = data.get("page_count", 0)
        self.estimated_total_mins = data.get("estimated_total_mins", 0.0)
        self.decision = data.get("decision", "process")


def load_precheck_results(report_path: str) -> dict:
    """从 file_detector 的 JSON 报告中加载预检结果。

    Args:
        report_path: file_detection_report_*.json 的路径

    Returns:
        dict: filepath_str -> PrecheckResult
    """
    detection_map = {}
    report_dir = Path(report_path)
    if report_dir.is_dir():
        # 目录模式：扫描目录下所有报告文件
        pattern = "file_detection_report_*.json"
        report_files = list(report_dir.glob(pattern))
    elif report_dir.is_file() and report_dir.suffix == ".json":
        report_files = [report_dir]
    else:
        print(f"  ⚠️ 预检报告路径无效: {report_path}")
        return detection_map

    for report_file in report_files:
        try:
            with open(report_file, encoding='utf-8') as f:
                data = json.load(f)
            for item in data.get("results", []):
                fp = item.get("filepath", "")
                if fp:
                    detection_map[fp] = PrecheckResult(item)
        except Exception as e:
            print(f"  ⚠️ 读取预检报告失败 {report_file}: {e}")

    if detection_map:
        skip_count = sum(1 for v in detection_map.values() if v.decision == "skip")
        print(f"[预检结果] 加载完成: {len(detection_map)} 个 PDF，"
              f"其中 {skip_count} 个标记为跳过")
    return detection_map


def batch_process(dry_run=False, skip_large=False, precheck_result=None):
    """Process all files in Inbox.

    Args:
        dry_run: If True, only scan and classify, don't process
        skip_large: If True, run file_detector pre-scan and skip
                    scanned PDFs with estimated processing time > 20 min
        precheck_result: Optional path to file_detector JSON report.
                         When provided, skip internal file_detector scan
                         and use the pre-existing results instead.

    Returns:
        dict: Batch processing report
    """
    # Scan Inbox
    inbox_path = Path(INBOX_DIR)
    all_files = [f for f in inbox_path.iterdir() if f.is_file()]

    # Filter to supported document files only
    supported_exts = {'.pdf', '.doc', '.docx', '.ppt', '.pptx', '.png', '.jpg', '.jpeg', '.bmp', '.tiff', '.tif', '.webp'}
    doc_files = [f for f in all_files if f.suffix.lower() in supported_exts]

    # Skip converted cache directory
    doc_files = [f for f in doc_files if "_converted" not in str(f)]

    # Auto-convert .doc to .docx
    converted = []
    for f in list(doc_files):
        if f.suffix.lower() == '.doc':
            try:
                from doc_extractor import convert_doc_to_docx, CONVERTED_DIR
                docx_path = convert_doc_to_docx(str(f))
                if docx_path and os.path.exists(docx_path):
                    converted.append(Path(docx_path))
                    print(f"  [转换] {f.name} → .docx")
                # Keep .doc in list for processing via extract_text (which also handles .doc)
            except Exception as e:
                print(f"  [转换失败] {f.name}: {e}")
    doc_files.extend(converted)

    print(f"\n{'='*60}")
    print(f"  批量文档处理 - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")
    print(f"  Inbox 文件数: {len(doc_files)}")

    # Find and mark duplicates (within Inbox)
    dup_indices = find_duplicates(doc_files)
    print(f"  检测到重复文件(Inbox内): {len(dup_indices)} 个")
    
    # Find and mark already-in-KB duplicates (跨库去重)
    kb_skip = _check_already_in_kb(doc_files, dup_indices)
    for idx in kb_skip:
        dup_indices.add(idx)
    if kb_skip:
        print(f"  检测到已入库文件: {len(kb_skip)} 个")

    # ---------- file-detector 预检 ----------
    detection_map = {}  # filepath_str -> PrecheckResult
    skip_large_count = 0

    if precheck_result:
        # 优先使用外部传入的预检结果（避免重复调用 file_detector）
        print(f"\n[文件判定] 使用外部预检报告: {precheck_result}")
        detection_map = load_precheck_results(precheck_result)
        skip_large_count = sum(1 for v in detection_map.values() if v.decision == "skip")
    elif skip_large and _FILE_DETECTOR_AVAILABLE:
        # 回退到内部 file_detector 预检
        print(f"\n[文件判定] 正在预检 PDF 类型（跳过阈值: 20分钟）...")
        pdf_files = [f for f in doc_files if f.suffix.lower() == ".pdf"]
        detection_results = {}
        for pdf_file in pdf_files:
            print(f"  判定中: {pdf_file.name}...", end=" ", flush=True)
            dr = detect_pdf_type(str(pdf_file))
            detection_results[str(pdf_file)] = dr
            icon = "🔄" if dr.decision == "process" else "⏭️"
            print(f"{icon} {dr.file_type} | {dr.estimated_total_mins}min | {dr.decision}")
            if dr.decision == "skip":
                skip_large_count += 1
        detection_map = detection_results
        print(f"[文件判定] 预检完成: {len(pdf_files)} 个 PDF，"
              f"将跳过 {skip_large_count} 个大文件扫描件")

    # Process each file
    results = []
    success_count = 0
    error_count = 0
    skipped_count = 0
    skipped_scan_large_count = 0

    for i, filepath in enumerate(doc_files):
        print(f"\n--- [{i+1}/{len(doc_files)}] {filepath.name} ---")

        # Skip duplicates
        if i in dup_indices:
            print(f"  ⏭️  跳过（重复文件）")
            results.append({"status": "skipped", "reason": "重复文件", "filename": filepath.name})
            skipped_count += 1
            continue

        # file-detector 预检结果
        dr = detection_map.get(str(filepath))

        if dry_run:
            # Just classify without processing
            doc_type_en, doc_type_zh = classify_document_type(filepath.name)
            doc_type_en, doc_type_zh = reclassify_by_content(filepath.name, doc_type_en, doc_type_zh)
            should_skip, skip_reason = should_skip_file(filepath.name)
            skip_info = ""
            if dr:
                skip_info = f" [{dr.file_type} | {dr.estimated_total_mins}min | {dr.decision}]"
            if should_skip:
                print(f"  ⏭️  {skip_reason}{skip_info}")
            else:
                print(f"  📄 {doc_type_zh} ({doc_type_en}){skip_info}")
            results.append({
                "status": "classified",
                "filename": filepath.name,
                "doc_type": doc_type_zh,
                "would_skip": should_skip,
                "skip_reason": skip_reason,
                "detection": asdict(dr) if dr else None,
            })
            continue

        # Process for real
        result = process_single_file(filepath, detection_result=dr)
        results.append(result)

        if result["status"] == "success":
            success_count += 1
            print(f"  ✅ {result['doc_type']} | {result['gb50300']} ({result['gb50300_code']}) | {result['content_length']} chars | {result['elapsed_seconds']}s")
            if result["ocr_warning"]:
                print(f"  ⚠️  OCR 提取")
            print(f"  📁 MD → {result['md_path']}")
        elif result["status"] == "skipped":
            skipped_count += 1
            print(f"  ⏭️  {result['reason']}")
        elif result["status"] == "skipped_scan_large":
            skipped_scan_large_count += 1
            print(f"  ⏭️  {result['reason']}")
        else:
            error_count += 1
            print(f"  ❌ {result['reason']}")

    # Summary
    print(f"\n{'='*60}")
    print(f"  处理完成")
    print(f"{'='*60}")
    print(f"  ✅ 成功: {success_count}")
    print(f"  ⏭️  跳过（重复/图集）: {skipped_count}")
    if skip_large:
        print(f"  ⏭️  跳过（扫描型大文件）: {skipped_scan_large_count}")
    print(f"  ❌ 失败: {error_count}")
    print(f"  📄 总计: {len(doc_files)}")

    # Save report
    report = {
        "timestamp": datetime.now().isoformat(),
        "total_files": len(doc_files),
        "success": success_count,
        "skipped": skipped_count,
        "skipped_scan_large": skipped_scan_large_count,
        "errors": error_count,
        "results": results,
    }

    # 追加大文件跳过清单
    if (skip_large or precheck_result) and detection_map:
        skip_large_files = []
        for dr in detection_map.values():
            if dr.decision == "skip":
                if hasattr(dr, 'file_type'):
                    # DetectionResult objects
                    skip_large_files.append(asdict(dr))
                else:
                    # PrecheckResult objects
                    skip_large_files.append({
                        "filepath": dr.filepath,
                        "file_type": dr.file_type,
                        "page_count": dr.page_count,
                        "estimated_total_mins": dr.estimated_total_mins,
                        "decision": dr.decision,
                    })
        report["skip_large_summary"] = {
            "threshold_min": 20,
            "count": len(skip_large_files),
            "files": skip_large_files,
        }

    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n  📊 报告已保存: {REPORT_PATH}")

    return report


if __name__ == "__main__":
    # Fix Windows console encoding
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="批量文档处理：提取、分类、入库并归档 Inbox 文件")
    parser.add_argument("--dry-run", action="store_true", help="仅扫描分类，不实际处理")
    parser.add_argument("--skip-large", action="store_true", help="跳过预检判定为超时的大型扫描件")
    parser.add_argument("--precheck-result", help="file-detector 预检 JSON 报告路径")
    parser.add_argument("--mineru-package", help="Post-process one MinerU package folder")
    parser.add_argument("--write-mineru", action="store_true", help="Actually write MinerU package outputs")
    args = parser.parse_args()

    dry_run = args.dry_run
    skip_large = args.skip_large
    precheck_result = args.precheck_result

    if dry_run:
        print("  [DRY RUN] 仅扫描分类，不实际处理")
    if skip_large:
        print("  [预检模式] 扫描型大文件将跳过提取，直接归档")
    if precheck_result:
        print(f"  [外部预检] 使用预检报告: {precheck_result}")

    if args.mineru_package:
        mineru_dry_run = not args.write_mineru
        if mineru_dry_run:
            print("  [MinerU DRY RUN] preview only; no files will be written")
        report = postprocess_mineru_package(args.mineru_package, dry_run=mineru_dry_run)
        print(f"  Package: {report['package_dir']}")
        print(f"  Would write: {len(report['would_write'])} files")
        print(f"  Chunks: {report['chunks']['chunk_count']}")
        print(f"  Body continuity: {report['chunks']['body_continuity']['Status']}")
        print(f"  Explanation continuity: {report['chunks']['explanation_continuity']['Status']}")
        print(f"  Index_Status: {report['chunks']['index_status']}")
        print(f"  Review_Status: {report['chunks']['review_status']}")
        print(f"  Allow body test index: {report['chunks']['allow_body_test_index']}")
        sys.exit(0)

    report = batch_process(dry_run=dry_run, skip_large=skip_large, precheck_result=precheck_result)
