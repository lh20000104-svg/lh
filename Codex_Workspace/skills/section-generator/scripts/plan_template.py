"""
施工方案模板管理器 — Plan Template Manager

定义 8 种常见施工方案类型的标准章节框架，
为 section-generator 提供"按什么结构生成、每章需要什么内容"的指引。

模板来源：
    1. 住建部令第37号 — 危大工程专项施工方案编制要求
    2. 从 chapter_index 中抽取的真实方案章节树（统计分析）
    3. JGJ/T 相关规范的结构要求

使用方式:
    python plan_template.py list                    # 列出所有方案类型
    python plan_template.py show 高支模             # 查看模板章节结构
    python plan_template.py generate 高支模 --json  # 输出 JSON 供 section-generator 使用
"""

import json
import sys
from pathlib import Path

# ============================================================
# 方案模板定义
# ============================================================

TEMPLATES = {
    "高支模": {
        "name": "高支模专项施工方案",
        "trigger": ["高支模", "高大模板", "模板支撑", "支模架", "模板工程"],
        "source": "高支模:33% 基坑:37-50% 脚手架:35-47% 出现率",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件"]},
            {"id": "3", "title": "施工安排", "type": "organizational",
             "sub": ["项目管理目标", "施工管理及作业人员配备和分工", "各项资源供应方式",
                    "工程施工重点和难点分析及应对措施", "施工流水段的划分及施工工艺流程"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "施工准备与资源配置计划", "type": "resource",
             "sub": ["施工准备计划", "资源配置计划"]},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["技术参数", "施工工艺流程", "施工要点", "检查要求"],
             "rag_queries": ["支撑体系 构造要求", "模板 搭设 拆除", "混凝土浇筑 模板",
                            "承载力 计算 支撑", "立杆 间距 步距"]},
            {"id": "7", "title": "施工安全保证措施", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施",
                    "应急救援程序", "应急物资准备", "应急响应/演练"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "计算书及相关图纸", "type": "calculation"},
        ]
    },

    "深基坑": {
        "name": "深基坑工程专项施工方案",
        "trigger": ["深基坑", "基坑支护", "基坑开挖", "基坑降水"],
        "source": "50%出现率",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件", "水文地质条件"]},
            {"id": "3", "title": "施工安排", "type": "organizational",
             "sub": ["项目管理目标", "人员配备和分工", "施工流水段划分及工艺流程",
                    "重难点分析及应对措施"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "施工准备与资源配置计划", "type": "resource",
             "sub": ["施工准备计划", "资源配置计划"]},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["支护形式选择", "降水方案", "土方开挖工艺", "支撑体系", "监测方案"],
             "rag_queries": ["支护 形式 选择", "降水 方案 基坑", "土方开挖 施工工艺",
                            "基坑监测 方案", "支撑 体系 基坑"]},
            {"id": "7", "title": "施工安全保证措施", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施",
                    "应急救援程序", "应急物资准备"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "计算书及相关图纸", "type": "calculation",
             "rag_queries": ["计算书 基坑支护", "支护 计算", "稳定性 验算 基坑"]},
        ]
    },

    "脚手架": {
        "name": "脚手架工程专项施工方案",
        "trigger": ["脚手架", "外脚手架", "落地脚手架", "悬挑脚手架", "附着式升降脚手架"],
        "source": "35-47%出现率",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件"]},
            {"id": "3", "title": "施工安排", "type": "organizational",
             "sub": ["项目管理目标", "人员配备和分工", "流水段划分", "施工工艺流程"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "施工准备与资源配置计划", "type": "resource",
             "sub": ["施工准备计划", "资源配置计划"]},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["技术参数", "施工工艺流程", "施工要点", "检查要求"],
             "rag_queries": ["架体 设计参数", "脚手架 搭设 要求", "脚手架 拆除",
                            "地基处理 脚手架", "连墙件 设置", "剪刀撑 设置"]},
            {"id": "7", "title": "施工安全保证措施", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施",
                    "应急救援程序", "应急物资准备"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "计算书及相关图纸", "type": "calculation"},
        ]
    },

    "塔吊安拆": {
        "name": "塔式起重机安装/拆卸专项施工方案",
        "trigger": ["塔吊", "塔式起重机", "塔机安装", "塔吊拆除"],
        "source": "84%编制依据 84%施工安排 84%施工方法 53%预案",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程塔吊布置情况", "工程建设概况", "工程施工条件"]},
            {"id": "3", "title": "施工安排", "type": "organizational",
             "sub": ["项目管理目标", "人员配备和分工", "施工工艺流程"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "资源配置计划", "type": "resource"},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["基础施工", "安装流程", "顶升/附着", "拆除流程"],
             "rag_queries": ["塔吊 基础 施工", "塔吊 安装 流程", "塔吊 顶升 附着",
                            "塔吊 拆除 流程", "汽车吊 选型 站位"]},
            {"id": "7", "title": "安全管理计划", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "计算书及相关图纸", "type": "calculation"},
        ]
    },

    "施工电梯": {
        "name": "施工升降机安装/拆卸专项施工方案",
        "trigger": ["施工电梯", "施工升降机", "人货梯", "物料提升机"],
        "source": "83%编制依据 75%工程概况 83%验收 50%管理计划",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件"]},
            {"id": "3", "title": "施工部署", "type": "organizational",
             "sub": ["项目管理目标", "人员配备和分工"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "施工准备与资源配置计划", "type": "resource"},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["基础设计", "附墙设置", "安装拆卸流程"],
             "rag_queries": ["施工电梯 安装 流程", "施工电梯 拆除", "附墙 设置 电梯"]},
            {"id": "7", "title": "安全管理计划", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "各项管理计划", "type": "management"},
            {"id": "11", "title": "计算书", "type": "calculation"},
        ]
    },

    "钢结构": {
        "name": "钢结构吊装/安装专项施工方案",
        "trigger": ["钢结构吊装", "钢结构安装", "钢构件吊装", "网架吊装", "钢构", "钢梁吊装", "钢屋架"],
        "source": "100%编制依据/工程概况/验收 92%应急预案 85%资源配置 64%计算书",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件", "施工平面布置"]},
            {"id": "3", "title": "施工安排", "type": "organizational",
             "sub": ["项目管理目标", "施工管理及作业人员配备和分工", "各项资源供应方式",
                    "施工流水段的划分及施工工艺流程", "吊装设备选型"]},
            {"id": "4", "title": "施工进度计划", "type": "schedule"},
            {"id": "5", "title": "施工准备与资源配置计划", "type": "resource",
             "sub": ["施工准备计划", "资源配置计划"]},
            {"id": "6", "title": "施工工艺技术", "type": "technical",
             "sub": ["钢结构深化设计", "测量施工工艺", "钢结构安装/吊装工艺",
                    "焊接施工工艺", "高强螺栓施工", "防腐涂装", "检试验计划"],
             "rag_queries": ["钢结构 深化设计", "吊装 方案 选型", "起重机 选型 站位",
                            "测量 施工 工艺 钢结构", "焊接 工艺 钢结构", "高强螺栓 施工"]},
            {"id": "7", "title": "施工安全保证措施", "type": "safety"},
            {"id": "8", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施",
                    "应急救援程序", "应急物资准备", "应急响应/演练"],
             "rag_queries": ["钢结构 应急预案", "吊装 事故 处理", "高处坠落 应急"]},
            {"id": "9", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "10", "title": "各项管理计划", "type": "management",
             "sub": ["进度管理计划", "质量管理计划", "安全管理计划",
                    "绿色施工管理计划", "成品保护计划"]},
            {"id": "11", "title": "计算书及相关图纸", "type": "calculation",
             "rag_queries": ["吊索具 计算", "吊耳 焊缝 验算", "地基承载力 吊车"]},
        ]
    },

    "移动式操作平台": {
        "name": "移动式操作平台专项施工方案",
        "trigger": ["移动式操作平台", "操作平台", "移动平台"],
        "source": "60%编制依据 50%工程概况/应急预案 40%施工安排 — 结构简",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "工程施工条件"]},
            {"id": "3", "title": "施工工艺技术", "type": "technical",
             "sub": ["技术参数", "施工工艺流程", "施工要点"],
             "rag_queries": ["移动式 操作平台 参数", "移动式 平台 搭设",
                            "滑轮 刹车 平台", "脚手板 护栏 平台"]},
            {"id": "4", "title": "施工安全保证措施", "type": "safety"},
            {"id": "5", "title": "应急处置措施", "type": "safety",
             "sub": ["应急指挥机构及职责", "事故风险分析", "应急处置措施"]},
            {"id": "6", "title": "验收要求", "type": "acceptance",
             "sub": ["验收标准", "验收程序", "验收人员", "验收内容"]},
            {"id": "7", "title": "计算书及相关图纸", "type": "calculation"},
        ]
    },

    "卸料平台": {
        "name": "卸料平台专项施工方案",
        "trigger": ["卸料平台", "悬挑卸料平台", "落地卸料平台"],
        "source": "92%编制依据/工程概况/应急预案 76%施工安排 46%验收",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive"},
            {"id": "3", "title": "卸料平台方案设计", "type": "technical"},
            {"id": "4", "title": "施工安排", "type": "organizational",
             "sub": ["人员配备和分工", "施工工艺流程"]},
            {"id": "5", "title": "施工进度计划", "type": "schedule"},
            {"id": "6", "title": "施工准备与资源配置计划", "type": "resource"},
            {"id": "7", "title": "施工工艺技术", "type": "technical",
             "sub": ["搭设方式", "施工要点", "检查要求"]},
            {"id": "8", "title": "施工安全保证措施", "type": "safety"},
            {"id": "9", "title": "应急处置措施", "type": "safety"},
            {"id": "10", "title": "验收要求", "type": "acceptance"},
            {"id": "11", "title": "计算书和相关图纸", "type": "calculation"},
        ]
    },

    "施工组织设计": {
        "name": "施工组织设计",
        "trigger": ["施工组织设计", "施组"],
        "source": "66%编制依据/工程概况/部署/合同/成本 50%进度/平面/绿色/质量",
        "chapters": [
            {"id": "1", "title": "编制依据", "type": "standard_list"},
            {"id": "2", "title": "工程概况", "type": "descriptive",
             "sub": ["工程建设概况", "设计概况", "工程施工条件"]},
            {"id": "3", "title": "总体施工部署", "type": "organizational",
             "sub": ["项目管理目标", "施工区段划分", "总体施工流程"]},
            {"id": "4", "title": "施工总进度计划", "type": "schedule"},
            {"id": "5", "title": "施工总平面布置图", "type": "descriptive"},
            {"id": "6", "title": "总体施工准备与主要资源配置计划", "type": "resource"},
            {"id": "7", "title": "主要施工方法", "type": "technical"},
            {"id": "8", "title": "质量管理计划", "type": "management"},
            {"id": "9", "title": "职业健康安全管理计划", "type": "safety"},
            {"id": "10", "title": "合同管理计划", "type": "management"},
            {"id": "11", "title": "成本管理计划", "type": "management"},
            {"id": "12", "title": "绿色施工管理计划", "type": "management"},
        ]
    },
}


