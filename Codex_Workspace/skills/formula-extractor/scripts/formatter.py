"""
Markdown 公式卡片格式化输出模块
将 VLM 转换结果格式化为标准 Markdown 公式卡片
可直接存入 04_Formula_Dictionary 知识库
"""

from datetime import datetime
from typing import Optional


class FormulaCardFormatter:
    """公式卡片 Markdown 格式化器"""

    def __init__(self):
        self.template_version = "v1.0"

    def make_card(
        self,
        index: int,
        source_file: str,
        source_page: str = "",
        latex: str = "",
        inline_latex: str = "",
        parameters: list = None,
        confidence: float = 0.0,
        uncertain_notes: str = "",
        needs_review: bool = False,
        dual_verification: dict = None,
        original_image_path: str = None,
    ) -> str:
        """
        生成一个完整的 Markdown 公式卡片

        Args:
            index: 公式序号
            source_file: 原文文件路径
            source_page: 原文页码
            latex: LaTeX 独立公式
            inline_latex: 行内 LaTeX
            parameters: 参数列表 [{symbol, meaning, unit, condition}]
            confidence: 置信度
            uncertain_notes: 不确定说明
            needs_review: 是否需要人工复核
            dual_verification: 双重验证结果
            original_image_path: 原始截图路径
        """

        if parameters is None:
            parameters = []

        # 构建 YAML frontmatter
        frontmatter = self._make_frontmatter(
            source_file, source_page, confidence, needs_review, dual_verification
        )

        # 构建公式主体
        formula_section = self._make_formula_section(latex, inline_latex)

        # 构建参数说明表格
        param_table = self._make_param_table(parameters)

        # 构建备注
        notes = self._make_notes(uncertain_notes, confidence, needs_review)

        # 构建原始图片引用
        original_img = self._make_original_image(original_image_path, index)

        # 双重验证说明
        dual_verify_section = self._make_dual_verify(dual_verification)

        # 组装完整卡片
        card = f"""{frontmatter}

## 公式卡片 #{index}

{formula_section}

{param_table}

{notes}

{dual_verify_section}

{original_img}
"""
        return card.strip()

    @staticmethod
    def _make_frontmatter(
        source_file: str, source_page: str, confidence: float,
        needs_review: bool, dual_verification: dict
    ) -> str:
        """生成 YAML frontmatter"""
        risk_level = "HIGH" if confidence < 0.8 or needs_review or dual_verification else (
            "MEDIUM" if confidence < 0.95 else "LOW"
        )

        return f"""---
type: formula_card
template_version: "{FormulaCardFormatter().template_version}"
source_file: "{source_file}"
source_page: "{source_page or 'N/A'}"
extracted_at: "{datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}"
confidence: {confidence}
risk_level: {risk_level}
needs_review: {str(needs_review).lower()}
{'has_dual_verification: true' if dual_verification else ''}
"""

    @staticmethod
    def _make_formula_section(latex: str, inline_latex: str) -> str:
        """构建公式区域"""
        # 确保 latex 用 $$...$$ 包裹
        if latex and not (latex.startswith("$$") or latex.startswith("$")):
            latex = f"$$\n{latex}\n$$"
        elif latex and latex.startswith("$") and not latex.startswith("$$"):
            latex = f"$$\n{latex[1:-1]}\n$$"

        return f"""### 公式

{latex}

> **行内版本**: {inline_latex or '(同上)'}"""

    @staticmethod
    def _make_param_table(parameters: list) -> str:
        """构建参数说明 Markdown 表格"""
        if not parameters:
            return """### 参数说明

> ⚠️ **警告**: 未检测到参数说明，请人工补充。"""

        header = "| 符号 | 意义 | 单位 | 适用条件 |"
        separator = "|------|------|------|----------|"
        rows = []

        for p in parameters:
            symbol = p.get("symbol", "—")
            meaning = p.get("meaning", "—")
            unit = p.get("unit", "—")
            condition = p.get("condition", "—")

            rows.append(f"| {symbol} | {meaning} | {unit} | {condition} |")

        table = "\n".join([header, separator] + rows)

        return f"""### 参数说明

{table}"""

    @staticmethod
    def _make_notes(uncertain_notes: str, confidence: float, needs_review: bool) -> str:
        """构建备注区域"""
        notes = []

        # 置信度警告
        if confidence < 0.9:
            notes.append(f"⚠️ **置信度偏低** ({confidence:.0%})，请重点复核")

        # 不确定项说明
        if uncertain_notes:
            notes.append(f"**识别不确定项**: {uncertain_notes}")

        # 复核标记
        if needs_review:
            notes.append("🔍 **此公式需人工复核**")

        if not notes:
            return "### 备注\n\n*无*"

        return "### 备注\n\n" + "\n\n".join(f"- {n}" for n in notes)

    @staticmethod
    def _make_dual_verify(dual_verification: dict) -> str:
        """构建双重验证说明"""
        if not dual_verification:
            return ""

        gemini = dual_verification.get("gemini", "N/A")
        openai = dual_verification.get("openai", "N/A")
        note = dual_verification.get("note", "")

        return f"""### 双重验证 ⚠️

> Gemini 结果:
$${gemini}$$

> GPT-4o 结果:
$${openai}$$

> {note}

**请人工核对两个版本，选择正确的一个并删除另一个。**"""

    @staticmethod
    def _make_original_image(image_path: str, index: int) -> str:
        """构建原始图片引用"""
        if not image_path:
            return ""

        return f"""### 原始图片

![公式 #{index} 原始截图]({image_path})

> 人工复核时，请对比上方 LaTeX 与原始截图是否一致。"""

    def make_batch_summary(self, cards: list, total: int, needs_review: int) -> str:
        """生成批量提取汇总报告"""
        summary = f"""# 公式提取汇总报告

**提取时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  
**公式总数**: {total}  
**待复核**: {needs_review} ({needs_review/total*100:.0f}%)  
**通过率**: {(total-needs_review)/total*100:.0f}%

---

## 复核清单

"""
        for card in cards:
            # 提取 frontmatter 中的 needs_review
            if "needs_review: true" in card:
                # 提取公式编号
                import re
                match = re.search(r"## 公式卡片 #(\d+)", card)
                if match:
                    idx = match.group(1)
                    # 提取置信度
                    conf_match = re.search(r"confidence: ([\d.]+)", card)
                    conf = float(conf_match.group(1)) if conf_match else 0
                    summary += f"- [ ] 公式卡片 #{idx} （置信度 {conf:.0%}）\n"

        summary += "\n---\n\n## 快速导航\n\n"
        for i, card in enumerate(cards, 1):
            summary += f"- [公式卡片 #{i}](#公式卡片-{i})\n"

        return summary
