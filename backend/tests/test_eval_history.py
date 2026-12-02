# -*- coding: utf-8 -*-
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.eval_history import compare_snapshots, list_snapshots, save_snapshot


def _evaluation(overall, schema_f1=0.9, coverage_f1=0.4):
    return {
        "overall": overall,
        "schema_f1": schema_f1,
        "coverage_f1": coverage_f1,
        "shacl_conforms": True,
        "coverage_rate": 0.3,
        "populated_fields": {"a": 1, "b": 1},
        "total_fields": 10,
        "conflict_count": 0,
        "yield": {"documents": 5},
    }


class EvalHistoryTests(unittest.TestCase):
    def test_save_list_and_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            old = save_snapshot("t", _evaluation(0.5), base_dir=base, version="1.0")
            new = save_snapshot("t", _evaluation(0.9), base_dir=base, version="1.1")
            snaps = list_snapshots("t", base_dir=base)
            self.assertEqual(len(snaps), 2)
            self.assertEqual(snaps[0]["id"], new["id"])
            result = compare_snapshots("t", old["id"], new["id"], base_dir=base)
            self.assertEqual(result["a"]["id"], old["id"])
            self.assertEqual(result["b"]["id"], new["id"])
            self.assertAlmostEqual(result["deltas"]["overall"], 0.4, places=4)


if __name__ == "__main__":
    unittest.main()
