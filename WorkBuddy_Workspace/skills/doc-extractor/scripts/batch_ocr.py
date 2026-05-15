"""
doc-extractor 混合OCR处理器 v3.0
- Phase 1: 本地 pytesseract OCR（所有页面）
- 公式检测: 规则引擎
- Phase 2: 通义千问 Qwen-VL（从 formula-extractor 技能导入）
"""
import os
import re
import sys
import json
import logging
import time
from pathlib import Path
from datetime import datetime
from typing import Optional

import pytesseract
from PIL import Image
import pdf2image

# ============== 公式识别引擎（从 formula-extractor 技能导入） ==============
# 不重复造轮子，直接使用 formula-extractor/skills/formula-extractor/scripts/qwen_vl_formula.py
_SKILL_ROOT = Path(__file__).parent.parent.parent / "formula-extractor" / "scripts"
if _SKILL_ROOT.exists():
    _FORMULA_SKILL = str(_SKILL_ROOT)
    if _FORMULA_SKILL not in sys.path:
        sys.path.insert(0, _FORMULA_SKILL)

try:
    from qwen_vl_formula import call_qwen_vl as _call_qwen_vl
    _QwenVLAvailable = True
except ImportError:
    _QwenVLAvailable = False
    def _call_qwen_vl(image_path: str) -> dict:
        return {"success": False, "error": "formula-extractor 技能未安装，请先安装 qwen_vl_formula.py"}

# ============== 配置 ==============
# API 配置（通义千问）- 优先从环境变量读取
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")

# 加载共享路径配置
_SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SKILL_SHARED))
from config import WORKSPACE_ROOT, KB_ROOT, ARCHIVE_DIR, TEMP_DIR

# 目录配置（基于 config，兼容旧变量名）
WORKSPACE = WORKSPACE_ROOT          # 原 WORKSPACE = r"C:\WorkBuddy_Workspace"
ARCHIVE_DIR = ARCHIVE_DIR            # 规范库归档目录
FORMULA_DIR = TEMP_DIR / "Formula_Dictionary"   # 公式词典存放位置
TEMP_DIR   = TEMP_DIR               # 临时文件（已有正确路径）
PROCESSED_DIR = KB_ROOT / "02_AI_KB"              # 处理后输出到 AI KB

# 处理配置
MAX_PAGES = 15          # 最多采样页数
OCR_DPI = 200           # OCR 图片分辨率
REQUEST_INTERVAL = 3    # 每请求间隔(秒)

# 公式页索引输出目录（供 formula-extractor 使用）
FORMULA_INDEX_DIR = TEMP_DIR / "formula_index"

