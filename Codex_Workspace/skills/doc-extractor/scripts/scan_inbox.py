#!/usr/bin/env python3
"""Scan Inbox - List files awaiting extraction with auto-classification.

Usage: python scan_inbox.py [inbox_path]
Default: INBOX_DIR from _shared/config.py
"""

import sys
import os
from pathlib import Path

# 加载共享路径配置
_SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SKILL_SHARED))
from config import WORKSPACE_ROOT, INBOX_DIR

# 兼容别名
DEFAULT_INBOX = INBOX_DIR

DOC_TYPE_RULES = {
    "Construction_Organization": {"zh": "施工组织设计", "keywords": ["施工组织设计"]},
    "Construction_Method": {"zh": "施工方案", "keywords": ["施工方案", "专项方案"]},
    "Technical_Management": {"zh": "技术管理策划", "keywords": ["技术管理策划", "技术策划"]},
    "Quality_Management": {"zh": "质量策划", "keywords": ["质量策划"]},
    "Technical_Standards": {"zh": "技术规范", "keywords": ["规范", "标准", "GB", "JGJ", "DL", "CECS", "SNI", "ASTM", "ASME", "IEEE", "NFPA", "ACI", "AISC"]},
    "Standard_Drawings": {"zh": "标准图集", "keywords": ["图集", "详图", "节点", "G101", "G329", "G901", "03G", "04G", "05G", "06G", "07G", "08G", "09G", "10G", "11G", "12G", "13G", "14G", "15G", "16G", "17G", "18G", "19G", "20G", "21G", "22G", "23G"]}
}

COUNTRY_RULES = {
    "CN_Standards": {"zh": "中国规范", "patterns": [r"GB\s*/?\s*T?\s*\d", r"JGJ\s*/?\s*T?\s*\d", r"CECS\s*\d", r"CJJ\s*/?\s*T?\s*\d", r"JTG\s*\d", r"JTJ\s*\d", r"中国", r"中华人民共和国"]},
    "ID_Standards": {"zh": "印尼规范", "patterns": [r"SNI\s*\d", r"印尼", r"Indonesia"]},
    "US_Standards": {"zh": "美国规范", "patterns": [r"ASTM\s*[A-Z]?\s*\d", r"ASME\s*[A-Z]?\s*\d", r"IEEE\s*\d", r"NFPA\s*\d", r"ACI\s*\d", r"AISC\s*\d", r"ASCE\s*\d", r"IBC\s*\d", r"NEC\s*\d", r"ANSI\s*/?\s*[A-Z]?\s*\d"]},
    "EU_Standards": {"zh": "欧洲规范", "patterns": [r"EN\s*\d{3,}", r"BS\s*EN\s*\d", r"DIN\s*\d", r"ISO\s*\d", r"IEC\s*\d", r"Eurocode", r"欧洲"]}
}


def classify_document(filename):
    for doc_type_en, rule in DOC_TYPE_RULES.items():
        for kw in rule["keywords"]:
            if kw in filename:
                return doc_type_en, rule["zh"]
    return "Construction_Method", "施工方案"


def classify_country(filename):
    import re
    for country_code, rule in COUNTRY_RULES.items():
        for pattern in rule.get("patterns", []):
            if re.search(pattern, filename, re.IGNORECASE):
                return country_code, rule["zh"]
    return "CN_Standards", "中国规范"


def format_size(size_bytes):
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


def scan_inbox(inbox_path=None):
    if inbox_path is None:
        inbox_path = DEFAULT_INBOX
    inbox = Path(inbox_path)
    if not inbox.exists():
        print(f"错误: 收件箱不存在: {inbox_path}")
        return []
    supported = {'.pdf', '.docx', '.doc', '.pptx', '.ppt'}
    files = []
    for fp in inbox.iterdir():
        if fp.is_file() and fp.suffix.lower() in supported:
            doc_en, doc_zh = classify_document(fp.name)
            cc, cz = ("", "")
            if doc_en == "Technical_Standards":
                cc, cz = classify_country(fp.name)
            files.append({
                'name': fp.name, 'path': str(fp),
                'type': fp.suffix.lower(), 'size': fp.stat().st_size,
                'doc_type_en': doc_en, 'doc_type_zh': doc_zh,
                'country_code': cc, 'country_zh': cz
            })
    return files


def main():
    inbox_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INBOX
    files = scan_inbox(inbox_path)
    if not files:
        print(f"\n[收件箱] {inbox_path}")
        print("状态: 空 (无待处理文件)")
        return
    grouped = {}
    for f in files:
        key = f['doc_type_zh']
        grouped.setdefault(key, []).append(f)
    print(f"\n{'='*70}")
    print(f"  [收件箱] {inbox_path}")
    print(f"  [待处理] {len(files)} 个文件")
    print(f"{'='*70}")
    for dt, flist in grouped.items():
        en = flist[0]['doc_type_en']
        print(f"\n  [{dt}] ({en}) - {len(flist)} 个文件")
        print(f"  {'-'*66}")
        for i, f in enumerate(flist, 1):
            print(f"  {i}. {f['name']}")
            d = f"     格式: {f['type'].upper()} | 大小: {format_size(f['size'])}"
            if f['country_zh']:
                d += f" | 体系: {f['country_zh']}"
            print(d)
    print(f"\n{'='*70}")
    print(f"  合计: {len(files)} 个文件待提取")
    print(f"{'='*70}")


if __name__ == "__main__":
    main()
