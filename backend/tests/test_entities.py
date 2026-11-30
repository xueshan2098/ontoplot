import unittest

from app.domain import DomainPackage, add_entity, delete_entity, edit_entity
from app.gold import (
    GoldClass,
    GoldField,
    GoldRule,
    GoldStandard,
)


def _package() -> DomainPackage:
    schema = GoldStandard(
        classes=[GoldClass("frac:WellInfo", "井基本信息"), GoldClass("frac:SegmentInfo", "段信息")],
        attributes=[
            GoldField("well_id", "井号", "-", "xsd:string", "frac:WellInfo"),
            GoldField("stage_no", "段号", "-", "xsd:integer", "frac:SegmentInfo"),
        ],
        relations=[],
        rules=[GoldRule("R01", "储层品质分级", "组合判断", "结合孔隙度分级", "储层品质等级", "frac:ComprehensiveEvaluation", [])],
        actions=[],
        object_properties=[],
    )
    return DomainPackage(
        id="test",
        name="测试领域",
        ontology_iri="https://example.org/ont/test",
        prefix="frac",
        schema=schema,
    )


class EntityEditTests(unittest.TestCase):
    def test_edit_entity_updates_field(self):
        pkg = _package()
        edit_entity(pkg, "attributes", "well_id", {"name": "井标识"})
        self.assertEqual(pkg.schema.field_map()["well_id"].name, "井标识")

    def test_add_entity_appends_class(self):
        pkg = _package()
        add_entity(pkg, "classes", {"iri": "frac:Pressure", "zh": "泵压"})
        iris = [c.iri for c in pkg.schema.classes]
        self.assertIn("frac:Pressure", iris)

    def test_delete_entity_removes_rule(self):
        pkg = _package()
        _, conflicts = delete_entity(pkg, "rules", "R01")
        self.assertEqual(conflicts, [])
        self.assertEqual(len(pkg.schema.rules), 0)

    def test_delete_referenced_class_reports_conflict(self):
        pkg = _package()
        _, conflicts = delete_entity(pkg, "classes", "frac:WellInfo")
        self.assertTrue(conflicts)
        iris = [c.iri for c in pkg.schema.classes]
        self.assertIn("frac:WellInfo", iris)


if __name__ == "__main__":
    unittest.main()
