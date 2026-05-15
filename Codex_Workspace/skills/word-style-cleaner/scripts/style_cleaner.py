"""
Word 样式清理与归一工具
用法: python style_cleaner.py <input.docx> [选项]

功能:
  1. 诊断: 列出样式使用统计、识别需要归一的样式组
  2. 样式归一: 按功能类别合并同类段落到统一样式
  3. TOC 清除: 删除 TOC 域段落 + 样式定义 + 域代码
  4. 清理: 删除未使用样式 + customizations.xml + 修复 Char 样式
  5. 验证: 确认归一结果满足标准
"""

import zipfile
import shutil
import os
import sys
import argparse
from collections import Counter, OrderedDict
from lxml import etree
from copy import deepcopy

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def parse_docx(path):
    """Read docx, return dict of {internal_path: etree.Element or bytes}."""
    parts = {}
    with zipfile.ZipFile(path, 'r') as z:
        for name in z.namelist():
            try:
                parts[name] = etree.fromstring(z.read(name))
            except Exception:
                parts[name] = z.read(name)
    return parts


def write_docx(path, parts):
    """Write parts back to docx."""
    tmp = path + '.tmp'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zout:
        for name, content in parts.items():
            if isinstance(content, etree._Element):
                zout.writestr(name, etree.tostring(
                    content, xml_declaration=True, encoding='UTF-8', standalone=True))
            else:
                zout.writestr(name, content)
    if os.path.exists(path):
        os.remove(path)
    shutil.move(tmp, path)


def get_all_styles(styles_tree):
    """Return OrderedDict of {styleId: {name, type, link, basedOn, element}}."""
    styles = OrderedDict()
    for style in styles_tree.iter(f'{{{W}}}style'):
        sid = style.get(f'{{{W}}}styleId', '')
        name_el = style.find(f'{{{W}}}name')
        name = name_el.get(f'{{{W}}}val', '') if name_el is not None else ''
        stype = style.get(f'{{{W}}}type', '')
        link = style.get(f'{{{W}}}link', '')
        based_on_el = style.find(f'{{{W}}}basedOn')
        based_on = based_on_el.get(f'{{{W}}}val', '') if based_on_el is not None else ''
        styles[sid] = {
            'name': name, 'type': stype, 'link': link,
            'basedOn': based_on, 'element': style
        }
    return styles


def get_used_styles(doc_tree):
    """Return Counter of styleId usage in paragraphs."""
    used = Counter()
    for p in doc_tree.iter(f'{{{W}}}p'):
        ppr = p.find(f'{{{W}}}pPr')
        if ppr is not None:
            ps = ppr.find(f'{{{W}}}pStyle')
            if ps is not None:
                used[ps.get(f'{{{W}}}val', '')] += 1
    return used


