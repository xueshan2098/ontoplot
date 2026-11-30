# -*- coding: utf-8 -*-
import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app.calibrate import (
    _infer_parent_key_column,
    _make_embedder,
    _canonical,
    _find_field_candidates,
    _hungarian,
    _score,
    apply_calibration,
    assign_columns,
    calibrate_extraction,
    embedding_match,
    load_synonyms,
    parse_table_structure,
    suggest_calibration,
)
from app.domain import DomainPackage
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _make_docx_tables(path, tables):
    """tables: list[(heading, rows)]，生成含标题段落与表格的最小 docx。"""
    import zipfile

    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', f'<w:document xmlns:w="{W}"><w:body>']
    for heading, rows in tables:
        parts.append(f"<w:p><w:r><w:t>{heading}</w:t></w:r></w:p>")
        parts.append("<w:tbl>")
        for row in rows:
            parts.append("<w:tr>")
            for cell in row:
                parts.append(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>")
            parts.append("</w:tr>")
        parts.append("</w:tbl>")
    parts.append("</w:body></w:document>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "".join(parts))


def _field(code, name):
    return GoldField(code, name, "-", "xsd:string", "t:WellInfo")


class CalibrateTests(unittest.TestCase):
    def test_hungarian_finds_optimal_assignment(self):
        cost = [
            [0.0, 1.0, 2.0],
            [2.0, 0.0, 1.0],
            [1.0, 2.0, 0.0],
        ]
        assignment = _hungarian(cost)
        self.assertEqual(sorted(assignment), [0, 1, 2])
        total = sum(cost[i][assignment[i]] for i in range(3))
        self.assertAlmostEqual(total, 0.0, places=6)

    def test_score_exact_synonym_and_mismatch(self):
        self.assertEqual(_score("井号", "井号", "normal"), 1.0)
        self.assertEqual(_score("施工压力", "压力", "normal"), 1.0)
        self.assertGreater(_score("井", "井号", "normal"), 0.0)
        self.assertEqual(_score("压力", "温度", "normal"), 0.0)

    def test_assign_columns_global_and_diagnostics(self):
        fields = [_field("well_id", "井号"), _field("pressure", "压力")]
        mapping, diagnostics = assign_columns(["井号", "泵压", "排量"], fields)
        by_header = {d["header"]: d for d in diagnostics}
        self.assertEqual(by_header["井号"]["field"], "well_id")
        self.assertEqual(by_header["泵压"]["field"], "pressure")
        self.assertIsNone(by_header["排量"]["field"])
        self.assertEqual(len(mapping), 2)
        statuses = {d["status"] for d in diagnostics}
        self.assertIn("exact", statuses)
        self.assertIn("unmatched", statuses)

    def test_load_synonyms_merges_domain_synonyms(self):
        pkg = SimpleNamespace(synonyms=[["井口", "井号"]])
        syns = load_synonyms(pkg)
        pairs = {variant: canonical for variant, canonical in syns}
        self.assertEqual(pairs.get("井口"), "井号")
        self.assertEqual(pairs.get("井名"), "井号")  # 内置表仍保留

    def test_canonical_uses_custom_synonyms(self):
        self.assertEqual(_canonical("井口", [("井口", "井号")]), "井号")

    def test_embedding_match_returns_none_without_key(self):
        self.assertIsNone(embedding_match(["井号"], ["井名"], "", "", ""))

    def test_suggest_calibration_maps_uncovered_fields_to_actions(self):
        pkg = SimpleNamespace(
            schema=SimpleNamespace(attributes=[SimpleNamespace(code="well_id")])
        )
        uncovered = [
            {"code": "well_id", "name": "井号", "class": "t:WellInfo", "status": "defined_unpopulated"},
            {"code": "foo", "name": "Foo", "class": "t:WellInfo", "status": "missing_in_ontology"},
        ]
        suggestions = suggest_calibration(pkg, uncovered)
        actions = {s["code"]: s["action"] for s in suggestions}
        self.assertEqual(actions["well_id"], "recalibrate_column")
        self.assertEqual(actions["foo"], "add_field_then_calibrate")

    def test_find_field_candidates_locates_column(self):
        tables = [("井信息", [["井号", "井名", "压力"], ["A1", "A", 30]])]
        candidates = _find_field_candidates("井号", tables)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["column"], 0)

    def test_apply_calibration_fills_root_and_child_columns(self):
        schema = GoldStandard(
            classes=[GoldClass("t:WellInfo", "井基本信息"), GoldClass("t:SegmentInfo", "段信息")],
            attributes=[
                GoldField("well_id", "井号", "-", "xsd:string", "t:WellInfo"),
                GoldField("top_depth", "顶深", "m", "xsd:decimal", "t:SegmentInfo"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[GoldObjectProperty("hasSegment", "含段", "t:WellInfo", "t:SegmentInfo", "", "")],
        )
        pkg = DomainPackage(
            "t",
            "测试",
            "https://example.org/ont/t",
            "t",
            schema,
            extraction={
                "version": 2,
                "entities": [
                    {
                        "key": "well",
                        "class_iri": "t:WellInfo",
                        "root": True,
                        "fields": {"meta_fields": [], "table_fields": [], "kv_tables": []},
                        "tables": [],
                    },
                    {
                        "key": "segments",
                        "class_iri": "t:SegmentInfo",
                        "root": False,
                        "tables": [],
                    },
                ]
            },
        )
        suggestions = [
            {
                "code": "well_id",
                "action": "recalibrate_column",
                "candidates": [{"column": 0, "header": "井号", "needles": ["井信息"]}],
            },
            {
                "code": "top_depth",
                "action": "recalibrate_column",
                "candidates": [{"column": 2, "header": "顶深", "needles": ["段信息"]}],
            },
        ]
        apply_calibration(pkg, suggestions)
        root = next(e for e in pkg.extraction["entities"] if e["root"])
        child = next(e for e in pkg.extraction["entities"] if not e["root"])
        self.assertEqual(root["fields"]["table_fields"][0]["code"], "well_id")
        self.assertEqual(child["tables"][0]["num_columns"]["top_depth"], 2)

    def test_parse_table_structure_skips_title_row(self):
        rows = [
            ["压裂施工参数表", "压裂施工参数表", "压裂施工参数表"],
            ["井号", "压力", "段长"],
            ["", "MPa", "m"],
            ["A1", "30", "2"],
        ]
        info = parse_table_structure(rows)
        self.assertEqual(info["header"], ["井号", "压力", "段长"])
        self.assertEqual(info["units"], {"压力": "MPa", "段长": "m"})
        self.assertEqual(info["data_start"], 3)

    def test_parse_table_structure_no_title(self):
        rows = [["井号", "压力"], ["A1", "30"]]
        info = parse_table_structure(rows)
        self.assertEqual(info["header"], ["井号", "压力"])
        self.assertEqual(info["units"], {})
        self.assertEqual(info["data_start"], 1)

    def test_infer_parent_key_column_finds_parent_id(self):
        self.assertEqual(_infer_parent_key_column(["段号", "顶深", "井号"], "井号"), 2)
        self.assertIsNone(_infer_parent_key_column(["段号", "顶深"], "井号"))

    def test_calibrate_emits_parent_key_column(self):
        schema = GoldStandard(
            classes=[GoldClass("t:WellInfo", "井基本信息"), GoldClass("t:SegmentInfo", "段信息")],
            attributes=[
                GoldField("well_id", "井号", "-", "xsd:string", "t:WellInfo", is_key=True),
                GoldField("stage_no", "段号", "-", "xsd:string", "t:SegmentInfo"),
                GoldField("top_depth", "顶深", "m", "xsd:decimal", "t:SegmentInfo"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[GoldObjectProperty("hasSegment", "含段", "t:WellInfo", "t:SegmentInfo", "", "")],
        )
        pkg = DomainPackage("t", "测试", "https://example.org/ont/t", "t", schema, {})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "doc.docx"
            _make_docx_tables(
                path,
                [
                    ("井信息", [["井号", "井名"], ["W1", "甲"]]),
                    ("段信息", [["段号", "顶深", "井号"], ["1", "3000", "W1"]]),
                ],
            )
            extraction, _ = calibrate_extraction(pkg, tmp)
        child = [e for e in extraction["entities"] if not e.get("root")]
        self.assertTrue(any(t.get("parent_key_column") == 2 for e in child for t in e.get("tables", [])))

    def test_make_embedder_precomputes_vectors_once(self):
        calls = {"n": 0}

        def fake_embed(texts, key, base, model=""):
            calls["n"] += 1
            dim = max(2, len(texts))
            return [
                [1.0 if j == (i % dim) else 0.0 for j in range(dim)]
                for i in range(len(texts))
            ]

        with mock.patch("app.search.embed_via_llm", side_effect=fake_embed):
            embedder = _make_embedder(["井号", "压力"], ["井号", "泵压"], "k", "https://e", "m")
            mat = embedder(["井号"], ["井号"])
        self.assertIsNotNone(embedder)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(mat[0][0], 1.0)

    def test_calibrate_skips_embedding_when_disabled(self):
        pkg = SimpleNamespace(
            schema=SimpleNamespace(attributes=[], classes=[], object_properties=[]),
            extraction={},
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("app.llm._embedding_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.calibrate._make_embedder",
                side_effect=AssertionError("embedder should not be built"),
            ):
                extraction, diag = calibrate_extraction(pkg, tmp, use_embedding=False)
        self.assertTrue(any("没有可解析的文档" in w for w in diag["warnings"]))


if __name__ == "__main__":
    unittest.main()
