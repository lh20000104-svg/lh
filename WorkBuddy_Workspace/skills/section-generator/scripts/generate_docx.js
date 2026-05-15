/**
 * 施工方案 Word 生成器 v2 — 图名表名 + MD自动读取 + 专业排版
 *
 * 功能:
 *   1. 表名: "表<章号>-<序号> <标题>"  居表上
 *   2. 图名: "图<章号>-<序号> <标题>"  居图下
 *   3. 中文编号: 一、二、三... (章) / 1.1 (节) / (1) (条)
 *   4. 黑体标题 + 宋体正文 + 斑马纹表格
 *   5. 自动读取 v2.md 文件生成
 *
 * 用法: node generate_docx.js
 */

const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  Header, Footer, AlignmentType, HeadingLevel, BorderStyle, WidthType,
  ShadingType, PageNumber, TabStopType, TabStopPosition,
} = require("docx");

// ============================================================
// 配置
// ============================================================
const PLAN_TITLE = "某厂房落地式盘扣脚手架专项施工方案";
const PLAN_SUBTITLE = "方案类型: 脚手架工程（危大工程）  |  编制日期: 2026-05-08";
const MD_PATH = "C:/WorkBuddy_Workspace/03_Temp/厂房盘扣脚手架方案/厂房盘扣脚手架方案_v2.md";
const OUT_PATH = "C:/WorkBuddy_Workspace/03_Temp/厂房盘扣脚手架方案/脚手架方案_专业版_v2.docx";
const A4_W = 11906, A4_H = 16838, MARGIN = 1440;
const CONTENT_W = A4_W - MARGIN * 2; // 9026 DXA

// ============================================================
// 表名 / 图名 编号体系
// ============================================================
let chapNum = 0, tblNum = 0, figNum = 0;
function nextChap() { chapNum++; tblNum = 0; figNum = 0; }
function nextTable(caption) { tblNum++; return `表 ${chapNum}-${tblNum}  ${caption || ""}`; }
function nextFigure(caption) { figNum++; return `图 ${chapNum}-${figNum}  ${caption || ""}`; }

// ============================================================
// 组件工厂
// ============================================================
const border = { style: BorderStyle.SINGLE, size: 1, color: "BBBBBB" };
const borders = { top: border, bottom: border, left: border, right: border };
const m = { top: 60, bottom: 60, left: 100, right: 100 };

function cols(n) {
  const w = Math.floor(CONTENT_W / n);
  const arr = Array(n).fill(w);
  arr[n-1] = CONTENT_W - w * (n-1); // 最后一列补齐
  return arr;
}

function h(level, text) {
  const hl = [HeadingLevel.HEADING_1, HeadingLevel.HEADING_2, HeadingLevel.HEADING_3][level-1];
  return new Paragraph({
    heading: hl, spacing: { before: level === 1 ? 400 : 240, after: 160 },
    children: [new TextRun({ text, font: "黑体" })],
  });
}

function body(text) {
  return new Paragraph({
    spacing: { line: 360, after: 120 },
    children: [new TextRun({ text, font: "宋体", size: 24 })],
  });
}

function empty() { return new Paragraph({ children: [] }); }

function makeTable(rows, caption) {
  const nCols = rows[0].length;
  const cw = cols(nCols);
  const ww = cw.reduce((a,b)=>a+b, 0);

  const captionLine = new Paragraph({
    alignment: AlignmentType.CENTER,
    spacing: { before: 120, after: 60 },
    children: [new TextRun({
      text: nextTable(caption),
      font: "黑体", size: 20, bold: true, color: "2E5A88",
    })],
  });

  const tbl = new Table({
    width: { size: ww, type: WidthType.DXA },
    columnWidths: cw,
    rows: rows.map((row, ri) => new TableRow({
      children: row.map((cell, ci) => new TableCell({
        borders, width: { size: cw[ci], type: WidthType.DXA }, margins: m,
        shading: ri === 0
          ? { fill: "2E5A88", type: ShadingType.CLEAR }
          : ri % 2 === 0
            ? { fill: "F5F5F5", type: ShadingType.CLEAR }
            : undefined,
        children: [new Paragraph({
          children: [new TextRun({
            text: String(cell) || " ",
            font: "宋体", size: 20, bold: ri === 0, color: ri === 0 ? "FFFFFF" : "333333",
          })],
        })],
      })),
    })),
  });

  return [captionLine, tbl, empty()];
}