def diagnose(docx_path, parts=None):
    """Print diagnostic info and return structured results."""
    if parts is None:
        parts = parse_docx(docx_path)

    styles_tree = parts.get('word/styles.xml')
    doc_tree = parts.get('word/document.xml')

    if styles_tree is None:
        print("ERROR: styles.xml not found")
        return None

    all_styles = get_all_styles(styles_tree)
    used_styles = get_used_styles(doc_tree) if doc_tree else Counter()
    total_paras = sum(1 for _ in doc_tree.iter(f'{{{W}}}p')) if doc_tree else 0

    # TOC detection
    toc_paras = []
    for p in doc_tree.iter(f'{{{W}}}p') if doc_tree else []:
        ppr = p.find(f'{{{W}}}pPr')
        if ppr is not None:
            ps = ppr.find(f'{{{W}}}pStyle')
            if ps is not None:
                val = ps.get(f'{{{W}}}val', '')
                if 'toc' in val.lower():
                    texts = []
                    for t in p.iter(f'{{{W}}}t'):
                        if t.text:
                            texts.append(t.text)
                    toc_paras.append(val)

    # Identify style groups (same name, different styleId)
    name_to_ids = {}
    for sid, info in all_styles.items():
        n = info['name']
        if n not in name_to_ids:
            name_to_ids[n] = []
        name_to_ids[n].append(sid)

    # Groups with multiple IDs
    dup_groups = {n: ids for n, ids in name_to_ids.items() if len(ids) > 1}

    print("=" * 65)
    print(f"  样式诊断: {os.path.basename(docx_path)}")
    print("=" * 65)
    print(f"\n  总段落数: {total_paras}")
    print(f"  样式定义: {len(all_styles)}")
    print(f"  被使用的样式: {len(used_styles)}")

    print(f"\n--- 段落样式使用统计 ---")
    no_style_count = total_paras - sum(used_styles.values())
    for sid, count in used_styles.most_common():
        info = all_styles.get(sid, {})
        name = info.get('name', '(未定义)')
        marker = ' [TOC]' if 'toc' in sid.lower() else ''
        print(f"  {sid:30s} = '{name}' : {count}{marker}")
    if no_style_count > 0:
        print(f"  {'(无样式)':30s} : {no_style_count}")

    # Duplicate style names
    if dup_groups:
        print(f"\n--- 同名不同ID的样式 ({len(dup_groups)} 组) ---")
        for name, ids in dup_groups.items():
            usage = {sid: used_styles.get(sid, 0) for sid in ids}
            total = sum(usage.values())
            if total > 0:
                usage_str = ', '.join(f'{sid}({c})' for sid, c in usage.items() if c > 0)
                zero = [sid for sid, c in usage.items() if c == 0]
                zero_str = f' [+{len(zero)}未使用]' if zero else ''
                print(f"  '{name}': {usage_str}{zero_str}")
            else:
                print(f"  '{name}': {', '.join(ids)} (均未使用)")

    # TOC
    if toc_paras:
        print(f"\n--- TOC 段落: {len(toc_paras)} 个 (样式: {Counter(toc_paras).most_common()}) ---")

    toc_style_ids = [sid for sid, info in all_styles.items()
                     if 'toc' in sid.lower() or 'toc' in info['name'].lower()]
    if toc_style_ids:
        print(f"  TOC 样式定义: {toc_style_ids}")

    # Customizations
    if 'word/customizations.xml' in parts:
        print(f"\n  ⚠ customizations.xml 存在")

    # Char integrity
    linked_chars = set()
    for sid, info in all_styles.items():
        if info['link']:
            linked_chars.add(info['link'])
    missing = [c for c in linked_chars if c not in all_styles]
    if missing:
        print(f"\n  ⚠ 缺失的 Char 样式: {missing}")

    # Unused
    unused_paragraph = [sid for sid in all_styles
                        if sid not in used_styles
                        and all_styles[sid]['type'] == 'paragraph'
                        and sid not in linked_chars]
    if unused_paragraph:
        print(f"\n--- 未使用的段落样式 ({len(unused_paragraph)}) ---")
        for sid in unused_paragraph:
            info = all_styles[sid]
            print(f"  {sid:30s} = '{info['name']}'")

    print()
    return {
        'all_styles': all_styles,
        'used_styles': used_styles,
        'toc_paras': toc_paras,
        'dup_groups': dup_groups,
        'linked_chars': linked_chars,
    }


def build_unify_map(all_styles, used_styles, template_styles=None):
    """Build style unification map: old_styleId → target_styleId.

    Rules:
    - If multiple styleIds share the same name, merge to the one with most usage
    - Recognize common aliases for standard styles
    """
    unify_map = {}

    # Group by name
    name_to_ids = {}
    for sid, info in all_styles.items():
        n = info['name']
        if n not in name_to_ids:
            name_to_ids[n] = []
        name_to_ids[n].append(sid)

    # For each name with multiple IDs, pick the one with most usage
    for name, ids in name_to_ids.items():
        if len(ids) <= 1:
            continue
        # Pick target: most used, or first if all zero
        usage = {sid: used_styles.get(sid, 0) for sid in ids}
        target = max(ids, key=lambda s: usage.get(s, 0))
        for sid in ids:
            if sid != target:
                unify_map[sid] = target

    # Alias mapping: common variant names → standard name
    aliases = {
        # heading → 级标题
        'heading 1': '1级标题', 'Heading 1': '1级标题', '标题 1': '1级标题', '标题1': '1级标题',
        'heading 2': '2级标题', 'Heading 2': '2级标题', '标题 2': '2级标题', '标题2': '2级标题',
        'heading 3': '3级标题', 'Heading 3': '3级标题', '标题 3': '3级标题', '标题3': '3级标题',
        'heading 4': '4级标题', 'Heading 4': '4级标题',
        # 正文
        'Body Text': 'Normal', '正文': 'Normal', 'Normal (Web)': 'Normal',
        # 图名
        '图片标题': '图名', 'Figure Caption': '图名',
        # 表名
        '表格标题': '表名', 'Table Caption': '表名',
        # 表内文字
        '表内文字': '表内居中文字', '表格内文字': '表内居中文字',
        '表内不居中': '表内不成段文字', '表格内不居中': '表内不成段文字',
        '居中文字': '表内居中文字',
    }

    # Build name → styleId for standard names
    name_to_target_id = {}
    for sid, info in all_styles.items():
        n = info['name']
        if n not in name_to_target_id:
            name_to_target_id[n] = sid

    # Apply aliases
    for alias_name, standard_name in aliases.items():
        if alias_name in name_to_ids and alias_name != standard_name:
            # Check if standard name exists
            if standard_name in name_to_ids:
                target_id = max(name_to_ids[standard_name],
                                key=lambda s: used_styles.get(s, 0))
                for sid in name_to_ids[alias_name]:
                    if sid not in unify_map:  # Don't override same-name merges
                        unify_map[sid] = target_id

    return unify_map


