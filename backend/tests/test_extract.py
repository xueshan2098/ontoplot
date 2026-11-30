# -*- coding: utf-8 -*-
import unittest

from rdflib import RDF, URIRef

from app.docxio import Table
from app.extract import _find_table, extract_entities, merge_records, normalize_extraction
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard
from app.owlbuild import build_ontology

ONT = "https://example.org/ont/t"


def _multi_root_extraction():
    return {
        "entities": [
            {
                "key": "order",
                "class_iri": "t:Order",
                "id_field": "order_id",
                "root": True,
                "prefix": "doc_",
                "id_from": {"filename_patterns": {"order_id": r"订单号(.+?)\.docx$"}},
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
            {
                "key": "customer",
                "class_iri": "t:Customer",
                "id_field": "customer_id",
                "root": True,
                "prefix": "doc_",
                "tables": [{"needles": ["客户"], "skip_rows": 1, "str_columns": {"customer_id": 0, "name": 1}}],
            },
            {
                "key": "contact",
                "class_iri": "t:Contact",
                "id_field": "contact_id",
                "parent": "customer",
                "link_property": "hasContact",
                "prefix": "doc_",
                "tables": [{"needles": ["联系人"], "skip_rows": 1, "str_columns": {"contact_id": 0}}],
            },
        ]
    }


def _multi_root_blocks():
    return [
        Table(rows=[["物料", "数量"], ["A01", "3"], ["A02", "5"]]),
        Table(rows=[["客户", "名称"], ["C1", "甲"]]),
        Table(rows=[["联系人"], ["P1"], ["P2"]]),
    ]


def _deep_extraction():
    return {
        "entities": [
            {
                "key": "order",
                "class_iri": "t:Order",
                "id_field": "order_id",
                "root": True,
                "prefix": "doc_",
                "id_from": {"filename_patterns": {"order_id": r"订单号(.+?)\.docx$"}},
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
            {
                "key": "step",
                "class_iri": "t:Step",
                "id_field": "step_id",
                "parent": "item",
                "link_property": "hasStep",
                "prefix": "doc_",
                "tables": [{"needles": ["工序"], "skip_rows": 1, "str_columns": {"step_id": 0}, "parent_key_column": 1}],
            },
        ]
    }


class MultiRootExtractTests(unittest.TestCase):
    def test_extract_two_roots(self):
        entities = normalize_extraction(_multi_root_extraction())
        recs = extract_entities(_multi_root_blocks(), "订单号O1.docx", entities)
        by_root = {r["_root"]: r for r in recs}
        self.assertEqual(set(by_root), {"order", "customer"})
        self.assertEqual(by_root["order"]["order_id"], "O1")
        self.assertEqual([i["item_no"] for i in by_root["order"]["item"]], ["A01", "A02"])
        self.assertEqual(by_root["customer"]["customer_id"], "C1")
        self.assertEqual([c["contact_id"] for c in by_root["customer"]["contact"]], ["P1", "P2"])

    def test_merge_records_multi_root(self):
        entities = normalize_extraction(_multi_root_extraction())
        records = [
            {"_root": "order", "order_id": "O1", "source": "a.docx", "total": "10"},
            {"_root": "customer", "customer_id": "C1", "source": "a.docx", "name": "甲"},
            {"_root": "order", "order_id": "O1", "source": "b.docx", "total": "20"},
            {"_root": "customer", "customer_id": "C1", "source": "b.docx", "name": "乙"},
        ]
        merged, conflicts = merge_records(records, entities)
        self.assertEqual(len(merged), 2)
        order = next(m for m in merged if m["_root"] == "order")
        customer = next(m for m in merged if m["_root"] == "customer")
        self.assertEqual(order["total"], "20")
        self.assertEqual(customer["name"], "乙")
        self.assertEqual(len(conflicts), 2)

    def test_build_ontology_multi_root(self):
        gold = GoldStandard(
            classes=[
                GoldClass("t:Order", "订单"),
                GoldClass("t:Item", "物料"),
                GoldClass("t:Customer", "客户"),
                GoldClass("t:Contact", "联系人"),
            ],
            attributes=[
                GoldField("order_id", "订单号", "-", "xsd:string", "t:Order"),
                GoldField("item_no", "物料号", "-", "xsd:string", "t:Item"),
                GoldField("qty", "数量", "-", "xsd:decimal", "t:Item"),
                GoldField("customer_id", "客户号", "-", "xsd:string", "t:Customer"),
                GoldField("contact_id", "联系人号", "-", "xsd:string", "t:Contact"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[
                GoldObjectProperty("hasItem", "含物料", "t:Order", "t:Item", "", ""),
                GoldObjectProperty("hasContact", "含联系人", "t:Customer", "t:Contact", "", ""),
            ],
        )
        entities = normalize_extraction(_multi_root_extraction())
        wells = [
            {"_root": "order", "order_id": "O1", "item": [{"item_no": "A01", "qty": 3.0}]},
            {"_root": "customer", "customer_id": "C1", "contact": [{"contact_id": "P1"}]},
        ]
        g = build_ontology(gold, wells, ONT, entities)

        def iri(local):
            return URIRef(ONT + "#" + local)

        self.assertIn((iri("doc_O1"), RDF.type, iri("Order")), g)
        self.assertIn((iri("doc_C1"), RDF.type, iri("Customer")), g)
        self.assertIn((iri("doc_O1"), iri("hasItem"), iri("doc_O1_itemA01")), g)
        self.assertIn((iri("doc_O1_itemA01"), RDF.type, iri("Item")), g)
        self.assertIn((iri("doc_C1"), iri("hasContact"), iri("doc_C1_contactP1")), g)
        self.assertIn((iri("doc_C1_contactP1"), RDF.type, iri("Contact")), g)

    def test_build_ontology_grandchild(self):
        gold = GoldStandard(
            classes=[
                GoldClass("t:Order", "订单"),
                GoldClass("t:Item", "物料"),
                GoldClass("t:Step", "工序"),
            ],
            attributes=[
                GoldField("order_id", "订单号", "-", "xsd:string", "t:Order"),
                GoldField("item_no", "物料号", "-", "xsd:string", "t:Item"),
                GoldField("qty", "数量", "-", "xsd:decimal", "t:Item"),
                GoldField("step_id", "工序号", "-", "xsd:string", "t:Step"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[
                GoldObjectProperty("hasItem", "含物料", "t:Order", "t:Item", "", ""),
                GoldObjectProperty("hasStep", "含工序", "t:Item", "t:Step", "", ""),
            ],
        )
        entities = normalize_extraction(_deep_extraction())
        wells = [
            {
                "_root": "order",
                "order_id": "O1",
                "item": [{"item_no": "A01", "qty": 3.0, "step": [{"step_id": "S1"}]}],
            }
        ]
        g = build_ontology(gold, wells, ONT, entities)

        def iri(local):
            return URIRef(ONT + "#" + local)

        self.assertIn((iri("doc_O1_itemA01"), iri("hasStep"), iri("doc_O1_itemA01_stepS1")), g)
        self.assertIn((iri("doc_O1_itemA01_stepS1"), RDF.type, iri("Step")), g)

    def _grandchild_schema(self):
        return (
            GoldStandard(
                classes=[
                    GoldClass("t:Order", "订单"),
                    GoldClass("t:Item", "物料"),
                    GoldClass("t:Step", "工序"),
                ],
                attributes=[
                    GoldField("order_id", "订单号", "-", "xsd:string", "t:Order"),
                    GoldField("item_no", "物料号", "-", "xsd:string", "t:Item"),
                    GoldField("qty", "数量", "-", "xsd:decimal", "t:Item"),
                    GoldField("step_id", "工序号", "-", "xsd:string", "t:Step"),
                ],
                relations=[],
                rules=[],
                actions=[],
                object_properties=[
                    GoldObjectProperty("hasItem", "含物料", "t:Order", "t:Item", "", ""),
                    GoldObjectProperty("hasStep", "含工序", "t:Item", "t:Step", "", ""),
                ],
            ),
            normalize_extraction(_deep_extraction()),
            [{"_root": "order", "order_id": "O1", "item": [{"item_no": "A01", "qty": 3.0, "step": [{"step_id": "S1"}]}]}],
        )

    def test_report_covers_grandchild(self):
        from app.report import build_report

        gold, entities, wells = self._grandchild_schema()
        rep = build_report(gold, wells, entities)
        self.assertEqual(rep["coverage"]["step_id"]["populated"], 1)
        self.assertEqual(rep["coverage"]["step_id"]["total"], 1)

    def test_evaluate_counts_grandchild(self):
        from app.evaluate import evaluate

        gold, entities, wells = self._grandchild_schema()
        g = build_ontology(gold, wells, ONT, entities)
        res = evaluate(gold, wells, g, ONT, None, 1, entities)
        self.assertEqual(res["yield"]["entities"]["item"], 1)
        self.assertEqual(res["yield"]["entities"]["step"], 1)

    def test_find_table_skips_title_row(self):
        blocks = [Table(rows=[["标题", "标题"], ["井号", "压力"], ["A1", "30"]])]
        self.assertIsNotNone(_find_table(blocks, ["井号"]))

    def test_extract_grandchild_and_foreign_key_split(self):
        entities = normalize_extraction(_deep_extraction())
        blocks = [
            Table(rows=[["物料", "数量"], ["A01", "3"], ["A02", "5"]]),
            Table(rows=[["工序", "物料号"], ["S1", "A01"], ["S2", "A02"]]),
        ]
        recs = extract_entities(blocks, "订单号O1.docx", entities)
        self.assertEqual(len(recs), 1)
        order = recs[0]
        by_item = {i["item_no"]: i for i in order["item"]}
        self.assertEqual(set(by_item), {"A01", "A02"})
        self.assertEqual([s["step_id"] for s in by_item["A01"]["step"]], ["S1"])
        self.assertEqual([s["step_id"] for s in by_item["A02"]["step"]], ["S2"])

    def test_extract_foreign_key_split_multi_parent(self):
        entities = normalize_extraction(
            {
                "entities": [
                    {
                        "key": "customer",
                        "class_iri": "t:Customer",
                        "id_field": "customer_id",
                        "root": True,
                        "prefix": "doc_",
                        "tables": [{"needles": ["客户"], "skip_rows": 1, "str_columns": {"customer_id": 0, "name": 1}}],
                    },
                    {
                        "key": "contact",
                        "class_iri": "t:Contact",
                        "id_field": "contact_id",
                        "parent": "customer",
                        "link_property": "hasContact",
                        "prefix": "doc_",
                        "tables": [{"needles": ["联系人"], "skip_rows": 1, "str_columns": {"contact_id": 0}, "parent_key_column": 1}],
                    },
                ]
            }
        )
        blocks = [
            Table(rows=[["客户", "名称"], ["C1", "甲"], ["C2", "乙"]]),
            Table(rows=[["联系人", "客户号"], ["P1", "C1"], ["P2", "C2"]]),
        ]
        recs = extract_entities(blocks, "f.docx", entities)
        by_customer = {r["customer_id"]: r for r in recs}
        self.assertEqual(set(by_customer), {"C1", "C2"})
        self.assertEqual([c["contact_id"] for c in by_customer["C1"]["contact"]], ["P1"])
        self.assertEqual([c["contact_id"] for c in by_customer["C2"]["contact"]], ["P2"])


if __name__ == "__main__":
    unittest.main()