// ============================================================
// MD 解析器
// ============================================================
function parseMD(mdText) {
  const lines = mdText.split("\n");
  const chapters = [];
  let currentChap = null;
  let currentSec = null;
  let buf = [];

  function flushBuf() {
    if (buf.length === 0) return;
    const text = buf.join("\n").trim();
    buf = [];
    if (!text) return;
    if (currentSec) currentSec.content.push({ type: "text", text });
    else if (currentChap) currentChap.content.push({ type: "text", text });
  }

  function parseTable(lines) {
    const rows = [];
    for (const l of lines) {
      if (!l.startsWith("|")) break;
      if (l.includes("---")) continue;
      rows.push(l.split("|").slice(1, -1).map(c => c.trim()));
    }
    return rows;
  }

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    // 章标题 (H1): # 一、xxx 或 # 第一章
    let m = line.match(/^#\s+(.+)$/);
    if (m && !m[1].startsWith(">") && !m[1].startsWith("RAG") && !m[1].startsWith("某")) {
      flushBuf();
      currentChap = { title: m[1].replace(/^第[一二三四五六七八九十]+章\s*/, "").trim(), content: [] };
      currentSec = null;
      if (currentChap.title) chapters.push(currentChap);
      continue;
    }

    // 节标题 (H2): ## x.x xxx
    m = line.match(/^##\s+(.+)$/);
    if (m && currentChap) {
      flushBuf();
      currentSec = { title: m[1].trim(), content: [] };
      currentChap.content.push(currentSec);
      continue;
    }

    // 子节 (H3): ### xxx
    m = line.match(/^###\s+(.+)$/);
    if (m && currentChap) {
      flushBuf();
      currentSec = { title: m[1].trim(), content: [] };
      currentChap.content.push(currentSec);
      continue;
    }

    // 表格
    if (line.startsWith("|") && line.includes("---")) {
      flushBuf();
      const tableLines = [lines[i-1], line];
      let j = i + 1;
      while (j < lines.length && lines[j].startsWith("|")) { tableLines.push(lines[j]); j++; }
      const rows = parseTable(tableLines.slice(1));
      if (rows.length > 0) {
        const tblCaption = tableLines[0].replace(/^\|/, "").replace(/\|$/, "").trim();
        (currentSec || currentChap).content.push({ type: "table", caption: tblCaption, data: rows });
      }
      i = j - 1;
      continue;
    }

    // 普通行
    if (line.trim()) buf.push(line.trim());
  }
  flushBuf();
  return chapters;
}

// ============================================================
// 渲染
// ============================================================
function render(chapters) {
  const children = [];

  // 封面
  children.push(empty(), empty());
  children.push(new Paragraph({
    alignment: AlignmentType.CENTER, spacing: { after: 60 },
    children: [new TextRun({ text: PLAN_TITLE, font: "黑体", size: 44, bold: true })],
  }));
  children.push(new Paragraph({
    alignment: AlignmentType.CENTER, spacing: { after: 400 },
    children: [new TextRun({ text: PLAN_SUBTITLE, font: "宋体", size: 22, color: "888888" })],
  }));
  children.push(empty());

  // 逐章
  for (const ch of chapters) {
    const chTitle = ch.title.match(/^[一二三四五六七八九十]+[、，]?\s*(.+)/);
    const displayTitle = chTitle ? chTitle[1] : ch.title;
    children.push(h(1, displayTitle));
    nextChap();

    for (const item of ch.content) {
      if (item.type === "table") {
        children.push(...makeTable(item.data, item.caption || ""));
      } else if (item.title && item.content && item.content.length > 0) {
        // H2/H3 节
        children.push(item.title.match(/^\d+\.\d+/) ? h(2, item.title) : h(3, item.title));
        for (const sub of item.content) {
          if (sub.type === "table") children.push(...makeTable(sub.data, sub.caption || ""));
          else if (sub.text) children.push(body(sub.text));
        }
      } else if (item.title) {
        children.push(item.title.match(/^\d+\.\d+/) ? h(2, item.title) : h(3, item.title));
      } else if (item.text) {
        children.push(body(item.text));
      }
    }
  }

  return children;
}

// ============================================================
// 主流程
// ============================================================
async function main() {
  const mdText = fs.readFileSync(MD_PATH, "utf-8");
  const chapters = parseMD(mdText);
  console.log(`解析到 ${chapters.length} 章`);

  const doc = new Document({
    styles: {
      default: { document: { run: { font: "宋体", size: 24 } } },
      paragraphStyles: [
        { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { size: 32, bold: true, font: "黑体", color: "2E5A88" },
          paragraph: { spacing: { before: 400, after: 200 }, outlineLevel: 0 } },
        { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { size: 28, bold: true, font: "黑体" },
          paragraph: { spacing: { before: 240, after: 160 }, outlineLevel: 1 } },
        { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
          run: { size: 24, bold: true, font: "黑体" },
          paragraph: { spacing: { before: 180, after: 120 }, outlineLevel: 2 } },
      ],
    },
    sections: [{
      properties: {
        page: { size: { width: A4_W, height: A4_H }, margin: { top: MARGIN, right: MARGIN, bottom: MARGIN, left: MARGIN } },
      },
      headers: {
        default: new Header({ children: [new Paragraph({
          alignment: AlignmentType.RIGHT,
          children: [new TextRun({ text: PLAN_TITLE, font: "宋体", size: 18, color: "BBBBBB" })],
        })] }),
      },
      footers: {
        default: new Footer({ children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({ text: "— ", font: "宋体", size: 18, color: "BBBBBB" }),
            new TextRun({ children: [PageNumber.CURRENT], font: "宋体", size: 18, color: "BBBBBB" }),
            new TextRun({ text: " —", font: "宋体", size: 18, color: "BBBBBB" }),
          ],
        })] }),
      },
      children: render(chapters),
    }],
  });

  const buffer = await Packer.toBuffer(doc);
  fs.writeFileSync(OUT_PATH, buffer);
  console.log("✅ 已生成: " + OUT_PATH);
}

main().catch(console.error);