# ============== 日志 ==============
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(WORKSPACE / 'ocr_processing.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)


# ============== 公式检测规则 ==============
# 规则分三层：强信号（1个即触发）、中信号（2个触发）、弱信号（3个触发）

# 强信号：出现即高度疑似公式（OCR 友好版 + Unicode 版）
STRONG_PATTERNS = [
    # LaTeX / 公式环境（电子版 PDF 常见）
    r'\$.*\$',
    r'\\\(.*\\\)',
    r'\\begin\{equation',
    r'\\begin\{align',
    r'\\frac\{.*\}',
    # 公式编号（中英文）
    r'公式\s*[\d\u4e00-\u9fff]',
    r'Formula\s*\d',
    r'Eq\s*\.?\s*\d',
    # 明显的数学运算符（Unicode，扫描版可能保留）
    r'[∑∫√∞∂∇∆∏∐]',
    # 等式行：连续字符+等号+连续字符（OCR 友好）
    r'[A-Za-z\u4e00-\u9fff]+\s*=\s*[A-Za-z\u4e00-\u9fff\d+\-*/^_\(\)]',
]

# 中信号：工程规范中公式常见关键词
MEDIUM_PATTERNS = [
    # 希腊字母（Unicode，扫描版 PDF 可能保留）
    r'[α-ωΑ-Ω]',
    # 上下标标记（OCR 可能保留或变成普通字符）
    r'[A-Za-z]\d+',           # 如 f1, f_t, H0
    r'[A-Za-z]_[A-Za-z0-9]',  # 如 f_t, N_k
    # 工程公式关键词（OCR 友好，纯中文/英文）
    r'计算[公值]',
    r'设计值|标准值|允许值|承载力',
    r'系数|参数|变量|常数',
    r'强度等级|轴心抗拉|轴心抗压',
    r'按[以下下列]公式',
    r'验算|校核|计算式',
    # 单位符号（公式常见）
    r'[Kk][Nn]|[Mm][Pp][Aa]|[kkgGg][Nn]',
]

# 弱信号：辅助判断
WEAK_PATTERNS = [
    r'[≤≥≠≈≡±×÷√]',
    r'σ|ρ|ε|δ|ν|λ|β|α|γ|θ',   # 常见希腊字母（可能保留）
    r'f_[cktyl]|E_[cs]|N_k|M_k',   # 工程符号
    r'\([A-Za-z0-9,\s]+\)',         # 括号包裹的参数
    r'\[?\d+\.?\d*\]?',             # 公式编号如 (3.2.1)
]

# 编译所有模式
ALL_PATTERNS = STRONG_PATTERNS + MEDIUM_PATTERNS + WEAK_PATTERNS
compiled_strong = [re.compile(p, re.MULTILINE) for p in STRONG_PATTERNS]
compiled_medium = [re.compile(p, re.MULTILINE) for p in MEDIUM_PATTERNS]
compiled_weak = [re.compile(p, re.MULTILINE) for p in WEAK_PATTERNS]


def has_formula(text: str) -> tuple[bool, list[str]]:
    """
    检测文本是否包含公式特征（三层规则引擎 v2.1）

    判定规则：
    - 强信号：1个即触发
    - 中信号：2个触发
    - 弱信号：3个触发
    - 兜底：3个以上等式行（含=号）也触发
    """
    strong_matches = []
    medium_matches = []
    weak_matches = []

    for pattern in compiled_strong:
        m = pattern.search(text)
        if m:
            strong_matches.append(('STRONG', pattern.pattern, m.group()[:30]))

    for pattern in compiled_medium:
        m = pattern.search(text)
        if m:
            medium_matches.append(('MEDIUM', pattern.pattern, m.group()[:30]))

    for pattern in compiled_weak:
        m = pattern.search(text)
        if m:
            weak_matches.append(('WEAK', pattern.pattern, m.group()[:30]))

    # 构建匹配信息列表（用于日志）
    info_parts = []
    for t, d, snippet in strong_matches[:1] + medium_matches[:2] + weak_matches[:1]:
        info_parts.append(f"{t}:{d[:40]}")
    matched_info = info_parts

    # 判定逻辑（任一满足即触发）
    if strong_matches:
        return True, matched_info

    if len(medium_matches) >= 2:
        return True, matched_info

    if len(weak_matches) >= 3:
        return True, matched_info

    # 兜底：含3个以上等式行（OCR 友好）
    equality_lines = [
        l for l in text.splitlines()
        if re.search(r'[A-Za-z\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+\s*=\s*.+', l.strip())
    ]
    if len(equality_lines) >= 3:
        return True, ['HEURISTIC:3+等式行']

    return False, []


# ============== 通义千问 API（已迁移至 formula-extractor 技能） ==============
# 旧版 call_qwen_vl() 已移除，现从 formula-extractor 技能导入
# API Key 优先从环境变量读取，用户可通过 $env:DASHSCOPE_API_KEY 设置
if DASHSCOPE_API_KEY:
    os.environ["DASHSCOPE_API_KEY"] = DASHSCOPE_API_KEY


def process_formula_page(image_path: str) -> dict:
    """处理公式页面（带限流）"""
    if not _QwenVLAvailable:
        logger.error("  [Qwen-VL] formula-extractor 技能未安装，跳过公式识别")
        return {"success": False, "error": "formula-extractor 技能未安装"}

    logger.info(f"  [Qwen-VL] 识别公式: {Path(image_path).name}")
    result = _call_qwen_vl(image_path)

    if result.get("success"):
        logger.info(f"  [Qwen-VL] 识别到 {len(result.get('formulas', []))} 个公式")
    else:
        logger.error(f"  [Qwen-VL] 失败: {result.get('error')}")

    return result


# ============== PDF 处理 ==============
def pdf_to_images(pdf_path: str, dpi: int = OCR_DPI) -> list[Image.Image]:
    """PDF 转图片列表"""
    try:
        images = pdf2image.convert_from_path(pdf_path, dpi=dpi)
        logger.info(f"  PDF 共 {len(images)} 页")
        return images
    except Exception as e:
        logger.error(f"  PDF 转换失败: {e}")
        return []


def sample_pages(images: list, max_pages: int = MAX_PAGES) -> list[tuple[int, Image.Image]]:
    """
    智能采样策略：
    - 开头 5 页
    - 均匀分布中间页
    - 末尾 5 页
    """
    total = len(images)
    if total <= max_pages:
        return [(i, img) for i, img in enumerate(images, 1)]

    samples = []
    # 开头 5 页
    for i in range(min(5, total)):
        samples.append((i + 1, images[i]))

    # 中间均匀采样
    remaining = max_pages - 10
    if remaining > 0 and total > 10:
        step = (total - 10) / remaining
        for j in range(remaining):
            idx = int(5 + j * step)
            if idx < total and idx >= 5:
                samples.append((idx + 1, images[idx]))

    # 末尾 5 页
    for i in range(max(5, total - 5), total):
        samples.append((i + 1, images[i]))

    # 去重并保持顺序
    seen = set()
    unique_samples = []
    for page_num, img in samples:
        if page_num not in seen:
            seen.add(page_num)
            unique_samples.append((page_num, img))

    return unique_samples[:max_pages]


# ============== OCR 处理 ==============
def ocr_image(img: Image.Image) -> str:
    """对单张图片进行 OCR"""
    try:
        # 配置 Tesseract（中文 + 英文）
        config = '--oem 3 --psm 4 -l chi_sim+eng'
        text = pytesseract.image_to_string(img, config=config)
        return text.strip()
    except Exception as e:
        logger.warning(f"  OCR 失败: {e}")
        return ""


# ============== 公式库管理 ==============
def get_formula_dir(spec_code: str) -> Path:
    """获取规范对应的公式目录"""
    spec_dir = FORMULA_DIR / spec_code
    spec_dir.mkdir(parents=True, exist_ok=True)
    (spec_dir / "images").mkdir(exist_ok=True)
    return spec_dir


def update_formula_manifest(spec_code: str, page_num: int, formula_result: dict):
    """更新公式清单"""
    manifest_path = FORMULA_DIR / "formula_manifest.json"

    # 读取现有清单
    if manifest_path.exists():
        with open(manifest_path, 'r', encoding='utf-8') as f:
            manifest = json.load(f)
    else:
        manifest = {"formulas": [], "images": []}

    # 添加工具信息
    spec_entry = {
        "spec_code": spec_code,
        "page": page_num,
        "timestamp": datetime.now().isoformat(),
        "formulas_count": len(formula_result.get('formulas', [])),
        "formulas": formula_result.get('formulas', []),
        "ocr_text": formula_result.get('ocr_text', '')[:500]  # 截取前500字
    }

    # 查找是否已存在
    found = False
    for i, entry in enumerate(manifest.get("formulas", [])):
        if entry["spec_code"] == spec_code and entry["page"] == page_num:
            manifest["formulas"][i] = spec_entry
            found = True
            break

    if not found:
        manifest["formulas"].append(spec_entry)

    # 保存
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    logger.info(f"  已更新公式清单: {spec_code}_p{page_num}")


# ============== 公式页索引保存 ==============
def save_formula_index(spec_code: str, pdf_path: str,
                       formula_pages: list, image_dir: Path):
    """
    保存公式页索引 JSON，供 formula-extractor 精提取使用

    formula_pages: [(page_num, PIL.Image), ...]
    """
    FORMULA_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    image_dir.mkdir(parents=True, exist_ok=True)

    pages_data = []
    for page_num, img in formula_pages:
        img_name = f"{spec_code}_p{page_num:03d}.png"
        img_path = image_dir / img_name
        img.save(img_path, "PNG")
        pages_data.append({
            "page": page_num,
            "image": str(img_path),
        })

    index = {
        "spec_code": spec_code,
        "pdf_path": str(Path(pdf_path).resolve()),
        "pages_count": len(pages_data),
        "formula_pages": pages_data,
        "generated_at": datetime.now().isoformat(),
    }

    index_path = FORMULA_INDEX_DIR / f"{spec_code}.formula_pages.json"
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

    logger.info(f"  公式页索引: {index_path} ({len(pages_data)} 页)")
    return str(index_path)


# ============== 主处理流程 ==============
def process_pdf(pdf_path: str, output_md: Optional[Path] = None) -> dict:
    """
    处理单个 PDF 文件

    工作流程:
    1. PDF 转图片
    2. Phase 1: 本地 OCR 所有采样页
    3. 公式检测（规则引擎）
    4. Phase 2: 仅对公式页调用 Qwen-VL
    5. 更新 MD + 公式库
    """
    logger.info(f"\n{'='*60}")
    logger.info(f"处理 PDF: {pdf_path}")

    # 提取规范编号
    spec_code = extract_spec_code(pdf_path)
    logger.info(f"规范编号: {spec_code}")

    # PDF 转图片
    images = pdf_to_images(pdf_path)
    if not images:
        return {"success": False, "error": "PDF 转换失败"}

    # 智能采样
    samples = sample_pages(images)
    logger.info(f"采样 {len(samples)} 页进行处理")

    # 存储结果
    all_ocr_text = []
    all_formulas = []
    formula_pages = []  # [(page_num, image)]

    # Phase 1: 本地 OCR
    logger.info("\n--- Phase 1: 本地 OCR ---")
    for page_num, img in samples:
        text = ocr_image(img)
        has_f, matched = has_formula(text)

        if text:
            all_ocr_text.append(f"\n## 第 {page_num} 页\n\n{text}")

        if has_f:
            logger.info(f"  第 {page_num} 页: 检测到公式 (匹配: {matched[:2]})")
            formula_pages.append((page_num, img))
        else:
            logger.info(f"  第 {page_num} 页: 普通页面")

    # Phase 2: Qwen-VL 公式识别（仅公式页）
    logger.info(f"\n--- Phase 2: Qwen-VL 识别 ({len(formula_pages)} 页) ---")

    # 持久化公式页截图目录
    temp_img_dir = TEMP_DIR / f"formula_images_{spec_code}"
    temp_img_dir.mkdir(parents=True, exist_ok=True)

    if formula_pages:
        for page_num, img in formula_pages:
            # 保存图片到持久化目录（供公式索引和后续精提取使用）
            img_name = f"{spec_code}_p{page_num:03d}.png"
            img_path = temp_img_dir / img_name
            img.save(img_path, "PNG")

            # 调用 Qwen-VL
            result = process_formula_page(str(img_path))

            if result.get("success"):
                all_formulas.extend(result.get('formulas', []))
                update_formula_manifest(spec_code, page_num, result)

            # 限流
            time.sleep(REQUEST_INTERVAL)
            # 不再删除图片——供 formula-extractor 阶段2使用

    # 更新 MD 文件
    if output_md:
        update_md_file(output_md, spec_code, all_ocr_text, all_formulas)

    # Phase 2.5: 保存公式页索引（供 formula-extractor 精提取使用）
    if formula_pages:
        save_formula_index(spec_code, pdf_path, formula_pages, temp_img_dir)

    # 总结
    logger.info(f"\n✅ 处理完成: {spec_code}")
    logger.info(f"   OCR 页数: {len(samples)}")
    logger.info(f"   公式页数: {len(formula_pages)}")
    logger.info(f"   公式数量: {len(all_formulas)}")

    return {
        "success": True,
        "spec_code": spec_code,
        "pages_ocr": len(samples),
        "pages_formula": len(formula_pages),
        "formulas_count": len(all_formulas)
    }


def extract_spec_code(path: str) -> str:
    """从文件名提取规范编号"""
    filename = Path(path).stem
    # 常见模式: GB50010, JGJ94, TCECS等
    patterns = [
        r'((?:GB|JGJ|TCECS|CECS|BJ)\s*[-/]?\s*\d+(?:\.\d+)*)',
        r'((?:JGJ|TJ|YS|JB|JG)\d+(?:\.\d+)*)',
        r'((?:DB|Q|SJ|F|CH)\d+)',
    ]
    for p in patterns:
        match = re.search(p, filename, re.IGNORECASE)
        if match:
            return match.group(1).replace(' ', '').replace('/', '-')

    return filename[:20]  # 兜底


def update_md_file(md_path: Path, spec_code: str, ocr_texts: list, formulas: list):
    """更新 Markdown 文件"""
    # 确保输出目录存在
    md_path.parent.mkdir(parents=True, exist_ok=True)

    content = f"""---
spec_code: {spec_code}
processed: {datetime.now().isoformat()}
has_formula_images: {"true" if formulas else "false"}
formula_count: {len(formulas)}
---

# {spec_code}

"""

    if ocr_texts:
        content += "## 规范正文\n\n"
        content += "\n".join(ocr_texts)

    if formulas:
        content += "\n\n## 规范公式\n\n"
        for i, f in enumerate(formulas, 1):
            content += f"\n### 公式 {i}\n\n"
            content += f"**LaTeX:** ${f.get('latex', 'N/A')}$\n\n"
            if f.get('description'):
                content += f"**说明:** {f['description']}\n\n"
            if f.get('parameters'):
                content += "| 参数 | 含义 | 单位 |\n|------|------|------|\n"
                for p in f['parameters']:
                    content += f"| {p.get('name', '-')} | {p.get('meaning', '-')} | {p.get('unit', '-')} |\n"

    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(content)

    logger.info(f"  已更新 MD 文件: {md_path}")


# ============== 批量处理入口 ==============
def scan_and_process():
    """扫描入口目录，批量处理待处理的 PDF"""
    inbox_dir = PROCESSED_DIR / "inbox"

    if not inbox_dir.exists():
        logger.warning(f"入口目录不存在: {inbox_dir}")
        return

    pdf_files = list(inbox_dir.glob("*.pdf")) + list(inbox_dir.glob("*.PDF"))
    logger.info(f"发现 {len(pdf_files)} 个待处理 PDF")

    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    FORMULA_DIR.mkdir(parents=True, exist_ok=True)

    results = []
    for pdf_path in pdf_files:
        result = process_pdf(str(pdf_path))
        results.append(result)

    # 统计
    success = sum(1 for r in results if r.get("success"))
    logger.info(f"\n{'='*60}")
    logger.info(f"批量处理完成: {success}/{len(results)} 成功")


# ============== CLI ==============
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="doc-extractor 混合 OCR 处理器")
    parser.add_argument("--file", "-f", help="处理指定 PDF 文件")
    parser.add_argument("--mode", "-m", choices=["hybrid", "ocr-only", "formula-only"],
                        default="hybrid", help="处理模式")
    parser.add_argument("--api-key", "-k", help="通义千问 API Key（可选）")

    args = parser.parse_args()

    # 临时设置 API Key
    if args.api_key:
        DASHSCOPE_API_KEY = args.api_key
        os.environ["DASHSCOPE_API_KEY"] = args.api_key

    if args.file:
        # 处理指定文件
        output_md = PROCESSED_DIR / f"{Path(args.file).stem}.md"
        process_pdf(args.file, output_md)
    else:
        # 批量扫描
        scan_and_process()
