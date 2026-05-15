---
name: standard-scraper
agent_created: true
description: >-
  土建工程规范智能检索与下载工具。采用「AI 搜索定位 → 针对性下载」策略：
  先用 WebSearch 和 WebFetch 找到规范的实际下载地址，再用浏览器或 HTTP 直接下载。
  覆盖 GB、GB/T、JGJ、CJJ、CECS 等主要标准体系。
  触发词：下载规范、搜索标准、找规范、规范下载、standard-scraper、
  获取规范、GB 50010、规范检索、标准下载。
---

# standard-scraper — 土建工程规范智能检索与下载

## 核心策略（v3.0）

**旧策略（已废弃）**：五通道自动爬取（搜索引擎/云盘/GitHub/国标系统/考试社群），效果不稳定。

**新策略**：AI 先搜索定位 → 再针对性下载。

```
用户说「下载 GB 50010-2010」
        ↓
Step 1: WebSearch 搜索「GB 50010-2010 混凝土结构设计规范 PDF 下载」
        ↓
Step 2: WebFetch 访问 2-3 个最有希望的搜索结果页面
        ↓
Step 3: 从页面中提取实际下载链接（直链/网盘/GitHub/国标系统）
        ↓
Step 4: 用 httpx 或 Playwright 直接下载 PDF
        ↓
Step 5: 重命名 → 归档到 00_Inbox
```

## 触发条件

当用户请求涉及以下任意一种情况时，立即激活本技能：

- 搜索或下载某个具体规范（如 "下载 GB 50010-2010"）
- 查找某个规范的最新版本
- 获取规范 PDF 文件并归档到 inbox

## 工作流程

### Step 1：解析用户意图

从用户输入中提取：
- **标准编号**（如 GB 50010-2010）
- **规范名称**（如 混凝土结构设计规范）
- **是否指定年份**

### Step 2：AI 搜索定位

**不要用脚本自动爬取**，而是用 WebSearch 和 WebFetch 工具：

1. 用 `web_search` 搜索：`"{标准编号} {规范名称} PDF 下载"`
2. 从搜索结果中筛选 2-3 个最有希望的链接（优先 .gov.cn、github.com、知名文档站）
3. 用 `web_fetch` 逐个访问这些页面，提取实际下载链接

**搜索关键词模板**：
- 单个规范：`"GB 50010-2010" PDF 下载`
- 带名称：`GB 50010-2010 混凝土结构设计规范 PDF`
- GitHub：`GB 50010 site:github.com`
- 国标系统：`GB 50010 site:openstd.samr.gov.cn`

### Step 3：提取下载链接

从 WebFetch 返回的页面内容中提取：
- 直链（以 `.pdf` 结尾的 URL）
- 网盘分享链接（pan.baidu.com / aliyundrive.com / pan.quark.cn）
- GitHub raw 链接（raw.githubusercontent.com）
- 国标系统在线阅读页面 URL

### Step 4：下载 PDF

根据链接类型选择下载方式：

| 链接类型 | 下载方式 |
|----------|----------|
| 直链 .pdf | `httpx.get(url)` 直接下载 |
| GitHub raw | `httpx.get(url)` |
| 网盘分享 | 用 Playwright 打开页面，尝试提取直链或截图记录 |
| 国标在线阅读 | 用 Playwright 逐页截图，PyMuPDF 合成 PDF |
| 需登录/付费 | 记录到「待人工获取清单」 |

### Step 5：归档

下载成功后：
1. 重命名为标准格式：`[现行]GB_50010-2010_混凝土结构设计规范.pdf`
2. 保存到：`C:/WorkBuddy_Workspace/00_Inbox/`
3. 输出下载报告

## 失败处理

当无法自动下载时，生成「待人工获取规范清单」：

```markdown
# 待人工获取规范清单

> 目标规范：GB 50010-2010 混凝土结构设计规范

## 搜索到的候选链接

| # | 来源 | 链接 | 备注 |
|---|------|------|------|
| 1 | 国标系统 | https://openstd.samr.gov.cn/... | 仅在线阅览 |
| 2 | 百度网盘 | https://pan.baidu.com/s/xxxx | 提取码: abcd |

## 建议操作
- 访问上述链接手动下载
- 下载后放入 00_Inbox，系统自动处理
```

## 输出报告格式

```markdown
## 📥 规范下载报告

- **目标规范**：GB 50010-2010 混凝土结构设计规范
- **下载来源**：[来源URL]
- **版本**：2010 (2015年修订版)
- **文件名**：[现行]GB_50010-2010_混凝土结构设计规范.pdf
- **保存路径**：C:/WorkBuddy_Workspace/00_Inbox/
- **文件大小**：15.2 MB
```

## 已知资源站点

以下站点在搜索时可优先尝试：

| 站点 | URL | 说明 |
|------|-----|------|
| 国家标准全文公开系统 | openstd.samr.gov.cn | 强制性国标可在线阅读 |
| 住建部标准公开 | mohurd.gov.cn | 工程建设标准 |
| GitHub 规范库 | github.com | 程序员整理的规范 PDF |
| 建标库 | jianbiaoku.com | 规范查询（部分需付费） |

## 踩坑经验

- **工程建设类 GB 标准（如 GB 50204、GB 50010）**：通常不在国家标准全文公开系统内。优先搜 GitHub 和网盘分享。
- **Playwright 安装**：中国环境需设置 `PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors`
- **网盘链接**：百度网盘通常需要提取码，阿里云盘/夸克相对友好
- **GitHub 搜索**：`/search/code` 匿名调用受限，建议用 `site:github.com` 通过搜索引擎找
