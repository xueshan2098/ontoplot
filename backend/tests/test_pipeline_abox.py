# -*- coding: utf-8 -*-
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from app import llm, pipeline
from app.docxio import Para


class AboxPlanTests(unittest.TestCase):
    def test_no_llm_when_rule_extraction_already_has_records(self):
        blocks = [Para("x" * 100)]
        text, skipped = pipeline._plan_abox([{"_root": "WellInfo"}], blocks, True)
        self.assertIsNone(text)
        self.assertFalse(skipped)

    def test_truncates_text_when_llm_is_needed(self):
        blocks = [Para("x" * (pipeline.ABOX_MAX_CHARS + 100))]
        text, skipped = pipeline._plan_abox([], blocks, True)
        self.assertEqual(len(text), pipeline.ABOX_MAX_CHARS)
        self.assertEqual(text, "x" * pipeline.ABOX_MAX_CHARS)
        self.assertFalse(skipped)

    def test_skips_oversized_document(self):
        blocks = [Para("y" * (pipeline.ABOX_MAX_SOURCE_CHARS + 1))]
        text, skipped = pipeline._plan_abox([], blocks, True)
        self.assertIsNone(text)
        self.assertTrue(skipped)

    def test_no_llm_when_feature_disabled(self):
        blocks = [Para("x" * 100)]
        text, skipped = pipeline._plan_abox([], blocks, False)
        self.assertIsNone(text)
        self.assertFalse(skipped)


class AboxBatchTests(unittest.TestCase):
    def test_batch_limits_concurrency_and_keeps_results(self):
        active = 0
        peak = 0
        lock = threading.Lock()

        def fake_fallback(text, entities, pkg):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return [{"_root": "WellInfo", "well_id": text}]

        with mock.patch.object(pipeline, "_llm_abox_fallback", fake_fallback):
            out = pipeline._run_llm_abox_batch(
                [(i, f"w{i}") for i in range(9)], entities=None, pkg=None, max_workers=3
            )

        self.assertEqual(set(out), set(range(9)))
        self.assertEqual(out[0], [{"_root": "WellInfo", "well_id": "w0"}])
        self.assertLessEqual(peak, 3)


class AboxLlmTimeoutTests(unittest.TestCase):
    def test_abox_uses_short_llm_timeout(self):
        calls = {}

        def fake_call_llm(text, prefix, key, base, model, system=None, temperature=0.0, timeout=90):
            calls["timeout"] = timeout
            return {"records": []}

        root = SimpleNamespace(
            key="WellInfo",
            class_iri="frac:WellInfo",
            id_field="well_id",
            root=True,
            parent=None,
            tables=[],
        )
        with mock.patch.object(llm, "_llm_config", return_value=("k", "https://api", "m")), mock.patch.object(
            llm, "_call_llm", fake_call_llm
        ):
            result = llm.extract_abox_via_llm("text", [root], "https://x/ont", "frac")

        self.assertEqual(calls.get("timeout"), llm.ABOX_LLM_TIMEOUT)
        self.assertEqual(result, [])


class AboxRecordSourceTests(unittest.TestCase):
    def test_llm_records_get_source_field(self):
        llm_out = {"records": [{"entity_key": "WellInfo", "well_id": "W1"}]}
        root = SimpleNamespace(
            key="WellInfo",
            class_iri="frac:WellInfo",
            id_field="well_id",
            root=True,
            parent=None,
            tables=[],
        )
        with mock.patch.object(llm, "_llm_config", return_value=("k", "https://api", "m")), mock.patch.object(
            llm, "_call_llm", return_value=llm_out
        ):
            records = llm.extract_abox_via_llm("text", [root], "https://x/ont", "frac")

        self.assertIsNotNone(records)
        self.assertEqual(records[0].get("source"), "llm")


