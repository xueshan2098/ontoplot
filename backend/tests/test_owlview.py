# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from app.owlview import list_owl_files, parse_owl_summary

EX = Namespace("https://example.org/test#")


def _write_owl(path: Path):
    g = Graph()
    g.bind("ex", EX)
    g.add((EX.Person, RDF.type, OWL.Class))
    g.add((EX.Person, RDFS.label, Literal("人", lang="zh")))
    g.add((EX.hasName, RDF.type, OWL.DatatypeProperty))
    g.add((EX.hasName, RDFS.domain, EX.Person))
    g.add((EX.hasName, RDFS.range, XSD.string))
    g.add((EX.knows, RDF.type, OWL.ObjectProperty))
    g.add((EX.knows, RDFS.domain, EX.Person))
    g.add((EX.knows, RDFS.range, EX.Person))
    g.add((EX.alice, RDF.type, EX.Person))
    g.serialize(destination=str(path), format="xml")


class OwlViewTests(unittest.TestCase):
    def test_parse_owl_summary_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ontology.owl"
            _write_owl(p)
            summary = parse_owl_summary(p)
        self.assertEqual(summary["counts"]["classes"], 1)
        self.assertEqual(summary["counts"]["object_properties"], 1)
        self.assertEqual(summary["counts"]["data_properties"], 1)
        self.assertEqual(summary["counts"]["individuals"], 1)
        self.assertEqual(summary["classes"][0]["label"], "人")
        self.assertEqual(summary["individuals"][0]["iri"], str(EX.alice))

    def test_list_owl_files_excludes_shapes_and_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            domain = Path(tmp) / "d"
            domain.mkdir()
            for name in ("drill_ontology.owl", "drill_ontology.ttl", "drill_ontology_inferred.ttl", "drill_shapes.ttl", "drill_rules.ttl"):
                (domain / name).write_text("", encoding="utf-8")
            files = list_owl_files(tmp, "d")
        names = {f["name"] for f in files}
        self.assertIn("drill_ontology.owl", names)
        self.assertIn("drill_ontology_inferred.ttl", names)
        self.assertNotIn("drill_shapes.ttl", names)
        self.assertNotIn("drill_rules.ttl", names)

    def test_parse_owl_summary_rules_and_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ontology.owl"
            g = Graph()
            g.bind("ex", EX)
            g.add((EX.BusinessRule, RDF.type, OWL.Class))
            g.add((EX.BusinessAction, RDF.type, OWL.Class))
            g.add((EX.ruleId, RDF.type, OWL.AnnotationProperty))
            g.add((EX.ruleType, RDF.type, OWL.AnnotationProperty))
            g.add((EX.targetClass, RDF.type, OWL.AnnotationProperty))
            g.add((EX.actionId, RDF.type, OWL.AnnotationProperty))
            g.add((EX.actionType, RDF.type, OWL.AnnotationProperty))
            g.add((EX.triggerRule, RDF.type, OWL.AnnotationProperty))
            g.add((EX.R1, RDF.type, EX.BusinessRule))
            g.add((EX.R1, RDFS.label, Literal("规则一", lang="zh")))
            g.add((EX.R1, EX.ruleId, Literal("R01")))
            g.add((EX.R1, EX.ruleType, Literal("阈值判断")))
            g.add((EX.R1, EX.targetClass, Literal("ex:Person")))
            g.add((EX.A1, RDF.type, EX.BusinessAction))
            g.add((EX.A1, RDFS.label, Literal("动作一", lang="zh")))
            g.add((EX.A1, EX.actionId, Literal("A01")))
            g.add((EX.A1, EX.actionType, Literal("预警")))
            g.add((EX.A1, EX.triggerRule, Literal("R01")))
            g.serialize(destination=str(p), format="xml")
            summary = parse_owl_summary(p)
        self.assertEqual(summary["counts"]["rules"], 1)
        self.assertEqual(summary["counts"]["actions"], 1)
        self.assertEqual(summary["rules"][0]["rid"], "R01")
        self.assertEqual(summary["actions"][0]["aid"], "A01")

    def test_parse_owl_summary_sorts_rules_and_actions_naturally(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ontology.owl"
            g = Graph()
            g.bind("ex", EX)
            g.add((EX.BusinessRule, RDF.type, OWL.Class))
            g.add((EX.BusinessAction, RDF.type, OWL.Class))
            g.add((EX.ruleId, RDF.type, OWL.AnnotationProperty))
            g.add((EX.actionId, RDF.type, OWL.AnnotationProperty))
            for rid in ("R10", "R02", "R11", "R01"):
                iri = URIRef(f"https://example.org/test#{rid}")
                g.add((iri, RDF.type, EX.BusinessRule))
                g.add((iri, EX.ruleId, Literal(rid)))
            for aid in ("A11", "A02", "A01"):
                iri = URIRef(f"https://example.org/test#{aid}")
                g.add((iri, RDF.type, EX.BusinessAction))
                g.add((iri, EX.actionId, Literal(aid)))
            g.serialize(destination=str(p), format="xml")
            summary = parse_owl_summary(p)
        self.assertEqual([r["rid"] for r in summary["rules"]], ["R01", "R02", "R10", "R11"])
        self.assertEqual([a["aid"] for a in summary["actions"]], ["A01", "A02", "A11"])


if __name__ == "__main__":
    unittest.main()
