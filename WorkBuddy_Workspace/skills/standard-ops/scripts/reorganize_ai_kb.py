"""
规范 MD 文件归位脚本
- 将 02_AI_KB 根目录散落的规范 MD 移入 Technical_Standards/CN_Standards/{division}/
- 补全 YAML header 中的 Standard_Type 和 Standard_System 标签
- 仅处理含规范编号（GB/JGJ/CJJ/DB 等）的 MD，不碰其他文件
"""

import os
import re
import sys
import shutil
from pathlib import Path
from datetime import datetime

# 添加 doc_extractor 脚本路径
_DOC_EXTRACTOR = Path(__file__).resolve().parents[2] / "doc-extractor" / "scripts"
sys.path.insert(0, str(_DOC_EXTRACTOR))
from doc_extractor import detect_standard_type, classify_standard_by_code

# 工作区路径
KB_ROOT = Path("C:/WorkBuddy_Workspace/02_Domains/Civil_Engineering/01_CE_Knowledge_Base/02_AI_KB")
TARGET_DIR = KB_ROOT / "Technical_Standards" / "CN_Standards"

# 白名单：规范编号模式（用于判断是否属于规范文件）
STANDARD_PATTERNS = [
    r'\bGB[-\s/]?[T]?\s*\d',
    r'\bJGJ[-\s/]?[T]?\s*\d',
    r'\bCJJ[-\s/]?\s*\d',
    r'\bDBJ?[-\s/]?\d',
    r'\bDG[J]?[-\s/]?\d',
    r'\bYB[-\s/]?\d',
    r'\bTCECS[-\s]?\d',
    r'\bASTM\b',
    r'\bEN[-\s]?\d',
    r'\bSNI[-\s]?\d',
]


def is_standard_md(filename: str) -> bool:
    """判断 MD 文件是否为规范文件"""
    upper = filename.upper()
    for pattern in STANDARD_PATTERNS:
        if re.search(pattern, upper):
            return True
    return False


def update_yaml_header(filepath: Path, standard_type: str, division_code: str) -> str:
    """更新 MD 文件的 YAML header，添加 Standard_Type 和 Standard_System 标签"""
    with open(filepath, encoding='utf-8') as f:
        content = f.read()

    # 检测是否已有 YAML header
    if content.startswith('---'):
        # 找到 YAML 结束的第二个 ---
        end_idx = content.index('---', 3)
        yaml_block = content[3:end_idx].strip()
        remaining = content[end_idx + 3:]

        # 添加缺失的标签
        new_tags = []
        if 'Standard_System' not in yaml_block:
            new_tags.append('Standard_System: 中国规范')
        if 'Standard_Type' not in yaml_block:
            new_tags.append(f'Standard_Type: {standard_type}')
        if 'GB50300_Code' not in yaml_block:
            new_tags.append(f'GB50300_Code: {division_code}')
        if 'Division' not in yaml_block:
            new_tags.append(f'Division: 自动分类')
        if 'Discipline' not in yaml_block:
            disc_map = {
                "01_Foundation": "岩土/基础", "02_Structure": "结构",
                "03_Architecture": "建筑", "04_Roofing": "建筑",
                "05_Electrical": "机电/电气", "05_MEP": "机电",
                "06_HVAC": "机电/暖通", "07_Plumbing": "机电/给排水",
                "09_Safety": "消防/安全", "10_Energy": "节能",
                "99_General": "通用"
            }
            new_tags.append(f'Discipline: {disc_map.get(division_code, "通用")}')

        if new_tags:
            yaml_block = yaml_block.rstrip() + '\n' + '\n'.join(new_tags)
            content = f'---\n{yaml_block}\n---{remaining}'
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content)
            return f"   ✅ 补标签: {', '.join(new_tags)}"
        return "   ✅ 标签已完整"
    else:
        return "   ⚠️ 无 YAML header，跳过"


def main():
    print("=" * 60)
    print("  02_AI_KB 规范 MD 归位")
    print("=" * 60)

    # 扫描根目录 MD 文件
    md_files = list(KB_ROOT.glob("*.md"))
    standard_files = [f for f in md_files if is_standard_md(f.name)]
    other_files = [f for f in md_files if not is_standard_md(f.name)]

    print(f"\n  根目录 MD 总数: {len(md_files)}")
    print(f"  规范文件: {len(standard_files)}")
    print(f"  其他文件: {len(other_files)}")

    if other_files:
        print("\n  保留在根目录的文件:")
        for f in other_files:
            print(f"    📄 {f.name}")

    # 统计分类
    stats = {}
    for sf in standard_files:
        std_type = detect_standard_type(sf.name)
        div_code = classify_standard_by_code(sf.name)
        key = f"{div_code}"
        stats[key] = stats.get(key, 0) + 1

    print(f"\n  规范分类统计:")
    for k, v in sorted(stats.items()):
        print(f"    {k}: {v} 个")

    # 执行移动
    print(f"\n  开始移动 {len(standard_files)} 个规范 MD ...\n")
    moved = 0
    for sf in sorted(standard_files):
        std_type = detect_standard_type(sf.name)
        div_code = classify_standard_by_code(sf.name)
        dest_dir = TARGET_DIR / div_code
        os.makedirs(dest_dir, exist_ok=True)

        # 更新 YAML header
        tag_status = update_yaml_header(sf, std_type, div_code)

        # 移动文件
        dest = dest_dir / sf.name
        shutil.move(str(sf), str(dest))
        moved += 1
        print(f"  [{moved}/{len(standard_files)}] {sf.name}")
        print(f"    → {dest.relative_to(KB_ROOT)}")
        print(tag_status)

    print(f"\n{'=' * 60}")
    print(f"  ✅ 完成！移动 {moved} 个规范 MD 到 Technical_Standards/CN_Standards/")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
