# -*- coding: utf-8 -*-
import unittest

from app.bootstrap import cluster_headers, infer_key_column


class BootstrapTests(unittest.TestCase):
    def test_cluster_headers_merges_similar_and_keeps_distinct(self):
        clusters = cluster_headers(["段信息", "压裂段信息", "井基本信息"], threshold=0.5)
        self.assertEqual(len(clusters), 2)
        merged = next(c for c in clusters if "段信息" in c)
        self.assertIn("压裂段信息", merged)
        self.assertNotIn("井基本信息", merged)

    def test_infer_key_column_prefers_unique_id_column(self):
        header = ["编号", "井号", "压力"]
        rows = [[1, "A", 30], [2, "B", 31], [3, "C", 32]]
        self.assertEqual(infer_key_column(header, rows), 0)

    def test_infer_key_column_returns_none_for_duplicates(self):
        header = ["名称", "数值"]
        rows = [["甲", 1], ["甲", 1], ["乙", 1]]
        self.assertIsNone(infer_key_column(header, rows))


if __name__ == "__main__":
    unittest.main()
