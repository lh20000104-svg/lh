# 规范库运营手册

> 基于 2026-04-29~30 实际运营经验总结

## 一、技能体系总图

```
入库流水线:
  PDF → file-detector(预检) → pre-ingest(质检) → doc-extractor(提取)
         ├─ --deep 精准判类型     ├─ 去废止/重复         ├─ pdfplumber(矢量)
         └─ --pre-ingest 质检      └─ 选最优版本           └─ OCR/VLM(扫描)

对标补缺:
  reconciler(对标) → scraper/网盘(获取) → 入库

知识库:
  02_AI_KB/MD → knowledge_index(FTS5) → 搜索查询
```

## 二、入库前必做：pre-ingest 质检

```bash
# 步骤1: 深度检测文件类型
python file_detector.py <Inbox目录> --deep

# 步骤2: 自动清理垃圾
python file_detector.py <Inbox目录> --pre-ingest
```

**6 条自动规则：**
1. 空文件(<1KB) → 删除
2. 废止文件(文件名含"废止") → 删除
3. 非正式文件(报批稿/征求意见) → 删除
4. 旧版替新版 → 自动删旧
5. 同名重复 → 矢量优先，同类取大
6. 真扫描件 → 标记

**深度检测分类（--deep）：**
- text_rich(≥200字/页) → 正常提取
- text_low(50-199) → 可提取
- text_sparse(5-49) → OCR/VLM
- true_scan(<5) → 必须OCR/VLM

## 三、提取引擎：双轨 OCR

doc-extractor 自动选择：
- 有 DASHSCOPE_API_KEY → Qwen-VL-Max（精度高，13s/页）
- 无 Key → Tesseract（免费，1.5s/页，中文精度90%）

```bash
# 批量（Tesseract，推荐日常）
python batch_process.py

# 单文件（自动选最优）
process_single_file(filepath)
```

## 四、对标流程

```bash
# 一步到位
python reconciler_cli.py -k <02_AI_KB路径> --scan-archive -o report.xlsx
```

Excel 三标签页：待采集 | 待更新 | 已对齐

## 五、百度网盘获取规范

```bash
# 安装
bash skills/百度网盘/scripts/install.sh --yes
bash skills/百度网盘/scripts/login.sh

# 查看链接内容
bdpan search "<规范编号>" --no-dir

# 转存
bdpan transfer "<分享链接>" -p <提取码> -d <目标>

# 下载（>50MB 用后台）
bdpan download "<云端路径>" "<本地路径>"
```

**经验：百度网盘分享链接中的文件 85% 是扫描件，必须过 pre-ingest 检测。**

## 六、知识库查询

```bash
# 搜索
python knowledge_index.py search "混凝土 AND 强度"
python knowledge_index.py search "GB50010" --type 国标

# 统计
python knowledge_index.py stats
```

## 七、路径约定

```
00_Inbox/          ← 新 PDF 放这里
01_Archive/        ← 原始 PDF 归档
02_AI_KB/          ← 提取的 MD 知识库（FTS5 索引的数据源）
03_Temp/           ← 报告、临时文件
  ├── knowledge_index/  ← FTS5 索引
  ├── true_scans/       ← 确认无法提取的真扫描件
  └── 待办事项/         ← 任务清单
```

## 八、踩坑记录

1. **file-detector 误判**：高图像覆盖率 ≠ 扫描件，需 `--deep` 10页采样验证
2. **百度网盘质量**：分享链接文件多扫描件，优先找标注"文字版"的链接
3. **工程建设 GB**：不在国家标准公开平台，只能通过网盘/同事获取
4. **OCR 比想象中能用**：Tesseract 中文精度 90%，对搜索和关键词匹配足够
5. **VLM 是终极方案**：Qwen-VL-Max 提取质量碾压 OCR，但成本 ¥0.005/页，批量不建议
6. **同名文件去重**：不能只看大小——先判矢量/扫描，同类中取大文件
7. **版本管理**：旧版规范保留标记但不入库正文，新版覆盖旧版
