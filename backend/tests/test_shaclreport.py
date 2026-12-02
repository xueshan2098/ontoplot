# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, XSD
from pyshacl import validate

from app import pipeline
from app.gold import GoldClass, GoldField, GoldStandard
from app.shaclbuild import build_shacl
from app.shaclreport import parse_shacl_report

ONT = "https://example.org/ont/t"


def _violating_graph():
    frac = Namespace(ONT + "#")
    g = Graph()
    well = URIRef(frac["well_1"])
    g.add((well, RDF.type, URIRef(frac["Well"])))
    g.add((well, URIRef(frac["depth"]), Literal("100.0", datatype=XSD.decimal)))
    g.add((well, URIRef(frac["depth"]), Literal("200.0", datatype=XSD.decimal)))
    return g


def _shapes():
    gold = GoldStandard(
        classes=[GoldClass("t:Well", "井")],
        attributes=[GoldField("depth", "深度", "m", "xsd:decimal", "t:Well", is_key=True)],
        relations=[],
        rules=[],
        actions=[],
    )
    return build_shacl(gold, ONT)


def _conforming_graph():
    frac = Namespace(ONT + "#")
    g = Graph()
    well = URIRef(frac["well_1"])
    g.add((well, RDF.type, URIRef(frac["Well"])))
    g.add((well, URIRef(frac["depth"]), Literal("100.0", datatype=XSD.decimal)))
    return g


def _two_violations_graph():
    frac = Namespace(ONT + "#")
    g = Graph()
    for name, values in (("well_1", ("100.0", "200.0")), ("well_2", ("300.0", "400.0"))):
        well = URIRef(frac[name])
        g.add((well, RDF.type, URIRef(frac["Well"])))
        for value in values:
            g.add((well, URIRef(frac["depth"]), Literal(value, datatype=XSD.decimal)))
    return g


class ShaclReportTests(unittest.TestCase):
    def test_parse_shacl_report_returns_violation_details(self):
        conforms, results_graph, _ = validate(_violating_graph(), shacl_graph=_shapes(), inference="none")
        self.assertFalse(conforms)
        violations = parse_shacl_report(results_graph)
        self.assertEqual(len(violations), 1)
        v = violations[0]
        self.assertIn("well_1", v["focus_node"])
        self.assertIn("depth", v["path"])
        self.assertIn("重复赋值", v["constraint_label"])

    def test_parse_shacl_report_empty_when_conforms(self):
        conforms, results_graph, _ = validate(_conforming_graph(), shacl_graph=_shapes(), inference="none")
        self.assertTrue(conforms)
        self.assertEqual(parse_shacl_report(results_graph), [])

    def test_parse_shacl_report_parses_all_results(self):
        conforms, results_graph, _ = validate(_two_violations_graph(), shacl_graph=_shapes(), inference="none")
        self.assertFalse(conforms)
        violations = parse_shacl_report(results_graph)
        self.assertEqual(len(violations), 2)
        self.assertTrue(all("重复赋值" in v["constraint_label"] for v in violations))

    def test_validate_shacl_returns_structured_result(self):
        result = pipeline.validate_shacl(_violating_graph(), _shapes())
        self.assertIs(result["conforms"], False)
        self.assertTrue(len(result["violations"]) >= 1)
        self.assertIsInstance(result["results_text"], str)
