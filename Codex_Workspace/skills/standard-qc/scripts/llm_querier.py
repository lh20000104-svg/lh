"""
LLM 查询器 — 调用 DeepSeek V4 Pro 和 GLM-5.1 API 进行规范质控

支持两种查询模式：
1. knowledge — 模型凭记忆回答某章应包含的内容
2. verification — 传入本地 MD 内容，让模型检查错误
"""

import json
import time
import sys
from pathlib import Path
from typing import Optional

# 导入共享配置
_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SHARED))

# API 配置文件路径：Codex 优先，兼容旧 WorkBuddy 位置
MODELS_JSON_CANDIDATES = [
    Path.home() / ".codex" / "models.json",
    Path.home() / ".workbuddy" / "models.json",
]


def load_api_config() -> dict:
    """从 models.json 加载 API 配置"""
    models_json = next((p for p in MODELS_JSON_CANDIDATES if p.exists()), MODELS_JSON_CANDIDATES[0])
    if not models_json.exists():
        raise FileNotFoundError(f"找不到 API 配置文件: {models_json}")
    with open(models_json, "r", encoding="utf-8") as f:
        config = json.load(f)
    
    apis = {}
    for model in config.get("models", []):
        model_id = model.get("id", "")
        if "deepseek" in model_id.lower():
            apis["deepseek"] = {
                "url": model.get("url", ""),
                "api_key": model.get("apiKey", ""),
                "model": "deepseek-chat",  # DeepSeek V4 Pro
                "max_tokens": 4096,
            }
        elif "glm" in model_id.lower():
            apis["glm"] = {
                "url": model.get("url", ""),
                "api_key": model.get("apiKey", ""),
                "model": "glm-4-plus",  # GLM-5.1
                "max_tokens": 4096,
            }
    return apis


# 提示词模板
KNOWLEDGE_PROMPT = """你是土木工程结构设计专家，精通中国工程建设标准。

请根据你对 {spec_name} 的了解，回答关于第{chapter_no}章「{chapter_name}」的问题：

1. **主要条款** — 该章包含哪些关键条款？（列出编号和主题，至少5条。如果该章条款很少，如实说明）
2. **重要公式** — 该章有哪些重要的计算公式？（列出公式名称和用途。如果该章没有公式，请明确说明"该章无公式"）
3. **关键参数** — 该章涉及哪些关键参数或限值？（如强度设计值、长细比限值等）
4. **常见误区** — 在工程实践中，该章内容有哪些容易出错或混淆的地方？

重要约束：
- 只回答你确定的内容，不确定的条款请标注"不确定"
- 不要编造条款编号。如果你不记得确切的编号，请说明"大致包括..."
- 总则类章节通常只有3-5条，不要为其编造大量条款
- 请用中文结构化回答"""

VERIFICATION_PROMPT = """你是土木工程结构设计专家。以下是 OCR 从 PDF 提取的 {spec_name} 第{chapter_no}章「{chapter_name}」的文本内容：

---OCR提取内容---
{chapter_content}
---

请仔细检查这段文字：

1. **OCR 错误** — 是否有明显的字符识别错误？（乱码、数字识别错误、符号混乱）
2. **内容缺失** — 对照规范原文，是否有重要的条款明显缺失？
3. **公式错误** — 公式的参数、系数、符号是否有明显错误？
4. **格式问题** — 段落划分、编号层级是否有问题？

输出格式要求：
- ✅ 确认正确的部分（简明摘要，不超过3句话）
- ⚠️ 疑似问题（逐条列出：原文片段 + 问题描述）
- ❌ 明确错误（逐条列出：错误原文 + 应改正为）
- 📋 应补充内容（列举该章应有但缺失的关键内容）

如果内容基本正确，也要明确说明。不确定的地方标注"不确定"。"""


def call_api(
    api_config: dict,
    prompt: str,
    system_prompt: str = "你是一位严谨的土木工程结构设计专家。请基于你的专业知识如实回答，不确定的地方请明确说明。",
    max_retries: int = 3,
    timeout: int = 60,
) -> dict:
    """
    调用 OpenAI 兼容 API
    
    返回 {"success": bool, "content": str, "error": str, "tokens": int}
    """
    try:
        import requests
    except ImportError as exc:
        raise ImportError("请先安装 requests: pip install requests") from exc

    url = api_config["url"]
    api_key = api_config["api_key"]
    model = api_config["model"]
    max_tokens = api_config.get("max_tokens", 4096)
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.3,  # 低温度，更确定性的回答
    }
    
    last_error = ""
    for attempt in range(max_retries):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            
            if resp.status_code == 200:
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})
                tokens = usage.get("total_tokens", 0)
                return {"success": True, "content": content, "error": "", "tokens": tokens}
            
            elif resp.status_code == 429:
                # 速率限制
                wait = (attempt + 1) * 3
                last_error = f"速率限制 (429)，等待 {wait}s"
                time.sleep(wait)
            
            elif resp.status_code >= 500:
                wait = (attempt + 1) * 2
                last_error = f"服务器错误 ({resp.status_code})，等待 {wait}s"
                time.sleep(wait)
            
            else:
                last_error = f"API 错误 ({resp.status_code}): {resp.text[:200]}"
                break  # 非重试类错误
        
        except requests.exceptions.Timeout:
            last_error = f"请求超时 ({timeout}s)"
            time.sleep(2)
        
        except requests.exceptions.ConnectionError as e:
            last_error = f"连接错误: {str(e)[:100]}"
            time.sleep(3)
        
        except Exception as e:
            last_error = f"未知错误: {str(e)[:200]}"
            time.sleep(2)
    
    return {"success": False, "content": "", "error": last_error, "tokens": 0}


