#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Doc Extractor - Engineering Document Purification Tool
Extracts and classifies engineering documents into structured Markdown
with GB50300-based classification and YAML metadata

Workspace: C:/AI_Workspace/
"""

import os
import sys
import re
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from datetime import datetime
from docx import Document

# ============================================================
# 加载共享路径配置（_shared/config.py）
# ============================================================
_SKILL_SHARED = Path(__file__).resolve().parents[2] / "_shared"
sys.path.insert(0, str(_SKILL_SHARED))
from config import WORKSPACE_ROOT, INBOX_DIR, KB_ROOT, ARCHIVE_DIR, AI_KB_DIR

# 兼容旧变量名（内部已消除硬编码，此处做别名映射）
KNOWLEDGE_BASE_ROOT = KB_ROOT
ARCHIVE_ROOT = ARCHIVE_DIR
AI_KB_ROOT = AI_KB_DIR
PROJECTS_ROOT = KB_ROOT.parent / "03_CE_Projects"


# ============================================================
# GB50300 Classification Dictionary (Simplified)
# ============================================================

GB50300_DIVISIONS = {
    "01_Foundation": {
        "zh": "地基与基础",
        "sub_divisions": ["地基", "基础", "基坑支护", "地下水控制", "土方", "边坡", "设备基础"],
        "keywords": ["桩基", "承台", "基础", "基坑", "土方", "开挖", "边坡", "地基处理",
                      "地下连续墙", "锚杆", "降水", "排水", "垫层", "回填"],
        "keywords_en": ["pile", "piling", "bored pile", "driven pile", "foundation", "footing",
                        "pile cap", "excavation", "earthwork", "shoring", "retaining wall",
                        "ground improvement", "dewatering", "subgrade", "embankment",
                        "pile treatment", "pit lift", "pier", "abutment"],
    },
    "02_Structure": {
        "zh": "主体结构",
        "sub_divisions": ["混凝土结构", "砌体结构", "钢结构", "钢管混凝土结构",
                          "型钢混凝土结构", "铝合金结构", "木结构"],
        "keywords": ["钢筋", "模板", "混凝土", "钢结构", "砌体", "主体结构", "框架",
                      "剪力墙", "梁板", "柱", "预应力", "螺栓", "焊接"],
        "keywords_en": ["reinforcement", "rebar", "concrete", "steel structure", "steelwork",
                        "formwork", "masonry", "frame", "shear wall", "beam", "column",
                        "slab", "prestressed", "welding", "bolting", "steel beam",
                        "metal deck", "composite deck", "shear key", "pedestal",
                        "casting", "grouting", "post-tensioning"],
    },
    "03_Architecture": {
        "zh": "建筑装饰装修",
        "sub_divisions": ["建筑地面", "抹灰", "外墙防水", "门窗", "吊顶",
                          "轻质隔墙", "饰面板", "幕墙", "涂饰", "细部"],
        "keywords": ["装饰", "装修", "地面", "抹灰", "门窗", "吊顶", "隔墙",
                      "饰面", "涂饰", "细部", "地面工程", "地坪"],
        "keywords_en": ["finishing", "plastering", "flooring", "ceiling", "partition",
                        "curtain wall", "cladding", "painting", "tiling", "floor finish",
                        "wall finish", "ceiling finish", "drywall"],
    },
    "04_Roofing": {
        "zh": "建筑屋面",
        "sub_divisions": ["基层与保护", "保温与隔热", "防水与密封", "瓦面与板面", "细部构造"],
        "keywords": ["屋面", "防水", "保温", "隔热", "瓦", "屋顶", "天沟", "檐口"],
        "keywords_en": ["roof", "roofing", "waterproofing", "insulation", "thermal",
                        "gutter", "flashing", "parapet", "roof deck", "roof covering"],
    },
    "05_Electrical": {
        "zh": "建筑电气",
        "sub_divisions": ["室外电气", "变配电室", "供电干线", "电气动力",
                          "电气照明", "备用和不间断电源", "防雷及接地"],
        "keywords": ["电气", "配电", "变压器", "电缆", "接地", "防雷", "照明",
                      "开关柜", "母线槽", "发电机", "UPS", "弱电", "变配电"],
        "keywords_en": ["electrical", "power", "distribution", "transformer", "cable",
                        "earthing", "grounding", "lightning", "lighting", "switchgear",
                        "busbar", "generator", "UPS", "ELV", "low voltage", "panel",
                        "tray", "conduit", "substation"],
    },
    "06_HVAC": {
        "zh": "通风与空调",
        "sub_divisions": ["送风系统", "排风系统", "防排烟系统", "舒适性空调系统",
                          "净化空调系统", "空调水系统", "冷却水系统", "设备自控系统"],
        "keywords": ["通风", "空调", "风机", "风管", "制冷", "冷却塔", "暖通",
                      "HVAC", "新风", "排烟", "冷机", "热泵", "空调水"],
        "keywords_en": ["ventilation", "air conditioning", "HVAC", "fan", "duct",
                        "cooling", "chiller", "heating", "AHU", "FCU", "exhaust",
                        "fresh air", "smoke extraction", "heat pump", "cooling tower",
                        "refrigeration", "BMS"],
    },
    "07_Plumbing": {
        "zh": "建筑给排水",
        "sub_divisions": ["室内给水系统", "室内排水系统", "室内热水系统",
                          "卫生器具", "室内供暖系统", "室外给水管网",
                          "室外排水管网", "建筑中水系统", "雨水系统"],
        "keywords": ["给排水", "给水", "排水", "管道", "水泵", "水箱", "阀门",
                      "消防水", "喷淋", "消火栓", "污水", "雨水"],
        "keywords_en": ["plumbing", "water supply", "drainage", "sewage", "wastewater",
                        "pipe", "piping", "pump", "valve", "hydrant", "sprinkler",
                        "fire protection", "fire fighting", "sanitary", "water tank",
                        "rain water", "storm water", "clean water", "PPR pipe",
                        "PVC pipe", "bioseptic", "septic tank", "grease trap",
                        "water pipe", "roof drain", "hot water", "chilled water"],
    },
    "08_Intelligent": {
        "zh": "智能建筑",
        "sub_divisions": ["智能化集成系统", "信息网络系统", "综合布线系统",
                          "安全防范系统", "火灾自动报警系统", "建筑设备监控系统"],
        "keywords": ["智能化", "综合布线", "监控", "安防", "门禁", "火灾报警",
                      "网络", "机房", "BA系统", "FA系统", "SA系统"],
        "keywords_en": ["intelligent building", "BMS", "fire alarm", "CCTV", "access control",
                        "security", "IT network", "structured cabling", "smoke detector",
                        "fire detection", "PA system", "CCTV system", "SCADA",
                        "building automation", "smart building"],
    },
    "09_Elevator": {
        "zh": "电梯",
        "sub_divisions": ["电力驱动的曳引式电梯", "液压电梯", "自动扶梯", "自动人行道"],
        "keywords": ["电梯", "扶梯", "升降机", "曳引", "电梯井", "机房"],
        "keywords_en": ["elevator", "lift", "escalator", "hoist", "elevator shaft",
                        "elevator machine room", "traction", "hydraulic lift"],
    },
    "10_Energy": {
        "zh": "建筑节能",
        "sub_divisions": ["墙体节能", "幕墙节能", "门窗节能", "屋面节能",
                          "地面节能", "采暖节能", "通风与空调节能", "配电照明节能"],
        "keywords": ["节能", "保温", "能耗", "绿色建筑", "LEED"],
        "keywords_en": ["energy saving", "energy efficiency", "thermal insulation",
                        "green building", "LEED", "BREEAM", "solar panel",
                        "heat recovery", "sustainable"],
    },
    "10_Outdoor": {
        "zh": "室外工程",
        "sub_divisions": ["室外建筑环境", "室外安装工程"],
        "keywords": ["道路", "广场", "停车场", "绿化", "景观", "围墙", "室外管网"],
        "keywords_en": ["road", "roadwork", "pavement", "carpark", "parking", "landscape",
                        "drainage channel", "external works", "site work", "earth road",
                        "asphalt", "concrete road", "culvert", "retaining wall",
                        "external paving", "hard scape", "soft scape"],
    },
    "11_Scaffolding": {
        "zh": "脚手架工程",
        "sub_divisions": ["落地式脚手架", "悬挑式脚手架", "门式脚手架", "附着式升降脚手架",
                          "卸料平台", "操作平台", "移动式脚手架", "外脚手架"],
        "keywords": ["脚手架", "脚手管", "门架", "门式架", "扣件", "连墙件", "扫地杆",
                      "卸料平台", "操作平台", "剪刀撑", "脚手板", "安全网", "架体", "外架"],
        "keywords_en": ["scaffolding", "scaffold", "shoring", "falsework", "staging",
                        "working platform", "loading platform", "unloading platform",
                        "bowl buckle", "ring lock", "cuplock", "tube and coupler",
                        "mobile scaffold", "tower scaffold", "birdcage scaffold",
                        "cantilever scaffold", "suspended scaffold"],
    },
    "12_Machinery": {
        "zh": "施工机械安装工程",
        "sub_divisions": ["塔式起重机", "施工升降机", "物料提升机", "吊篮"],
        "keywords": ["塔吊", "塔式起重机", "施工升降机", "施工电梯", "物料提升机",
                      "吊篮", "安拆", "安装拆卸", "起重机械", "起重吊装"],
        "keywords_en": ["tower crane", "crane", "hoist", "passenger hoist", "material hoist",
                        "gondola", "crane erection", "crane installation", "crane dismantling",
                        "crane assembly", "crane disassembly", "lifting equipment",
                        "mobile crane", "crawler crane", "gantry crane",
                        "crane foundation", "crane base", "mast climber"],
    },
    "13_Fire_Safety": {
        "zh": "消防",
        "sub_divisions": [],
        "keywords": ["消防", "防火", "灭火", "火灾", "气体灭火", "消防炮",
                      "消火栓", "水喷雾", "喷淋", "火警", "阻燃"],
        "keywords_en": ["fire safety", "fire protection", "fire fighting", "fire alarm",
                        "sprinkler", "hydrant", "fire extinguisher", "smoke detector",
                        "fireproof", "fire resistant"],
    },
    "14_Safety": {
        "zh": "安全",
        "sub_divisions": [],
        "keywords": ["安全技术", "安全检查", "安全生产", "安全管理",
                      "高处作业", "安全帽", "安全网", "安全带",
                      "安全防护", "临边防护", "洞口防护", "安全通道"],
        "keywords_en": ["safety", "fall protection", "hard hat", "safety net",
                        "safety harness", "lifeline", "guardrail", "edge protection"],
    },
    "99_General": {
        "zh": "通用/跨专业",
        "sub_divisions": [],
        "keywords": ["安全文明", "测量", "检验试验", "工程测量",
                      "制图标准", "术语标准", "质量管理体系", "文件归档"],
        "keywords_en": ["general requirement", "survey", "terminology",
                        "drafting standard", "quality management system"],
    }
}

# Document type classification rules (Chinese keywords -> English folder name)
DOC_TYPE_RULES = {
    "Project_Document": {
        "zh": "项目文档",
        "keywords": ["地勘报告", "勘察报告", "地质勘察", "测量报告", "测绘报告",
                      "检测报告", "试验报告", "施工日志", "图纸会审", "设计交底",
                      "桩基检测", "沉降观测", "竣工验收", "开工报告", "竣工报告"],
        "has_gb50300_subdirs": True  # Sub-classified by GB50300
    },
    "Construction_Organization": {
        "zh": "施工组织设计",
        "keywords": ["施工组织设计"],
        "has_gb50300_subdirs": False  # Project-level, flat storage
    },
    "Construction_Method": {
        "zh": "施工方案",
        "keywords": ["施工方案", "专项方案", "method statement", "method of statement",
                      "work method", "construction method", "method of construction",
                      "联审记录", "联审意见", "方案评审", "方案审查", "方案审核",
                      "联审纪要", "联审会议", "联审确认单", "审查意见"],
        "has_gb50300_subdirs": False  # Use YAML tags instead
    },
    "Technical_Management": {
        "zh": "技术管理策划",
        "keywords": ["技术管理策划", "技术策划"],
        "has_gb50300_subdirs": False  # Project-level, flat storage
    },
    "Quality_Management": {
        "zh": "质量策划",
        "keywords": ["质量策划"],
        "has_gb50300_subdirs": False  # Project-level, flat storage
    },
    "Technical_Standards": {
        "zh": "技术规范",
        "keywords": ["规范", "标准", "规程", "GB", "JGJ", "DL", "CECS", "SNI", "ASTM", "ASME", "IEEE", "IEC", "NFPA", "ACI", "AISC"],
        "has_gb50300_subdirs": True  # Sub-classified by country + GB50300
    },
    "Company_Regulations": {
        "zh": "公司管理规定",
        "keywords": ["管理规定", "管理制度", "管理手册", "企业标准", "公司制度", "内部规定", "危大工程管理"],
        "has_gb50300_subdirs": False,  # Flat storage under CN_Standards/Company_Regulations/
        "exclude_keywords": ["住建部", "建设部", "国务院", "部委", "令第", "建办质", "建质", "公告", "中华人民共和国"]  # Gov documents → Technical_Standards
    },
    "Standard_Drawings": {
        "zh": "标准图集",
        "keywords": ["图集", "详图", "节点", "G101", "G329", "G901", "03G", "04G", "05G", "06G", "07G", "08G", "09G", "10G", "11G", "12G", "13G", "14G", "15G", "16G", "17G", "18G", "19G", "20G", "21G", "22G", "23G"],
        "has_gb50300_subdirs": True  # Sub-classified by GB50300
    },
    "Calculation_Sheets": {
        "zh": "计算书",
        "keywords": ["计算书"],
        "has_gb50300_subdirs": True  # Sub-classified by GB50300 (e.g. 02_Structure for formwork calcs)
    },
    "Equipment_Manuals": {
        "zh": "机械设备说明书",
        "keywords": ["说明书", "manual book", "manual", "brosur", "brochure", "handbook", "catalog",
                      "product specification", "technical data", "specification sheet",
                      "操作手册", "使用手册", "安装手册", "spec", "datasheet", "技术参数"],
        "has_gb50300_subdirs": True,  # Sub-classified by GB50300 (e.g. 12_Machinery for crane manuals)
        "exclude_keywords": ["施工方案", "专项方案", "method statement", "管理手册", "管理制度"]
        # Exclude: method statements and management manuals → Construction_Method / Company_Regulations
    }
}

# Country code detection for Technical_Standards
# IMPORTANT: Keywords must be specific enough to avoid false substring matches.
# Short codes like "UL", "EN", "BS", "DL", "HB" etc. are removed because they
# match random substrings in Chinese text (e.g., "UL" inside words, "EN" inside "人民ENB...").
# Instead, we use regex patterns with word boundaries or standard-number patterns.
COUNTRY_RULES = {
    "CN_Standards": {
        # 中国规范编号：GB, GB/T, JGJ, JGJ/T, CECS, CJJ, JTG, JTJ etc.
        # Use regex patterns to match standard numbers like "GB 50096", "JGJ 130", "CECS 273"
        "patterns": [
            r"GB\s*/?\s*T?\s*\d",       # GB 50096, GB/T 50001
            r"JGJ\s*/?\s*T?\s*\d",       # JGJ 130, JGJ/T
            r"CECS\s*\d",                 # CECS 273
            r"CJJ\s*/?\s*T?\s*\d",       # CJJ 1, CJJ/T
            r"JTG\s*\d",                  # JTG D60
            r"JTJ\s*\d",                  # JTJ 001
            r"中国",                      # 中文 "中国"
            r"中华人民共和国",            # Full name
        ],
        "zh": "中国规范"
    },
    "ID_Standards": {
        "patterns": [
            r"SNI\s*\d",                  # SNI 03-2847
            r"印尼",
            r"Indonesia",
        ],
        "zh": "印尼规范"
    },
    "US_Standards": {
        # 美国规范编号：ASTM, ASME, IEEE, NFPA, ACI, AISC, ASCE, IBC, NEC
        # All are 3+ letter codes followed by numbers, very specific
        "patterns": [
            r"ASTM\s*[A-Z]?\s*\d",       # ASTM A36, ASTM C150
            r"ASME\s*[A-Z]?\s*\d",       # ASME B31.3
            r"IEEE\s*\d",                  # IEEE 802.3
            r"NFPA\s*\d",                  # NFPA 70
            r"ACI\s*\d",                   # ACI 318
            r"AISC\s*\d",                  # AISC 360
            r"ASCE\s*\d",                  # ASCE 7
            r"IBC\s*\d",                   # IBC 2021
            r"NEC\s*\d",                   # NEC 2020
            r"ANSI\s*/?\s*[A-Z]?\s*\d",   # ANSI/AISC 360
        ],
        "zh": "美国规范"
    },
    "EU_Standards": {
        # 欧洲规范编号：EN xxxx, BS EN, DIN, ISO, IEC, Eurocode
        # EN must be followed by a number to avoid matching random "EN" substrings
        "patterns": [
            r"EN\s*\d{3,}",              # EN 1991 (at least 3 digits)
            r"BS\s*EN\s*\d",             # BS EN 1991
            r"DIN\s*\d",                  # DIN 1045
            r"ISO\s*\d",                  # ISO 9001
            r"IEC\s*\d",                  # IEC 60364
            r"Eurocode",                  # Eurocode 2
            r"欧洲",                      # 中文 "欧洲"
        ],
        "zh": "欧洲规范"
    }
}


# ============================================================
# Extraction Prompts (per document type)
# ============================================================

EXTRACTION_PROMPTS = {
    "Construction_Organization": """
