"""只读检查脚本：预览 docx / xlsx 的结构与内容（标准库实现，无第三方依赖）。

用法：
  python scripts/inspect_docs.py <文件路径> [最大行数]
"""

import sys
import zipfile
from xml.etree import ElementTree as ET

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def cell_text(tc):
    return "".join(t.text or "" for t in tc.iter(W + "t"))


def docx_preview(path, limit, offset=0):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    lines = []
    for child in body:
        if child.tag == W + "p":
            text = "".join(t.text or "" for t in child.iter(W + "t"))
            if text.strip():
                lines.append(text)
        elif child.tag == W + "tbl":
            for tr in child.findall(W + "tr"):
                cells = [cell_text(tc) for tc in tr.findall(W + "tc")]
                if any(c.strip() for c in cells):
                    lines.append(" | ".join(cells))
    print(f"[docx] 段落/行数(含表): {len(lines)}")
    for line in lines[offset:offset + limit]:
        print(line)


def xlsx_preview(path, limit, sheet_filter=None):
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.iter(S + "si"):
                shared.append("".join(t.text or "" for t in si.iter(S + "t")))

        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [(s.get("name"), s.get(R + "id")) for s in wb.iter(S + "sheet")]
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        relmap = {r.get("Id"): r.get("Target") for r in rels}

        for name, rid in sheets:
            if sheet_filter and sheet_filter not in name:
                continue
            target = relmap[rid]
            if target.startswith("/"):
                target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            sheet = ET.fromstring(z.read(target))
            print(f"\n===== sheet: {name} =====")
            row_count = 0
            printed = 0
            for row in sheet.iter(S + "row"):
                row_count += 1
                if limit == 0 or printed >= limit:
                    continue
                cells = []
                for c in row.findall(S + "c"):
                    v = c.find(S + "v")
                    if v is None or v.text is None:
                        continue
                    t = c.get("t")
                    val = shared[int(v.text)] if t == "s" else v.text
                    cells.append(val.strip())
                line = " | ".join(cells).strip()
                if line:
                    print(line)
                    printed += 1
            print(f"[xlsx] 该表总行数: {row_count}，已打印 {printed} 行")


def main():
    path = sys.argv[1]
    limit = int(sys.argv[2]) if len(sys.argv) > 2 else 80
    sheet_filter = sys.argv[3] if len(sys.argv) > 3 else None
    offset = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    if path.lower().endswith(".docx"):
        docx_preview(path, limit, offset)
    elif path.lower().endswith(".xlsx"):
        xlsx_preview(path, limit, sheet_filter)
    else:
        print("仅支持 .docx / .xlsx")


if __name__ == "__main__":
    main()