def remove_toc(doc_tree, styles_tree):
    """Remove TOC paragraphs and style definitions."""
    removed_paras = 0
    removed_styles = 0

    # Remove paragraphs with TOC style
    for p in list(doc_tree.iter(f'{{{W}}}p')):
        ppr = p.find(f'{{{W}}}pPr')
        if ppr is not None:
            ps = ppr.find(f'{{{W}}}pStyle')
            if ps is not None:
                val = ps.get(f'{{{W}}}val', '')
                if 'toc' in val.lower():
                    parent = p.getparent()
                    if parent is not None:
                        parent.remove(p)
                        removed_paras += 1

    # Remove TOC style definitions
    for style in list(styles_tree.iter(f'{{{W}}}style')):
        sid = style.get(f'{{{W}}}styleId', '')
        name_el = style.find(f'{{{W}}}name')
        name = name_el.get(f'{{{W}}}val', '') if name_el is not None else ''
        if 'toc' in sid.lower() or 'toc' in name.lower():
            styles_tree.remove(style)
            removed_styles += 1

    print(f"  删除 TOC 段落: {removed_paras}")
    print(f"  删除 TOC 样式定义: {removed_styles}")
    return removed_paras, removed_styles


def apply_unify(doc_tree, styles_tree, unify_map, template_styles_tree=None):
    """Apply unification map: replace paragraph refs + inject missing styles."""
    replaced = 0

    existing_ids = set()
    for style in styles_tree.iter(f'{{{W}}}style'):
        existing_ids.add(style.get(f'{{{W}}}styleId', ''))

    # Replace paragraph references
    for p in doc_tree.iter(f'{{{W}}}p'):
        ppr = p.find(f'{{{W}}}pPr')
        if ppr is not None:
            ps = ppr.find(f'{{{W}}}pStyle')
            if ps is not None:
                val = ps.get(f'{{{W}}}val', '')
                if val in unify_map:
                    ps.set(f'{{{W}}}val', unify_map[val])
                    replaced += 1

    print(f"  替换段落样式引用: {replaced}")

    # Inject missing target styles from template
    target_ids_needed = set(unify_map.values()) - existing_ids
    if target_ids_needed and template_styles_tree is not None:
        for style in template_styles_tree.iter(f'{{{W}}}style'):
            sid = style.get(f'{{{W}}}styleId', '')
            if sid in target_ids_needed:
                # Avoid ID conflict
                final_id = sid
                if sid in existing_ids:
                    final_id = sid + '_merged'
                    # Update map and paragraph refs
                    for old, target in list(unify_map.items()):
                        if target == sid:
                            unify_map[old] = final_id
                    for p in doc_tree.iter(f'{{{W}}}p'):
                        ppr = p.find(f'{{{W}}}pPr')
                        if ppr is not None:
                            ps = ppr.find(f'{{{W}}}pStyle')
                            if ps is not None and ps.get(f'{{{W}}}val', '') == sid:
                                ps.set(f'{{{W}}}val', final_id)
                    style_clone = deepcopy(style)
                    style_clone.set(f'{{{W}}}styleId', final_id)
                    styles_tree.append(style_clone)
                    print(f"  ⚠ ID冲突，注入为 {final_id}")
                else:
                    styles_tree.append(deepcopy(style))
                target_ids_needed.discard(sid)
        print(f"  从模板注入样式: {len(set(unify_map.values()) - target_ids_needed - existing_ids)}")
    elif target_ids_needed:
        print(f"  ⚠ 以下目标样式缺失且无模板: {target_ids_needed}")

    # Print mapping
    print(f"\n  归一映射:")
    for old, new in sorted(unify_map.items()):
        print(f"    {old:30s} → {new}")

    return replaced