请从以下施工组织设计文档中提取关键信息，严格按照以下结构输出：

## 一、项目基本信息
- 工程名称、地点、规模
- 建设单位、设计单位、监理单位
- 合同工期、质量目标

## 二、工程概况
- 建筑概况（建筑面积、层数、结构类型）
- 结构概况（基础形式、主体结构）
- 机电概况（如有）
- 现场条件（场地、气候、周边环境）

## 三、总体部署
- 项目管理组织架构
- 施工区段划分
- 总体施工流程
- 关键线路

## 四、重点难点
- 组织管理重点
- 技术难点
- 应对措施

## 五、资源配置
- 劳动力计划
- 主要材料计划
- 机械设备计划

## 六、进度计划
- 主要里程碑节点
- 工期控制参数

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Construction_Method": """
请从以下施工方案文档中提取关键信息，严格按照以下结构输出：

## 一、编制依据
- 规范标准清单
- 设计图纸
- 施工组织设计

## 二、工程概况
- 方案适用范围
- 设计参数（本专业）
- 施工条件

## 三、施工安排
- 管理组织及分工
- 施工流水段划分
- 与总进度计划的衔接

## 四、施工准备
- 技术准备（交底、检测）
- 现场准备（场地、防护）
- 机具设备配置
- 劳动力配置

## 五、施工工艺流程
- 工艺流程图/步骤
- 操作要点
- 技术要求
- 质量控制标准

## 六、安全文明施工
- 危险源识别
- 安全措施
- 应急预案（如有）

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Technical_Management": """
请从以下技术管理策划文档中提取关键信息，严格按照以下结构输出：

## 一、项目基本信息
- 工程名称、地点、规模
- 项目基础信息

## 二、工程概况与风险
- 工程概况
- 工程重难点分析
- 工程风险识别
- 危大工程管控计划

## 三、技术管理体系
- 项目组织架构
- 技术系统人员配置
- 技术管理制度编制计划

## 四、技术措施总览
- 各专业主要技术措施（土方、地下、钢筋、模板、混凝土、钢结构、幕墙、装饰、机电等）
- 关键工序工艺要点

## 五、技术工作计划
- 施组方案编制计划
- 三优化创效计划（设计优化、方案优化）
- 科技进步计划
- 四新技术应用计划
- 技术培训计划
- 技术交底计划

## 六、资源配置计划
- 主要施工设备计划
- 检试验测量计划
- 实测实量计划
- 技术复核计划

## 七、技术管理计划
- 资料管理计划
- 绿色施工计划
- 人才培养计划
- 影像资料计划

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Quality_Management": """
请从以下质量策划文档中提取关键信息，严格按照以下结构输出：

## 一、项目基本信息
- 工程名称、地点、规模
- 建设概况、设计概况（建筑/结构/机电）
- 环境特征及现场条件

## 二、质量目标
- 总体质量目标
- 分部分项工程目标分解

## 三、质量管理体系
- 质量管理组织机构
- 主要管理人员职责
- 质量管理制度

## 四、总体思路及实施策划
- 教育培训计划
- 技术准备、资料管理
- 测量控制、原材料控制
- 计量管理、检试验管理
- 隐蔽工程管理
- 新技术应用

## 五、质量控制措施
- 细部亮点策划（基础、主体、装饰、机电、室外）
- 主要分部分项工程质量控制措施
- 关键过程和特殊过程控制
- 质量通病防治措施（全专业）

## 六、成品保护措施
- 成品保护计划
- 主要分项成品和设备保护措施
- 交工前成品保护措施

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Technical_Standards": """
请从以下技术规范文档中提取关键信息，严格按照以下结构输出：

## 一、规范基本信息
- 规范名称、编号
- 适用范围
- 版本日期

## 二、核心工艺逻辑
- 主要技术要求
- 关键工艺参数
- 材料设备要求

## 三、质量验收标准
- 检验项目
- 验收指标
- 检测方法
- 强制性条文

## 四、安全风险点
- 安全注意事项
- 强制性条文
- 禁止事项

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Standard_Drawings": """
请从以下标准图集文档中提取关键信息，严格按照以下结构输出：

## 一、图集基本信息
- 图集名称、编号
- 适用部位
- 版本日期

## 二、节点构造
- 构造层次
- 各层材料及厚度
- 关键尺寸

## 三、材料要求
- 材料规格
- 性能指标
- 替代选项

## 四、施工要点
- 施工工艺
- 注意事项
- 质量要求

请保持原文的技术参数和数值准确，不添加个人解释。
""",
    "Calculation_Sheets": """
请从以下结构计算书文档中提取关键信息，严格按照以下结构输出：

## 一、计算基本信息
- 计算项目名称
- 计算依据（规范标准）
- 设计参数（荷载、材料、截面尺寸等）

## 二、计算模型
- 结构简图描述
- 边界条件
- 荷载组合

## 三、计算过程
- 关键计算步骤
- 中间结果
- 控制参数

## 四、计算结论
- 承载力/变形/稳定性验算结果
- 是否满足规范要求
- 结论性意见

请保持原文的所有数值、公式、参数准确，不添加个人解释。
""",
    "Equipment_Manuals": """
请从以下机械设备说明书中提取关键信息，严格按照以下结构输出：

## 一、设备基本信息
- 设备名称、型号、制造商
- 出厂编号/序列号
- 主要技术参数（起重量、功率、尺寸等）

## 二、技术规格
- 性能参数表
- 工作范围
- 速度/效率参数

## 三、安装要求
- 基础/地基要求
- 安装空间要求
- 附属设备要求

## 四、安全要求
- 安全装置
- 操作限制
- 维护保养要求

## 五、主要部件
- 关键零部件清单
- 润滑/保养要求

