# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from app.domain import DomainPackage
from app.excel_export import ontology_to_xlsx_bytes
from app.gold import GoldAction, GoldClass, GoldField, GoldObjectProperty, GoldRelation, GoldRule, GoldStandard


class ExcelExportTests(unittest.TestCase):
    def test_export_roundtrip_contains_all_sheets(self):
        schema = GoldStandard(
            classes=[GoldClass("t:WellInfo", "井基本信息")],
            attributes=[GoldField("well_id", "井号", "-", "xsd:string", "t:WellInfo", is_key=True)],
            relations=[GoldRelation("井→段", "井", "段", "组成关系", "一对多", "")],
            rules=[GoldRule("R1", "规则一", "阈值判断", "压力>60", "预警", "t:WellInfo", [])],
            actions=[GoldAction("A1", "动作一", "R1", "", "预警", "预警内容", "t:WellInfo")],
            object_properties=[GoldObjectProperty("hasSegment", "含段", "t:WellInfo", "t:SegmentInfo", "", "")],
        )
        pkg = DomainPackage("t", "测试", "https://example.org/ont/t", "t", schema, {})
        data = ontology_to_xlsx_bytes(pkg)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.xlsx"
            path.write_bytes(data)
            wb = load_workbook(path)
        self.assertIn("类", wb.sheetnames)
        self.assertIn("属性", wb.sheetnames)
        self.assertIn("关系", wb.sheetnames)
        self.assertIn("规则", wb.sheetnames)
        self.assertIn("动作", wb.sheetnames)
        self.assertIn("依赖", wb.sheetnames)
        self.assertEqual(wb["属性"]["A2"].value, "well_id")


if __name__ == "__main__":
    unittest.main()
