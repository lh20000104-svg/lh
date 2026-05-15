"""
通义千问 Qwen-VL 视觉公式识别
使用 DashScope SDK 调用 Qwen-VL2 模型
"""
import os
import json
import base64
import time
import logging
from pathlib import Path

import dashscope
from dashscope import MultiModalConversation

# ============== 配置 ==============
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
# 默认使用 Qwen-VL2 模型（公式识别能力强）
DEFAULT_MODEL = "qwen-vl-plus"  # 或 "qwen-vl-max"
# 限流配置
REQUEST_INTERVAL = 3  # 每请求间隔(秒)
MAX_RETRIES = 3

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def encode_image_to_base64(image_path: str) -> str:
    """将图片文件转为base64"""
    with open(image_path, 'rb') as f:
        return base64.b64encode(f.read()).decode('utf-8')


def call_qwen_vl(image_path: str, prompt: str = None, model: str = None) -> dict:
    """
    调用通义千问 Qwen-VL 进行视觉理解

    Args:
        image_path: 图片路径
        prompt: 提示词（可选）
        model: 模型名（可选）

    Returns:
        {"success": True, "text": "...", "formulas": [...]} 或 {"success": False, "error": "..."}
    """
    if not DASHSCOPE_API_KEY:
        return {"success": False, "error": "DASHSCOPE_API_KEY 未设置"}

    model = model or DEFAULT_MODEL
    dashscope.api_key = DASHSCOPE_API_KEY

    # 公式识别提示词
    if prompt is None:
        prompt = """你是一个工程规范文档分析助手。请分析这张图片：

1. 提取所有文字内容，保持原有格式
2. 识别所有数学公式，转换为LaTeX格式
3. 如果公式中有参数，说明每个参数的含义

请用JSON格式返回：
{
    "ocr_text": "识别的全部文字内容",
    "page_has_formula": true或false,
    "formulas": [
        {
            "latex": "LaTeX公式",
            "description": "公式说明",
            "parameters": [{"name": "参数名", "meaning": "含义", "unit": "单位"}]
        }
    ]
}
"""

    try:
        image_b64 = encode_image_to_base64(image_path)

        # 调用 DashScope 多模态对话接口
        messages = [
            {
                "role": "user",
                "content": [
                    {"image": f"data:image/jpeg;base64,{image_b64}"},
                    {"text": prompt}
                ]
            }
        ]

        response = MultiModalConversation.call(
            model=model,
            messages=messages,
            temperature=0.1,
            result_format='message'
        )

        if response.status_code == 200:
            content = response.output.choices[0].message.content[0]["text"]
            # 尝试解析JSON
            try:
                result = json.loads(content)
                return {"success": True, **result}
            except json.JSONDecodeError:
                return {"success": True, "text": content, "page_has_formula": False, "formulas": []}
        else:
            error_msg = response.message or f"HTTP {response.status_code}"
            logger.error(f"Qwen-VL API 错误: {error_msg}")
            return {"success": False, "error": error_msg}

    except Exception as e:
        logger.error(f"Qwen-VL 调用异常: {e}")
        return {"success": False, "error": str(e)}


def process_formula_image(image_path: str, max_retries: int = MAX_RETRIES) -> dict:
    """处理公式图片（带重试）"""
    for attempt in range(max_retries):
        result = call_qwen_vl(image_path)

        if result.get("success"):
            return result

        if attempt < max_retries - 1:
            wait_time = (attempt + 1) * 5
            logger.warning(f"重试 ({attempt + 1}/{max_retries}), 等待 {wait_time}s...")
            time.sleep(wait_time)

    return result


# ============== 主程序 ==============
if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python qwen_vl_formula.py <图片路径>")
        sys.exit(1)

    image_path = sys.argv[1]

    if not os.path.exists(image_path):
        print(f"❌ 文件不存在: {image_path}")
        sys.exit(1)

    print(f"🔍 处理图片: {image_path}")
    print(f"⏳ 正在调用通义千问 Qwen-VL...")

    result = process_formula_image(image_path)

    if result.get("success"):
        print("\n✅ 识别成功!")
        print(f"\n📝 文字内容:\n{result.get('ocr_text', '')}")

        if result.get("page_has_formula"):
            print(f"\n📐 公式列表 ({len(result.get('formulas', []))} 个):")
            for i, f in enumerate(result.get("formulas", []), 1):
                print(f"\n  公式 {i}:")
                print(f"    LaTeX: {f.get('latex', 'N/A')}")
                print(f"    说明: {f.get('description', 'N/A')}")
                if f.get("parameters"):
                    print(f"    参数:")
                    for p in f["parameters"]:
                        print(f"      - {p['name']}: {p['meaning']} ({p.get('unit', '')})")
        else:
            print("\n⚠️ 未检测到公式")
    else:
        print(f"\n❌ 识别失败: {result.get('error')}")
