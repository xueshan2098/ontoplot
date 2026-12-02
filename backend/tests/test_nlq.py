# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient

from app.domain import DomainPackage
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard
from app.main import app
from app.nlq import build_schema_context, extract_sparql, generate_sparql


def _pkg():
    schema = GoldStandard(
        classes=[GoldClass("t:Well", "井"), GoldClass("t:Segment", "段")],
        attributes=[GoldField("well_id", "井号", "-", "xsd:string", "t:Well", definition="井的唯一标识")],
        relations=[],
        rules=[],
        actions=[],
        object_properties=[GoldObjectProperty("hasSegment", "含段", "t:Well", "t:Segment", "", "")],
    )
    return DomainPackage("t", "测试", "https://example.org/ont/t", "t", schema, {})


class NlqTests(unittest.TestCase):
    def test_extract_sparql_strips_markdown_fence(self):
        text = "```sparql\nSELECT * WHERE { ?s ?p ?o }\n```"
        self.assertEqual(extract_sparql(text), "SELECT * WHERE { ?s ?p ?o }")

    def test_extract_sparql_returns_plain_query(self):
        text = "SELECT * WHERE { ?s ?p ?o }"
        self.assertEqual(extract_sparql(text), text)

    def test_extract_sparql_drops_leading_prose(self):
        text = "查询所有井：\nSELECT ?w WHERE { ?w a t:Well }"
        self.assertTrue(extract_sparql(text).startswith("SELECT ?w"))

    def test_build_schema_context_contains_classes_and_fields(self):
        ctx = build_schema_context(_pkg())
        self.assertIn("t:Well", ctx)
        self.assertIn("t:well_id", ctx)
        self.assertIn("井的唯一标识", ctx)

    def test_generate_sparql_extracts_llm_output(self):
        with patch("app.nlq._call_llm_text", return_value="```sparql\nSELECT ?w WHERE { ?w a t:Well }\n```"):
            q = generate_sparql("有哪些井", build_schema_context(_pkg()), "t", "k", "https://x/v1", "m")
        self.assertEqual(q, "SELECT ?w WHERE { ?w a t:Well }")


class NlqApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_nlq_missing_q_is_validation_error(self):
        r = self.client.post("/api/v1/nlq", json={"domain_id": "t"})
        self.assertEqual(r.status_code, 400)

    def test_nlq_no_key_falls_back_to_local(self):
        with patch("app.main._resolve_domain", return_value=(_pkg(), "t", "")), patch(
            "app.llm._llm_config", return_value=("", "", "")
        ):
            r = self.client.post("/api/v1/nlq", json={"q": "井号", "domain_id": "t"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["engine"], "local")
        self.assertIn("results", body)


if __name__ == "__main__":
    unittest.main()
