import unittest

from app.gold import GoldClass, GoldStandard
from app.search import cosine, local_embed, search_concepts


def _gold() -> GoldStandard:
    return GoldStandard(
        classes=[GoldClass("frac:WellInfo", "井基本信息"), GoldClass("frac:SegmentInfo", "段信息")],
        attributes=[],
        relations=[],
        rules=[],
        actions=[],
        object_properties=[],
    )


class SearchTests(unittest.TestCase):
    def test_local_embed_dimensions_consistent(self):
        vectors = local_embed(["井基本信息", "段信息", "压裂"])
        self.assertEqual(len(vectors), 3)
        dim = len(vectors[0])
        for v in vectors:
            self.assertEqual(len(v), dim)

    def test_cosine_extremes(self):
        self.assertAlmostEqual(cosine([1, 0, 0], [1, 0, 0]), 1.0, places=6)
        self.assertAlmostEqual(cosine([1, 0], [0, 1]), 0.0, places=6)

    def test_search_concepts_ranks_match_first(self):
        results = search_concepts(_gold(), "井基本信息", top_k=1)
        self.assertTrue(results)
        self.assertEqual(results[0]["id"], "frac:WellInfo")
        self.assertIn("score", results[0])

    def test_search_query_without_shared_chars_scores_zero(self):
        results = search_concepts(_gold(), "泵压异常", top_k=2)
        for r in results:
            self.assertLessEqual(r["score"], 0.05)


if __name__ == "__main__":
    unittest.main()
