"""
知识库 FTS5 全文索引构建器
- 扫描 02_AI_KB 下所有 .md 文件
- 提取 YAML header 中的标签字段
- 对正文内容建 FTS5 全文索引
- 支持按标签过滤（Standard_Type/GB50300/Discipline/Project）
"""

import os
import re
import sys
import sqlite3
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import Optional


# ============================================================
# 路径配置
# ============================================================
KB_ROOT = Path("C:/WorkBuddy_Workspace/02_Domains/Civil_Engineering/01_CE_Knowledge_Base/02_AI_KB")
INDEX_DIR = Path("C:/WorkBuddy_Workspace/03_Temp/knowledge_index")
INDEX_DB = INDEX_DIR / "kb_index.db"


# ============================================================
# YAML 解析
# ============================================================
def parse_yaml_header(content: str) -> dict:
    """提取 MD 文件的 YAML front matter 标签"""
    tags = {}
    if not content.startswith('---'):
        return tags
    try:
        end_idx = content.index('---', 3)
        yaml_text = content[3:end_idx]
        for line in yaml_text.strip().split('\n'):
            line = line.strip()
            if ':' in line and not line.startswith('#'):
                key, _, val = line.partition(':')
                tags[key.strip()] = val.strip().strip('"\'')
    except ValueError:
        pass
    return tags


# ============================================================
# 索引构建
# ============================================================
def build_index():
    """构建/重建 FTS5 全文索引"""
    os.makedirs(INDEX_DIR, exist_ok=True)

    # 扫描所有 MD 文件
    md_files = list(KB_ROOT.rglob("*.md"))
    # 排除 .obsidian 目录
    md_files = [f for f in md_files if '.obsidian' not in str(f)]

    print(f"📂 扫描到 {len(md_files)} 个 MD 文件")

    conn = sqlite3.connect(str(INDEX_DB))
    conn.execute("PRAGMA encoding = 'UTF-8'")

    # 重建表
    conn.execute("DROP TABLE IF EXISTS kb_docs")
    conn.execute("DROP TABLE IF EXISTS kb_fts")

    conn.execute("""
        CREATE TABLE kb_docs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filepath TEXT UNIQUE NOT NULL,
            filename TEXT NOT NULL,
            relpath TEXT NOT NULL,
            doc_type TEXT DEFAULT '',
            standard_type TEXT DEFAULT '',
            standard_system TEXT DEFAULT '',
            gb50300_code TEXT DEFAULT '',
            discipline TEXT DEFAULT '',
            project TEXT DEFAULT '',
            division TEXT DEFAULT '',
            char_count INTEGER DEFAULT 0,
            indexed_at TEXT DEFAULT ''
        )
    """)

    # FTS5 全文索引（直接存储内容）
    conn.execute("""
        CREATE VIRTUAL TABLE kb_fts USING fts5(
            filename,
            standard_type,
            discipline,
            gb50300_code,
            project,
            relpath,
            content,
            tokenize='unicode61 remove_diacritics 2'
        )
    """)

    now = datetime.now().isoformat()
    indexed = 0

    for f in md_files:
        try:
            with open(f, encoding='utf-8') as fp:
                full = fp.read()

            tags = parse_yaml_header(full)
            rel = f.relative_to(KB_ROOT)

            conn.execute("""
                INSERT INTO kb_docs (filepath, filename, relpath, doc_type,
                    standard_type, standard_system, gb50300_code, discipline,
                    project, division, char_count, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                str(f),
                f.name,
                str(rel),
                tags.get('Type', ''),
                tags.get('Standard_Type', ''),
                tags.get('Standard_System', ''),
                tags.get('GB50300_Code', ''),
                tags.get('Discipline', ''),
                tags.get('Project', ''),
                tags.get('Division', ''),
                len(full),
                now,
            ))

            # 提取正文（跳过 YAML header）
            if full.startswith('---'):
                try:
                    end = full.index('---', 3)
                    body = full[end + 3:]
                except ValueError:
                    body = full
            else:
                body = full

            # 插入 FTS5 索引
            conn.execute("""
                INSERT INTO kb_fts (filename, standard_type, discipline,
                    gb50300_code, project, relpath, content)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                f.name,
                tags.get('Standard_Type', ''),
                tags.get('Discipline', ''),
                tags.get('GB50300_Code', ''),
                tags.get('Project', ''),
                str(rel),
                body,
            ))

            indexed += 1
            if indexed % 100 == 0:
                print(f"  已索引 {indexed}/{len(md_files)} ...")

        except Exception as e:
            print(f"  ⚠️ 跳过 {f.name}: {e}")

    conn.commit()
    conn.close()

    print(f"\n✅ 索引完成: {indexed} 个文件")
    print(f"📁 索引文件: {INDEX_DB}")
    print(f"📊 大小: {INDEX_DB.stat().st_size / 1024 / 1024:.1f} MB")

    return indexed


