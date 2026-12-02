# -*- coding: utf-8 -*-
import unittest

from fastapi.testclient import TestClient

from app.main import app


class ApiErrorTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def _assert_error_envelope(self, response, status, code=None):
        self.assertEqual(response.status_code, status)
        body = response.json()
        self.assertIn("code", body)
        self.assertIn("message", body)
        self.assertIn("detail", body)
        if code:
            self.assertEqual(body["code"], code)
        return body

    def test_reason_missing_domain_id_is_validation_error(self):
        body = self._assert_error_envelope(
            self.client.post("/api/v1/reason", json={}), 400, "VALIDATION_ERROR"
        )
        self.assertIn("domain_id", body["detail"])

    def test_search_unsupported_mode_is_validation_error(self):
        self._assert_error_envelope(
            self.client.post("/api/v1/search", json={"q": "井", "mode": "bad", "domain_id": "frac"}),
            400,
            "VALIDATION_ERROR",
        )

    def test_export_excel_summary_requires_summary(self):
        self._assert_error_envelope(
            self.client.post("/api/v1/export/excel-summary", json={}),
            400,
            "VALIDATION_ERROR",
        )

    def test_export_excel_summary_returns_xlsx(self):
        response = self.client.post(
            "/api/v1/export/excel-summary",
            json={
                "summary": {
                    "file": "drilling.owl",
                    "classes": [{"iri": "t:Well", "label": "井", "definition": ""}],
                    "data_properties": [
                        {
                            "iri": "t:well_id",
                            "label": "井号",
                            "domain": "t:Well",
                            "range": "http://www.w3.org/2001/XMLSchema#string",
                        }
                    ],
                    "object_properties": [],
                    "rules": [],
                    "actions": [],
                    "individuals": [],
                }
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response.headers["content-type"])
        self.assertIn(".xlsx", response.headers["content-disposition"])

    def test_export_package_downloads_json(self):
        import tempfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            import json
            from pathlib import Path

            Path(tmp, "t.json").write_text(json.dumps({"id": "t", "name": "t"}), encoding="utf-8")
            with patch("app.main.PACKAGES_DIR", Path(tmp)):
                response = self.client.get("/api/v1/domains/t/package/export")
        self.assertEqual(response.status_code, 200)
        self.assertIn("json", response.headers["content-type"])
        self.assertIn("t_package.json", response.headers["content-disposition"])

    def test_sparql_invalid_query_is_sparql_error(self):
        body = self._assert_error_envelope(
            self.client.post("/api/v1/sparql", json={"query": "附带", "domain_id": "frac"}),
            400,
            "SPARQL_ERROR",
        )
        self.assertIn("SELECT", body["detail"])


if __name__ == "__main__":
    unittest.main()
