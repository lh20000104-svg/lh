import sys, os, json, time
from pathlib import Path

# 统一路径管理
from utils import script_dir, add_skill_paths
SCRIPT = script_dir(__file__)
add_skill_paths(SCRIPT, "standard-namer", "file-detector", "vlm-table-extractor", "doc-extractor")

import pipeline_orchestrator
from config import INBOX_DIR

# 新日志
log_path = r"C:\WorkBuddy_Workspace\03_Temp\autopilot\run_v3.log"
pipeline_orchestrator.logger = pipeline_orchestrator.PipelineLogger(log_path)
_ = pipeline_orchestrator._log

# 只处理明确下载的标准文件，跳过 15J012、附件 等
inbox = Path(INBOX_DIR)
manifest = json.loads(open(r"C:\WorkBuddy_Workspace\03_Temp\autopilot\download_manifest.json", encoding='utf-8').read())
target_names = {m['bdpan_name'] for m in manifest['matched']}
pdfs = sorted([p for p in inbox.glob("*.pdf") if p.name in target_names])

_("\n" + "="*60)
_(f"📊 全链路 v3: {len(pdfs)} 个目标文件")
_(f"Inbox: {INBOX_DIR}")

stats = {"replace":0,"keep":0,"both":0,"new_only":0,"vector":0,"ocr":0,"vlm":0,"error":0}
t0 = time.time()

for i, pdf in enumerate(pdfs):
    _(f"\n[{i+1}/{len(pdfs)}] {pdf.name[:45]}")
    try:
        r = pipeline_orchestrator.process_file_with_quality_route(pdf)
        d = r.get('decision','?')
        rt = r.get('route','skip')
        stats[d] = stats.get(d,0) + 1
        if r['status'].startswith('extracted'):
            stats[rt] = stats.get(rt,0) + 1
        _(f"  => {d} | {rt}")
    except Exception as e:
        _(f"  ERROR: {e}", "ERROR")
        stats['error'] += 1

elapsed = time.time() - t0
_(f"\n{'='*60}")
_(f"✅ 完成 ({elapsed:.0f}s)")
_(f"替换{stats['replace']} 保留{stats['keep']} 并存{stats['both']} 全新{stats['new_only']} 失败{stats['error']}")
_(f"矢量{stats['vector']} OCR{stats['ocr']} VLM{stats['vlm']}")
pipeline_orchestrator.logger.close()
