import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

from app.reasoner import _find_java, _new_triples, filter_invalid_triples, reason_external, reason_in_memory

EX = Namespace("https://example.org/test#")


def _sample_graph() -> Graph:
    g = Graph()
    g.bind("ex", EX)
    g.add((EX.A, RDFS.subClassOf, EX.B))
    g.add((EX.a, RDF.type, EX.A))
    return g


class ReasonerTests(unittest.TestCase):
    def test_rdfs_reasoning_derives_subclass_type(self):
        g = _sample_graph()
        inferred = reason_in_memory(g, "rdfs")
        self.assertIn((EX.a, RDF.type, EX.B), inferred)

    def test_owl_rl_profile_runs(self):
        g = _sample_graph()
        inferred = reason_in_memory(g, "owl_rl")
        self.assertIn((EX.a, RDF.type, EX.B), inferred)

    @unittest.skipUnless(_find_java(), "requires Java")
    def test_hermit_consistency_check(self):
        result = reason_external(_sample_graph(), "hermit")
        self.assertTrue(result.get("available"))
        self.assertIn("consistent", result)
        self.assertTrue(result["consistent"])

    def test_find_java_prefers_highest_jdk_over_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            java_home = root / "Java"
            for name in ("jdk-11.0.2", "jdk-24"):
                (java_home / name / "bin").mkdir(parents=True, exist_ok=True)
                (java_home / name / "bin" / "java.exe").write_bytes(b"")
            path_java = str(java_home / "jdk-11.0.2" / "bin" / "java.exe")
            with mock.patch.dict(
                os.environ, {"ProgramFiles": str(root), "ProgramFiles(x86)": str(root)}, clear=False
            ), mock.patch("app.reasoner.shutil.which", return_value=path_java):
                found = _find_java()
            self.assertEqual(
                Path(found).resolve(), (java_home / "jdk-24" / "bin" / "java.exe").resolve()
            )

    def test_new_triples_counts_only_new(self):
        base = Graph()
        inferred = Graph()
        base.add((EX.A, RDFS.subClassOf, EX.B))
        inferred.add((EX.A, RDFS.subClassOf, EX.B))
        inferred.add((EX.B, RDFS.subClassOf, EX.C))
        self.assertEqual(_new_triples(base, inferred), 1)

    def test_filter_invalid_triples_removes_literal_subjects(self):
        g = Graph()
        g.add((EX.A, RDFS.label, Literal("合法主语为 IRI")))
        g.add((Literal("非法主语"), RDF.type, RDFS.Resource))
        g.add((Literal("另一个非法主语"), RDFS.label, Literal("x")))
        removed = filter_invalid_triples(g)
        self.assertEqual(removed, 2)
        self.assertEqual(len(g), 1)
        self.assertIn((EX.A, RDFS.label, Literal("合法主语为 IRI")), g)


if __name__ == "__main__":
    unittest.main()
