---
name: "section-generator"
description: "施工方案章节 RAG 生成器 — 基于 chapter_index 检索规范条文和已有方案片段，用 RAG 增强方式生成施工方案各章节。触发：生成章节、写施工方案、方案编制、施工工艺"
agent_created: true
---

# 施工方案章节 RAG 生成器 (Section Generator)

## 工作原理

```
用户输入（方案描述）
    ↓
plan_template 匹配方案类型 → 加载标准章节模板
    ↓
逐章：chapter_index 检索（规范条文 + 类似方案章节）
    ↓
RAG Prompt 构建（检索结果 + 模板大纲注入上下文）
    ↓
LLM 生成（DeepSeek V4-Pro 主生成）
    ↓
自校验（交叉比对检索事实 vs 生成内容）
    ↓
输出（Markdown 格式方案 + 校验报告）
```

## 方案模板体系（plan_template.py）

**8 种标准化方案模板，每种含预设章节 + RAG 检索锚点：**

| 方案类型 | 章数 | 触发词 |
|----------|------|--------|
| 高支模 | 9 | 高支模、高大模板、支模架 |
| 深基坑 | 9 | 深基坑、基坑支护、基坑开挖 |
| 脚手架 | 9 | 脚手架、外脚手架、落地脚手架 |
| 塔吊安拆 | 8 | 塔吊、塔式起重机、塔机安装 |
| 施工电梯 | 8 | 施工电梯、施工升降机 |
| 钢结构吊装 | 9 | 钢结构吊装、钢结构安装 |
| 移动式操作平台 | 7 | 移动式操作平台、操作平台 |
| 群塔防碰撞 | 7 | 群塔、防碰撞 |

```bash
python scripts/plan_template.py list              # 查看所有类型
python scripts/plan_template.py show 高支模       # 查看章节结构+RAG检索词
python scripts/plan_template.py match "厂房盘扣脚手架18m"  # 匹配方案类型
```

## 使用方式

### 方式一：直接对话（推荐）
```
用户: 某厂房落地式盘扣脚手架，高度18m，生成脚手架施工方案
→ 自动匹配模板 → 逐章RAG检索 → 逐章生成 → 校验 → 输出全文
```

### 方式二：调用 Python 检索助手
```bash
python scripts/rag_retrieve.py --query "脚手架 搭设 要求" --section "施工工艺技术"
```

### 方式三：完整生成
```bash
python scripts/generate_section.py \
    --type "施工工艺技术" \
    --project "某厂房移动式操作平台,高度6m,钢管φ48×3.0" \
    --section 5
```

## 关键设计

1. **检索优先**：生成前必须通过 chapter_index 检索，不允许纯 LLM 生成
2. **事实锚定**：生成内容中每条规范引用必须能在检索结果中找到依据
3. **自校验**：自动比对生成内容中的规范编号与检索结果，标注"可追溯/需验证"
4. **模板驱动**：每类章节有预设大纲（如"编制依据"= 规范列表 + 设计文件 + 施工组织设计）

## 依赖

- `standard-ops/scripts/chapter_index.py` — 章节检索
- `standard-ops/scripts/quality_scorer.py` — 检索结果质量过滤

## 输出格式

每章输出包含三部分：
```markdown
## RAG 检索摘要
- 检索到 N 条规范条文，M 个类似方案章节

## 生成内容
(生成的施工方案章节，含规范引用标注)

## 校验报告
| 声称 | 检索依据 | 状态 |
|------|----------|------|
| JGJ 130-2011 | ✅ 检索命中 | 可追溯 |
| 剪刀撑 45° | ⚠️ 未检索到 | 需验证 |
```