请保持原文的技术参数和数值准确，不添加个人解释。
"""
}


# ============================================================
# Classification Functions
# ============================================================

def classify_document_type(filename):
    """Classify document type based on filename keywords.
    
    Returns:
        tuple: (doc_type_en, doc_type_zh)
    """
    filename_lower = filename.lower()
    for doc_type_en, rule in DOC_TYPE_RULES.items():
        for keyword in rule["keywords"]:
            if keyword.lower() in filename_lower:
                # Check exclude_keywords (e.g., government docs should not be Company_Regulations)
                exclude_kws = rule.get("exclude_keywords", [])
                if any(ex_kw.lower() in filename_lower for ex_kw in exclude_kws):
                    # Government document → Technical_Standards
                    return "Technical_Standards", "技术规范"
                return doc_type_en, rule["zh"]
    return "Technical_Standards", "技术规范"  # Default: treat unknown docs as standards


# ============================================================
# Hazardous Project Classification (危大/超危大工程判定)
# Based on 住建部31号令 + 建办质〔2018〕31号
# ============================================================

HAZARDOUS_RULES = {
    # 一、基坑工程（01_Foundation）
    "01_Foundation": {
        "危大": [
            {"name": "基坑工程", "conditions": ["开挖深度≥3m", "开挖深度<3m但地质/周边复杂"], "patterns": [r"开挖深度[^，。]*[3-9]\d*\.?\d*\s*m", r"深度[^，。]*[3-9]\d*\.?\d*\s*m", r"基坑.*支护", r"基坑.*降水"]},
            {"name": "土方开挖工程", "conditions": ["可能影响周边安全的土方开挖"], "patterns": [r"土方开挖"]},
            {"name": "人工挖孔桩", "conditions": ["人工挖孔桩工程"], "patterns": [r"人工挖孔桩"]},
        ],
        "超危大": [
            {"name": "深基坑工程", "conditions": ["开挖深度≥5m", "开挖深度<5m但地质/周边复杂"], "patterns": [r"开挖深度[^，。]*[5-9]\d*\.?\d*\s*m", r"深度[^，。]*[5-9]\d*\.?\d*\s*m"]},
            {"name": "人工挖孔桩-深", "conditions": ["开挖深度≥5m的人工挖孔桩"], "patterns": [r"人工挖孔桩.*深度[^，。]*[5-9]"]},
        ]
    },
    # 二、模板工程及支撑体系（02_Structure）
    "02_Structure": {
        "危大": [
            {"name": "工具式模板工程", "conditions": ["滑模/爬模/飞模/隧道模"], "patterns": [r"滑模|爬模|飞模|隧道模"]},
            {"name": "混凝土模板支撑-高度", "conditions": ["搭设高度≥5m"], "patterns": [r"模板.*搭设高度[^，。]*[5-9]\d*\.?\d*\s*m", r"搭设高度[^，。]*[5-9]\d*\.?\d*\s*m.*模板"]},
            {"name": "混凝土模板支撑-跨度", "conditions": ["搭设跨度≥10m"], "patterns": [r"模板.*跨度[^，。]*(?:1[0-9]|[2-9]\d)\.?\d*\s*m", r"跨度[^，。]*(?:1[0-9]|[2-9]\d)\.?\d*\s*m.*模板"]},
            {"name": "混凝土模板支撑-荷载", "conditions": ["施工总荷载≥10kN/m²", "集中线荷载≥15kN/m"], "patterns": [r"总荷载[^，。]*1[0-9]\d*\s*kN", r"线荷载[^，。]*1[5-9]\d*\s*kN"]},
            {"name": "承重支撑体系", "conditions": ["钢结构安装等满堂支撑体系"], "patterns": [r"满堂支撑|承重支撑|支模架|模板支架"]},
            {"name": "钢结构安装工程", "conditions": ["钢结构/网架/索膜结构安装"], "patterns": [r"钢结构.*安装", r"网架.*安装", r"索膜.*安装"]},
        ],
        "超危大": [
            {"name": "工具式模板工程", "conditions": ["滑模/爬模/飞模/隧道模"], "patterns": [r"滑模|爬模|飞模|隧道模"]},
            {"name": "混凝土模板支撑-高度", "conditions": ["搭设高度≥8m"], "patterns": [r"模板.*搭设高度[^，。]*[89]\d*\.?\d*\s*m", r"搭设高度[^，。]*[89]\d*\.?\d*\s*m.*模板", r"搭设高度[^，。]*[1-9]\d{2,}\.?\d*\s*m"]},
            {"name": "混凝土模板支撑-跨度", "conditions": ["搭设跨度≥18m"], "patterns": [r"模板.*跨度[^，。]*(?:1[8-9]|[2-9]\d)\.?\d*\s*m", r"跨度[^，。]*(?:1[8-9]|[2-9]\d)\.?\d*\s*m.*模板"]},
            {"name": "混凝土模板支撑-荷载", "conditions": ["施工总荷载≥15kN/m²", "集中线荷载≥20kN/m"], "patterns": [r"总荷载[^，。]*1[5-9]\d*\s*kN", r"线荷载[^，。]*2[0-9]\d*\s*kN"]},
            {"name": "承重支撑-单点≥7kN", "conditions": ["承受单点集中荷载≥7kN"], "patterns": [r"单点集中荷载[^，。]*[7-9]\d*\s*kN"]},
            {"name": "钢结构-高度≥100m", "conditions": ["安装高度≥100m"], "patterns": [r"钢结构.*安装高度[^，。]*(?:1\d{2}|[2-9]\d{2,})\s*m"]},
            {"name": "钢结构-跨度≥36m", "conditions": ["跨度≥36m或悬挑≥18m"], "patterns": [r"钢结构.*跨度[^，。]*(?:[3-9]\d|[1-9]\d{2,})\s*m"]},
            {"name": "钢结构-临时支架≥18m", "conditions": ["临时承重支架高度>18m或受力>50kN"], "patterns": [r"临时.*支架.*高度[^，。]*(?:1[8-9]|[2-9]\d)\s*m", r"临时.*支架.*受力[^，。]*[5-9]\d\s*kN"]},
        ]
    },
    # 三、起重吊装及起重机械安装拆卸工程（12_Machinery）
    "12_Machinery": {
        "危大": [
            {"name": "非常规起重吊装", "conditions": ["非常规方法且单件≥10kN"], "patterns": [r"非常规.*起重", r"自制起重设备"]},
            {"name": "起重机械安装工程", "conditions": ["采用起重机械进行安装的工程"], "patterns": [r"起重机械.*安装"]},
            {"name": "起重机械安拆", "conditions": ["起重机械安装和拆卸工程"], "patterns": [r"塔吊[^，。]*安拆", r"塔式起重机[^，。]*安拆", r"施工升降机[^，。]*安拆", r"起重机械.*安拆"]},
            {"name": "多台机械作业", "conditions": ["2台及以上起重机械相互干扰"], "patterns": [r"2台.*起重|多台.*起重|相互干扰|群塔"]},
            {"name": "装配式构件吊装", "conditions": ["装配式建筑构件吊装"], "patterns": [r"装配式.*吊装|构件.*吊装"]},
        ],
        "超危大": [
            {"name": "非常规起重-大重量", "conditions": ["非常规方法且单件≥100kN"], "patterns": [r"单件[^，。]*[1-9]\d{2,}\s*kN", r"起吊重量[^，。]*[1-9]\d{2,}\s*kN"]},
            {"name": "起重机械-大型", "conditions": ["起重量≥300kN或搭设高度≥200m或基础标高≥200m"], "patterns": [r"起重量[^，。]*[3-9]\d{2,}\s*kN", r"搭设.*高度[^，。]*(?:[2-9]\d{2,})\s*m"]},
            {"name": "非标准升降机安装", "conditions": ["非说明书基础/附墙形式的施工升降机"], "patterns": [r"非.*说明书.*基础|非.*说明书.*附墙"]},
            {"name": "外挂式塔吊", "conditions": ["外挂式塔式起重机安拆"], "patterns": [r"外挂式.*塔吊|外挂.*塔式起重机"]},
            {"name": "屋面吊拆塔吊", "conditions": ["使用屋面吊拆卸塔吊"], "patterns": [r"屋面吊.*拆卸|拆卸.*屋面吊"]},
            {"name": "架桥机", "conditions": ["架桥机安拆或使用"], "patterns": [r"架桥机"]},
            {"name": "群塔-4台以上", "conditions": ["4台及以上塔吊起重臂交叉"], "patterns": [r"[4-9]台.*塔|群塔.*交叉|4台.*塔式起重机"]},
        ]
    },
    # 四、脚手架工程（11_Scaffolding）
    "11_Scaffolding": {
        "危大": [
            {"name": "落地式脚手架", "conditions": ["搭设高度≥24m"], "patterns": [r"落地式.*脚手架.*高度[^，。]*(?:[2-9]\d|[1-9]\d{2,})\.?\d*\s*m", r"搭设高度[^，。]*(?:[2-9]\d|[1-9]\d{2,})\.?\d*\s*m.*落地", r"脚手架.*(?:架体|搭设|最高).*高度[^，。]*(?:[2-9]\d|[1-9]\d{2,})\.?\d*\s*m", r"高度[^，。]*(?:[2-9]\d|[1-9]\d{2,})\.?\d*\s*m.*脚手架"]},
            {"name": "附着式升降脚手架", "conditions": ["各类附着式升降脚手架"], "patterns": [r"附着式.*升降.*脚手架|爬架"]},
            {"name": "悬挑式脚手架", "conditions": ["各类悬挑式脚手架"], "patterns": [r"悬挑.*脚手架"]},
            {"name": "吊篮工程", "conditions": ["高处作业吊篮"], "patterns": [r"吊篮"]},
            {"name": "卸料平台", "conditions": ["各类卸料平台"], "patterns": [r"卸料平台"]},
            {"name": "操作平台", "conditions": ["各类操作平台"], "patterns": [r"操作平台"]},
            {"name": "异型脚手架", "conditions": ["异型脚手架工程"], "patterns": [r"异型.*脚手架"]},
        ],
        "超危大": [
            {"name": "落地式脚手架-高", "conditions": ["搭设高度≥50m"], "patterns": [r"落地.*脚手架.*高度[^，。]*(?:[5-9]\d|[1-9]\d{2,})\s*m", r"搭设高度[^，。]*(?:[5-9]\d|[1-9]\d{2,})\s*m.*落地"]},
            {"name": "附着式升降脚手架", "conditions": ["各类附着式升降脚手架"], "patterns": [r"附着式.*升降.*脚手架|爬架"]},
            {"name": "悬挑式-段高≥20m", "conditions": ["分段架体搭设高度≥20m"], "patterns": [r"悬挑.*段.*高度[^，。]*(?:[2-9]\d)\s*m", r"分段.*高度[^，。]*(?:[2-9]\d)\s*m"]},
            {"name": "吊挂平台操作架", "conditions": ["用于装饰装修及机电安装的吊挂平台操作架及索网式脚手架"], "patterns": [r"吊挂平台|索网式.*脚手架"]},
            {"name": "落地运输接料平台架-高", "conditions": ["搭设高度≥50m"], "patterns": [r"运输接料.*平台.*高度[^，。]*(?:[5-9]\d|[1-9]\d{2,})\s*m"]},
            {"name": "异型脚手架-无法设连墙件", "conditions": ["无法按标准设连墙件或立杆无法落地"], "patterns": [r"无法.*连墙件|立杆.*无法.*落地"]},
            {"name": "吊篮-非标准安装", "conditions": ["无法按产品说明书安装的吊篮"], "patterns": [r"吊篮.*无法.*安装|无法.*说明书.*吊篮"]},
        ]
    },
    # 五/六/七/八类归入 99_General
    "99_General": {
        "危大": [
            {"name": "拆除工程", "conditions": ["可能影响行人/交通/设施的拆除"], "patterns": [r"拆除工程", r"拆除施工"]},
            {"name": "暗挖工程", "conditions": ["矿山法/盾构法/顶管法/箱涵法施工的隧道、洞室"], "patterns": [r"暗挖|矿山法|盾构法|顶管法|箱涵法|隧道.*施工"]},
            {"name": "幕墙安装", "conditions": ["建筑幕墙安装工程"], "patterns": [r"幕墙.*安装"]},
            {"name": "水下作业", "conditions": ["水下作业工程"], "patterns": [r"水下作业"]},
            {"name": "注浆帷幕", "conditions": ["地下隧道注浆帷幕工程"], "patterns": [r"注浆帷幕"]},
            {"name": "冻结法", "conditions": ["冻结法工程"], "patterns": [r"冻结法"]},
            {"name": "装配式构件安装", "conditions": ["装配式建筑混凝土预制构件安装"], "patterns": [r"装配式.*构件.*安装"]},
            {"name": "无梁楼盖土方回填", "conditions": ["无梁楼盖结构地下室顶板上的土方回填"], "patterns": [r"无梁楼盖.*回填"]},
            {"name": "底板钢筋支撑>1.5m", "conditions": ["厚度>1.5m的底板钢筋支撑工程"], "patterns": [r"底板.*钢筋支撑.*厚度[^，。]*(?:[2-9]\d*\.?\d*|1\.[5-9])\s*m"]},
            {"name": "有限空间作业", "conditions": ["含有有限空间作业的分部分项工程"], "patterns": [r"有限空间"]},
            {"name": "四新技术", "conditions": ["新技术/新工艺/新材料/新设备尚无标准的"], "patterns": [r"新技术|新工艺|新材料|新设备"]},
        ],
        "超危大": [
            {"name": "拆除-特殊构筑物", "conditions": ["码头/桥梁/高架/烟囱/水塔/有毒/易燃等特殊拆除"], "patterns": [r"烟囱.*拆除|桥梁.*拆除|高架.*拆除|码头.*拆除|水塔.*拆除"]},
            {"name": "拆除-文保建筑", "conditions": ["文物保护建筑/优秀历史建筑/历史文化风貌区影响范围"], "patterns": [r"文物保护.*拆除|历史建筑.*拆除|风貌区.*拆除"]},
            {"name": "拆除-大型", "conditions": ["待拆高度≥10m或面积≥1000m²"], "patterns": [r"拆除.*高度[^，。]*(?:[1-9]\d)\s*m|拆除.*面积[^，。]*(?:[1-9]\d{3,})\s*m²"]},
            {"name": "暗挖工程", "conditions": ["矿山法/盾构法/顶管法/箱涵法施工的隧道、洞室"], "patterns": [r"暗挖|矿山法|盾构法|顶管法|箱涵法"]},
            {"name": "幕墙-高≥50m", "conditions": ["施工高度≥50m的建筑幕墙安装"], "patterns": [r"幕墙.*高度[^，。]*(?:[5-9]\d|[1-9]\d{2,})\s*m"]},
            {"name": "水下作业", "conditions": ["水下作业工程"], "patterns": [r"水下作业"]},
            {"name": "注浆帷幕", "conditions": ["地下隧道注浆帷幕工程"], "patterns": [r"注浆帷幕"]},
            {"name": "冻结法", "conditions": ["冻结法工程"], "patterns": [r"冻结法"]},
            {"name": "大型结构整体施工", "conditions": ["重量≥1000kN的大型结构整体顶升/平移/转体"], "patterns": [r"整体.*顶升|整体.*平移|整体.*转体"]},
            {"name": "四新技术", "conditions": ["新技术/新工艺/新材料/新设备尚无标准的"], "patterns": [r"新技术|新工艺|新材料|新设备"]},
        ]
    },
}


def classify_project_info(content, filename=""):
    """Extract project name and building type from document content.
    
    Uses filename keywords + content patterns to identify:
    1. Project name (工程名称)
    2. Building type (建筑类型): 工业厂房, 公寓, 超高层, 会展中心, 
       数据中心, 商业综合体, 办公楼, 学校, 医院, 住宅, 仓储物流, etc.
    
    Args:
        content: Document text content
        filename: Document filename
        
    Returns:
        dict: {project_name: str, building_type: str}
    """
    combined = filename + " " + content[:8000]
    combined_lower = combined.lower()
    
    # ============================================================
    # 1. Extract project name
    # ============================================================
    project_name = ""
    
    # Pattern A: "工程名称：XXX" or "工程名称:XXX" or "工程名称 XXX"
    name_patterns = [
        r"工程名称[：:]\s*(.{2,40}?)[\n,，。；]",
        r"工程名称[：:\s]+(.{2,40}?)(?:\n|$)",
        r"项目名称[：:]\s*(.{2,40}?)[\n,，。；]",
        r"项目名称[：:\s]+(.{2,40}?)(?:\n|$)",
        r"工程名称[：:]\s*(.{2,40})",
        r"项目名称[：:]\s*(.{2,40})",
    ]
    for pat in name_patterns:
        match = re.search(pat, combined)
        if match:
            name = match.group(1).strip()
            # Clean trailing punctuation
            name = re.sub(r"[，,。；;\s]+$", "", name)
            if 2 <= len(name) <= 40:
                project_name = name
                break
    
    # Pattern B: filename-based extraction (for filenames like "XX项目_施工方案.docx")
    if not project_name:
        # Remove common suffixes from filename to extract project name
        stem = Path(filename).stem if filename else ""
        # Remove document type keywords
        suffixes = [
            "施工方案", "专项方案", "施工组织设计", "施组", "技术交底",
            "施工方案_草稿", "施工方案-草稿", "方法声明", "method statement",
            "work method", "method of statement",
            "_draft", "-draft", "(draft)", "（草稿）",
            "质量策划", "技术管理策划", "技术策划",
        ]
        name = stem
        for suffix in suffixes:
            if suffix.lower() in name.lower():
                name = name.lower().replace(suffix.lower(), "")
                break
        # Remove trailing separators (_ - | etc.)
        name = re.sub(r"[_\-|]+$", "", name).strip()
        # Remove date-like suffixes
        name = re.sub(r"[_\-]?\d{8}$", "", name).strip()
        name = re.sub(r"[_\-]?\d{4}\d{2}\d{2}$", "", name).strip()
        if 2 <= len(name) <= 40:
            project_name = name
    
    # ============================================================
    # 2. Classify building type
    # ============================================================
    building_type = "其他建筑"
    
    BUILDING_TYPE_RULES = [
        # Data centers (check first - high priority, specific)
        (["数据中心", "data center", "datacentre", "idc", "dc机房",
          "服务器机房", "机房工程", "damac", "damac"],
         "数据中心"),
        # Industrial factories / warehouses
        (["厂房", "工业厂房", "车间", "factory", "plant", "workshop",
          "warehouse", "仓储", "仓库", "物流", "logistics",
          "工业建筑", "工业设施", "生产车间"],
         "工业厂房"),
        # Convention / exhibition centers
        (["会展中心", "会展", "展览中心", "展览馆", "展厅",
          "convention", "exhibition", "expocenter", "fairground"],
         "会展中心"),
        # Super high-rise (≥100m or specifically named)
        (["超高层", "摩天楼", "super high-rise", "skyscraper",
          "supertall"],
         "超高层"),
        # High-rise residential
        (["高层住宅", "高层建筑", "高层", "住宅楼", "公寓",
          "residential", "apartment", "condominium", "residence"],
         "住宅/公寓"),
        # Commercial complexes
        (["商业综合体", "综合体", "购物中心", "商场", "商业中心",
          "shopping mall", "commercial complex", "retail",
          "商铺", "商业街"],
         "商业综合体"),
        # Office buildings
        (["办公楼", "写字楼", "办公", "office building", "office tower",
          "headquarter", "总部大楼"],
         "办公楼"),
        # Hospitals
        (["医院", "医疗", "门诊", "住院楼", "病房楼", "卫生中心",
          "hospital", "clinic", "medical center", "healthcare"],
         "医院"),
        # Schools / universities
        (["学校", "学校工程", "教学楼", "校园", "学校建设",
          "小学", "中学", "高中", "大学", "学院", "校区",
          "school", "university", "campus", "academy", "college"],
         "学校"),
        # Hotels
        (["酒店", "宾馆", "旅馆", "饭店", "度假村", "resort",
          "hotel", "resort hotel", "hospitality"],
         "酒店"),
        # Sports facilities
        (["体育场", "体育馆", "体育中心", "游泳馆", "竞技场",
          "stadium", "arena", "sports center", "gymnasium"],
         "体育设施"),
        # Airport / transportation
        (["机场", "航站楼", "火车站", "地铁站", "交通枢纽",
          "airport", "terminal", "metro station", "railway station"],
         "交通枢纽"),
        # Power plants / energy facilities
        (["发电厂", "变电站", "电厂", "电站", "光伏", "风电",
          "power plant", "substation", "power station",
          "solar farm", "wind farm"],
         "电力设施"),
        # Residential (lower-rise)
        (["住宅", "别墅", "住宅小区", "住宅工程", "安置房", "保障房",
          "housing", "residential project", "housing estate",
          "low-rise residential"],
         "住宅"),
    ]
    
    for keywords, btype in BUILDING_TYPE_RULES:
        for kw in keywords:
            if kw in combined_lower:
                building_type = btype
                break
        if building_type != "其他建筑":
            break
    
    # Height-based override: if content mentions building height > 100m
    if building_type not in ("超高层", "其他建筑"):
        height_match = re.search(r"(?:建筑|结构|房屋)?高度[^0-9]*(\d{3,})\s*m", combined_lower)
        if height_match:
            height = int(height_match.group(1))
            if height >= 100:
                building_type = "超高层"
    
    return {
        "project_name": project_name,
        "building_type": building_type,
    }


def classify_risk_level(content, filename, gb50300_code):
    """Classify construction method as 超危大/危大/普通 based on content analysis.
    
    Based on:
    - 住建部令第37号《危险性较大的分部分项工程安全管理规定》
    - 建办质〔2018〕31号 附件《危大工程专项施工方案编制指南》
    - 危大工程和超危大工程范围图例（2021版）
    
    Eight categories:
    1. 基坑工程 → 01_Foundation
    2. 模板工程及支撑体系 → 02_Structure
    3. 起重吊装及起重机械安装拆卸工程 → 12_Machinery
    4. 脚手架工程 → 11_Scaffolding
    5. 拆除工程 → 99_General
    6. 暗挖工程 → 99_General
    7. 钢结构/网架/索膜结构安装工程 → 02_Structure
    8. 其他 → 99_General
    
    Args:
        content: Document text content
        filename: Document filename
        gb50300_code: GB50300 division code (e.g., "11_Scaffolding")
        
    Returns:
        dict: {risk_level: str, risk_basis: str}
               risk_level: "超危大" / "危大" / "普通"
               risk_basis: matched rule description
    """
    result_level = "普通"
    result_basis = ""
    combined = (filename + " " + content[:30000]).lower()
    
    rules = HAZARDOUS_RULES.get(gb50300_code, {})
    
    # Check 超危大 first (higher priority)
    for rule in rules.get("超危大", []):
        for pattern in rule["patterns"]:
            if re.search(pattern, combined):
                return {
                    "risk_level": "超危大",
                    "risk_basis": f"建办质〔2018〕31号-{rule['name']}-{','.join(rule['conditions'])}"
                }
    
    # Check 危大
    for rule in rules.get("危大", []):
        for pattern in rule["patterns"]:
            # Template-related rules only match when "模板" is present in content
            if "模板" in rule["name"] and "模板" not in combined:
                continue
            if re.search(pattern, combined):
                if result_level == "普通":
                    result_level = "危大"
                    result_basis = f"建办质〔2018〕31号-{rule['name']}-{','.join(rule['conditions'])}"
    
    # Filename-based fallback: certain keywords always indicate at least 危大
    fname_lower = filename.lower()
    dangerous_keywords = ["深基坑", "高大模板", "超危大", "危大", "高支模",
                          "deep excavation", "deep foundation", "shoring",
                          "tower crane", "scaffolding", "crane erection",
                          "crane installation", "crane dismantling",
                          "formwork", "falsework", "working platform"]
    for kw in dangerous_keywords:
        if kw in fname_lower:
            if result_level == "普通":
                result_level = "危大"
                result_basis = f"文件名关键词-{kw}"
            break
    
    return {"risk_level": result_level, "risk_basis": result_basis}


def classify_gb50300(content, filename=""):
    """Classify document into GB50300 division based on content and filename.
    
    Args:
        content: Document text content
        filename: Document filename for additional context
        
    Returns:
        dict: {division_code, division_zh, sub_division, confidence}
    """
    # --- Filename priority rules ---
    # When the filename explicitly indicates a division, use it directly
    # to avoid false matches from ambiguous words like "基础" in content.
    FILENAME_PRIORITY_RULES = [
        # --- Specific first (longer phrases before shorter ones) ---
        # 01_Foundation: "XX基础" means actual foundation work, not machinery
        (["塔吊基础", "升降机基础", "施工电梯基础",
          "tower crane foundation", "crane foundation", "crane base",
          "pile", "piling", "excavation", "earthwork",
          "pit lift", "pile treatment", "pile cap"],
         "01_Foundation", "地基与基础"),
        (["深基坑", "基坑支护", "地基处理", "桩基工程"],
         "01_Foundation", "地基与基础"),
        # 11_Scaffolding keywords (Chinese + English)
        (["脚手架", "卸料平台", "操作平台", "门式架", "移动式脚手架",
          "scaffolding", "scaffold", "shoring", "falsework",
          "working platform", "loading platform", "cuplock", "ring lock"],
         "11_Scaffolding", "脚手架工程"),
        # 12_Machinery: installation/dismantling of heavy equipment
        (["塔吊安拆", "升降机安拆", "施工电梯安拆", "塔吊", "塔机", "施工升降机",
          "施工电梯", "物料提升机", "吊篮", "塔式起重机", "群塔",
          "履带吊", "履带起重机", "汽车吊", "汽车起重机", "吊索",
          "crawler crane", "mobile crane", "truck crane",
          "tower crane installation", "tower crane erection",
          "tower crane dismantling", "crane installation",
          "crane assembly", "crane disassembly",
          "crane erection", "crane dismantling",
          "tower crane", "passenger hoist", "material hoist",
          "gondola", "mast climber", "mobile crane"],
         "12_Machinery", "施工机械安装工程"),
        # 07_Plumbing: English plumbing keywords in filenames
        (["rain water pipe", "hydrant", "sprinkler", "pvc pipe",
          "bioseptic", "septic tank", "ppr pipe", "clean water",
          "roof drain", "water pipe", "plumbing"],
         "07_Plumbing", "建筑给排水"),
        # 05_Electrical: English electrical keywords
        (["electrical works", "lightning protection", "lightning grounding",
          "electrical and lightning"],
         "05_Electrical", "建筑电气"),
        # 08_Intelligent: fire alarm (distinct from plumbing fire protection)
        (["fire alarm installation"],
         "08_Intelligent", "智能建筑"),
        # 02_Structure: structural English keywords
        (["metal deck", "shear key", "pedestal repair",
          "steel structure", "reinforcement", "concrete casting",
          "chemical rebar", "post tensioning"],
         "02_Structure", "主体结构"),
        # 10_Outdoor: road works
        (["road work", "roadwork", "pavement", "site work"],
         "10_Outdoor", "室外工程"),
        # 03_Architecture (Architecture): roof works
        (["roof work", "roofing work", "roof installation"],
         "03_Architecture", "建筑装饰装修"),
        # 13_Fire_Safety (消防)
        (["fire safety", "fire fighting", "fire protection", "fire alarm",
          "fireproof", "fire resistant"],
         "13_Fire_Safety", "消防"),
        # 14_Safety (安全)
        (["安全检查", "安全技术规范", "高处作业", "安全帽", "安全网",
          "fall protection", "safety harness", "lifeline", "safety net"],
         "14_Safety", "安全"),
    ]
    
    # Equipment model → GB50300 division mapping (for Equipment_Manuals etc.)
    # Maps known construction equipment model patterns to 12_Machinery
    EQUIPMENT_MODEL_RULES = [
        (["wa350", "wa380", "wa600", "pc200", "pc300", "pc400",
          "excavator", "digger", "backhoe",
          "komatsu", "cat ", "caterpillar", "hitachi",
          "volvo ce", "doosan", "hyundai excavator",
          "loader", "bulldozer", "grader", "compactor",
          "dump truck", "generator", "compressor",
          "crane", "hoist", "winch",
          "tower crane", "crawler crane", "mobile crane", "truck crane",
          "tc7525", "tc7", "tc5610", "tc6015"],
         "12_Machinery", "施工机械安装工程"),
    ]
    
    fname_lower = filename.lower()
    for keywords, div_code, div_zh in FILENAME_PRIORITY_RULES:
        for kw in keywords:
            if kw.lower() in fname_lower:
                # Find best sub-division within the matched division
                division_info = GB50300_DIVISIONS[div_code]
                combined_for_sub = (filename + " " + content[:3000]).lower()
                best_sub = ""
                sub_scores = {}
                for sub in division_info["sub_divisions"]:
                    sub_scores[sub] = combined_for_sub.count(sub.lower())
                if sub_scores and max(sub_scores.values()) > 0:
                    best_sub = max(sub_scores, key=sub_scores.get)
                return {
                    "division_code": div_code,
                    "division_zh": div_zh,
                    "sub_division": best_sub,
                    "confidence": 0.95  # High confidence from filename match
                }
    
    # --- Equipment model matching (for Equipment_Manuals, Calculation_Sheets, etc.) ---
    for keywords, div_code, div_zh in EQUIPMENT_MODEL_RULES:
        for kw in keywords:
            if kw.lower() in fname_lower:
                division_info = GB50300_DIVISIONS[div_code]
                combined_for_sub = (filename + " " + content[:3000]).lower()
                best_sub = ""
                sub_scores = {}
                for sub in division_info["sub_divisions"]:
                    sub_scores[sub] = combined_for_sub.count(sub.lower())
                if sub_scores and max(sub_scores.values()) > 0:
                    best_sub = max(sub_scores, key=sub_scores.get)
                return {
                    "division_code": div_code,
                    "division_zh": div_zh,
                    "sub_division": best_sub,
                    "confidence": 0.85  # Medium-high confidence from equipment model match
                }
    
    # --- Content-based scoring (original logic + English keywords) ---
    combined_text = (filename + " " + content[:3000]).lower()
    combined_text_zh = combined_text  # For Chinese keyword matching
    combined_text_en = combined_text  # For English keyword matching (same string, different keyword sets)
    
    scores = {}
    for code, info in GB50300_DIVISIONS.items():
        score = 0
        # Chinese keywords
        for keyword in info["keywords"]:
            count = combined_text_zh.count(keyword.lower())
            score += count
        # English keywords (only if available)
        for keyword in info.get("keywords_en", []):
            count = combined_text_en.count(keyword.lower())
            score += count
        # Also check sub-division names (Chinese only, they are Chinese terms)
        for sub in info["sub_divisions"]:
            count = combined_text_zh.count(sub.lower())
            score += count * 2  # Higher weight for sub-division matches
        scores[code] = score
    
    if not scores or max(scores.values()) == 0:
        return {
            "division_code": "99_General",
            "division_zh": "通用/跨专业",
            "sub_division": "",
            "confidence": 0.0
        }
    
    best_division = max(scores, key=scores.get)
    best_score = scores[best_division]
    total_score = sum(scores.values())
    confidence = round(best_score / total_score, 2) if total_score > 0 else 0
    
    # Find best sub-division
    best_sub = ""
    division_info = GB50300_DIVISIONS[best_division]
    sub_scores = {}
    for sub in division_info["sub_divisions"]:
        sub_scores[sub] = combined_text.count(sub.lower())
    if sub_scores and max(sub_scores.values()) > 0:
        best_sub = max(sub_scores, key=sub_scores.get)
    
    return {
        "division_code": best_division,
        "division_zh": division_info["zh"],
        "sub_division": best_sub,
        "confidence": confidence
    }


def match_project(content, filename=""):
    """匹配文件内容到已知项目。
    
    从内容中搜索项目中文全称/简称/英文全称/缩写。
    
    Returns:
        dict or None: {'folder': 'POLYGROUP', 'cn_short': '保利高', ...}
    """
    import json
    mapping_file = PROJECTS_ROOT / "project_mapping.json"
    if not mapping_file.exists():
        return None
    
    with open(mapping_file, encoding='utf-8') as f:
        projects = json.load(f)
    
    head = (content or '')[:5000] + (filename or '')
    
    for p in projects:
        for key in ('cn_full', 'cn_short', 'en_full', 'en_short'):
            name = p.get(key, '')
            if name and len(name) >= 3 and name in head:
                return p
    
    return None


def classify_country(filename, content=""):
    """Detect country/standard system from filename and content.
    
    Uses regex patterns (with word boundaries/number suffixes) to avoid
    false substring matches like "UL" inside Chinese text or "EN" inside
    random words.
    
    Returns:
        str: Country folder name (e.g., "CN_Standards")
    """
    import re
    combined = filename + " " + content[:2000]
    
    for country_code, rule in COUNTRY_RULES.items():
        patterns = rule.get("patterns", [])
        for pattern in patterns:
            if re.search(pattern, combined, re.IGNORECASE):
                return country_code
    
    return "CN_Standards"  # Default to Chinese standards


def detect_language(content, filename=""):
    """Detect the primary language of the document content.
    
    Uses a simple heuristic: ratio of CJK characters vs ASCII.
    
    Returns:
        str: Language code (zh-CN, en, id, etc.)
    """
    sample = (filename + " " + content[:3000]).strip()
    
    # Count CJK characters (Chinese/Japanese/Korean)
    cjk_count = 0
    latin_count = 0
    for ch in sample:
        if '\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf':
            cjk_count += 1
        elif '\u0041' <= ch <= '\u007a' or '\u00c0' <= ch <= '\u024f':
            latin_count += 1
    
    total = cjk_count + latin_count
    if total == 0:
        return "zh-CN"
    
    cjk_ratio = cjk_count / total
    
    # Check for Indonesian-specific words
    id_keywords = ["dan", "yang", "dengan", "untuk", "dari", "pada", "ini",
                   "adalah", "akan", "tidak", "ke", "di", "sebuah", "atau"]
    sample_lower = sample.lower()
    id_hits = sum(1 for kw in id_keywords if f" {kw} " in f" {sample_lower} ")
    
    if cjk_ratio > 0.15:
        return "zh-CN"
    elif id_hits >= 3:
        return "id"  # Indonesian
    else:
        return "en"


# ============================================================
# .doc → .docx Conversion
# ============================================================

# Converted files cache directory（已由 config.py 统一提供）
from config import CONVERTED_DIR


def convert_doc_to_docx(doc_path):
    """Convert a .doc file to .docx format.
    
    Strategy: win32com (MS Word COM) → LibreOffice CLI → raise error
    
    Args:
        doc_path: Absolute path to the .doc file
        
    Returns:
        str: Path to the converted .docx file
        
    Raises:
        RuntimeError: If no conversion method is available
    """
    doc_path = str(Path(doc_path).resolve())
    
    # Ensure converted cache directory exists
    os.makedirs(CONVERTED_DIR, exist_ok=True)
    
    # Generate output path in cache
    base_name = Path(doc_path).stem
    output_path = os.path.join(CONVERTED_DIR, f"{base_name}.docx")
    
    # Skip if already converted (and source is older)
    if os.path.exists(output_path):
        src_mtime = os.path.getmtime(doc_path)
        dst_mtime = os.path.getmtime(output_path)
        if dst_mtime >= src_mtime:
            print(f"  [转换] 使用缓存: {output_path}")
            return output_path
    
    # Method 1: win32com (Microsoft Word COM automation)
    try:
        import win32com.client
        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        word.DisplayAlerts = False  # Disable alerts
        
        doc = word.Documents.Open(doc_path)
        
        # wdFormatXMLDocument = 12 (.docx format)
        doc.SaveAs2(output_path, FileFormat=12)
        doc.Close(False)
        word.Quit()
        
        print(f"  [转换] win32com 成功: {output_path}")
        return output_path
    except ImportError:
        print("  [转换] win32com 不可用，尝试 LibreOffice...")
    except Exception as e:
        print(f"  [转换] win32com 失败: {e}，尝试 LibreOffice...")
        # Make sure Word process is cleaned up
        try:
            word.Quit()
        except:
            pass
    
    # Method 2: LibreOffice CLI
    libre_paths = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    # Also search PATH
    soffice = shutil.which("soffice")
    if soffice:
        libre_paths.insert(0, soffice)
    
    for libre_path in libre_paths:
        if os.path.exists(libre_path):
            try:
                cmd = [
                    libre_path,
                    "--headless",
                    "--convert-to", "docx",
                    "--outdir", CONVERTED_DIR,
                    doc_path
                ]
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=120
                )
                if result.returncode == 0 and os.path.exists(output_path):
                    print(f"  [转换] LibreOffice 成功: {output_path}")
                    return output_path
                else:
                    print(f"  [转换] LibreOffice 返回码: {result.returncode}")
                    if result.stderr:
                        print(f"  [转换] 错误: {result.stderr[:200]}")
            except subprocess.TimeoutExpired:
                print("  [转换] LibreOffice 超时（120s）")
            except Exception as e:
                print(f"  [转换] LibreOffice 异常: {e}")
    
    # All methods failed
    raise RuntimeError(
        "无法转换 .doc 文件。请安装 Microsoft Word 或 LibreOffice。\n"
        "  - Microsoft Word: https://www.microsoft.com/office\n"
        "  - LibreOffice: https://www.libreoffice.org/"
    )


# ============================================================
# Watermark Detection & Cleaning (PDF text layer)
# ============================================================

# Common watermark patterns in Chinese engineering PDFs
WATERMARK_PATTERNS = [
    # Commercial watermark / ad text
    r"恒智天成.*",
    r"订购热线.*",
    r"\d{3,4}[-\s]?\d{7,8}",        # Phone numbers like 4006338987, 010-12345678
    # Generic watermark indicators
    r"仅供.*参考",
    r"样本.*专用",
    r"DRAFT",
    r"CONFIDENTIAL",
    r"版权所有.*未经授权",
    r"未经许可.*不得复制",
    r"内部资料",
]


def detect_watermarks(text):
    """Detect watermark patterns in extracted PDF text.
    
    Scans through text for watermark indicators:
    1. Pattern matching: repeated regex patterns (phone numbers, ad text)
    2. Vertical watermark: many short single-char lines at page boundaries
       (pdfplumber splits rotated watermarks into individual chars)
    3. Repeated short lines: identical short lines appearing on 5+ pages
    
    Args:
        text: Extracted text from PDF (may contain page separators)
        
    Returns:
        list: Matched watermark patterns/keywords found in the text
    """
    found = set()
    lines = text.split('\n')
    
    # --- Method 1: Regex pattern matching ---
    pattern_counts = {}
    for pat in WATERMARK_PATTERNS:
        count = sum(1 for line in lines if re.search(pat, line, re.IGNORECASE))
        if count >= 2:
            pattern_counts[pat] = count
    
    for pat, count in pattern_counts.items():
        found.add(pat)
    
    # --- Method 2: Repeated short lines ---
    line_counts = {}
    for line in lines:
        stripped = line.strip()
        if 2 < len(stripped) < 30:
            line_counts[stripped] = line_counts.get(stripped, 0) + 1
    
    for line_text, count in line_counts.items():
        if count >= 5:
            found.add(line_text)
    
    # --- Method 3: Vertical/diagonal watermark detection ---
    # pdfplumber splits rotated watermark text into single characters
    # Detect sequences of single-char lines that form a watermark
    WATERMARK_KEYWORDS = [
        "恒智天成", "订购热线", "仅供阅读", "仅供参考",
        "内部资料", "样本专用", "版权所有",
    ]

    # Find single-char line clusters (consecutive single-char lines)
    i = 0
    cluster_candidates = {}  # cluster_text -> occurrence count
    while i < len(lines):
        # Collect consecutive single-char lines
        if len(lines[i].strip()) == 1:
            cluster_start = i
            chars = []
            while i < len(lines) and len(lines[i].strip()) == 1:
                chars.append(lines[i].strip())
                i += 1
            # Only check clusters with 3+ chars (shorter clusters are likely not watermarks)
            if len(chars) >= 3:
                cluster_text = ''.join(chars)
                # 3a: Match against known watermark keywords (fast path)
                for kw in WATERMARK_KEYWORDS:
                    if kw in cluster_text or kw[::-1] in cluster_text:
                        found.add(kw)
                        break
                # 3b: Generic detection — cluster ≥4 chars appearing ≥2 times → auto-mark as watermark
                if len(cluster_text) >= 4:
                    cluster_candidates[cluster_text] = cluster_candidates.get(cluster_text, 0) + 1
                    # Also try reverse (vertical text may be read bottom-up)
                    cluster_rev = cluster_text[::-1]
                    if cluster_rev != cluster_text:
                        cluster_candidates[cluster_rev] = cluster_candidates.get(cluster_rev, 0) + 1
        else:
            i += 1

    # Mark frequently appearing clusters as watermarks (any text, not just known keywords)
    for cluster_text, count in cluster_candidates.items():
        if count >= 2:
            found.add(cluster_text)

    # Also scan for watermark keywords anywhere in the full text
    for kw in WATERMARK_KEYWORDS:
        if kw in text:
            found.add(kw)
    
    return list(found)


def clean_watermarks(text, watermark_list=None):
    """Remove watermark lines from extracted text.
    
    If watermark_list is provided, uses those specific patterns.
    Otherwise, auto-detects watermarks from the text.
    
    Handles both inline watermarks (matching full lines) and vertical
    watermarks (single-char lines from rotated text in pdfplumber).
    
    Args:
        text: Extracted text content
        watermark_list: Optional list of specific watermark patterns to remove
        
    Returns:
        tuple: (cleaned_text, removed_count)
    """
    if watermark_list is None:
        watermark_list = detect_watermarks(text)
    
    if not watermark_list:
        return text, 0
    
    # Build regex patterns from watermark list (with error protection)
    patterns = []
    for wm in watermark_list:
        try:
            if any(c in wm for c in r"()[]{}.*+?^$|\\"):
                patterns.append(re.compile(wm, re.IGNORECASE))
            else:
                patterns.append(re.compile(re.escape(wm), re.IGNORECASE))
        except re.error:
            pass  # Skip malformed regex patterns

    # Also add default WATERMARK_PATTERNS
    for pat in WATERMARK_PATTERNS:
        try:
            patterns.append(re.compile(pat, re.IGNORECASE))
        except re.error:
            pass

    # Remove matching lines and vertical watermark char clusters
    lines = text.split('\n')
    cleaned = []
    removed = 0
    i = 0

    while i < len(lines):
        line = lines[i]
        is_watermark = False

        # Check if line matches any pattern
        for pat in patterns:
            if pat.search(line):
                is_watermark = True
                break

        # Check if this is part of a vertical watermark cluster
        # (sequence of single-char lines that form a watermark keyword)
        # IMPORTANT: only flag as watermark if it matches known watermark text
        # or appears multiple times. Random single-char clusters are NOT watermarks.
        if not is_watermark and len(line.strip()) == 1:
            cluster_start = i
            chars = [line.strip()]
            j = i + 1
            while j < len(lines) and len(lines[j].strip()) == 1:
                chars.append(lines[j].strip())
                j += 1
            # Only consider clusters with 3+ chars
            if len(chars) >= 3:
                cluster_text = ''.join(chars)
                cluster_texts = {cluster_text, cluster_text[::-1]}
                # Check against known watermark keywords only
                for wm in watermark_list:
                    for ct in cluster_texts:
                        if wm in ct or ct in wm:
                            is_watermark = True
                            break
                    if is_watermark:
                        break
            if is_watermark:
                removed += (j - i)
                i = j
                continue
        
        if is_watermark:
            removed += 1
        else:
            cleaned.append(line)
        i += 1
    
    result = '\n'.join(cleaned)

    # Safety check: if removal rate > 30%, the "watermarks" are likely
    # legitimate repeated content (e.g. table headers, inspection criteria in standards)
    total_lines = len(lines)
    if total_lines > 0 and removed / total_lines > 0.30:
        return text, 0  # Return original text, don't remove anything

    return result, removed


# ============================================================
# Document Extraction Functions
# ============================================================

def extract_pptx_text(filepath):
    """Extract text from PowerPoint (.pptx) file.
    
    Returns:
        str: Extracted text content
    """
    try:
        try:
            from pptx import Presentation
        except ImportError as exc:
            raise ImportError("请先安装 python-pptx: pip install python-pptx") from exc

        prs = Presentation(filepath)
        slides_text = []
        
        for i, slide in enumerate(prs.slides, 1):
            slide_parts = [f"## 幻灯片 {i}"]
            
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        text = para.text.strip()
                        if text:
                            # Detect heading by font size (heuristic)
                            slide_parts.append(text)
                
                # Extract table content from PPT
                if shape.has_table:
                    table = shape.table
                    table_data = []
                    for row in table.rows:
                        row_data = [cell.text.strip() for cell in row.cells]
                        table_data.append(" | ".join(row_data))
                    slide_parts.append("[表格]\n" + "\n".join(table_data))
            
            if len(slide_parts) > 1:  # More than just the slide header
                slides_text.append("\n".join(slide_parts))
        
        return "\n\n".join(slides_text)
    except Exception as e:
        return f"Error extracting PPT: {str(e)}"


def extract_pdf_text(filepath):
    """Extract text from PDF file using pdfplumber.
    
    For scanned PDFs (no text layer), will attempt OCR if pytesseract
    is available; otherwise returns a warning message.
    
    Watermark detection and cleaning is automatically applied to extracted
    text to remove common watermark patterns (phone numbers, ad text, etc.)
    
    Returns:
        str: Extracted text content (watermarks removed)
    """
    try:
        try:
            import pdfplumber
        except ImportError as exc:
            raise ImportError("请先安装 pdfplumber: pip install pdfplumber") from exc

        pages_text = []
        total_pages = 0
        
        with pdfplumber.open(filepath) as pdf:
            total_pages = len(pdf.pages)
            print(f"  [PDF] 共 {total_pages} 页")
            
            for i, page in enumerate(pdf.pages):
                text = page.extract_text()
                if text and text.strip():
                    pages_text.append(text.strip())
                
                # Extract tables from PDF
                tables = page.extract_tables()
                for j, table in enumerate(tables):
                    if table:
                        table_lines = []
                        for row in table:
                            row_data = [str(cell).strip() if cell else "" for cell in row]
                            table_lines.append(" | ".join(row_data))
                        pages_text.append(f"[表格 {j+1}]\n" + "\n".join(table_lines))
                
                # Progress indicator for large PDFs
                if total_pages > 20 and (i + 1) % 20 == 0:
                    print(f"  [PDF] 已处理 {i+1}/{total_pages} 页...")
        
        # Check if this is a scanned PDF (very little text extracted)
        total_chars = sum(len(p) for p in pages_text)
        avg_chars_per_page = total_chars / total_pages if total_pages > 0 else 0
        
        if avg_chars_per_page < 20:
            print(f"  [PDF] 检测到扫描件（平均 {avg_chars_per_page:.0f} 字符/页），尝试 OCR...")
            # 默认 Tesseract；设 USE_VLM=1 才用 Qwen-VL
            ocr_text = None
            if os.environ.get('USE_VLM') == '1':
                ocr_text = _extract_pdf_vlm(filepath, total_pages)
            if not ocr_text:
                ocr_text = _extract_pdf_ocr(filepath, total_pages)
            if ocr_text and not ocr_text.startswith("Error"):
                # Clean watermarks from OCR text too
                cleaned_ocr, wm_count = clean_watermarks(ocr_text)
                if wm_count > 0:
                    print(f"  [水印] OCR 文本中发现并清除 {wm_count} 行水印")
                return "[OCR_EXTRACTED]\n" + cleaned_ocr
            else:
                # OCR failed or unavailable, return what we have + warning
                warning = (f"\n\n⚠️ 此 PDF 为扫描件（图片PDF），无法直接提取文字。\n"
                          f"- 已提取文字: {total_chars} 字符（{total_pages} 页）\n"
                          f"- 建议: 使用 OCR 工具处理，或将扫描件转换为可搜索 PDF 后重新提交")
                if pages_text:
                    return "\n\n".join(pages_text) + warning
                return warning
        
        raw_text = "\n\n".join(pages_text)
        
        # Step: Detect and clean watermarks
        watermarks = detect_watermarks(raw_text)
        if watermarks:
            print(f"  [水印] 检测到 {len(watermarks)} 种水印模式: {[w[:20]+'...' if len(w)>20 else w for w in watermarks[:3]]}")
            cleaned_text, removed_count = clean_watermarks(raw_text)
            if removed_count > 0:
                print(f"  [水印] 已清除 {removed_count} 行水印内容")
                return cleaned_text
        else:
            print(f"  [水印] 未检测到水印")
        
        return raw_text
    except Exception as e:
        return f"Error extracting PDF: {str(e)}"


def _extract_pdf_ocr(filepath, total_pages):
    """Attempt OCR extraction for scanned PDFs.
    
    Requires: pytesseract, pdf2image, Tesseract OCR engine
    
    Returns:
        str or None: OCR extracted text, or None if OCR unavailable
    """
    try:
        import pytesseract
        from pdf2image import convert_from_path
        
        # Set Tesseract executable path (Windows default)
        tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.exists(tesseract_path):
            pytesseract.pytesseract.tesseract_cmd = tesseract_path
        
        print(f"  [OCR] 开始 OCR 处理（{total_pages} 页）...")
        
        # Convert PDF to images
        # Limit to first 50 pages for performance
        max_pages = min(total_pages, 50)
        
        # Poppler path for Windows (pdf2image dependency)
        poppler_path = None
        poppler_candidates = [
            r"C:\Program Files\Poppler\Library\bin",
            r"C:\Program Files\poppler\bin",
            r"C:\tools\poppler\bin",
        ]
        # Also search via PATH
        import shutil as _shutil
        pdftoppm_in_path = _shutil.which("pdftoppm")
        if pdftoppm_in_path:
            poppler_path = os.path.dirname(pdftoppm_in_path)
        else:
            for candidate in poppler_candidates:
                if os.path.exists(candidate):
                    poppler_path = candidate
                    break
        
        images = convert_from_path(
            filepath, 
            first_page=1, 
            last_page=max_pages, 
            dpi=200,
            poppler_path=poppler_path
        )
        
        ocr_texts = []
        for i, img in enumerate(images):
            text = pytesseract.image_to_string(img, lang='chi_sim+eng')
            if text.strip():
                ocr_texts.append(text.strip())
            if (i + 1) % 10 == 0:
                print(f"  [OCR] 已处理 {i+1}/{max_pages} 页...")
        
        if max_pages < total_pages:
            ocr_texts.append(f"\n[注意] 仅处理了前 {max_pages} 页（共 {total_pages} 页）")
        
        result = "\n\n".join(ocr_texts)
        print(f"  [OCR] 完成，提取 {len(result)} 字符")
        return result
        
    except ImportError as e:
        missing = []
        try:
            import pytesseract
        except ImportError:
            missing.append("pytesseract")
        try:
            from pdf2image import convert_from_path
        except ImportError:
            missing.append("pdf2image")
        
        print(f"  [OCR] 不可用，缺少依赖: {', '.join(missing)}")
        print(f"  [OCR] 安装方法: pip install pytesseract pdf2image")
        print(f"  [OCR] 还需安装 Tesseract OCR: https://github.com/UB-Mannheim/tesseract/wiki")
        return None
    except Exception as e:
        print(f"  [OCR] 处理失败: {e}")
        return None


def _extract_pdf_vlm(filepath, total_pages, max_pages=20):
    """使用 Qwen-VL-Max 提取扫描件文字。
    
    比 Tesseract OCR 精度高 10x，适合表格/公式密集的规范。
    速度慢（~13秒/页），建议只对重点文件使用。
    
    Requires: dashscope, pdf2image, DASHSCOPE_API_KEY
    """
    try:
        import base64, io, time
        from pdf2image import convert_from_path
        from dashscope import MultiModalConversation
        import dashscope
        
        api_key = os.environ.get('DASHSCOPE_API_KEY')
        if not api_key:
            config_paths = [
                os.path.expanduser('~/.codex/config/qwen.env'),
                os.path.expanduser('~/.workbuddy/config/qwen.env'),
            ]
            for config_path in config_paths:
                if os.path.exists(config_path):
                    with open(config_path) as f:
                        for line in f:
                            if 'DASHSCOPE_API_KEY' in line:
                                api_key = line.split('=', 1)[1].strip().strip('"').strip("'")
                                break
                if api_key:
                    break
        if not api_key:
            print("  [VLM] 未配置 DASHSCOPE_API_KEY，跳过")
            return None
        
        dashscope.api_key = api_key
        
        poppler_path = None
        import shutil as _shutil
        pdftoppm = _shutil.which("pdftoppm")
        if pdftoppm:
            poppler_path = os.path.dirname(pdftoppm)
        
        pages = min(total_pages, max_pages)
        print(f"  [VLM] 开始 Qwen-VL-Max 提取（{pages}/{total_pages} 页）...")
        
        images = convert_from_path(filepath, first_page=1, last_page=pages,
                                   poppler_path=poppler_path)
        
        all_text = []
        t0 = time.time()
        
        for i, img in enumerate(images):
            buf = io.BytesIO()
            img.save(buf, format='PNG')
            img_b64 = base64.b64encode(buf.getvalue()).decode()
            
            response = MultiModalConversation.call(model='qwen-vl-max', messages=[{
                'role': 'user',
                'content': [
                    {'image': f'data:image/png;base64,{img_b64}'},
                    {'text': '精确提取这张工程建设标准规范页面的全部文字，保留表格结构用Markdown表格格式，保留公式。'}
                ]
            }])
            
            if response.output:
                text = response.output.choices[0].message.content[0]['text']
                all_text.append(text)
            
            if (i + 1) % 5 == 0:
                elapsed = time.time() - t0
                eta = elapsed / (i + 1) * (pages - i - 1)
                print(f"  [VLM] {i+1}/{pages} 页 | {elapsed:.0f}s | ETA {eta:.0f}s")
        
        elapsed = time.time() - t0
        full_text = '\n\n---\n\n'.join(all_text)
        print(f"  [VLM] 完成，{len(full_text)} 字符 | {elapsed:.0f}s")
        return full_text
    
    except ImportError:
        print("  [VLM] dashscope 未安装")
        return None
    except Exception as e:
        print(f"  [VLM] 失败: {e}")
        return None


def extract_image_text(filepath):
    """Extract text from image file using OCR (pytesseract).
    
    Supports: .png, .jpg, .jpeg, .bmp, .tiff, .tif, .webp
    
    Returns:
        str: OCR extracted text content
    """
    try:
        import pytesseract
        from PIL import Image
        
        # Set Tesseract executable path (Windows default)
        tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.exists(tesseract_path):
            pytesseract.pytesseract.tesseract_cmd = tesseract_path
        
        print(f"  [OCR] 正在识别图片: {os.path.basename(filepath)}")
        
        img = Image.open(filepath)
        text = pytesseract.image_to_string(img, lang='chi_sim+eng')
        
        if text.strip():
            print(f"  [OCR] 完成，提取 {len(text)} 字符")
            return "[OCR_EXTRACTED]\n" + text.strip()
        else:
            print(f"  [OCR] 未识别到文字内容")
            return ""
            
    except ImportError as e:
        missing = []
        try:
            import pytesseract
        except ImportError:
            missing.append("pytesseract")
        try:
            from PIL import Image
        except ImportError:
            missing.append("Pillow")
        
        print(f"  [OCR] 不可用，缺少依赖: {', '.join(missing)}")
        print(f"  [OCR] 安装方法: pip install pytesseract Pillow")
        return f"Error: 图片OCR不可用，缺少依赖: {', '.join(missing)}"
    except Exception as e:
        return f"Error: 图片OCR失败: {str(e)}"


def extract_doc_text(filepath):
    """Extract text from Word document (.docx or .doc).
    
    If a .doc file is detected, it will be automatically converted to .docx
    using win32com (MS Word) or LibreOffice CLI as fallback.
    
    Returns:
        str: Extracted text content
    """
    try:
        # Auto-convert .doc to .docx if needed
        filepath_str = str(filepath)
        if filepath_str.lower().endswith('.doc') and not filepath_str.lower().endswith('.docx'):
            print("  [格式] 检测到 .doc 文件，正在转换为 .docx ...")
            filepath_str = convert_doc_to_docx(filepath_str)
            print(f"  [格式] 转换完成，读取: {filepath_str}")
        
        doc = Document(filepath_str)
        
        # Extract paragraphs with heading detection
        paragraphs = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if text:
                # Detect heading level
                style_name = para.style.name if para.style else ""
                if "Heading" in style_name or "标题" in style_name:
                    level = 1
                    match = re.search(r'(\d+)', style_name)
                    if match:
                        level = int(match.group(1))
                    paragraphs.append(f"{'#' * level} {text}")
                else:
                    paragraphs.append(text)
        
        # Extract tables
        tables_text = []
        for i, table in enumerate(doc.tables):
            table_data = []
            for row in table.rows:
                row_data = [cell.text.strip() for cell in row.cells]
                table_data.append(" | ".join(row_data))
            tables_text.append(f"[Table {i+1}]\n" + "\n".join(table_data))
        
        # Combine content
        full_text = "\n\n".join(paragraphs)
        if tables_text:
            full_text += "\n\n[表格数据]\n" + "\n\n".join(tables_text)
        
        return full_text
    except Exception as e:
        return f"Error extracting document: {str(e)}"


def extract_text(filepath):
    """Universal text extraction entry point.
    
    Automatically detects file format and delegates to the appropriate extractor:
    - .docx / .doc → extract_doc_text() (python-docx + win32com/LibreOffice)
    - .pptx / .ppt → extract_pptx_text() (python-pptx)
    - .pdf → extract_pdf_text() (pdfplumber)
    
    Args:
        filepath: Path to the document file
        
    Returns:
        str: Extracted text content
    """
    filepath_str = str(filepath).lower()
    
    if filepath_str.endswith('.pdf'):
        print("  [格式] PDF 文件，使用 pdfplumber 提取")
        return extract_pdf_text(filepath)
    elif filepath_str.endswith('.pptx'):
        print("  [格式] PowerPoint 文件，使用 python-pptx 提取")
        return extract_pptx_text(filepath)
    elif filepath_str.endswith('.ppt'):
        # Convert .ppt to .pptx first via LibreOffice, then extract
        print("  [格式] 检测到 .ppt 文件，需先转换为 .pptx")
        # Use LibreOffice for .ppt conversion (similar to .doc conversion)
        ppt_path = str(Path(filepath).resolve())
        os.makedirs(CONVERTED_DIR, exist_ok=True)
        base_name = Path(ppt_path).stem
        output_path = os.path.join(CONVERTED_DIR, f"{base_name}.pptx")
        
        # Check cache
        if os.path.exists(output_path):
            src_mtime = os.path.getmtime(ppt_path)
            dst_mtime = os.path.getmtime(output_path)
            if dst_mtime >= src_mtime:
                print(f"  [转换] 使用缓存: {output_path}")
                return extract_pptx_text(output_path)
        
        # Try LibreOffice conversion
        libre_paths = [
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ]
        soffice = shutil.which("soffice")
        if soffice:
            libre_paths.insert(0, soffice)
        
        for libre_path in libre_paths:
            if os.path.exists(libre_path):
                try:
                    cmd = [
                        libre_path, "--headless",
                        "--convert-to", "pptx",
                        "--outdir", CONVERTED_DIR,
                        ppt_path
                    ]
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    if result.returncode == 0 and os.path.exists(output_path):
                        print(f"  [转换] LibreOffice 成功: {output_path}")
                        return extract_pptx_text(output_path)
                except Exception as e:
                    print(f"  [转换] LibreOffice 失败: {e}")
        
        return "Error: 无法转换 .ppt 文件，请安装 LibreOffice"
    elif filepath_str.endswith('.docx') or filepath_str.endswith('.doc'):
        return extract_doc_text(filepath)
    elif filepath_str.endswith(('.png', '.jpg', '.jpeg', '.bmp', '.tiff', '.tif', '.webp')):
        print("  [格式] 图片文件，使用 OCR 提取文字")
        return extract_image_text(filepath)
    else:
        return f"Error: 不支持的文件格式 ({Path(filepath).suffix})"


# ============================================================
# Output Path Generator
# ============================================================

def get_output_paths(doc_type, gb50300_result, country_code=""):
    """Generate output paths for both AI_KB and Archive.
    
    Args:
        doc_type: Document type (English folder name)
        gb50300_result: GB50300 classification result dict
        country_code: Country folder name for Technical_Standards
    
    Returns:
        dict: {ai_kb_path, archive_path}
    """
    rule = DOC_TYPE_RULES.get(doc_type, {})
    
    if doc_type == "Technical_Standards" and country_code:
        # Technical_Standards: /Technical_Standards/CN_Standards/01_Foundation/
        division_code = gb50300_result["division_code"]
        ai_kb_path = os.path.join(AI_KB_ROOT, doc_type, country_code, division_code)
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type, country_code, division_code)
    elif doc_type == "Company_Regulations":
        # Company_Regulations: /Technical_Standards/CN_Standards/Company_Regulations/
        ai_kb_path = os.path.join(AI_KB_ROOT, "Technical_Standards", "CN_Standards", "Company_Regulations")
        archive_path = os.path.join(ARCHIVE_ROOT, "Technical_Standards", "CN_Standards", "Company_Regulations")
    elif doc_type == "Standard_Drawings":
        # Standard_Drawings: /Standard_Drawings/01_Foundation/
        division_code = gb50300_result["division_code"]
        ai_kb_path = os.path.join(AI_KB_ROOT, doc_type, division_code)
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type, division_code)
    elif doc_type in ("Construction_Method", "Calculation_Sheets", "Equipment_Manuals"):
        # These doc types: subdivide by GB50300 division code
        # e.g. Construction_Method/01_Foundation/, Calculation_Sheets/02_Structure/
        division_code = gb50300_result.get("division_code", "99_General")
        ai_kb_path = os.path.join(AI_KB_ROOT, doc_type, division_code)
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type, division_code)
    elif doc_type == "Project_Document":
        # 项目文档 → 03_CE_Projects/{项目文件夹}/
        ai_kb_path = os.path.join(str(PROJECTS_ROOT), "未分配项目")
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type)
    elif doc_type in ("Construction_Organization", "Quality_Management", "Technical_Management"):
        ai_kb_path = os.path.join(AI_KB_ROOT, doc_type)
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type)
    else:
        # Other types: flat storage
        ai_kb_path = os.path.join(AI_KB_ROOT, doc_type)
        archive_path = os.path.join(ARCHIVE_ROOT, doc_type)
    
    return {
        "ai_kb_path": ai_kb_path,
        "archive_path": archive_path
    }


# ============================================================
# YAML Header Generator
# ============================================================

def detect_standard_type(filename: str) -> str:
    """从文件名推断标准类型标签。

    用于 YAML 的 Standard_Type 字段，方便按标准体系检索。

    Returns:
        国标 / 国标(推荐) / 建工行标 / 建工行标(推荐) / 城镇建设 / 地方标准 /
        冶金行标 / 协会标准 / 国际标准 / 欧洲标准 / 印尼标准 / 其他
    """
    import re
    upper = filename.upper()

    # 国标（含推荐性）
    if re.search(r'\bGB\s*/\s*T\b', upper):
        return "国标(推荐)"
    if re.search(r'\bGB[-\s]?\d', upper):
        return "国标"

    # 建工行标（含推荐性）
    if re.search(r'\bJGJ\s*/\s*T\b', upper):
        return "建工行标(推荐)"
    if re.search(r'\bJGJ[-\s]?\d', upper):
        return "建工行标"

    # 城镇建设
    if re.search(r'\bCJJ[-\s]?\d', upper):
        return "城镇建设"

    # 地方标准
    if re.search(r'\bDBJ?[-\s/]?\d|DG[J]?[-\s/]?\d', upper):
        return "地方标准"

    # 冶金行标
    if re.search(r'\bYB[-\s/]?\d', upper):
        return "冶金行标"

    # 协会标准
    if re.search(r'\bTCECS\b', upper):
        return "协会标准"

    # 国际标准
    if re.search(r'\bASTM\b', upper):
        return "国际标准"

    # 欧洲标准
    if re.search(r'\bEN[-\s]?\d|Eurocode', upper):
        return "欧洲标准"

    # 印尼标准
    if re.search(r'\bSNI[-\s]?\d', upper):
        return "印尼标准"

    return "其他"


def classify_standard_by_code(filename: str) -> str:
    """从文件名中的规范编号推断 GB50300 分类代码。

    基于常见规范编号的领域映射。

    Returns:
        GB50300 division code (e.g. '01_Foundation')
    """
    import re
    upper = filename.upper().replace(" ", "")

    # 地基基础类
    foundation = [
        r'GB50007', r'GB50021', r'GB50086', r'GB50330', r'GB/T50123',
        r'JGJ79', r'JGJ94', r'JGJ106', r'JGJ120', r'JGJ/T282',
        r'GB50202', r'GB51004', r'GB/T50783', r'GB/T50279',
        r'CJJ56', r'CJJ/T285', r'JGJ/T111',
    ]
    for pat in foundation:
        if re.search(pat, upper):
            return "01_Foundation"

    # 主体结构类
    structure = [
        r'GB50010', r'GB50011', r'GB50017', r'GB50003', r'GB50005',
        r'GB50009', r'GB50068', r'GB50204', r'GB50666',
        r'GB50205', r'GB50661', r'GB50135', r'GB/T50107',
        r'GB/T51231', r'JGJ3', r'JGJ8', r'JGJ138', r'JGJ149',
        r'JGJ/T114', r'GB/T50476',
    ]
    for pat in structure:
        if re.search(pat, upper):
            return "02_Structure"

    # 屋面/防水
    roof = [r'GB50345', r'GB50207', r'GB/T50108', r'JGJ155', r'JGJ/T235']
    for pat in roof:
        if re.search(pat, upper):
            return "04_Roofing"

    # 机电（电气/暖通/给排水）
    mep = [
        r'GB50034', r'GB50052', r'GB50054', r'GB50189', r'GB51348',
        r'GB50019', r'GB50736', r'GB/T50114',
        r'GB50015', r'GB50014', r'GB50268',
        r'JGJ16', r'JGJ242', r'JGJ/T16', r'JGJ142',
        r'GB50084', r'GB50974', r'GB50261', r'GB/T50981',
    ]
    for pat in mep:
        if re.search(pat, upper):
            return "05_MEP"

    # 消防/安全
    safety = [
        r'GB50016', r'GB50045', r'GB50116', r'GB51251', r'GB51309',
        r'GB50263', r'GB50974', r'GB/T50383', r'GB55037', r'GB50140',
    ]
    for pat in safety:
        if re.search(pat, upper):
            return "09_Safety"

    # 节能
    energy = [r'GB50189', r'GB/T50185', r'GB/T50824', r'JGJ26', r'JGJ176']
    for pat in energy:
        if re.search(pat, upper):
            return "10_Energy"

    # 通用
    general = [
        r'GB50300', r'GB50352', r'GB/T50353', r'GB50500',
        r'GB55001', r'GB55031', r'GB55032', r'GB55036',
        r'GB/T50326', r'GB/T50319', r'GB/T50328', r'GB/T50502',
        r'GB50368', r'GB/T8478',
    ]
    for pat in general:
        if re.search(pat, upper):
            return "99_General"

    return "99_General"


def generate_yaml_header(doc_type, doc_type_zh, filename, gb50300_result,
                         country_code="", language="zh-CN", ocr_warning=False,
                         char_count=0, risk_level="", risk_basis="",
                         project_name="", building_type="", **extra_fields):
    """Generate standard YAML front matter for the Markdown output.
    
    IMPORTANT: YAML must be plain --- delimited at file top.
    No XML tags wrapping YAML — tools like Obsidian/Dataview require
    standard format to parse correctly.
    
    Args:
        doc_type: Document type (English)
        doc_type_zh: Document type (Chinese)
        filename: Original filename
        gb50300_result: GB50300 classification result
        country_code: Country folder name (for Technical_Standards)
        language: Detected language code (zh-CN, en, id)
        ocr_warning: Whether content was OCR-extracted (less reliable)
        char_count: Character count of raw extracted content
    
    Returns:
        str: YAML front matter string
    """
    timestamp = extra_fields.get("Extraction_Date") or datetime.now().strftime("%Y-%m-%d")
    
    # Determine strictness (for Technical_Standards only)
    strictness = ""
    if doc_type == "Technical_Standards":
        strictness = "一般条文"  # Default, AI should update during extraction
    
    # Determine discipline
    discipline_map = {
        "01_Foundation": "岩土/基础",
        "02_Structure": "结构",
        "03_Architecture": "建筑",
        "04_Roofing": "建筑",
        "05_Electrical": "机电/电气",
        "06_HVAC": "机电/暖通",
        "07_Plumbing": "机电/给排水",
        "08_Intelligent": "智能化",
        "09_Elevator": "特种设备",
        "10_Energy": "节能",
        "11_Scaffolding": "脚手架/模板支架",
        "12_Machinery": "施工机械",
        "99_General": "通用"
    }
    discipline = discipline_map.get(gb50300_result["division_code"], "通用")
    
    # Language display name
    lang_names = {"zh-CN": "中文", "en": "English", "id": "Bahasa Indonesia"}
    lang_display = lang_names.get(language, language)
    
    # Build YAML lines
    yaml_lines = [
        "---",
        f"Type: {doc_type_zh}",
        f"Source: {filename}",
    ]

    for field in [
        "Doc_ID",
        "Title",
        "Source_Path",
        "Extractor",
        "Extractor_Model",
        "PDF_Type",
        "Index_Level",
        "Index_Status",
        "Standard_No",
        "Standard_Name",
        "Issue_Date",
        "Implementation_Date",
        "Status",
    ]:
        value = extra_fields.get(field)
        if value not in (None, ""):
            yaml_lines.append(f"{field}: {value}")
    
    # Project name (if detected)
    if project_name:
        yaml_lines.append(f"Project: {project_name}")
    
    # Building type (if detected)
    if building_type and building_type != "其他建筑":
        yaml_lines.append(f"Building_Type: {building_type}")
    
    yaml_lines.extend([
        f"Language: {language}",
        f"Extraction_Date: {timestamp}",
        f"Char_Count: {char_count}",
    ])
    
    # OCR warning (only for OCR-extracted content)
    if ocr_warning:
        yaml_lines.append("OCR_Warning: true")
    
    if doc_type == "Technical_Standards":
        yaml_lines.append(f"Strictness: {strictness}")
        country_map = {
            "CN_Standards": "中国规范",
            "ID_Standards": "印尼规范",
            "US_Standards": "美国规范",
            "EU_Standards": "欧洲规范"
        }
        yaml_lines.append(f"Standard_System: {country_map.get(country_code, '未知')}")
        # 标准类型标签（国标/建工行标/城镇建设/地方标准 等）
        std_type = detect_standard_type(filename)
        yaml_lines.append(f"Standard_Type: {std_type}")
    elif doc_type == "Company_Regulations":
        yaml_lines.append("Standard_System: 公司管理规定")
    
    # Risk level (for Construction_Method only)
    if doc_type == "Construction_Method" and risk_level:
        yaml_lines.append(f"Risk_Level: {risk_level}")
        if risk_basis:
            yaml_lines.append(f"Risk_Basis: \"{risk_basis}\"")
    
    yaml_lines.extend([
        f"Division: {gb50300_result['division_zh']}",
        f"Sub_Division: {gb50300_result['sub_division'] or '未提供'}",
        f"GB50300_Code: {gb50300_result['division_code']}",
        f"Discipline: {discipline}",
        f"Confidence: {gb50300_result['confidence']}",
        "---"
    ])
    
    return "\n".join(yaml_lines)


# ============================================================
# Main Processing Function
# ============================================================

def process_document(filepath, output_to_ai_kb=True):
    """Process a single document: classify, extract, generate output info.
    
    Args:
        filepath: Path to the document file
        output_to_ai_kb: Whether to output to AI_KB (default True)
    
    Returns:
        dict: Processing result with all metadata and content
    """
    filepath = Path(filepath)
    filename = filepath.name
    
    # Step 1: Classify document type
    doc_type_en, doc_type_zh = classify_document_type(filename)
    print(f"  [文档类型] {doc_type_zh} ({doc_type_en})")
    
    # Step 2: Extract text content (auto-detect format)
    print(f"  [提取内容...]")
    content = extract_text(str(filepath))
    
    if content.startswith("Error"):
        print(f"  [错误] 提取失败: {content}")
        return None
    
    # Step 2.5: Re-check document type using content
    # If classified as Company_Regulations but content is clearly a government document, reclassify
    if doc_type_en == "Company_Regulations":
        gov_indicators = ["住建部", "建设部", "国务院", "中华人民共和国住房和城乡建设部",
                          "令第", "建办质", "建质", "公告", "部令", "国标"]
        if any(ind in content[:3000] for ind in gov_indicators):
            doc_type_en = "Technical_Standards"
            doc_type_zh = "技术规范"
            print(f"  [类型修正] 内容含政府发布标识 → 技术规范")
    
    # Step 3: Detect language
    language = detect_language(content, filename)
    lang_names = {"zh-CN": "中文", "en": "English", "id": "Bahasa Indonesia"}
    print(f"  [语言] {lang_names.get(language, language)} ({language})")
    
    # Step 4: Detect if OCR was used
    # OCR functions insert "[OCR_EXTRACTED]" marker at start of content
    ocr_warning = "[OCR_EXTRACTED]" in content
    
    # Step 5: Classify by GB50300
    gb50300_result = classify_gb50300(content, filename)
    print(f"  [GB50300] {gb50300_result['division_zh']} → {gb50300_result['sub_division'] or '通用'} (置信度: {gb50300_result['confidence']})")
    
    # Step 5.5: Extract project name and building type
    project_info = classify_project_info(content, filename)
    project_name = project_info["project_name"]
    building_type = project_info["building_type"]
    if project_name:
        print(f"  [项目] {project_name}")
    if building_type != "其他建筑":
        print(f"  [建筑类型] {building_type}")
    
    # Step 6: Detect country (for Technical_Standards)
    country_code = ""
    if doc_type_en == "Technical_Standards":
        country_code = classify_country(filename, content)
        country_zh = COUNTRY_RULES.get(country_code, {}).get("zh", "未知")
        print(f"  [规范体系] {country_zh} ({country_code})")
    
    # Step 7: Classify risk level (for Construction_Method)
    risk_level = ""
    risk_basis = ""
    if doc_type_en == "Construction_Method":
        risk_result = classify_risk_level(content, filename, gb50300_result["division_code"])
        risk_level = risk_result["risk_level"]
        risk_basis = risk_result["risk_basis"]
        if risk_level != "普通":
            print(f"  [危大判定] {risk_level} | {risk_basis}")
    
    # Step 8: Generate output paths
    paths = get_output_paths(doc_type_en, gb50300_result, country_code)
    
    # Step 9: Get extraction prompt
    prompt = EXTRACTION_PROMPTS.get(doc_type_en, EXTRACTION_PROMPTS["Construction_Method"])
    
    # Step 10: Generate YAML header (standard format, no XML wrapping)
    yaml_header = generate_yaml_header(
        doc_type_en, doc_type_zh, filename, gb50300_result,
        country_code=country_code, language=language,
        ocr_warning=ocr_warning, char_count=len(content),
        risk_level=risk_level, risk_basis=risk_basis,
        project_name=project_name, building_type=building_type
    )
    
    # Step 11: Generate output filename
    base_name = filepath.stem
    timestamp = datetime.now().strftime("%Y%m%d")
    output_filename = f"{base_name}_{timestamp}.md"
    
    # Step 12: Determine if chunking is needed (>15000 chars)
    needs_chunking = len(content) > 15000
    
    return {
        "doc_type_en": doc_type_en,
        "doc_type_zh": doc_type_zh,
        "filename": filename,
        "content": content,
        "content_length": len(content),
        "language": language,
        "ocr_warning": ocr_warning,
        "needs_chunking": needs_chunking,
        "prompt": prompt,
        "yaml_header": yaml_header,
        "gb50300": gb50300_result,
        "country_code": country_code,
        "risk_level": risk_level,
        "risk_basis": risk_basis,
        "project_name": project_name,
        "building_type": building_type,
        "ai_kb_path": paths["ai_kb_path"],
        "archive_path": paths["archive_path"],
        "output_filename": output_filename
    }


def main():
    """Main function for command-line usage"""
    if len(sys.argv) < 2:
        print("Usage: python doc_extractor.py <file_path> [--json]")
        print("  --json  Output result as JSON")
        sys.exit(1)
    
    filepath = sys.argv[1]
    output_json = "--json" in sys.argv
    
    if not os.path.exists(filepath):
        print(f"[ERROR] 文件不存在: {filepath}")
        sys.exit(1)
    
    print(f"\n{'='*60}")
    print(f"  [处理文件] {os.path.basename(filepath)}")
    print(f"{'='*60}")
    
    result = process_document(filepath)
    
    if result:
        print(f"\n{'='*60}")
        print(f"  [处理完成]")
        print(f"{'='*60}")
        print(f"  文档类型: {result['doc_type_zh']} ({result['doc_type_en']})")
        print(f"  语言: {result['language']}")
        print(f"  GB50300:  {result['gb50300']['division_zh']} ({result['gb50300']['division_code']})")
        if result['country_code']:
            print(f"  规范体系: {result['country_code']}")
        if result['ocr_warning']:
            print(f"  [OCR] 警告: OCR 来源，数值可能不准确，需人工校验")
        print(f"  内容长度: {result['content_length']} 字符")
        if result['needs_chunking']:
            print(f"  [分块] 需分块: 内容超过 15,000 字符，建议分块提纯")
        print(f"  AI知识库: {result['ai_kb_path']}")
        print(f"  归档路径: {result['archive_path']}")
        print(f"  输出文件: {result['output_filename']}")
        print(f"\n  [YAML 头信息预览]")
        print(result['yaml_header'])
        
        if output_json:
            # Remove content for brevity
            output = {k: v for k, v in result.items() if k != "content"}
            print(f"\n[JSON Output]")
            print(json.dumps(output, ensure_ascii=False, indent=2))
        
        return result
    else:
        print("\n[处理失败]")
        return None


if __name__ == "__main__":
    main()
