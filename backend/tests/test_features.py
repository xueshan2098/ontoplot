# -*- coding: utf-8 -*-
"""针对三项增量功能的回归测试：属性语义/值域、来源/置信度、LLM 候选审核通道。"""

import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app import llm  # noqa: E402
from app.domain import DomainPackage, load_package  # noqa: E402
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard  # noqa: E402
from app.report import build_report  # noqa: E402
from app.shaclbuild import build_shacl  # noqa: E402

ONT = "https://example.org/ont/t"


def _schema():
    classes = [
        GoldClass("t:WellInfo", "井基本信息"),
        GoldClass("t:SegmentInfo", "段信息"),
    ]
    fields = [
        GoldField("well_id", "井号", "-", "xsd:string", "t:WellInfo", is_key=True),
        GoldField(
            "top_depth",
            "顶深",
            "m",
            "xsd:decimal",
            "t:SegmentInfo",
            definition="压裂段顶深，单位米",
            value_min=0.0,
            value_max=10000.0,
            source="金标本体",
            confidence=0.9,
            review_status="approved",
        ),
    ]
    return GoldStandard(classes, fields, [], [], [], [])


class TestDomainPackageSemantics(unittest.TestCase):
    def test_field_semantic_and_provenance_roundtrip(self):
        pkg = DomainPackage("t", "测试", ONT, "t", _schema(), {})
        d = pkg.to_dict()
        f = next(x for x in d["schema"]["attributes"] if x["code"] == "top_depth")
        self.assertEqual(f["definition"], "压裂段顶深，单位米")
        self.assertEqual(f["value_min"], 0.0)
        self.assertEqual(f["value_max"], 10000.0)
        self.assertEqual(f["source"], "金标本体")
        self.assertEqual(f["confidence"], 0.9)
        self.assertEqual(f["review_status"], "approved")

        pkg2 = DomainPackage.from_dict(d)
        f2 = pkg2.schema.field_map()["top_depth"]
        self.assertEqual(f2.value_min, 0.0)
        self.assertEqual(f2.value_max, 10000.0)
        self.assertEqual(f2.definition, "压裂段顶深，单位米")
        self.assertEqual(f2.review_status, "approved")

    def test_legacy_package_without_new_fields_still_loads(self):
        legacy = {
            "id": "t",
            "name": "t",
            "ontology_iri": ONT,
            "prefix": "t",
            "schema": {
                "classes": [{"iri": "t:WellInfo", "zh": "井"}],
                "attributes": [
                    {
                        "code": "well_id",
                        "name": "井号",
                        "unit": "-",
                        "datatype": "xsd:string",
                        "class_iri": "t:WellInfo",
                        "is_key": True,
                    }
                ],
                "relations": [],
                "rules": [],
                "actions": [],
                "object_properties": [],
            },
            "extraction": {},
        }
        pkg = DomainPackage.from_dict(legacy)
        f = pkg.schema.field_map()["well_id"]
        self.assertEqual(f.review_status, "approved")
        self.assertIsNone(f.value_min)
        self.assertEqual(f.confidence, 1.0)

    def test_extra_unknown_keys_are_ignored(self):
        d = {
            "id": "t",
            "name": "t",
            "ontology_iri": ONT,
            "prefix": "t",
            "schema": {
                "classes": [{"iri": "t:C", "zh": "c", "_checked": True}],
                "attributes": [
                    {
                        "code": "f",
                        "name": "f",
                        "unit": "-",
                        "datatype": "xsd:string",
                        "class_iri": "t:C",
                        "_checked": True,
                    }
                ],
                "relations": [],
                "rules": [],
                "actions": [],
                "object_properties": [],
            },
            "extraction": {},
        }
        pkg = DomainPackage.from_dict(d)
        self.assertEqual(pkg.schema.classes[0].iri, "t:C")
        self.assertEqual(pkg.schema.attributes[0].code, "f")


class TestShaclValueRange(unittest.TestCase):
    def test_value_range_and_description_in_shacl(self):
        g = build_shacl(_schema(), ONT)
        ttl = g.serialize(format="turtle")
        if isinstance(ttl, bytes):
            ttl = ttl.decode("utf-8")
        self.assertIn("minInclusive", ttl)
        self.assertIn("maxInclusive", ttl)
        self.assertIn("压裂段顶深，单位米", ttl)


class TestReportProvenance(unittest.TestCase):
    def test_provenance_summary_and_range_violations(self):
        gold = _schema()
        wells = [{"well_id": "W1", "segments": [{"stage_no": 1, "top_depth": 99999.0}]}]
        model = {"root_class": "t:WellInfo", "child_class": "t:SegmentInfo"}
        rep = build_report(gold, wells, model)
        self.assertIn("provenance", rep)
        self.assertIn("value_range_violations", rep)
        codes = [v["code"] for v in rep["value_range_violations"]]
        self.assertIn("top_depth", codes)
        self.assertEqual(rep["provenance"]["fields"]["pending"], 0)
        self.assertEqual(rep["provenance"]["fields"]["with_source"], 1)


