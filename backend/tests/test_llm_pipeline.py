# -*- coding: utf-8 -*-
import unittest
import tempfile
from pathlib import Path
from unittest import mock

from app.docxio import Para, Table
from app.extract import normalize_extraction
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldStandard
from app.llm import (
    ExtractionConfig,
    Chunk,
    LLMHttpError,
    _merge_chunks,
    _abox_structure,
    _call_llm_retry,
    chunk_document,
    enforce_provenance,
    extract_abox_via_llm,
    extract_candidates_two_stage,
    generate_candidates,
    merge_abox_records,
    merge_llm_drafts,
    validate_draft,
)


def _valid_draft():
    return {
        "name": "钻井",
        "classes": [{"iri": "drill:WellInfo", "zh": "井基本信息", "confidence": 0.9}],
        "data_properties": [{"code": "well_id", "name": "井号", "class_iri": "drill:WellInfo", "confidence": 0.8}],
        "object_properties": [],
        "relations": [],
        "rules": [],
        "actions": [],
    }


class LlmPipelineTests(unittest.TestCase):
    def test_validate_draft_accepts_valid(self):
        self.assertEqual(validate_draft(_valid_draft()), [])

    def test_validate_draft_reports_missing_sections(self):
        errors = validate_draft({"name": "x"})
        self.assertTrue(any("classes" in e for e in errors))

    def test_merge_llm_drafts_keeps_higher_confidence(self):
        a = _valid_draft()
        b = {
            "name": "钻井",
            "classes": [{"iri": "drill:WellInfo", "zh": "井基本信息", "confidence": 0.5}],
            "data_properties": [{"code": "well_id", "name": "井号", "class_iri": "drill:WellInfo", "confidence": 0.95}],
            "object_properties": [],
            "relations": [],
            "rules": [],
            "actions": [],
        }
        merged = merge_llm_drafts([a, b])
        self.assertEqual(len(merged["classes"]), 1)
        self.assertAlmostEqual(merged["classes"][0]["confidence"], 0.9)
        self.assertEqual(len(merged["data_properties"]), 1)
        self.assertAlmostEqual(merged["data_properties"][0]["confidence"], 0.95)