# ============================================================
# 搜索函数
# ============================================================
def search(query: str, limit: int = 10,
           standard_type: str = None,
           gb50300_code: str = None,
           discipline: str = None,
           project: str = None) -> list:
    """
    FTS5 全文搜索

    Args:
        query: 搜索关键词（支持 FTS5 语法：AND, OR, NEAR, 前缀*）
        limit: 返回结果数
        standard_type: 按标准类型过滤（国标/建工行标/地方标准 等）
        gb50300_code: 按 GB50300 分类过滤（01_Foundation 等）
        discipline: 按专业过滤（岩土/基础、结构 等）
        project: 按项目过滤

    Returns:
        [{filepath, filename, relpath, standard_type, gb50300_code, discipline, rank, snippet}, ...]
    """
    if not INDEX_DB.exists():
        return [{"error": "索引不存在，请先运行 build_index()"}]

    conn = sqlite3.connect(str(INDEX_DB))

    # 构建搜索条件
    where_clauses = ["kb_fts MATCH ?"]
    params = [query]

    if standard_type:
        where_clauses.append("kb_docs.standard_type = ?")
        params.append(standard_type)
    if gb50300_code:
        where_clauses.append("kb_docs.gb50300_code = ?")
        params.append(gb50300_code)
    if discipline:
        where_clauses.append("kb_docs.discipline = ?")
        params.append(discipline)
    if project:
        where_clauses.append("kb_docs.project LIKE ?")
        params.append(f"%{project}%")

    sql = f"""
        SELECT kb_docs.filepath, kb_docs.filename, kb_docs.relpath,
               kb_docs.standard_type, kb_docs.gb50300_code, kb_docs.discipline,
               kb_docs.project, kb_docs.doc_type,
               kb_docs.standard_system, kb_docs.division,
               kb_docs.char_count,
               rank,
               snippet(kb_fts, 2, '<mark>', '</mark>', '...', 40) as snippet
        FROM kb_fts
        JOIN kb_docs ON kb_docs.filename = kb_fts.filename AND kb_docs.relpath = kb_fts.relpath
        WHERE {' AND '.join(where_clauses)}
        ORDER BY rank
        LIMIT ?
    """
    params.append(limit)

    results = []
    for row in conn.execute(sql, params):
        results.append({
            "filepath": row[0],
            "filename": row[1],
            "relpath": row[2],
            "standard_type": row[3],
            "gb50300_code": row[4],
            "discipline": row[5],
            "project": row[6],
            "doc_type": row[7],
            "standard_system": row[8],
            "division": row[9],
            "char_count": row[10],
            "rank": row[11],
            "snippet": row[12],
        })

    conn.close()
    return results


# ============================================================
# 统计信息
# ============================================================
def get_stats() -> dict:
    """获取索引统计信息"""
    if not INDEX_DB.exists():
        return {"error": "索引不存在"}

    conn = sqlite3.connect(str(INDEX_DB))

    total = conn.execute("SELECT COUNT(*) FROM kb_docs").fetchone()[0]

    # 按文档类型统计
    by_type = {}
    for row in conn.execute(
        "SELECT doc_type, COUNT(*) FROM kb_docs WHERE doc_type != '' GROUP BY doc_type"
    ):
        by_type[row[0]] = row[1]

    # 按标准类型统计
    by_std = {}
    for row in conn.execute(
        "SELECT standard_type, COUNT(*) FROM kb_docs WHERE standard_type != '' GROUP BY standard_type"
    ):
        by_std[row[0]] = row[1]

    # 按 GB50300 统计
    by_gb = {}
    for row in conn.execute(
        "SELECT gb50300_code, COUNT(*) FROM kb_docs WHERE gb50300_code != '' GROUP BY gb50300_code"
    ):
        by_gb[row[0]] = row[1]

    # 按专业统计
    by_disc = {}
    for row in conn.execute(
        "SELECT discipline, COUNT(*) FROM kb_docs WHERE discipline != '' GROUP BY discipline"
    ):
        by_disc[row[0]] = row[1]

    conn.close()

    return {
        "total": total,
        "db_size_mb": round(INDEX_DB.stat().st_size / 1024 / 1024, 1),
        "by_doc_type": by_type,
        "by_standard_type": by_std,
        "by_gb50300": by_gb,
        "by_discipline": by_disc,
    }


# ============================================================
# CLI
# ============================================================
if __name__ == "__main__":
    if sys.platform == "win32":
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if len(sys.argv) < 2:
        print("用法:")
        print("  python knowledge_index.py build          # 构建索引")
        print("  python knowledge_index.py search <关键词>  # 搜索")
        print("  python knowledge_index.py stats           # 统计")
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "build":
        build_index()
    elif cmd == "search":
        if len(sys.argv) < 3:
            print("请提供搜索关键词")
            sys.exit(1)
        results = search(sys.argv[2])
        for i, r in enumerate(results):
            print(f"\n[{i+1}] {r['filename']}  (rank: {r['rank']:.2f})")
            print(f"    路径: {r['relpath']}")
            tags = f"   "
            if r['standard_type']:
                tags += f"[{r['standard_type']}] "
            if r['gb50300_code']:
                tags += f"[{r['gb50300_code']}] "
            if r['discipline']:
                tags += f"[{r['discipline']}] "
            print(tags)
            print(f"   {r['snippet']}")
    elif cmd == "stats":
        stats = get_stats()
        print("知识库索引统计")
        print("=" * 50)
        print(f"总文件数: {stats['total']}")
        print(f"索引大小: {stats['db_size_mb']} MB")
        print(f"\n按标准类型:")
        for k, v in sorted(stats['by_standard_type'].items()):
            print(f"  {k}: {v}")
        print(f"\n按专业:")
        for k, v in sorted(stats['by_discipline'].items()):
            print(f"  {k}: {v}")
