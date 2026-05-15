import sys, os, json, time

# 必须在导入 pipeline_orchestrator 之前设置路径
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\standard-autopilot\scripts")
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\_shared")
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\standard-namer\scripts")
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\file-detector\scripts")
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\vlm-table-extractor\scripts")
sys.path.insert(0, r"C:\Users\duzhenhua\.workbuddy\skills\doc-extractor\scripts")

import pipeline_orchestrator
from config import INBOX_DIR
from pathlib import Path

log_path = r"C:\WorkBuddy_Workspace\03_Temp\autopilot\_run_full_v2.log"
pipeline_orchestrator.logger = pipeline_orchestrator.PipelineLogger(log_path)

def plog(msg, level="INFO"):
    pipeline_orchestrator._log(msg, level)

plog("\n" + "="*60)
plog("📊 全链路: 质量比对 + 智能路由提取")
plog(f"Inbox: {INBOX_DIR}")
pdfs = sorted(INBOX_DIR.glob("*.pdf"))
plog(f"文件数: {len(pdfs)}")

stats = {"replace": 0, "keep": 0, "both": 0, "new_only": 0,
         "vector": 0, "ocr": 0, "vlm": 0, "error": 0}

t0 = time.time()
for i, pdf in enumerate(pdfs):
    plog(f"\n━━━ [{i+1}/{len(pdfs)}] {pdf.name[:45]} ━━━")
    try:
        result = pipeline_orchestrator.process_file_with_quality_route(pdf)
        d = result.get('decision', '?')
        r = result.get('route', 'skip')
        stats[d] = stats.get(d, 0) + 1
        if result['status'].startswith('extracted'):
            stats[r] = stats.get(r, 0) + 1
        plog(f"  ✓ {d} | 路由: {r}")
    except Exception as e:
        plog(f"  ❌ 异常: {e}", "ERROR")
        stats['error'] = stats.get('error', 0) + 1

elapsed = time.time() - t0
plog(f"\n{'='*60}")
plog(f"✅ 全流程完成 ({elapsed:.0f}s)")
plog(f"  决策: 替换{stats.get('replace',0)} | 保留旧版{stats.get('keep',0)} | 并存{stats.get('both',0)} | 全新{stats.get('new_only',0)}")
plog(f"  路由: 矢量{stats.get('vector',0)} | OCR{stats.get('ocr',0)} | VLM{stats.get('vlm',0)} | 失败{stats.get('error',0)}")
pipeline_orchestrator.logger.flush()