# ============================================================
# 功能函数
# ============================================================

def list_types():
    """列出所有方案类型"""
    print(f"\n{'方案类型':16s} {'章节数':>4s}  {'数据来源'} {'典型触发词'}")
    print("-" * 80)
    for key, tmpl in TEMPLATES.items():
        ch_count = len(tmpl["chapters"])
        src = tmpl.get("source", "-")
        triggers = ", ".join(tmpl["trigger"][:3])
        print(f"  {key:14s} {ch_count:>4d}章  {src[:12]:12s}  {triggers}")


def show_template(plan_type: str):
    """展示模板详情"""
    tmpl = TEMPLATES.get(plan_type)
    if not tmpl:
        # 模糊匹配
        for key, t in TEMPLATES.items():
            for trig in t["trigger"]:
                if plan_type in trig:
                    tmpl = t
                    plan_type = key
                    break
            if tmpl:
                break

    if not tmpl:
        print(f"未知方案类型: {plan_type}")
        print(f"可用类型: {', '.join(TEMPLATES.keys())}")
        return

    print(f"\n{'='*60}")
    print(f"  {tmpl['name']}")
    print(f"{'='*60}")
    if tmpl.get("regulatory_basis"):
        print(f"  法规依据: {tmpl['regulatory_basis']}")
    if tmpl.get("min_risk_level"):
        print(f"  风险等级: {tmpl['min_risk_level']}")
    print(f"\n  章节结构 ({len(tmpl['chapters'])} 章):")
    print(f"  {'-'*50}")
    for ch in tmpl['chapters']:
        desc = ch.get('description', '')
        queries = ch.get('rag_queries', [])
        print(f"  第{ch['id']}章 {ch['title']} [{ch['type']}]")
        if desc:
            print(f"    {desc}")
        if queries:
            print(f"    RAG检索词: {', '.join(queries[:3])}")

    print()