class LlmAboxTests(unittest.TestCase):
    def _entities(self):
        return normalize_extraction(
            {
                "entities": [
                    {"key": "order", "class_iri": "t:Order", "id_field": "order_id", "root": True, "prefix": "doc_"},
                    {
                        "key": "item",
                        "class_iri": "t:Item",
                        "id_field": "item_no",
                        "parent": "order",
                        "link_property": "hasItem",
                        "prefix": "doc_",
                        "tables": [{"needles": ["物料"], "skip_rows": 1, "num_columns": {"qty": 1}, "str_columns": {"sku": 0}}],
                    },
                ]
            }
        )

    def test_extract_abox_coerces_records(self):
        llm_out = {"records": [{"entity_key": "order", "order_id": "O1", "item": [{"item_no": "A01", "qty": "3.0"}]}]}
        with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
            "app.llm._call_llm", return_value=llm_out
        ):
            records = extract_abox_via_llm("文档文本", self._entities(), "https://example.org/ont/t", "t")
        self.assertEqual(records[0]["_root"], "order")
        self.assertEqual(records[0]["order_id"], "O1")
        self.assertEqual(records[0]["item"][0]["qty"], 3.0)

    def test_extract_abox_returns_none_on_invalid(self):
        with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
            "app.llm._call_llm", return_value={"records": "not-a-list"}
        ):
            self.assertIsNone(extract_abox_via_llm("文档文本", self._entities(), "https://example.org/ont/t", "t"))

    def test_extract_abox_returns_none_without_key(self):
        with mock.patch("app.llm._llm_config", return_value=("", "", "")):
            self.assertIsNone(extract_abox_via_llm("文档文本", self._entities(), "https://example.org/ont/t", "t"))

    def _gold(self):
        return GoldStandard(
            classes=[GoldClass("t:Order", "订单"), GoldClass("t:Item", "物料")],
            attributes=[
                GoldField("order_id", "订单号", "-", "xsd:string", "t:Order"),
                GoldField("item_no", "物料号", "-", "xsd:string", "t:Item"),
                GoldField("qty", "数量", "-", "xsd:decimal", "t:Item"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[GoldObjectProperty("hasItem", "含物料", "t:Order", "t:Item", "", "")],
        )

    def test_extract_abox_drops_invalid_numeric_field(self):
        llm_out = {
            "records": [
                {
                    "entity_key": "order",
                    "order_id": "O1",
                    "item": [{"item_no": "A01", "qty": "整段长文本"}],
                }
            ]
        }
        with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
            "app.llm._call_llm", return_value=llm_out
        ):
            records = extract_abox_via_llm(
                "文档文本", self._entities(), "https://example.org/ont/t", "t", gold=self._gold()
            )
        self.assertEqual(len(records), 1)
        self.assertNotIn("qty", records[0]["item"][0])

    def test_extract_abox_skips_root_with_narrative_id(self):
        llm_out = {
            "records": [
                {
                    "entity_key": "order",
                    "order_id": "风险类别风险识别条件符合项。",
                    "item": [],
                }
            ]
        }
        with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
            "app.llm._call_llm", return_value=llm_out
        ):
            records = extract_abox_via_llm(
                "文档文本", self._entities(), "https://example.org/ont/t", "t", gold=self._gold()
            )
        self.assertEqual(records, [])

    def test_extract_abox_skips_child_with_invalid_numeric_id(self):
        entities = normalize_extraction(
            {
                "entities": [
                    {"key": "well", "class_iri": "t:Well", "id_field": "well_id", "root": True, "prefix": "doc_"},
                    {
                        "key": "seg",
                        "class_iri": "t:Segment",
                        "id_field": "stage_no",
                        "parent": "well",
                        "link_property": "hasSegment",
                        "prefix": "doc_",
                        "tables": [{"needles": ["段"], "skip_rows": 1, "num_columns": {"net": 1}}],
                    },
                ]
            }
        )
        gold = GoldStandard(
            classes=[GoldClass("t:Well", "井"), GoldClass("t:Segment", "段")],
            attributes=[
                GoldField("well_id", "井号", "-", "xsd:string", "t:Well"),
                GoldField("stage_no", "段号", "-", "xsd:integer", "t:Segment", is_key=True),
                GoldField("net", "净液量", "m3", "xsd:decimal", "t:Segment"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[GoldObjectProperty("hasSegment", "分段", "t:Well", "t:Segment", "", "")],
        )
        llm_out = {
            "records": [
                {
                    "entity_key": "well",
                    "well_id": "W1",
                    "seg": [{"stage_no": "整段长文本", "net": 5.0}],
                }
            ]
        }
        with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
            "app.llm._call_llm", return_value=llm_out
        ):
            records = extract_abox_via_llm(
                "文档文本", entities, "https://example.org/ont/t", "t", gold=gold
            )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["seg"], [])


class AboxMergeTests(unittest.TestCase):
    def _entities(self):
        return normalize_extraction(
            {
                "entities": [
                    {"key": "order", "class_iri": "t:Order", "id_field": "order_id", "root": True, "prefix": "doc_"},
                    {
                        "key": "item",
                        "class_iri": "t:Item",
                        "id_field": "item_no",
                        "parent": "order",
                        "link_property": "hasItem",
                        "prefix": "doc_",
                        "tables": [{"needles": ["物料"], "skip_rows": 1, "num_columns": {"qty": 1}, "str_columns": {"sku": 0}}],
                    },
                ]
            }
        )

    def _gold(self):
        return GoldStandard(
            classes=[GoldClass("t:Order", "订单"), GoldClass("t:Item", "物料")],
            attributes=[
                GoldField("order_id", "订单号", "-", "xsd:string", "t:Order"),
                GoldField("total", "金额", "元", "xsd:decimal", "t:Order"),
                GoldField("item_no", "物料号", "-", "xsd:string", "t:Item"),
                GoldField("qty", "数量", "-", "xsd:decimal", "t:Item"),
            ],
            relations=[],
            rules=[],
            actions=[],
            object_properties=[GoldObjectProperty("hasItem", "含物料", "t:Order", "t:Item", "", "")],
        )

    def test_abox_structure_aligns_to_schema(self):
        structure = _abox_structure(self._entities(), self._gold())
        order = next(s for s in structure if s["key"] == "order")
        codes = {f["code"] for f in order["fields"]}
        self.assertIn("total", codes)
        self.assertIn("order_id", codes)
        self.assertTrue(any(f["code"] == "total" and f["name"] == "金额" for f in order["fields"]))

    def test_merge_abox_records_fills_missing_and_appends(self):
        entities = self._entities()
        rule = [
            {"_root": "order", "order_id": "O1", "source": "a.docx", "item": [{"item_no": "A01", "qty": 3.0}]}
        ]
        llm = [
            {"_root": "order", "order_id": "O1", "total": 100.0, "item": [{"item_no": "A02", "qty": 5.0}]},
            {"_root": "order", "order_id": "O2", "total": 50.0},
        ]
        merged = merge_abox_records(rule, llm, entities)
        by_id = {r["order_id"]: r for r in merged}
        self.assertEqual(by_id["O1"]["total"], 100.0)
        self.assertEqual({i["item_no"] for i in by_id["O1"]["item"]}, {"A01", "A02"})
        self.assertEqual(by_id["O2"]["total"], 50.0)


