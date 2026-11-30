"""金标对齐评估：schema 完整性 + 数据填充覆盖 + 文档产出 + SHACL 一致性。"""

from rdflib import Namespace
from rdflib.namespace import OWL, RDF

from .extract import iter_records
from .report import build_report

STRUCTURAL_CLASS_NAMES = ["SemanticEntity", "Evaluation", "BusinessRule", "BusinessAction"]
DEFAULT_WEIGHTS = {"schema": 0.5, "coverage": 0.35, "shacl": 0.15}


def _local(term) -> str:
    return str(term).split("#")[-1].split("/")[-1]


def _prf(expected, found) -> dict:
    expected = {e.split(":")[-1] for e in expected}
    found = set(found)
    tp = len(expected & found)
    fp = len(found - expected)
    fn = len(expected - found)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "expected": len(expected),
        "found": len(found),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate(
    gold,
    wells,
    graph,
    ontology_iri,
    shacl_conforms=None,
    doc_count=0,
    model=None,
    weights: dict | None = None,
) -> dict:
    frac = Namespace(ontology_iri + "#")
    w = {**DEFAULT_WEIGHTS, **(weights or {})}

    expected_classes = [c.iri for c in gold.classes] + STRUCTURAL_CLASS_NAMES
    found_classes = {_local(s) for s in graph.subjects(RDF.type, OWL.Class)}
    found_dp = {_local(s) for s in graph.subjects(RDF.type, OWL.DatatypeProperty)}
    found_op = {_local(s) for s in graph.subjects(RDF.type, OWL.ObjectProperty)}
    found_rules = {_local(s) for s in graph.subjects(RDF.type, frac.BusinessRule)}
    found_actions = {_local(s) for s in graph.subjects(RDF.type, frac.BusinessAction)}

    schema = {
        "classes": _prf(expected_classes, found_classes),
        "data_properties": _prf([f.code for f in gold.attributes], found_dp),
        "object_properties": _prf([op.code for op in gold.object_properties], found_op),
        "rules": _prf([r.rid for r in gold.rules], found_rules),
        "actions": _prf([a.aid for a in gold.actions], found_actions),
    }

    report = build_report(gold, wells, model)
    coverage = report["coverage"]
    populated_fields = {k: v for k, v in coverage.items() if v["populated"] > 0}
    coverage_rate = round(len(populated_fields) / len(coverage), 4) if coverage else 0.0
    tp = len(populated_fields)
    fn = len(coverage) - tp
    fp = 0  # 抽取以金标属性集合为约束，不会产出金标之外的属性
    coverage_precision = tp / (tp + fp) if (tp + fp) else 1.0
    coverage_recall = tp / (tp + fn) if (tp + fn) else 1.0
    coverage_f1 = (
        2 * coverage_precision * coverage_recall / (coverage_precision + coverage_recall)
        if (coverage_precision + coverage_recall)
        else 0.0
    )

    def _field_status(in_ontology: bool, populated: bool) -> tuple[str, str, str]:
        if in_ontology and populated:
            return "covered", "本体已定义且文档已抽取到值", ""
        if in_ontology and not populated:
            return (
                "defined_unpopulated",
                "本体已定义，但文档中未抽取到值",
                "检查 extraction 中该属性的列映射/表定位（needles、column、row_contains）",
            )
        return (
            "missing_in_ontology",
            "本体未定义该属性",
            "在领域包 schema.attributes 中补充该属性定义",
        )

    field_alignment = []
    for code, c in coverage.items():
        in_ontology = code in found_dp
        populated = c["populated"] > 0
        status, reason, suggestion = _field_status(in_ontology, populated)
        field_alignment.append(
            {
                "code": code,
                "name": c["name"],
                "class": c["class"],
                "in_ontology": in_ontology,
                "populated": populated,
                "total": c["total"],
                "status": status,
                "reason": reason,
                "suggestion": suggestion,
            }
        )
    uncovered_fields = [
        {
            "code": f["code"],
            "name": f["name"],
            "class": f["class"],
            "status": f["status"],
            "reason": f["reason"],
            "suggestion": f["suggestion"],
        }
        for f in field_alignment
        if f["status"] != "covered"
    ]

    if isinstance(model, list):
        entities = model
        counts = {}
        for ent, _ in iter_records(wells, entities):
            counts[ent.key] = counts.get(ent.key, 0) + 1
        entity_counts = {e.key: counts.get(e.key, 0) for e in entities}
        root_count = sum(counts.get(e.key, 0) for e in entities if e.root)
        child_count = sum(counts.get(e.key, 0) for e in entities if not e.root)
    else:
        root_count = len(wells)
        child_count = sum(len(w.get("segments", [])) for w in wells)
        entity_counts = {"root": root_count, "segments": child_count}
    schema_f1 = round(sum(v["f1"] for v in schema.values()) / len(schema), 4)
    coverage_f1 = round(coverage_f1, 4)
    shacl_ok = 1.0 if shacl_conforms else 0.0
    overall = round(w["schema"] * schema_f1 + w["coverage"] * coverage_f1 + w["shacl"] * shacl_ok, 4)
    formula = (
        f"overall = {w['schema']}*schema_f1 + {w['coverage']}*coverage_f1 + {w['shacl']}*shacl_ok"
    )

    return {
        "overall": overall,
        "formula": formula,
        "weights": w,
        "schema": schema,
        "schema_f1": schema_f1,
        "coverage_f1": coverage_f1,
        "field_alignment": field_alignment,
        "uncovered_fields": uncovered_fields,
        "coverage_rate": coverage_rate,
        "populated_fields": populated_fields,
        "total_fields": len(coverage),
        "conflicts": report.get("conflicts", []),
        "conflict_count": report.get("conflict_count", 0),
        "yield": {
            "documents": doc_count,
            "root_entities": root_count,
            "child_entities": child_count,
            "entities": entity_counts,
        },
        "shacl_conforms": shacl_conforms,
    }
