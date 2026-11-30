# -*- coding: utf-8 -*-
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from app.docxio import Table, _expand_rows, parse_docx

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _xml_tc(text, gridspan=None, vmerge=None):
    attrs = f' xmlns:w="{W}"'
    tcpr = ""
    if gridspan is not None or vmerge is not None:
        parts = []
        if gridspan is not None:
            parts.append(f'<w:gridSpan w:val="{gridspan}"/>')
        if vmerge is not None:
            parts.append(
                '<w:vMerge/>' if vmerge == "continue" else '<w:vMerge w:val="restart"/>'
            )
        tcpr = f"<w:tcPr>{''.join(parts)}</w:tcPr>"
    text_xml = f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>' if text else "<w:p/>"
    return f"<w:tc>{tcpr}{text_xml}</w:tc>"


def _make_docx(path, body_xml):
    doc = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W}"><w:body>{body_xml}</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", doc)


class ExpandRowsTests(unittest.TestCase):
    def test_expand_gridspan(self):
        rows = _expand_rows([[("A", 2, None), ("B", 1, None)]])
        self.assertEqual(rows, [["A", "A", "B"]])

    def test_expand_vmerge(self):
        raw = [
            [("A", 1, "restart"), ("B", 1, None)],
            [("A", 1, "continue"), ("C", 1, None)],
        ]
        self.assertEqual(_expand_rows(raw), [["A", "B"], ["A", "C"]])

    def test_expand_combined(self):
        raw = [
            [("A", 2, "restart"), ("B", 1, None)],
            [("A", 2, "continue"), ("D", 1, None)],
        ]
        self.assertEqual(_expand_rows(raw), [["A", "A", "B"], ["A", "A", "D"]])

    def test_expand_irregular_widths_pads(self):
        rows = _expand_rows([[("A", 2, None)], [("B", 1, None), ("C", 1, None), ("D", 1, None)]])
        self.assertEqual(rows, [["A", "A", ""], ["B", "C", "D"]])


class ParseDocxMergedTests(unittest.TestCase):
    def test_parse_docx_merges(self):
        tbl = "".join(
            [
                "<w:tr>",
                _xml_tc("标题", gridspan=3),
                "</w:tr>",
                "<w:tr>",
                _xml_tc("物料", gridspan=2),
                _xml_tc("数量"),
                "</w:tr>",
                "<w:tr>",
                _xml_tc("A01", gridspan=1, vmerge="restart"),
                _xml_tc("甲"),
                _xml_tc("3"),
                "</w:tr>",
                "<w:tr>",
                _xml_tc("", gridspan=1, vmerge="continue"),
                _xml_tc("乙"),
                _xml_tc("5"),
                "</w:tr>",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.docx"
            _make_docx(p, f"<w:tbl>{tbl}</w:tbl>")
            blocks = parse_docx(p)
        tables = [b for b in blocks if isinstance(b, Table)]
        self.assertEqual(len(tables), 1)
        rows = tables[0].rows
        self.assertEqual(rows[0], ["标题", "标题", "标题"])
        self.assertEqual(rows[1], ["物料", "物料", "数量"])
        self.assertEqual(rows[2], ["A01", "甲", "3"])
        self.assertEqual(rows[3], ["A01", "乙", "5"])


if __name__ == "__main__":
    unittest.main()