def generate_template(plan_type: str) -> dict:
    """生成 JSON 格式模板（供 section-generator 调用）"""
    tmpl = TEMPLATES.get(plan_type)
    if not tmpl:
        return {"error": f"未知类型: {plan_type}"}
    return tmpl


def match_type(description: str) -> str:
    """根据描述文本匹配方案类型"""
    for key, tmpl in TEMPLATES.items():
        for trig in tmpl["trigger"]:
            if trig in description:
                return key
    return ""


# ============================================================
# CLI
# ============================================================
if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"

    if cmd == "list":
        list_types()
    elif cmd == "show":
        plan_type = sys.argv[2] if len(sys.argv) > 2 else ""
        if plan_type:
            show_template(plan_type)
        else:
            list_types()
    elif cmd == "generate":
        plan_type = sys.argv[2] if len(sys.argv) > 2 else ""
        tmpl = generate_template(plan_type)
        if "error" in tmpl:
            print(tmpl["error"])
        else:
            print(json.dumps(tmpl, ensure_ascii=False, indent=2))
    elif cmd == "match":
        desc = " ".join(sys.argv[2:]) if len(sys.argv) > 2 else ""
        result = match_type(desc)
        print(result if result else "未匹配到方案类型")
    else:
        print("用法: python plan_template.py [list|show|generate|match] [参数]")
