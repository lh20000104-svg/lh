"""
MD 文件对比工具 — 对比同一规范的新旧提取版本
用法: python md_compare.py <旧版.md> <新版.md>
输出: 质量评分、覆盖度、乱码、建议
"""

import re, os, sys
from pathlib import Path


def read_md(filepath):
    with open(filepath, encoding='utf-8', errors='replace') as f:
        return f.read()


def strip_yaml(content):
    """去掉 YAML 头和 note 标签"""
    content = re.sub(r'^---\n.*?\n---\n', '', content, flags=re.DOTALL)
    content = re.sub(r'<note>.*?</note>', '', content, flags=re.DOTALL)
    return content


def extract_meta(content):
    """提取 YAML 元数据"""
    m = re.search(r'^---\n(.*?)\n---', content, re.DOTALL)
    meta = {}
    if m:
        for line in m.group(1).split('\n'):
            kv = line.split(':', 1)
            if len(kv) == 2:
                meta[kv[0].strip().lower()] = kv[1].strip()
    return meta


def analyze(body, lang='auto'):
    """分析正文质量"""
    # 自动检测语言
    if lang == 'auto':
        cn = len(re.findall(r'[\u4e00-\u9fff]', body))
        en = len(re.findall(r'[a-zA-Z]{3,}', body))
        lang = 'zh' if cn > en else 'en'

    chars = len(body)
    lines = [l for l in body.split('\n') if l.strip()]
    
    # 乱码检测
    garbage = len(re.findall(r'[锛堛€匸哘ꆣ玙榛]{2,}', body))
    ocr_warning = 'ocr_warning' in body.lower()
    
    # 内容分段
    if lang == 'zh':
        articles = re.findall(r'\d+\.\d+\.\d+', body)
        chapters = re.findall(r'^## \d+', body, re.MULTILINE)
    else:
        articles = re.findall(r'\*\*\d+\.\d+\.\d+\*\*', body)
        chapters = re.findall(r'## PASAL \d+', body, re.IGNORECASE)
    
    # 质量评分
    score = 100
    if chars < 500:
        score -= 40
    if garbage > 0:
        score -= min(50, garbage * 3)
    if ocr_warning:
        score -= 20
    if chars > 1000 and len(lines) / max(chars, 1) < 0.02:
        score -= 15  # 碎片化
    
    return {
        'chars': chars,
        'lines': len(lines),
        'articles': len(articles),
        'chapters': len(chapters),
        'garbage': garbage,
        'ocr_warning': ocr_warning,
        'score': max(0, score),
        'lang': lang,
        'article_range': f'{articles[0]}~{articles[-1]}' if articles else 'N/A',
    }


def compare(old_path, new_path):
    """对比两个 MD 文件"""
    old_raw = read_md(old_path)
    new_raw = read_md(new_path)
    
    old_meta = extract_meta(old_raw)
    new_meta = extract_meta(new_raw)
    
    old_body = strip_yaml(old_raw)
    new_body = strip_yaml(new_raw)
    
    old_info = analyze(old_body)
    new_info = analyze(new_body)
    
    # 章节覆盖度
    old_chs = set(re.findall(r'## (\d+|PASAL \d+)', old_body, re.I))
    new_chs = set(re.findall(r'## (\d+|PASAL \d+)', new_body, re.I))
    if old_chs and new_chs:
        coverage = len(new_chs & old_chs) / len(old_chs) * 100
    else:
        coverage = new_info['chars'] / max(old_info['chars'], 1) * 100
    
    # 输出报告
    print(f"{'='*70}")
    print(f" MD 文件对比报告")
    print(f"{'='*70}")
    print(f" 旧版: {Path(old_path).name}")
    print(f" 新版: {Path(new_path).name}")
    print()
    
    # 基本信息对比
    print(f" {'指标':<16} {'旧版':>12} {'新版':>12}")
    print(f" {'-'*42}")
    print(f" {'文件大小':<16} {os.path.getsize(old_path):>9}B  {os.path.getsize(new_path):>9}B")
    print(f" {'中文字符':<16} {old_info['chars']:>9}  {new_info['chars']:>9}")
    print(f" {'乱码':<16} {old_info['garbage']:>9}  {new_info['garbage']:>9}")
    print(f" {'章节数':<16} {old_info['chapters']:>9}  {new_info['chapters']:>9}")
    print(f" {'条文数':<16} {old_info['articles']:>9}  {new_info['articles']:>9}")
    print(f" {'条文范围':<16} {old_info['article_range']:>12}  {new_info['article_range']}")
    print(f" {'置信度':<16} {old_meta.get('confidence', '?'):>12}  {new_meta.get('confidence', '?'):>12}")
    print(f" {'质量分':<16} {old_info['score']:>9}  {new_info['score']:>9}")
    print()
    
    # 章节覆盖
    if old_chs:
        only_old = sorted(old_chs - new_chs)
        only_new = sorted(new_chs - old_chs)
        print(f" 旧版独有章节: {only_old[:10]}{'...' if len(only_old)>10 else ''}")
        print(f" 新版独有章节: {only_new[:10]}{'...' if len(only_new)>10 else ''}")
    print(f" 覆盖度: {coverage:.1f}%")
    print()
    
    # YAML 差异
    meta_diff = []
    for k in set(list(old_meta.keys()) + list(new_meta.keys())):
        ov = old_meta.get(k, '(无)')
        nv = new_meta.get(k, '(无)')
        if ov != nv:
            meta_diff.append((k, ov, nv))
    if meta_diff:
        print(" YAML 差异:")
        for k, ov, nv in meta_diff:
            print(f"   {k}: {ov} → {nv}")
        print()
    
    # 综合建议
    print(f" === 综合建议 ===")
    if new_info['score'] >= 80 and coverage < 20:
        print(f" 新版质量高({new_info['score']}分)但仅覆盖{coverage:.0f}%，需继续提取剩余内容")
        print(f" 保留两版：旧版兜底 + 新版替换已覆盖部分")
    elif new_info['score'] < old_info['score']:
        print(f" 新版质量({new_info['score']}分)低于旧版({old_info['score']}分)，建议保留旧版")
    elif coverage >= 80 and new_info['score'] >= 80:
        print(f" 新版可替换旧版（覆盖{coverage:.0f}%，质量{new_info['score']}分）")
    elif new_info['score'] >= 80:
        print(f" 新版质量高({new_info['score']}分)，继续提取后替换")
    else:
        print(f" 两版均不理想，建议重新提取")
    
    # 检查新版亮点
    highlights = []
    if 'penjelasan' in new_body.lower() and 'penjelasan' not in old_body.lower():
        highlights.append('含条文说明(PENJELASAN)')
    if new_info['garbage'] == 0 and old_info['garbage'] > 0:
        highlights.append(f'无乱码(旧版{old_info["garbage"]}处)')
    if highlights:
        print(f"\n 新版亮点: {', '.join(highlights)}")
    
    return {'old': old_info, 'new': new_info, 'coverage': coverage}


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("用法: python md_compare.py <旧版.md> <新版.md>")
        sys.exit(1)
    compare(sys.argv[1], sys.argv[2])
