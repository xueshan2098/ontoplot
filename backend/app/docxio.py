"""docx 解析：段落与表格结构化提取（标准库实现）。"""

import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass
class Para:
    text: str


@dataclass
class Table:
    rows: list = field(default_factory=list)  # list[list[str]]

    def records(self, header_rows=1):
        """将表格转为 [{列名: 值}]（以 header_rows 行为表头）。"""
        if len(self.rows) <= header_rows:
            return []
        header = self.rows[header_rows - 1]
        out = []
        for r in self.rows[header_rows:]:
            rec = {}
            for i, h in enumerate(header):
                h = (h or f"col{i}").strip()
                val = r[i].strip() if i < len(r) else ""
                rec[h] = val
            out.append(rec)
        return out


def _para_text(p):
    return "".join(t.text or "" for t in p.iter(W + "t"))


def _tc_spans(tc):
    """读取单元格的 gridSpan（水平合并）与 vMerge（垂直合并）状态。"""
    gridspan = 1
    vmerge = None
    tc_pr = tc.find(W + "tcPr")
    if tc_pr is not None:
        for el in tc_pr:
            if el.tag == W + "gridSpan":
                try:
                    gridspan = max(1, int(el.get(W + "val") or "1"))
                except (TypeError, ValueError):
                    gridspan = 1
            elif el.tag == W + "vMerge":
                val = el.get(W + "val")
                vmerge = "continue" if val in (None, "", "continue") else "restart"
    return gridspan, vmerge


def _expand_rows(raw_rows):
    """展开 gridSpan（水平合并）与 vMerge（垂直合并）为矩形行列。

    raw_rows 每行是一列 (text, gridspan, vmerge) 的列表，vmerge 取值
    None / "restart" / "continue"。
    """
    if not raw_rows:
        return []
    max_cols = max((sum(span for _, span, _ in row) for row in raw_rows), default=0)
    grid = [[""] * max_cols for _ in raw_rows]
    vmerge_active: dict = {}
    for r, cells in enumerate(raw_rows):
        col = 0
        for text, span, vm in cells:
            if vm == "restart":
                for k in range(span):
                    if col + k < max_cols:
                        grid[r][col + k] = text
                        vmerge_active[col + k] = text
            elif vm == "continue":
                for k in range(span):
                    if col + k < max_cols and (col + k) in vmerge_active:
                        grid[r][col + k] = vmerge_active[col + k]
            else:
                for k in range(span):
                    if col + k < max_cols:
                        grid[r][col + k] = text
            col += span
    return grid


def parse_docx(path) -> list:
    """返回有序块列表：Para / Table。"""
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    blocks = []
    for child in body:
        if child.tag == W + "p":
            text = _para_text(child).strip()
            if text:
                blocks.append(Para(text=text))
        elif child.tag == W + "tbl":
            raw_rows = []
            for tr in child.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    text = "".join(t.text or "" for t in tc.iter(W + "t")).strip()
                    span, vm = _tc_spans(tc)
                    cells.append((text, span, vm))
                raw_rows.append(cells)
            if raw_rows:
                blocks.append(Table(rows=_expand_rows(raw_rows)))
    return blocks


def find_table(blocks, *needles):
    """找到表头包含任一 needle 的表格。"""
    for b in blocks:
        if isinstance(b, Table) and b.rows:
            head = " ".join(b.rows[0])
            if any(n in head for n in needles):
                return b
    return None
