"""
formula-extractor · 主入口脚本
根据输入文件类型自动调度提取逻辑，输出 Markdown 公式卡片
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# 加载环境变量
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# 导入子模块
from pdf_extractor import PDFExtractor
from word_extractor import WordExtractor
from vlm_converter import VLMConverter
from formatter import FormulaCardFormatter


class FormulaExtractor:
    """公式提取主控类"""

    def __init__(self, output_dir: str, image_cache_dir: str, keep_images: bool = True):
        self.output_dir = Path(output_dir)
        self.image_cache_dir = Path(image_cache_dir)
        self.keep_images = keep_images
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.image_cache_dir.mkdir(parents=True, exist_ok=True)

        # 初始化 VLM 转换器
        self.vlm = VLMConverter()
        # 初始化格式化器
        self.formatter = FormulaCardFormatter()

        # 全局计数
        self.total_extracted = 0
        self.needs_review = 0

    def extract_from_pdf(self, pdf_path: str, pages: str = None) -> list:
        """
        从 PDF 提取公式
        pages: 页码范围，如 "12-28" 或 "all"
        """
        print(f"[PDF] 开始提取: {pdf_path}")
        extractor = PDFExtractor(pdf_path)
        formula_blocks = extractor.extract(pages=pages)
        print(f"[PDF] 共识别 {len(formula_blocks)} 个公式区域")
        return formula_blocks

    def extract_from_word(self, docx_path: str) -> list:
        """从 Word 文档提取公式"""
        print(f"[Word] 开始提取: {docx_path}")
        extractor = WordExtractor(docx_path)
        formula_blocks = extractor.extract()
        print(f"[Word] 共识别 {len(formula_blocks)} 个公式")
        return formula_blocks

    def extract_from_image(self, image_path: str, source_info: str = "") -> list:
        """从单张图片提取公式"""
        print(f"[Image] 开始提取: {image_path}")
        return [{
            "type": "image",
            "image_path": image_path,
            "source": source_info or image_path
        }]

    def extract_batch(self, input_dir: str) -> dict:
        """批量处理目录下所有文件"""
        input_path = Path(input_dir)
        results = {"pdf": [], "docx": [], "image": [], "failed": []}

        for f in input_path.rglob("*"):
            if not f.is_file():
                continue
            suffix = f.suffix.lower()
            try:
                if suffix == ".pdf":
                    results["pdf"].extend(self.extract_from_pdf(str(f)))
                elif suffix in [".docx", ".doc"]:
                    results["docx"].extend(self.extract_from_word(str(f)))
                elif suffix in [".png", ".jpg", ".jpeg"]:
                    results["image"].extend(self.extract_from_image(str(f)))
            except Exception as e:
                results["failed"].append({"file": str(f), "error": str(e)})

        return results

    def process_blocks(self, blocks: list, source_file: str) -> list:
        """
        将公式区域块转换为最终的 Markdown 卡片
        核心流程：区域截取 → VLM 转换 → 格式化输出
        """
        cards = []
        for i, block in enumerate(blocks, 1):
            image_path = block.get("image_path") or block.get("image_data")

            # Step 1: VLM 视觉转换
            print(f"  处理公式 {i}/{len(blocks)}: 调用 VLM 转换...")
            result = self.vlm.convert(image_path)

            # Step 2: 高风险公式双重验证
            formula_text = result.get("formula_latex", "")
            if self._is_high_risk_formula(formula_text):
                print(f"  ⚠️ 高风险公式，进行双重验证...")
                result2 = self.vlm.convert(image_path, provider="openai")
                if result2.get("formula_latex") != result.get("formula_latex"):
                    result["dual_verification"] = {
                        "gemini": result["formula_latex"],
                        "openai": result2["formula_latex"],
                        "note": "两个模型结果不一致，请人工选择"
                    }
                    result["needs_review"] = True

            # Step 3: 保存原始截图（人工复核用）
            saved_image_path = None
            if self.keep_images and image_path and os.path.exists(str(image_path)):
                saved_name = f"formula_{datetime.now().strftime('%Y%m%d%H%M%S')}_{i}.png"
                saved_image_path = self.image_cache_dir / saved_name
                import shutil
                shutil.copy(str(image_path), str(saved_image_path))

            # Step 4: 构建公式卡片
            card = self.formatter.make_card(
                index=i,
                source_file=source_file,
                source_page=block.get("page", ""),
                latex=result.get("formula_latex", ""),
                inline_latex=result.get("inline_latex", ""),
                parameters=result.get("parameters", []),
                confidence=result.get("confidence", 0.0),
                uncertain_notes=result.get("uncertain_notes", ""),
                needs_review=result.get("needs_review", False) or result.get("confidence", 0.0) < 0.9,
                dual_verification=result.get("dual_verification"),
                original_image_path=saved_image_path
            )
            cards.append(card)

            if card.get("needs_review"):
                self.needs_review += 1
            self.total_extracted += 1

            # 限流：VLM API 有频率限制
            time.sleep(0.5)

        return cards

    @staticmethod
    def _is_high_risk_formula(formula_text: str) -> bool:
        """判断是否为高风险公式，需要双重验证"""
        risk_keywords = [
            '承载力', '安全系数', '抗弯', '抗剪', '抗压', '抗拉',
            '稳定性', '极限', '设计值', '承载力', 'fc', 'fy', 'σ',
            'ε', 'φ', 'ψ', 'ν'
        ]
        return any(kw in formula_text for kw in risk_keywords)

    def run(self, input_path: str, output_path: str = None, pages: str = None):
        """主运行入口"""
        input_p = Path(input_path)

        # 判断输入类型
        if input_p.is_dir():
            print(f"[Batch] 批量处理目录: {input_path}")
            blocks = self.extract_batch(input_path)
            all_cards = []
            for btype, bblocks in blocks.items():
                if btype != "failed":
                    all_cards.extend(
                        self.process_blocks(bblocks, source_file=btype)
                    )
            output_path = output_path or str(self.output_dir / "batch_formulas.md")

        elif input_p.suffix.lower() == ".pdf":
            blocks = self.extract_from_pdf(input_path, pages)
            all_cards = self.process_blocks(blocks, source_file=input_path)
            output_path = output_path or str(self.output_dir / f"{input_p.stem}_formulas.md")

        elif input_p.suffix.lower() in [".docx", ".doc"]:
            blocks = self.extract_from_word(input_path)
            all_cards = self.process_blocks(blocks, source_file=input_path)
            output_path = output_path or str(self.output_dir / f"{input_p.stem}_formulas.md")

        elif input_p.suffix.lower() in [".png", ".jpg", ".jpeg"]:
            blocks = self.extract_from_image(input_path)
            all_cards = self.process_blocks(blocks, source_file=input_path)
            output_path = output_path or str(self.output_dir / "single_formula.md")

        else:
            raise ValueError(f"不支持的文件类型: {input_p.suffix}")

        # 输出 Markdown 文件
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(f"# 公式提取报告\n\n")
            f.write(f"**提取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
            f.write(f"**总计公式**: {self.total_extracted}\n")
            f.write(f"**待复核**: {self.needs_review}\n\n")
            f.write("---\n\n")
            for card in all_cards:
                f.write(card + "\n\n")

        print(f"\n✅ 提取完成，共 {self.total_extracted} 个公式，{self.needs_review} 个需人工复核")
        print(f"📄 输出文件: {output_path}")
        if self.needs_review > 0:
            print(f"⚠️ 请查看标记 needs_review: true 的公式卡片进行人工核对")


def main():
    parser = argparse.ArgumentParser(description="工程公式提取工具")
    parser.add_argument("--input", "-i", required=True, help="输入文件路径或目录")
    parser.add_argument("--output", "-o", help="输出 Markdown 文件路径")
    parser.add_argument("--pages", "-p", default="all", help="PDF 页码范围，如 12-28")
    parser.add_argument("--image", help="直接传入公式图片路径（跳过 PDF/Word 解析）")
    parser.add_argument("--batch", help="批量处理目录模式")

    args = parser.parse_args()

    # 默认输出路径
    output_dir = os.environ.get("OUTPUT_DIR",
                                "C:\\WorkBuddy_Workspace\\03_Temp\\Formula_Extracted")
    image_cache_dir = os.environ.get("IMAGE_CACHE_DIR",
                                     "C:\\WorkBuddy_Workspace\\03_Temp\\Formula_Images")
    keep_images = os.environ.get("KEEP_ORIGINAL_IMAGES", "true").lower() == "true"

    extractor = FormulaExtractor(output_dir, image_cache_dir, keep_images)

    if args.batch:
        extractor.run(args.batch, args.output)
    elif args.image:
        extractor.run(args.image, args.output)
    else:
        extractor.run(args.input, args.output, args.pages)


if __name__ == "__main__":
    main()
