import unittest

from rdflib import Graph, Namespace
from rdflib.namespace import OWL, RDF

from app.evaluate import evaluate
from app.gold import GoldClass, GoldField, GoldStandard

IRI = "https://example.org/ont/test"
FRAC = Namespace(IRI + "#")


def _graph() -> Graph:
    g = Graph()
    g.bind("frac", FRAC)
    g.add((FRAC.WellInfo, RDF.type, OWL.Class))
    g.add((FRAC.well_id, RDF.type, OWL.DatatypeProperty))
    return g


class EvaluateTests(unittest.TestCase):
    def test_evaluate_returns_f1_and_alignment(self):
        gold = GoldStandard(
            classes=[GoldClass("frac:WellInfo", "井基本信息")],
            attributes=[GoldField("well_id", "井号", "-", "xsd:string", "frac:WellInfo")],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[],
        )
        result = evaluate(
            gold,
            [{"id": "井A", "well_id": "井A"}],
            _graph(),
            IRI,
            shacl_conforms=True,
            doc_count=1,
        )
        self.assertIn("schema_f1", result)
        self.assertIn("coverage_f1", result)
        self.assertIn("field_alignment", result)
        self.assertIn("formula", result)
        self.assertGreaterEqual(result["schema_f1"], 0)
        self.assertLessEqual(result["schema_f1"], 1)
        self.assertGreaterEqual(result["coverage_f1"], 0)
        self.assertLessEqual(result["coverage_f1"], 1)
        self.assertEqual(result["field_alignment"][0]["code"], "well_id")
        self.assertTrue(result["field_alignment"][0]["in_ontology"])
        self.assertTrue(result["field_alignment"][0]["populated"])

    def test_evaluate_field_reasons_and_uncovered_list(self):
        gold = GoldStandard(
            classes=[GoldClass("frac:WellInfo", "井基本信息")],
            attributes=[
                GoldField("well_id", "井号", "-", "xsd:string", "frac:WellInfo"),
                GoldField("top_depth", "顶深", "m", "xsd:decimal", "frac:WellInfo"),
                GoldField("bottom_depth", "底深", "m", "xsd:decimal", "frac:WellInfo"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[],
        )
        g = _graph()
        g.add((FRAC.top_depth, RDF.type, OWL.DatatypeProperty))
        result = evaluate(
            gold,
            [{"id": "A", "well_id": "A"}],
            g,
            IRI,
            shacl_conforms=True,
            doc_count=1,
        )
        fa = {f["code"]: f for f in result["field_alignment"]}
        self.assertEqual(fa["well_id"]["status"], "covered")
        self.assertEqual(fa["top_depth"]["status"], "defined_unpopulated")
        self.assertEqual(fa["bottom_depth"]["status"], "missing_in_ontology")
        uncovered = {u["code"] for u in result["uncovered_fields"]}
        self.assertIn("top_depth", uncovered)
        self.assertIn("bottom_depth", uncovered)
        self.assertNotIn("well_id", uncovered)
        for u in result["uncovered_fields"]:
            self.assertIn("reason", u)
            self.assertIn("suggestion", u)

    def test_evaluate_weights_configurable(self):
        gold = GoldStandard(
            classes=[GoldClass("frac:WellInfo", "井基本信息")],
            attributes=[
                GoldField("well_id", "井号", "-", "xsd:string", "frac:WellInfo"),
                GoldField("top_depth", "顶深", "m", "xsd:decimal", "frac:WellInfo"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[],
        )
        g = _graph()
        g.add((FRAC.top_depth, RDF.type, OWL.DatatypeProperty))
        result = evaluate(
            gold,
            [{"id": "A", "well_id": "A"}],
            g,
            IRI,
            shacl_conforms=True,
            doc_count=1,
            weights={"schema": 0.2, "coverage": 0.3, "shacl": 0.5},
        )
        expected = 0.2 * result["schema_f1"] + 0.3 * result["coverage_f1"] + 0.5 * 1.0
        self.assertAlmostEqual(result["overall"], expected, places=4)
        self.assertIn("0.2", result["formula"])
        self.assertIn("0.5", result["formula"])


if __name__ == "__main__":
    unittest.main()