class TestLlmCandidates(unittest.TestCase):
    def _connected_components(self, pkg):
        classes = pkg.schema.classes
        idx = {c.iri for c in classes}
        adj = {c.iri: set() for c in classes}
        for op in pkg.schema.object_properties:
            if op.domain in idx and op.range in idx:
                adj[op.domain].add(op.range)
                adj[op.range].add(op.domain)
        seen = set()
        components = []
        for iri in adj:
            if iri in seen:
                continue
            stack = [iri]
            seen.add(iri)
            size = 0
            while stack:
                x = stack.pop()
                size += 1
                for y in adj[x]:
                    if y not in seen:
                        seen.add(y)
                        stack.append(y)
            components.append(size)
        return components

    def test_link_orphan_classes(self):
        classes = [
            GoldClass("t:Wellbore", "井筒"),
            GoldClass("t:Centralizer", "扶正器"),
            GoldClass("t:Pump", "抽油泵"),
        ]
        fields = [GoldField("pump_id", "泵编号", "-", "xsd:string", "t:Pump", is_key=True)]
        ops = [GoldObjectProperty("contains", "包含", "t:Wellbore", "t:Pump", "", "")]
        pkg = DomainPackage("t", "t", ONT, "t", GoldStandard(classes, fields, [], [], [], ops), {})
        llm._link_orphan_classes(pkg)
        ranges = {op.range for op in pkg.schema.object_properties}
        self.assertIn("t:Centralizer", ranges)
        self.assertEqual(pkg.schema.object_properties[1].domain, "t:Wellbore")

    def test_link_orphan_classes_bridges_disconnected_islands(self):
        classes = [
            GoldClass("t:Root", "根"),
            GoldClass("t:A", "甲"),
            GoldClass("t:B", "乙"),
            GoldClass("t:C", "丙"),
        ]
        fields = []
        ops = [GoldObjectProperty("ab", "甲乙", "t:A", "t:B", "", "")]
        pkg = DomainPackage("t", "t", ONT, "t", GoldStandard(classes, fields, [], [], [], ops), {})
        llm._link_orphan_classes(pkg)
        components = self._connected_components(pkg)
        self.assertEqual(components, [4])
        bridges = [op for op in pkg.schema.object_properties if (op.meaning or "").startswith("自动推断")]
        self.assertEqual(len(bridges), 2)
        self.assertTrue(all(op.domain == "t:Root" and op.range != "t:Root" for op in bridges))

    def test_link_orphan_classes_marks_source(self):
        classes = [GoldClass("t:Root", "根"), GoldClass("t:A", "甲"), GoldClass("t:B", "乙")]
        pkg = DomainPackage("t", "t", ONT, "t", GoldStandard(classes, [], [], [], [], []), {})
        llm._link_orphan_classes(pkg)
        bridges = [op for op in pkg.schema.object_properties if (op.meaning or "").startswith("自动推断")]
        self.assertTrue(bridges)
        self.assertTrue(all(op.source == "自动推断" for op in bridges))

        pkg2 = DomainPackage.from_dict(pkg.to_dict())
        bridges2 = [op for op in pkg2.schema.object_properties if (op.meaning or "").startswith("自动推断")]
        self.assertTrue(all(op.source == "自动推断" for op in bridges2))

    def test_llm_to_package_auto_adds_missing_class(self):
        data = {
            "name": "t",
            "classes": [{"iri": "t:Wellbore", "zh": "井筒", "confidence": 0.8, "source": "doc"}],
            "data_properties": [
                {
                    "code": "pump_diameter",
                    "name": "泵径",
                    "unit": "mm",
                    "datatype": "xsd:decimal",
                    "class_iri": "t:SuckerRodPump",
                    "is_key": False,
                    "confidence": 0.9,
                    "source": "doc",
                }
            ],
            "object_properties": [],
            "relations": [],
            "rules": [],
            "actions": [],
        }
        pkg = llm._llm_to_package(data, "t", "t", ONT)
        self.assertIn("t:SuckerRodPump", {c.iri for c in pkg.schema.classes})

    def test_llm_to_package_builds_pending_candidates(self):
        data = {
            "name": "测试",
            "classes": [
                {
                    "iri": "t:WellInfo",
                    "zh": "井基本信息",
                    "definition": "井",
                    "confidence": 0.8,
                    "source": "doc1",
                }
            ],
            "data_properties": [
                {
                    "code": "top_depth",
                    "name": "顶深",
                    "unit": "m",
                    "datatype": "xsd:decimal",
                    "class_iri": "t:WellInfo",
                    "is_key": False,
                    "definition": "段顶深",
                    "value_min": 0,
                    "value_max": 10000,
                    "confidence": 0.9,
                    "source": "doc1",
                }
            ],
            "object_properties": [],
            "relations": [],
            "rules": [],
            "actions": [],
        }
        pkg = llm._llm_to_package(data, "t", "测试", ONT)
        c = pkg.schema.classes[0]
        self.assertEqual(c.review_status, "pending")
        self.assertEqual(c.confidence, 0.8)
        self.assertEqual(c.source, "doc1")
        f = pkg.schema.field_map()["top_depth"]
        self.assertEqual(f.review_status, "pending")
        self.assertEqual(f.value_min, 0)
        self.assertEqual(f.value_max, 10000)
        self.assertEqual(f.confidence, 0.9)
        self.assertEqual(f.source, "doc1")

    def test_llm_to_package_dedupes_rule_names(self):
        data = {
            "name": "t",
            "classes": [
                {"iri": "t:WellInfo", "zh": "井基础信息", "confidence": 0.8, "source": "doc"},
                {"iri": "t:RuleCheckDetail", "zh": "规则校验明细", "confidence": 0.8, "source": "doc"},
            ],
            "data_properties": [],
            "object_properties": [],
            "relations": [],
            "rules": [
                {
                    "rid": "R1",
                    "name": "井号唯一",
                    "rule_type": "组合判断",
                    "logic": "井号不得重复",
                    "output": "通过/问题",
                    "target_class": "t:WellInfo",
                    "inputs": [],
                },
                {
                    "rid": "R2",
                    "name": "井号唯一",
                    "rule_type": "组合判断",
                    "logic": "井号不得重复",
                    "output": "问题数、判定",
                    "target_class": "t:RuleCheckDetail",
                    "inputs": [],
                },
            ],
            "actions": [],
        }
        pkg = llm._llm_to_package(data, "t", "t", ONT)
        names = [r.name for r in pkg.schema.rules]
        self.assertEqual(len(names), 2)
        self.assertEqual(len(set(names)), 2)
        self.assertIn("井号唯一（校验明细）", names)

    def test_approve_candidates_stamps_approved_and_saves(self):
        pkg = DomainPackage("t2", "测试2", ONT, "t2", _schema(), {})
        for c in pkg.schema.classes:
            c.review_status = "pending"
        for f in pkg.schema.attributes:
            f.review_status = "pending"
        with tempfile.TemporaryDirectory() as tmp:
            pd = Path(tmp) / "packages"
            cd = Path(tmp) / "candidates"
            pd.mkdir(parents=True)
            cd.mkdir(parents=True)
            (cd / "t2.json").write_text("{}", encoding="utf-8")
            path = llm.approve_candidates("t2", pkg.to_dict(), packages_dir=pd, candidates_dir=cd)
            pkg2 = load_package(path)
            self.assertTrue(all(c.review_status == "approved" for c in pkg2.schema.classes))
            self.assertTrue(all(f.review_status == "approved" for f in pkg2.schema.attributes))
            self.assertFalse((cd / "t2.json").exists())


