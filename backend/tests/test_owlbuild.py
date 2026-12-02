# -*- coding: utf-8 -*-
import unittest
from decimal import Decimal

from rdflib import RDF, URIRef
from pyshacl import validate

from app.extract import normalize_extraction
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard
from app.owlbuild import build_ontology
from app.shaclbuild import build_shacl

ONT = "https://example.org/ont/t"


def _schema():
    gold = GoldStandard(
        classes=[
            GoldClass("t:Well", "井"),
            GoldClass("t:Segment", "段"),
        ],
        attributes=[
            GoldField("well_id", "井号", "-", "xsd:string", "t:Well"),
            GoldField("depth", "深度", "m", "xsd:decimal", "t:Well"),
            GoldField("stage_no", "段号", "-", "xsd:integer", "t:Segment", is_key=True),
            GoldField("net_fluid", "净液量", "m3", "xsd:decimal", "t:Segment"),
        ],
        relations=[],
        rules=[],
        actions=[],
        object_properties=[
            GoldObjectProperty("hasSegment", "分段", "t:Well", "t:Segment", "", ""),
        ],
    )
    entities = normalize_extraction(
        {
            "entities": [
                {
                    "key": "well",
                    "class_iri": "t:Well",
                    "id_field": "well_id",
                    "root": True,
                    "prefix": "doc_",
                },
                {
                    "key": "seg",
                    "class_iri": "t:Segment",
                    "id_field": "stage_no",
                    "parent": "well",
                    "link_property": "hasSegment",
                    "prefix": "doc_",
                },
            ]
        }
    )
    return gold, entities


def _iri(local):
    return URIRef(ONT + "#" + local)


class OwlBuildDefensiveTests(unittest.TestCase):
    def test_drops_invalid_numeric_literal(self):
        gold, entities = _schema()
        wells = [{"_root": "well", "well_id": "W1", "depth": "非数字"}]
        g = build_ontology(gold, wells, ONT, entities)
        self.assertEqual(list(g.objects(_iri("doc_W1"), _iri("depth"))), [])

    def test_skips_root_record_without_id(self):
        gold, entities = _schema()
        wells = [{"_root": "well", "well_id": "", "depth": 100.0}]
        g = build_ontology(gold, wells, ONT, entities)
        self.assertEqual(list(g.subjects(RDF.type, _iri("Well"))), [])

    def test_skips_child_record_without_id(self):
        gold, entities = _schema()
        wells = [
            {
                "_root": "well",
                "well_id": "W1",
                "seg": [{"stage_no": None, "net_fluid": 5.0}],
            }
        ]
        g = build_ontology(gold, wells, ONT, entities)
        self.assertEqual(list(g.subjects(RDF.type, _iri("Segment"))), [])

    def test_skips_child_record_with_non_numeric_id(self):
        gold, entities = _schema()
        wells = [
            {
                "_root": "well",
                "well_id": "W1",
                "seg": [{"stage_no": "整段长文本", "net_fluid": 5.0}],
            }
        ]
        g = build_ontology(gold, wells, ONT, entities)
        self.assertEqual(list(g.subjects(RDF.type, _iri("Segment"))), [])

    def test_dedupes_duplicate_property_values(self):
        gold, entities = _schema()
        wells = [
            {
                "_root": "well",
                "well_id": "W1",
                "seg": [
                    {"stage_no": 2, "net_fluid": 3.0},
                    {"stage_no": 2, "net_fluid": 5.0},
                ],
            }
        ]
        g = build_ontology(gold, wells, ONT, entities)
        seg = _iri("doc_W1_seg2")
        self.assertIn((seg, RDF.type, _iri("Segment")), g)
        self.assertEqual(len(list(g.objects(seg, _iri("net_fluid")))), 1)

    def test_decimal_literal_is_typed_decimal_and_passes_shacl(self):
        gold, entities = _schema()
        wells = [{"_root": "well", "well_id": "W1", "depth": 100.0}]
        g = build_ontology(gold, wells, ONT, entities)
        lit = next(g.objects(_iri("doc_W1"), _iri("depth")))
        self.assertIsInstance(lit.toPython(), Decimal)
        shapes = build_shacl(gold, ONT)
        conforms, _, _ = validate(g, shacl_graph=shapes, inference="none")
        self.assertTrue(conforms)


if __name__ == "__main__":
    unittest.main()