class AcceptRecordsTests(unittest.TestCase):
    def test_accepts_valid_root_and_counts_children(self):
        roots_by_key = {"WellInfo": SimpleNamespace(key="WellInfo", id_field="well_id")}
        wells = []
        recs = [{"_root": "WellInfo", "well_id": "W1", "SegmentInfo": [{"stage_no": 1}, {"stage_no": 2}]}]
        roots, segments = pipeline._accept_records(recs, roots_by_key, ["SegmentInfo"], wells)
        self.assertEqual(roots, 1)
        self.assertEqual(segments, 2)
        self.assertEqual(len(wells), 1)

    def test_skips_record_without_root_key(self):
        roots_by_key = {"WellInfo": SimpleNamespace(key="WellInfo", id_field="well_id")}
        wells = []
        roots, segments = pipeline._accept_records(
            [{"_root": "Unknown", "well_id": "W1"}], roots_by_key, [], wells
        )
        self.assertEqual(roots, 0)
        self.assertEqual(segments, 0)
        self.assertEqual(wells, [])

    def test_skips_record_with_empty_id(self):
        roots_by_key = {"WellInfo": SimpleNamespace(key="WellInfo", id_field="well_id")}
        wells = []
        roots, segments = pipeline._accept_records(
            [{"_root": "WellInfo", "well_id": ""}], roots_by_key, [], wells
        )
        self.assertEqual(roots, 0)
        self.assertEqual(segments, 0)
        self.assertEqual(wells, [])


class FinalizeDocumentsTests(unittest.TestCase):
    def _roots(self):
        return {"WellInfo": SimpleNamespace(key="WellInfo", id_field="well_id")}

    def test_no_records_reports_no_entity(self):
        plan = [{"name": "a.pdf", "skip_gold": False, "recs": [], "llm_text": None, "llm_skipped": False}]
        wells, doc_count, source_docs = pipeline._finalize_documents(plan, {}, self._roots(), [])
        self.assertEqual(doc_count, 0)
        self.assertEqual(source_docs, [{"name": "a.pdf", "status": "no_entity"}])

    def test_invalid_record_reports_no_entity(self):
        plan = [
            {
                "name": "b.pdf",
                "skip_gold": False,
                "recs": [{"_root": "Unknown", "well_id": "W1"}],
                "llm_text": None,
                "llm_skipped": False,
            }
        ]
        wells, doc_count, source_docs = pipeline._finalize_documents(plan, {}, self._roots(), [])
        self.assertEqual(doc_count, 0)
        self.assertEqual(source_docs[0]["status"], "no_entity")

    def test_valid_root_without_children_reports_ok_with_counts(self):
        plan = [
            {
                "name": "c.pdf",
                "skip_gold": False,
                "recs": [{"_root": "WellInfo", "well_id": "W1", "SegmentInfo": []}],
                "llm_text": None,
                "llm_skipped": False,
            }
        ]
        wells, doc_count, source_docs = pipeline._finalize_documents(plan, {}, self._roots(), ["SegmentInfo"])
        self.assertEqual(doc_count, 1)
        self.assertEqual(source_docs[0]["status"], "ok")
        self.assertEqual(source_docs[0]["roots"], 1)
        self.assertEqual(source_docs[0]["segments"], 0)

    def test_llm_records_report_llm(self):
        plan = [{"name": "d.pdf", "skip_gold": False, "recs": [], "llm_text": "text", "llm_skipped": False}]
        llm_results = {0: [{"_root": "WellInfo", "well_id": "W2"}]}
        wells, doc_count, source_docs = pipeline._finalize_documents(plan, llm_results, self._roots(), [])
        self.assertEqual(doc_count, 1)
        self.assertEqual(source_docs[0]["status"], "llm")

    def test_llm_skipped_reports_llm_skipped(self):
        plan = [{"name": "e.pdf", "skip_gold": False, "recs": [], "llm_text": None, "llm_skipped": True}]
        wells, doc_count, source_docs = pipeline._finalize_documents(plan, {}, self._roots(), [])
        self.assertEqual(doc_count, 0)
        self.assertEqual(source_docs[0]["status"], "llm_skipped")


if __name__ == "__main__":
    unittest.main()