class TestCalibration(unittest.TestCase):
    def test_calibrate_extraction_returns_diagnostics(self):
        from app.calibrate import calibrate_extraction

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.txt").write_text("泵径：44\n冲程：5\n", encoding="utf-8")
            classes = [
                GoldClass("t:Wellbore", "井筒"),
                GoldClass("t:SuckerRodPump", "抽油泵"),
            ]
            fields = [
                GoldField("pump_diameter", "泵径", "mm", "xsd:decimal", "t:SuckerRodPump"),
                GoldField("stroke_length", "冲程", "m", "xsd:decimal", "t:SuckerRodPump"),
            ]
            pkg = DomainPackage("t", "t", ONT, "t", GoldStandard(classes, fields, [], [], [], []), {})
            extraction, diag = calibrate_extraction(pkg, tmp)
            self.assertEqual(diag["documents"], 1)
            self.assertIn("pump_diameter", diag["prose_fields"])
            self.assertEqual(extraction["model"]["root_class"], "t:SuckerRodPump")
            self.assertGreaterEqual(len(extraction["well"]["meta_fields"]), 1)


class TestGenericExtraction(unittest.TestCase):
    def test_normalize_and_extract_multi_entities(self):
        from app.docxio import Table
        from app.extract import extract_entities, normalize_extraction

        extraction = {
            "entities": [
                {
                    "key": "order",
                    "class_iri": "t:Order",
                    "id_field": "order_id",
                    "root": True,
                    "prefix": "doc_",
                    "id_from": {"filename_patterns": {"order_id": r"订单号[：:]\s*(.+?)\.docx$"}},
                    "fields": {},
                },
                {
                    "key": "item",
                    "class_iri": "t:Item",
                    "id_field": "item_no",
                    "parent": "order",
                    "link_property": "hasItem",
                    "prefix": "doc_",
                    "tables": [{"needles": ["物料"], "skip_rows": 1, "num_columns": {"qty": 1}, "str_columns": {"sku": 0}}],
                },
            ]
        }
        entities = normalize_extraction(extraction)
        self.assertEqual(len(entities), 2)
        blocks = [Table(rows=[["物料", "数量"], ["A01", "3"]])]
        recs = extract_entities(blocks, "订单号：O1.docx", entities)
        self.assertEqual(recs[0]["order_id"], "O1")
        self.assertEqual(recs[0]["item"][0]["item_no"], "A01")
        self.assertEqual(recs[0]["item"][0]["qty"], 3.0)


if __name__ == "__main__":
    unittest.main()
