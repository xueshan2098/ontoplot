import unittest

from rdflib import Graph, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF

from app.gold import (
    GoldClass,
    GoldObjectProperty,
    GoldRule,
    GoldStandard,
)
from app.swrlbuild import build_swrl, count_swrl_rules

SWRL = Namespace("http://www.w3.org/2003/11/swrl#")
IRI = "https://example.org/ont/test"
FRAC = Namespace(IRI + "#")


def _standard(rules, object_properties):
    return GoldStandard(
        classes=[
            GoldClass("frac:ComprehensiveEvaluation", "综合评价"),
            GoldClass("frac:GeologicalConstraint", "地质约束"),
        ],
        attributes=[],
        relations=[],
        rules=rules,
        actions=[],
        object_properties=object_properties,
    )


class SwrlBuildTests(unittest.TestCase):
    def test_builds_imp_for_connected_rule(self):
        gold = _standard(
            [
                GoldRule(
                    rid="R01",
                    name="储层品质分级",
                    rule_type="组合判断",
                    logic="结合孔隙度、渗透率分级",
                    output="储层品质等级",
                    target_class="frac:ComprehensiveEvaluation",
                    inputs=["frac:GeologicalConstraint"],
                )
            ],
            [
                GoldObjectProperty(
                    code="eval_depends_on_geo",
                    label="依赖地质约束",
                    domain="frac:ComprehensiveEvaluation",
                    range="frac:GeologicalConstraint",
                    inverse_of="",
                    meaning="",
                )
            ],
        )
        g = build_swrl(gold, ontology_iri=IRI)
        self.assertEqual(count_swrl_rules(g), 1)

        imp = next(g.subjects(RDF.type, SWRL.Imp))
        body = next(g.objects(imp, SWRL.body))
        head = next(g.objects(imp, SWRL.head))
        body_atoms = list(Collection(g, body))
        head_atoms = list(Collection(g, head))
        self.assertTrue(body_atoms)
        self.assertTrue(head_atoms)

        predicates = {str(g.value(a, SWRL.classPredicate)) for a in body_atoms}
        self.assertIn(str(FRAC.GeologicalConstraint), predicates)

    def test_skips_rule_without_connection(self):
        gold = _standard(
            [
                GoldRule(
                    rid="R09",
                    name="无连接规则",
                    rule_type="组合判断",
                    logic="无对应对象属性",
                    output="某结论",
                    target_class="frac:ComprehensiveEvaluation",
                    inputs=["frac:GeologicalConstraint"],
                )
            ],
            [],
        )
        g = build_swrl(gold, ontology_iri=IRI)
        self.assertEqual(count_swrl_rules(g), 0)

    def test_unknown_input_class_ignored(self):
        gold = _standard(
            [
                GoldRule(
                    rid="R10",
                    name="含未知输入",
                    rule_type="组合判断",
                    logic="部分输入类不存在",
                    output="某结论",
                    target_class="frac:ComprehensiveEvaluation",
                    inputs=["frac:GeologicalConstraint", "frac:Missing"],
                )
            ],
            [
                GoldObjectProperty(
                    code="eval_depends_on_geo",
                    label="依赖地质约束",
                    domain="frac:ComprehensiveEvaluation",
                    range="frac:GeologicalConstraint",
                    inverse_of="",
                    meaning="",
                )
            ],
        )
        g = build_swrl(gold, ontology_iri=IRI)
        self.assertEqual(count_swrl_rules(g), 1)
        class_predicates = set()
        for imp in g.subjects(RDF.type, SWRL.Imp):
            body = next(g.objects(imp, SWRL.body))
            for atom in Collection(g, body):
                p = g.value(atom, SWRL.classPredicate)
                if p is not None:
                    class_predicates.add(str(p))
        self.assertNotIn(str(FRAC.Missing), class_predicates)

    def test_serialize_roundtrip(self):
        gold = _standard(
            [
                GoldRule(
                    rid="R01",
                    name="储层品质分级",
                    rule_type="组合判断",
                    logic="结合孔隙度、渗透率分级",
                    output="储层品质等级",
                    target_class="frac:ComprehensiveEvaluation",
                    inputs=["frac:GeologicalConstraint"],
                )
            ],
            [
                GoldObjectProperty(
                    code="eval_depends_on_geo",
                    label="依赖地质约束",
                    domain="frac:ComprehensiveEvaluation",
                    range="frac:GeologicalConstraint",
                    inverse_of="",
                    meaning="",
                )
            ],
        )
        g = build_swrl(gold, ontology_iri=IRI)
        turtle = g.serialize(format="turtle")
        reparsed = Graph()
        reparsed.parse(data=turtle, format="turtle")
        self.assertEqual(count_swrl_rules(reparsed), 1)


if __name__ == "__main__":
    unittest.main()
