"""只读 xlsx 解析（标准库实现，无第三方依赖）。"""

import zipfile
from xml.etree import ElementTree as ET

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _shared_strings(z: zipfile.ZipFile):
    out = []
    if "xl/sharedStrings.xml" not in z.namelist():
        return out
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    for si in root.iter(S + "si"):
        out.append("".join(t.text or "" for t in si.iter(S + "t")))
    return out


def read_sheets(path):
    """返回 {sheet_name: list[list[str]]}，每个内层列表是一行。"""
    with zipfile.ZipFile(path) as z:
        shared = _shared_strings(z)
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        sheets = [(s.get("name"), s.get(R + "id")) for s in wb.iter(S + "sheet")]
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        relmap = {r.get("Id"): r.get("Target") for r in rels}
        result = {}
        for name, rid in sheets:
            target = relmap[rid].lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            root = ET.fromstring(z.read(target))
            rows = []
            for row in root.iter(S + "row"):
                cells = []
                for c in row.findall(S + "c"):
                    v = c.find(S + "v")
                    if v is None or v.text is None:
                        cells.append("")
                        continue
                    val = shared[int(v.text)] if c.get("t") == "s" else v.text
                    cells.append(val.strip())
                if any(cells):
                    rows.append(cells)
            result[name] = rows
        return result