class TwoStageExtractionTests(unittest.TestCase):
    def test_chunk_document_splits_by_heading(self):
        blocks = [
            Para(text="# 井信息"),
            Para(text="井号：A1"),
            Table(rows=[["物料", "数量"], ["A01", "3"]]),
            Para(text="# 段信息"),
            Para(text="顶深：3000"),
        ]
        chunks = chunk_document(blocks, "doc.md")
        self.assertEqual([c.heading for c in chunks], ["井信息", "段信息"])
        self.assertIn("物料 | 数量", chunks[0].text)
        self.assertIn("A01 | 3", chunks[0].text)
        self.assertIn("顶深：3000", chunks[1].text)

    def test_merge_chunks_reduces_count(self):
        chunks = [Chunk(source="s", heading="", text="x", index=i) for i in range(8)]
        merged = _merge_chunks(chunks, 4)
        self.assertEqual(len(merged), 4)
        self.assertEqual(sum(c.text.count("x") for c in merged), 8)

    def test_extraction_config_defaults(self):
        cfg = ExtractionConfig()
        self.assertEqual(cfg.temperature, 0.0)
        self.assertEqual(cfg.max_retries, 2)
        self.assertEqual(cfg.max_chunk_chars, 8000)
        self.assertEqual(cfg.max_chunks, 16)
        self.assertEqual(cfg.max_workers, 6)
        self.assertEqual(cfg.few_shot, "")
        self.assertEqual(cfg.prompt_template, "")

    def test_call_llm_retry_retries(self):
        calls = {"n": 0}

        def flaky(text, prefix, key, base, model, system=None, temperature=0.0):
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("boom")
            return {"ok": True}

        with mock.patch("app.llm._call_llm", side_effect=flaky):
            out = _call_llm_retry("t", "p", "k", "b", "m", max_retries=2)
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls["n"], 3)

    def test_extract_candidates_two_stage_merges_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.md").write_text("# 井信息\n井号\n# 段信息\n顶深\n", encoding="utf-8")

            def fake_retry(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2):
                if "井号" in text:
                    return {
                        "name": "t",
                        "classes": [{"iri": "t:WellInfo", "zh": "井基本信息", "source": "井信息"}],
                        "data_properties": [],
                        "object_properties": [],
                        "relations": [],
                        "rules": [],
                        "actions": [],
                    }
                return {
                    "name": "t",
                    "classes": [{"iri": "t:SegmentInfo", "zh": "段信息", "source": "段信息"}],
                    "data_properties": [],
                    "object_properties": [],
                    "relations": [],
                    "rules": [],
                    "actions": [],
                }

            with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.llm._call_llm_retry", side_effect=fake_retry
            ):
                merged = extract_candidates_two_stage(tmp, "t")
        self.assertEqual(len(merged["classes"]), 2)

    def test_extract_candidates_two_stage_uses_few_shot_and_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.md").write_text("# 井信息\n井号\n", encoding="utf-8")
            captured = {}

            def fake_retry(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2):
                captured["system"] = system
                return {
                    "name": "t",
                    "classes": [],
                    "data_properties": [],
                    "object_properties": [],
                    "relations": [],
                    "rules": [],
                    "actions": [],
                }

            config = ExtractionConfig(few_shot="示例：一口井有多个段", prompt_template="自定义模板，来源：<source>")
            with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.llm._call_llm_retry", side_effect=fake_retry
            ):
                extract_candidates_two_stage(tmp, "t", config)
        self.assertIn("自定义模板", captured["system"])
        self.assertIn("Few-shot 示例", captured["system"])
        self.assertIn("一口井有多个段", captured["system"])
        self.assertNotIn("<source>", captured["system"])
        self.assertIn("doc.md", captured["system"])

    def test_extract_candidates_two_stage_caps_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.md").write_text("# S1\nA\n# S2\nB\n# S3\nC\n# S4\nD\n# S5\nE\n", encoding="utf-8")
            calls = []

            def fake_retry(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2):
                calls.append(text)
                return {
                    "name": "t",
                    "classes": [{"iri": "t:C", "zh": "类", "source": "s"}],
                    "data_properties": [],
                    "object_properties": [],
                    "relations": [],
                    "rules": [],
                    "actions": [],
                }

            config = ExtractionConfig(max_chunks=2, max_workers=2, max_chunk_chars=10)
            with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.llm._call_llm_retry", side_effect=fake_retry
            ):
                merged = extract_candidates_two_stage(tmp, "t", config)
        self.assertIsNotNone(merged)
        self.assertEqual(len(calls), 2)

    def test_extract_candidates_two_stage_fails_fast_on_http_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "doc.md").write_text("# S1\nA\n# S2\nB\n", encoding="utf-8")
            calls = []

            def fail(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2):
                calls.append(text)
                raise LLMHttpError(401, "bad key")

            with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.llm._call_llm_retry", side_effect=fail
            ):
                merged = extract_candidates_two_stage(tmp, "t", ExtractionConfig(max_workers=1))
        self.assertIsNone(merged)
        self.assertEqual(len(calls), 1)

    def test_enforce_provenance_marks_missing_source(self):
        data = {
            "name": "t",
            "classes": [{"iri": "t:C", "zh": "类", "source": ""}],
            "data_properties": [{"code": "f", "name": "属性", "class_iri": "t:C"}],
            "object_properties": [],
            "relations": [],
            "rules": [],
            "actions": [],
        }
        out = enforce_provenance(data)
        self.assertEqual(out["classes"][0]["source"], "待人工确认（缺出处）")
        self.assertEqual(out["data_properties"][0]["source"], "待人工确认（缺出处）")

    def test_generate_candidates_two_stage_writes_pending(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as cand:
            Path(tmp, "doc.md").write_text("# 井信息\n井号\n# 段信息\n顶深\n", encoding="utf-8")

            def fake_retry(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2):
                if "井号" in text:
                    return {
                        "name": "t",
                        "classes": [{"iri": "t:WellInfo", "zh": "井基本信息", "source": "井信息"}],
                        "data_properties": [{"code": "well_id", "name": "井号", "class_iri": "t:WellInfo", "source": "井信息"}],
                        "object_properties": [],
                        "relations": [],
                        "rules": [],
                        "actions": [],
                    }
                return {
                    "name": "t",
                    "classes": [{"iri": "t:SegmentInfo", "zh": "段信息", "source": "段信息"}],
                    "data_properties": [{"code": "top_depth", "name": "顶深", "class_iri": "t:SegmentInfo", "source": "段信息"}],
                    "object_properties": [],
                    "relations": [],
                    "rules": [],
                    "actions": [],
                }

            with mock.patch("app.llm._llm_config", return_value=("k", "https://e", "m")), mock.patch(
                "app.llm._call_llm_retry", side_effect=fake_retry
            ), mock.patch("app.llm.CANDIDATES_DIR", Path(cand)):
                pkg, mode, path = generate_candidates("t", "测试", tmp)
            self.assertEqual(mode, "llm")
            self.assertEqual(len(pkg.schema.classes), 2)
            self.assertTrue(all(c.review_status == "pending" for c in pkg.schema.classes))
            self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
