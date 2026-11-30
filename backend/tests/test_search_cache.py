# -*- coding: utf-8 -*-
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import search


def _items():
    return [
        {"id": "frac:WellInfo", "kind": "class", "label": "井基本信息", "text": "井基本信息"},
        {"id": "frac:SegmentInfo", "kind": "class", "label": "段信息", "text": "段信息"},
    ]


class SearchCacheTests(unittest.TestCase):
    def test_concept_fingerprint_changes_with_content_and_version(self):
        items = _items()
        fp1 = search.concept_fingerprint(items, "1.0.0")
        fp2 = search.concept_fingerprint(items, "2.0.0")
        changed = [dict(items[0], text="井基本信息 修改"), items[1]]
        fp3 = search.concept_fingerprint(changed, "1.0.0")
        self.assertNotEqual(fp1, fp2)
        self.assertNotEqual(fp1, fp3)

    def test_embedding_cache_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "embedding_cache.json"
            vectors = [[1.0, 0.0], [0.0, 1.0]]
            search.write_embedding_cache(path, "abc123", vectors)
            loaded = search.read_embedding_cache(path)
        self.assertIsNotNone(loaded)
        fp, cached = loaded
        self.assertEqual(fp, "abc123")
        self.assertEqual(cached, vectors)

    def test_embed_items_cached_reuses_vectors_without_reembedding(self):
        items = _items()
        calls = {"n": 0}

        def fake_embed(texts, key, base, model=""):
            calls["n"] += 1
            return [[float(i + 1)] for i in range(len(texts))]

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "embedding_cache.json"
            with mock.patch.object(search, "embed_via_llm", side_effect=fake_embed):
                vectors, hit1 = search.embed_items_cached(items, "k", "https://e", "m", path, "1.0.0")
                vectors2, hit2 = search.embed_items_cached(items, "k", "https://e", "m", path, "1.0.0")
        self.assertFalse(hit1)
        self.assertTrue(hit2)
        self.assertEqual(calls["n"], 1)
        self.assertEqual(vectors, vectors2)


if __name__ == "__main__":
    unittest.main()