def query_knowledge(
    api_config: dict,
    spec_name: str,
    chapter_no: str,
    chapter_name: str,
) -> dict:
    """知识回忆查询：模型凭记忆回答章节内容"""
    prompt = KNOWLEDGE_PROMPT.format(
        spec_name=spec_name,
        chapter_no=chapter_no,
        chapter_name=chapter_name,
    )
    return call_api(api_config, prompt)


def query_verification(
    api_config: dict,
    spec_name: str,
    chapter_no: str,
    chapter_name: str,
    chapter_content: str,
    max_content_chars: int = 6000,
) -> dict:
    """内容校验查询：传入本地 MD 让模型检查"""
    # 截断过长内容
    if len(chapter_content) > max_content_chars:
        truncated = chapter_content[:max_content_chars]
        truncated += f"\n\n…[内容截断，原文共 {len(chapter_content)} 字符，仅展示前 {max_content_chars} 字符]…"
    else:
        truncated = chapter_content
    
    prompt = VERIFICATION_PROMPT.format(
        spec_name=spec_name,
        chapter_no=chapter_no,
        chapter_name=chapter_name,
        chapter_content=truncated,
    )
    return call_api(api_config, prompt)


def query_both(
    api_config: dict,
    spec_name: str,
    chapter_no: str,
    chapter_name: str,
    chapter_content: str,
) -> dict:
    """
    对同一章节同时执行知识回忆和内容校验
    返回 {"knowledge": {...}, "verification": {...}}
    """
    result = {}
    
    # 知识回忆
    k_result = query_knowledge(api_config, spec_name, chapter_no, chapter_name)
    result["knowledge"] = k_result
    time.sleep(1)  # 避免速率限制
    
    # 内容校验（仅当内容有意义时）
    if chapter_content and len(chapter_content.strip()) > 50:
        v_result = query_verification(
            api_config, spec_name, chapter_no, chapter_name, chapter_content
        )
        result["verification"] = v_result
        time.sleep(1)
    else:
        result["verification"] = {
            "success": False, "content": "", 
            "error": "章节内容过短，跳过校验", "tokens": 0
        }
    
    return result


def get_spec_name(spec_info: dict) -> str:
    """生成规范名称用于提示词"""
    spec_no = spec_info.get("spec_no", "")
    title = spec_info.get("title", "")
    if spec_no and title:
        return f"{spec_no}《{title}》"
    elif spec_no:
        return spec_no
    elif title:
        return f"《{title}》"
    return "该规范"


# ============================================================
# 命令行测试
# ============================================================
if __name__ == "__main__":
    # 测试 API 连通性
    apis = load_api_config()
    
    print("已加载 API 配置:")
    for name, cfg in apis.items():
        key_preview = cfg["api_key"][:6] + "..." if cfg.get("api_key") else "无"
        print(f"  {name}: {cfg['url']} (key: {key_preview})")
    
    # 快速测试 DeepSeek
    if "deepseek" in apis:
        print("\n测试 DeepSeek...")
        result = query_knowledge(
            apis["deepseek"],
            spec_name="GB50017-2017《钢结构设计标准》",
            chapter_no="1",
            chapter_name="总则",
        )
        if result["success"]:
            print(f"✓ 成功 (tokens: {result['tokens']})")
            print(result["content"][:300])
        else:
            print(f"✗ 失败: {result['error']}")
    
    # 快速测试 GLM
    if "glm" in apis:
        print("\n测试 GLM-5.1...")
        result = query_knowledge(
            apis["glm"],
            spec_name="GB50017-2017《钢结构设计标准》",
            chapter_no="1",
            chapter_name="总则",
        )
        if result["success"]:
            print(f"✓ 成功 (tokens: {result['tokens']})")
            print(result["content"][:300])
        else:
            print(f"✗ 失败: {result['error']}")