def remove_unused(styles_tree, used_styles):
    """Remove unused paragraph/character style definitions."""
    # Collect linked Char styleIds
    linked_chars = set()
    for style in styles_tree.iter(f'{{{W}}}style'):
        link = style.get(f'{{{W}}}link', '')
        if link:
            linked_chars.add(link)

    removed = 0
    for style in list(styles_tree.iter(f'{{{W}}}style')):
        sid = style.get(f'{{{W}}}styleId', '')
        stype = style.get(f'{{{W}}}type', '')
        name_el = style.find(f'{{{W}}}name')
        name = name_el.get(f'{{{W}}}val', '') if name_el is not None else ''

        # Keep if: used by paragraphs, linked Char, system style, table/numbering type
        if sid in used_styles:
            continue
        if sid in linked_chars:
            continue
        if stype in ('table', 'numbering'):
            continue
        if name in ('Default Paragraph Font', 'Normal Table', 'No List',
                     'Normal Indent', 'List Paragraph'):
            continue

        styles_tree.remove(style)
        removed += 1

    print(f"  删除未使用样式: {removed}")
    return removed


def remove_customizations(parts):
    """Remove customizations.xml and its relationship."""
    removed = False
    if 'word/customizations.xml' in parts:
        del parts['word/customizations.xml']
        removed = True
        print("  删除 customizations.xml")

    rels = parts.get('word/_rels/document.xml.rels')
    if isinstance(rels, etree._Element):
        for rel in list(rels):
            target = rel.get('Target', '')
            if 'customizations' in target:
                rels.remove(rel)
                print(f"  删除 rels: {target}")
                removed = True
    return removed


def fix_char_styles(styles_tree):
    """Inject missing Char styles that are linked by paragraph styles."""
    existing = set()
    for style in styles_tree.iter(f'{{{W}}}style'):
        existing.add(style.get(f'{{{W}}}styleId', ''))

    fixed = 0
    for style in styles_tree.iter(f'{{{W}}}style'):
        link = style.get(f'{{{W}}}link', '')
        if link and link not in existing:
            char_style = etree.SubElement(styles_tree, f'{{{W}}}style')
            char_style.set(f'{{{W}}}type', 'character')
            char_style.set(f'{{{W}}}styleId', link)

            name_el = style.find(f'{{{W}}}name')
            p_name = name_el.get(f'{{{W}}}val', '') if name_el is not None else ''
            name = etree.SubElement(char_style, f'{{{W}}}name')
            name.set(f'{{{W}}}val', p_name + ' Char')

            existing.add(link)
            fixed += 1
            print(f"  修复: {link} ('{p_name} Char')")

    return fixed


def verify(styles_tree, doc_tree):
    """Verify unification results."""
    all_styles = get_all_styles(styles_tree)
    used = get_used_styles(doc_tree)
    total_paras = sum(1 for _ in doc_tree.iter(f'{{{W}}}p'))

    # Build name→used_ids map
    name_used = {}
    for sid, count in used.items():
        info = all_styles.get(sid, {})
        name = info.get('name', '(未定义)')
        if name not in name_used:
            name_used[name] = []
        name_used[name].append((sid, count))

    print("\n" + "=" * 65)
    print("  验证结果")
    print("=" * 65)

    no_style = total_paras - sum(used.values())
    print(f"\n  总段落: {total_paras}, 有样式: {sum(used.values())}, 无样式: {no_style}")

    issues = []
    for name, entries in name_used.items():
        if len(entries) > 1:
            total = sum(c for _, c in entries)
            detail = ', '.join(f'{sid}({c})' for sid, c in entries)
            issues.append(f"'{name}' 仍有多ID: {detail}")
            print(f"  ⚠ {name}: {detail} (共{total}段)")

    if not issues:
        print("  ✅ 所有样式已归一，每种名称只对应一个 styleId")

    # Check for TOC
    toc_used = {sid: c for sid, c in used.items() if 'toc' in sid.lower()}
    if toc_used:
        print(f"  ⚠ 仍有 TOC 样式被使用: {toc_used}")
    else:
        print("  ✅ 无 TOC 样式残留")

    # Check Char integrity
    linked = set()
    for style in styles_tree.iter(f'{{{W}}}style'):
        link = style.get(f'{{{W}}}link', '')
        if link:
            linked.add(link)
    existing = set(s.get(f'{{{W}}}styleId', '') for s in styles_tree.iter(f'{{{W}}}style'))
    missing = linked - existing
    if missing:
        print(f"  ⚠ 缺失 Char 样式: {missing}")
    else:
        print("  ✅ Char 样式完整")

    print()
    return len(issues) == 0 and not toc_used and not missing


