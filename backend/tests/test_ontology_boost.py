# -*- coding: utf-8 -*-
import unittest

from app.bootstrap import classify_field
from app.calibrate import flatten_kv_generic, infer_parent_children, is_kv_layout, parse_table_structure


class OntologyBoostTests(unittest.TestCase):
    def test_parse_table_structure_extracts_header_and_units(self):
        rows = [
            ["顶深", "压力", "砂比"],
            ["m", "MPa", "%"],
            [1200, 60, 15],
            [1300, 62, 16],
        ]
        info = parse_table_structure(rows)
        self.assertEqual(info["header"], ["顶深", "压力", "砂比"])
        self.assertEqual(info["units"]["顶深"], "m")
        self.assertEqual(info["units"]["压力"], "MPa")
        self.assertEqual(info["data_start"], 2)

    def test_parse_table_structure_no_unit_row(self):
        rows = [["井号", "井名"], ["A1", "井A"]]
        info = parse_table_structure(rows)
        self.assertEqual(info["data_start"], 1)
        self.assertEqual(info["units"], {})

    def test_is_kv_layout_two_col_and_paired(self):
        self.assertEqual(is_kv_layout([["名称", "数值"], ["砂量", 10]]), "two_col")
        self.assertEqual(
            is_kv_layout([["名称", "数值", "名称", "数值"], ["砂量", 10, "液量", 20]]),
            "paired",
        )

    def test_flatten_kv_generic_paired_and_triple(self):
        paired = flatten_kv_generic([["名称", "数值", "名称", "数值"], ["砂量", 10, "液量", 20]])
        self.assertEqual([p["key"] for p in paired], ["砂量", "液量"])
        triple = flatten_kv_generic([["参数", "数值", "单位"], ["压力", 60, "MPa"]])
        self.assertEqual(triple[0], {"key": "压力", "value": "60", "unit": "MPa"})

    def test_infer_parent_children_by_key_column(self):
        tables = [
            {"heading": "井信息", "header": ["井号", "井名"]},
            {"heading": "段信息", "header": ["井号", "段号", "段长"]},
            {"heading": "材料信息", "header": ["材料编号", "名称"]},
        ]
        edges = infer_parent_children(tables)
        self.assertIn(("井信息", "段信息"), edges)

    def test_classify_field_measure_percentage_dimension(self):
        measure = classify_field("顶深（m）", ["1200", "1300"])
        self.assertEqual(measure["role"], "measure")
        self.assertEqual(measure["datatype"], "xsd:decimal")
        self.assertEqual(measure["unit"], "m")
        pct = classify_field("砂比（%）", ["15", "16"])
        self.assertEqual(pct["role"], "percentage")
        self.assertEqual(pct["unit"], "%")
        dim = classify_field("施工工艺", ["加砂压裂", "酸化"])
        self.assertEqual(dim["role"], "dimension")


if __name__ == "__main__":
    unittest.main()
