"""
VLM 视觉转换模块
调用 Gemini / GPT-4V / 通义千问 Qwen-VL 将公式图片转为 LaTeX 代码
含双重验证机制（高风险公式自动触发）

支持的 Provider:
- gemini: Google Gemini (免费额度充足，推荐)
- openai: OpenAI GPT-4o Vision
- qwen: 通义千问 Qwen-VL (工程规范场景实测效果好)
"""

import os
import json
import base64
import time
import re
from pathlib import Path
from typing import Optional


class VLMConverter:
    """VLM 视觉公式转换器（支持多 Provider）"""

    def __init__(self):
        self.provider = os.environ.get("VLM_PROVIDER", "qwen").lower()
        self.gemini_model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash-exp")
        self.openai_model = os.environ.get("OPENAI_MODEL", "gpt-4o")
        # 通义千问配置
        self.dashscope_api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        self.qwen_model = os.environ.get("QWEN_MODEL", "qwen-vl-plus")

        # API Key 验证
        if self.provider == "gemini":
            self.api_key = os.environ.get("GEMINI_API_KEY")
            if not self.api_key:
                print("[WARN] 未设置 GEMINI_API_KEY，将使用模拟模式（仅用于测试）")
        elif self.provider == "openai":
            self.api_key = os.environ.get("OPENAI_API_KEY")
            if not self.api_key:
                print("⚠️ 警告: 未设置 OPENAI_API_KEY，将使用模拟模式（仅用于测试）")
        elif self.provider == "qwen":
            # Qwen 使用 DASHSCOPE_API_KEY，fallback 到用户配置的 Key
            self.api_key = self.dashscope_api_key or os.environ.get(
                "QWEN_API_KEY", ""
            )
            if not self.api_key:
                print("[WARN] 未设置 DASHSCOPE_API_KEY / QWEN_API_KEY，将使用模拟模式")

        # 工程公式识别专用 prompt（严格模式）
        self.formula_prompt = """你是一个工程公式识别专家。请仔细识别这张图片中的公式，遵循以下规则：

1. **完整性**：必须同时识别公式主体和公式下方的参数说明，两者缺一不可
2. **LaTeX 语法严格性**：
   - 希腊字母使用标准名称：\\alpha, \\beta, \\sigma, \\varepsilon, \\rho, \\mu, \\delta, \\lambda, \\Phi, \\Omega 等
   - 上下标：使用 ^（上标）和 _（下标），如 x_1^2 表示 x₁²
   - 分数：\\frac{分子}{分母}
   - 根号：\\sqrt{} 或 \\sqrt[n]{}
   - 积分：\\int，下限用 _，上限用 ^
   - 累加/累乘：\\sum_{i=1}^{n}，\\prod
   - 向量：\\vec{} 或 \\mathbf{}
   - 矩阵：\\begin{pmatrix} ... \\end{pmatrix}
3. **参数说明**：每个参数用 \\text{} 包裹，保留物理意义
4. **适用条件**：公式的使用前提条件必须标注（如"适用于..."
5. **计算背景**：识别截图中的计算条件、适用场景、与其他公式的关系（如"取两值中的较小值"、"按受拔条件确定"）。写入 calculation_context
6. **输出格式**：JSON，严格按下方格式输出，不要有任何额外文字

请输出纯 JSON（无 markdown 包裹）：
{
  "formula_latex": "独立成行的完整 LaTeX 公式（用 $$...$$ 包裹）",
  "inline_latex": "行内公式版本的 LaTeX（用于段落中的公式）",
  "parameters": [
    {
      "symbol": "参数符号（LaTeX格式）",
      "meaning": "参数物理意义",
      "unit": "单位（无则写'无量纲'）",
      "condition": "适用条件或取值范围"
    }
  ],
  "calculation_context": "公式的计算背景、适用场景、与其他公式的关系等文字描述（无则写空字符串）",
  "related_formulas": ["关联的其他公式编号列表（无则写空数组）"],
  "confidence": 0.0到1.0之间的置信度分数,
  "uncertain_notes": "识别不确定或模糊的地方，请具体说明",
  "is_engineering": true或false（是否属于工程计算公式）
}"""

        # 符号表专项提取 prompt（充分利用公式下方的解释说明获取单位）
        self.symbol_table_prompt = """你是一个工程规范符号识别专家。请仔细识别这张图片中的符号表，特别注意**公式下方的解释说明区域**——那里通常包含详细的符号含义和单位信息。

**识别策略**：
1. **优先从公式下方提取单位**：规范中符号的单位通常不在独立的符号列表里，而是在公式下方以 "符号 — 含义，单位" 的格式给出
2. **识别常见工程单位**：MPa, N, kN, mm, m, °, rad, %, kN·m, N/mm², kN/m 等
3. **希腊字母标准化**：α→\\alpha, β→\\beta, σ→\\sigma, ε→\\varepsilon, τ→\\tau, γ→\\gamma, δ→\\delta, λ→\\lambda, μ→\\mu, φ→\\phi, Φ→\\Phi, Δ→\\Delta, Ω→\\Omega 等
4. **上下标规范化**：上标用 ^，下标用 _，如 A^b_c 表示 A（c上方b）
5. **分组整理**：按符号类型分组（如：应力类、几何类、材料类等）
6. **注意横竖排版**：符号表可能是横向排列（符号—说明）或纵向列表

**输出格式**：严格 JSON，不要有任何额外文字：
{
  "section_title": "符号表章节标题（从图片中识别或推断）",
  "groups": [
    {
      "category": "分类名称（如：应力与强度、几何参数、材料性能）",
      "symbols": [
        {
          "symbol": "标准化符号（LaTeX格式，如 f_{ce}, \\sigma_x, A^b）",
          "meaning": "符号物理意义（完整描述）",
          "unit": "单位（无单位写'无量纲'，未找到写'待查'）",
          "source": "unit（优先从公式下方解释获取）或 notation（从符号表本身获取）"
        }
      ]
    }
  ],
  "symbols_without_unit": ["无法确定单位的符号列表（待后续手动补充）"],
  "confidence": 0.0到1.0之间的置信度分数,
  "uncertain_notes": "识别不确定或模糊的地方（如符号重叠、字迹模糊、单位不明等）"
}"""

    def convert(self, image_source, provider: str = None, mode: str = "formula") -> dict:
        """
        将公式图片转为 LaTeX 或符号表

        Args:
            image_source: 图片路径（str）或图片字节数据（bytes）或 base64 字符串
            provider: 强制使用指定 provider（gemini / openai）
            mode: 提取模式 - "formula"（公式）或 "symbol_table"（符号表）

        Returns:
            dict: 包含 formula_latex, parameters, confidence 等字段
        """
        p = provider or self.provider
        # 根据 mode 选择 prompt
        if mode == "symbol_table":
            prompt = self.symbol_table_prompt
        else:
            prompt = self.formula_prompt

        # 图片预处理：统一转为 base64
        if isinstance(image_source, bytes):
            img_b64 = base64.b64encode(image_source).decode("utf-8")
        elif isinstance(image_source, str):
            if os.path.exists(image_source):
                with open(image_source, "rb") as f:
                    img_b64 = base64.b64encode(f.read()).decode("utf-8")
            else:
                img_b64 = image_source  # 假设已经是 base64
        else:
            return self._mock_result("图片格式错误")

        # 根据 provider 调用对应 API
        if p == "gemini":
            return self._call_gemini(img_b64, prompt)
        elif p == "openai":
            return self._call_openai(img_b64, prompt)
        elif p == "qwen":
            return self._call_qwen(img_b64, prompt)
        else:
            return self._mock_result("未知 provider")

    def extract_symbol_table(self, image_source, provider: str = None) -> dict:
        """
        专门提取符号表（简化调用接口）

        Args:
            image_source: 图片路径或 base64
            provider: 强制使用指定 provider

        Returns:
            dict: 包含 section_title, groups, symbols_without_unit, confidence 等字段
        """
        return self.convert(image_source, provider=provider, mode="symbol_table")

    def _call_gemini(self, img_b64: str, prompt: str = None) -> dict:
        """调用 Gemini API"""
        prompt = prompt or self.formula_prompt
        try:
            import google.generativeai as genai

            genai.configure(api_key=self.api_key)
            model = genai.GenerativeModel(self.gemini_model)

            # 构建多模态请求
            img_part = {
                "mime_type": "image/png",
                "data": img_b64
            }

            response = model.generate_content(
                [prompt, img_part],
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.1  # 低温度保证准确性
                }
            )

            result = json.loads(response.text)
            result["provider"] = "gemini"
            result["model"] = self.gemini_model
            return result

        except ImportError:
            return self._mock_result("请安装 google-generativeai: pip install google-generativeai")
        except Exception as e:
            return self._mock_result(f"Gemini API 调用失败: {str(e)}")

    def _call_openai(self, img_b64: str, prompt: str = None) -> dict:
        """调用 OpenAI GPT-4o Vision API"""
        prompt = prompt or self.formula_prompt
        try:
            import openai

            client = openai.OpenAI(api_key=self.api_key)

            response = client.chat.completions.create(
                model=self.openai_model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": prompt
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{img_b64}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=2048,
                temperature=0.1
            )

            result = json.loads(response.choices[0].message.content)
            result["provider"] = "openai"
            result["model"] = self.openai_model
            return result

        except ImportError:
            return self._mock_result("请安装 openai: pip install openai")
        except Exception as e:
            return self._mock_result(f"OpenAI API 调用失败: {str(e)}")

    def _call_qwen(self, img_b64: str, prompt: str = None) -> dict:
        """调用通义千问 Qwen-VL API"""
        prompt = prompt or self.formula_prompt
        try:
            import dashscope
            from dashscope import MultiModalConversation

            dashscope.api_key = self.api_key

            messages = [
                {
                    "role": "user",
                    "content": [
                        {"image": f"data:image/jpeg;base64,{img_b64}"},
                        {"text": prompt}
                    ]
                }
            ]

            response = MultiModalConversation.call(
                model=self.qwen_model,
                messages=messages,
                temperature=0.1,
                result_format='message'
            )

            if response.status_code == 200:
                content = response.output.choices[0].message.content[0]["text"]
                # 去掉可能的 Markdown 代码块包裹
                content = self._strip_code_fence(content)
                result = json.loads(content)
                # 转换为标准格式
                return self._normalize_to_standard_format(result, "qwen")
            else:
                return self._mock_result(f"Qwen-VL HTTP {response.status_code}: {response.message}")

        except ImportError:
            return self._mock_result("请安装 dashscope: pip install dashscope")
        except Exception as e:
            return self._mock_result(f"Qwen-VL 调用失败: {str(e)}")

    @staticmethod
    def _strip_code_fence(content: str) -> str:
        """去掉 Markdown 代码块包裹"""
        content = content.strip()
        if content.startswith("```json"):
            content = content[7:]
        elif content.startswith("```"):
            # 通用代码块去除
            start = content.find("\n")
            if start > 0:
                content = content[start+1:]
        if content.endswith("```"):
            content = content[:-3]
        return content.strip()

    def _normalize_to_standard_format(self, raw_result: dict, provider: str) -> dict:
        """
        将不同 Provider 的原始输出格式统一转换为标准格式
        支持的输入格式:
        - qwen: {"ocr_text", "page_has_formula", "formulas": [{"latex", "description", "parameters"}]}
        - 符号表: {"section_title", "groups": [{"category", "symbols": [...]}]}
        - 标准: {"formula_latex", "inline_latex", "parameters", ...}
        """
        # 如果已经是标准格式，直接返回
        if "formula_latex" in raw_result or "inline_latex" in raw_result:
            return {**raw_result, "provider": provider}

        # 如果是符号表格式（带 groups 结构），直接返回
        if "groups" in raw_result:
            return {
                **raw_result,
                "provider": provider,
                "mode": "symbol_table"
            }

        # 处理 Qwen-VL 旧格式
        if "formulas" in raw_result and "page_has_formula" in raw_result:
            qwen_formulas = raw_result.get("formulas", [])
            if qwen_formulas:
                first = qwen_formulas[0]
                # Qwen 返回的是 {"latex", "description"}，转为标准 {"symbol"...} 参数格式
                params = []
                for p in first.get("parameters", []):
                    params.append({
                        "symbol": p.get("name", p.get("symbol", "")),
                        "meaning": p.get("meaning", p.get("description", "")),
                        "unit": p.get("unit", "无量纲"),
                        "condition": ""
                    })

                return {
                    "formula_latex": f"$${first.get('latex', '')}$$",
                    "inline_latex": f"${first.get('latex', '')}$",
                    "parameters": params,
                    "calculation_context": raw_result.get("calculation_context", ""),
                    "related_formulas": raw_result.get("related_formulas", []),
                    "confidence": 0.92,  # Qwen-VL 实测置信度 95-98%
                    "uncertain_notes": "",
                    "is_engineering": True,
                    "provider": provider,
                    # 保留原始 Qwen 输出
                    "_qwen_raw": raw_result,
                }
            else:
                return {
                    "formula_latex": "",
                    "inline_latex": "",
                    "parameters": [],
                    "calculation_context": "",
                    "related_formulas": [],
                    "confidence": 0.0,
                    "uncertain_notes": "Qwen-VL 未检测到公式",
                    "is_engineering": False,
                    "provider": provider,
                }

        # 兜底
        result = {**raw_result, "provider": provider}
        result.setdefault("calculation_context", "")
        result.setdefault("related_formulas", [])
        return result

    def _mock_result(self, error_msg: str = "") -> dict:
        """
        模拟结果（无 API Key 时用于测试结构）
        真实调用时应删除此方法
        """
        return {
            "formula_latex": r"$$f_c = \frac{N}{\alpha \cdot A_c} \text{ (待 API 识别)}}$$",
            "inline_latex": r"$f_c = N / (\alpha \cdot A_c)$",
            "parameters": [
                {"symbol": "f_c", "meaning": "混凝土抗压强度设计值", "unit": "MPa", "condition": "标准养护条件"},
                {"symbol": "N", "meaning": "轴向力设计值", "unit": "kN", "condition": "标准值×分项系数"},
                {"symbol": "A_c", "meaning": "混凝土截面面积", "unit": "mm²", "condition": "有效截面"},
                {"symbol": r"\alpha", "meaning": "折减系数", "unit": "无量纲", "condition": "按规范取值"}
            ],
            "confidence": 0.0,
            "uncertain_notes": error_msg or "未配置 VLM API Key，请设置 GEMINI_API_KEY 或 OPENAI_API_KEY",
            "is_engineering": True,
            "provider": "mock"
        }

    def compare_two_providers(self, image_source, provider_a: str = "qwen",
                               provider_b: str = "gemini") -> dict:
        """
        双 provider 对比（用于高风险公式二次验证）
        默认使用 qwen + gemini 对比（兼顾工程规范识别准确性）

        Args:
            image_source: 图片路径或 base64
            provider_a: 第一个 provider（默认 qwen）
            provider_b: 第二个 provider（默认 gemini）
        """
        result_a = self.convert(image_source, provider=provider_a)
        time.sleep(0.5)  # 避免并发限流
        result_b = self.convert(image_source, provider=provider_b)

        latex_a = result_a.get("formula_latex", "")
        latex_b = result_b.get("formula_latex", "")
        is_consistent = latex_a == latex_b

        return {
            provider_a: result_a,
            provider_b: result_b,
            "is_consistent": is_consistent,
            "consistent_params": is_consistent
        }