def main():
    parser = argparse.ArgumentParser(description='Word 样式清理与归一工具')
    parser.add_argument('input', help='输入 docx 文件路径')
    parser.add_argument('--template', help='参考模板 docx（注入标准样式定义）')
    parser.add_argument('--replace', help='自定义替换映射 (格式: old1:new1,old2:new2)')
    parser.add_argument('--unify', action='store_true', help='自动归一同名样式')
    parser.add_argument('--remove-toc', action='store_true', help='删除 TOC 段落和样式')
    parser.add_argument('--remove-unused', action='store_true', help='删除未使用样式')
    parser.add_argument('--remove-customizations', action='store_true', help='删除 customizations.xml')
    parser.add_argument('--fix-char', action='store_true', help='修复缺失 Char 样式')
    parser.add_argument('--diagnose-only', action='store_true', help='仅诊断')
    parser.add_argument('--output', help='输出路径（默认覆盖）')
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"ERROR: 文件不存在: {args.input}")
        sys.exit(1)

    output = args.output or args.input
    print(f"输入: {args.input}")
    print(f"输出: {output}")

    parts = parse_docx(args.input)

    template_parts = None
    template_styles = None
    if args.template:
        print(f"模板: {args.template}")
        template_parts = parse_docx(args.template)
        template_styles = template_parts.get('word/styles.xml')

    # Phase 1: Diagnose
    diag = diagnose(args.input, parts)

    if args.diagnose_only:
        sys.exit(0)

    # If no action flags, default to full cleanup
    do_unify = args.unify
    do_toc = args.remove_toc
    do_unused = args.remove_unused
    do_cust = args.remove_customizations
    do_char = args.fix_char

    if not any([do_unify, do_toc, do_unused, do_cust, do_char, args.replace]):
        # Default: full cleanup
        do_unify = True
        do_toc = True
        do_unused = True
        do_cust = True
        do_char = True

    doc_tree = parts.get('word/document.xml')
    styles_tree = parts.get('word/styles.xml')

    all_styles = get_all_styles(styles_tree)
    used_styles = get_used_styles(doc_tree)

    # Phase 2: Custom replace
    if args.replace:
        print("\n[自定义替换]")
        custom_map = {}
        for pair in args.replace.split(','):
            if ':' in pair:
                old, new = pair.split(':', 1)
                custom_map[old.strip()] = new.strip()
        apply_unify(doc_tree, styles_tree, custom_map, template_styles)
        # Refresh used styles
        used_styles = get_used_styles(doc_tree)

    # Phase 2b: Auto unify
    if do_unify:
        print("\n[样式归一]")
        unify_map = build_unify_map(all_styles, used_styles, template_styles)
        if unify_map:
            apply_unify(doc_tree, styles_tree, unify_map, template_styles)
            used_styles = get_used_styles(doc_tree)
        else:
            print("  无需归一（每个样式名只对应一个 styleId）")

    # Phase 3: TOC
    if do_toc:
        print("\n[TOC 清除]")
        remove_toc(doc_tree, styles_tree)
        used_styles = get_used_styles(doc_tree)

    # Phase 4: Fix Char
    if do_char:
        print("\n[Char 样式修复]")
        fix_char_styles(styles_tree)

    # Phase 5: Remove unused
    if do_unused:
        print("\n[清理未使用样式]")
        remove_unused(styles_tree, used_styles)

    # Phase 6: Remove customizations
    if do_cust:
        print("\n[清理 customizations]")
        remove_customizations(parts)

    # Write
    print(f"\n写入: {output}")
    write_docx(output, parts)

    # Verify
    parts2 = parse_docx(output)
    verify(parts2.get('word/styles.xml'), parts2.get('word/document.xml'))

    print("完成!")


if __name__ == '__main__':
    main()
