"""端到端流水线：领域包加载 → 文档解析抽取 → OWL/SHACL/报告生成 → 导出。"""

import json
import sys
from pathlib import Path

from rdflib import Graph

from .config import DEFAULT_DOC_DIR, DEFAULT_GOLD_FILE, ensure_output_dir, safe_filename
from .docio import SUPPORTED_EXT, parse_document
from .docxio import Para
from .domain import DomainPackage, build_frac_package, load_package
from .evaluate import evaluate
from .extract import extract_entities, merge_records, normalize_extraction
from .owlbuild import build_ontology
from .report import build_report
from .shaclbuild import build_shacl
from .swrlbuild import build_swrl, count_swrl_rules

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def merge_wells(wells, root_id_field="well_id", child_id_field="stage_no"):
    """按主体标识合并多版文档：标量属性最新一版优先，冲突记录到 conflicts。"""
    merged = {}
    conflicts = []
    for w in wells:
        wid = w[root_id_field]
        if wid not in merged:
            base = dict(w)
            base["segments"] = list(w["segments"])
            base["sources"] = [w["source"]]
            merged[wid] = base
            continue
        base = merged[wid]
        base["sources"].append(w["source"])
        for key in w.keys():
            if key in ("segments", "source", "sources", "design_params", root_id_field):
                continue
            old, new = base.get(key), w.get(key)
            if old not in (None, "") and new not in (None, "") and old != new:
                conflicts.append(
                    {
                        "well": wid,
                        "field": key,
                        "values": [old, new],
                        "sources": [base["sources"][-2], w["source"]],
                    }
                )
                base[key] = new
            elif old in (None, "") and new not in (None, ""):
                base[key] = new
        seen = {s[child_id_field] for s in base["segments"] if child_id_field in s}
        for s in w["segments"]:
            if s.get(child_id_field) not in seen:
                base["segments"].append(s)
                seen.add(s[child_id_field])
    return list(merged.values()), conflicts


def resolve_package(domain_package=None, domain_package_path=None, gold_file=None) -> DomainPackage:
    if domain_package is not None:
        return domain_package if isinstance(domain_package, DomainPackage) else DomainPackage.from_dict(domain_package)
    if domain_package_path:
        return load_package(domain_package_path)
    return build_frac_package(gold_file or DEFAULT_GOLD_FILE)


def _blocks_text(blocks) -> str:
    lines = []
    for b in blocks:
        if isinstance(b, Para):
            lines.append(b.text)
        else:
            for r in getattr(b, "rows", []) or []:
                lines.append(" | ".join(r))
    return "\n".join(lines)


def _llm_abox_fallback(blocks, entities, pkg):
    from .llm import extract_abox_via_llm

    return extract_abox_via_llm(_blocks_text(blocks), entities, pkg.ontology_iri, pkg.prefix, gold=pkg.schema) or []


def run(
    domain_package=None,
    domain_package_path=None,
    doc_dir=None,
    gold_file=None,
    include_abox=True,
    use_llm_abox=False,
    weights=None,
) -> dict:
    pkg = resolve_package(domain_package, domain_package_path, gold_file)
    gold = pkg.schema
    doc_dir = Path(doc_dir or DEFAULT_DOC_DIR)

    wells = []
    files = []
    for ext in SUPPORTED_EXT:
        files.extend(doc_dir.glob(f"*{ext}"))
    files = sorted(files)
    gold_path = Path(DEFAULT_GOLD_FILE).resolve()
    entities = normalize_extraction(pkg.extraction)
    roots_by_key = {e.key: e for e in entities if e.root}
    child_keys = [e.key for e in entities if not e.root]
    doc_count = 0
    source_docs = []
    for f in files:
        if f.resolve() == gold_path:
            source_docs.append({"name": f.name, "status": "skipped_gold"})
            continue
        blocks = parse_document(f)
        recs = extract_entities(blocks, f.name, entities)
        llm_used = False
        if use_llm_abox:
            from .llm import merge_abox_records

            llm_recs = _llm_abox_fallback(blocks, entities, pkg)
            if not recs:
                recs = llm_recs
                llm_used = bool(recs)
            elif llm_recs:
                recs = merge_abox_records(recs, llm_recs, entities)
                llm_used = True
        if not recs:
            source_docs.append({"name": f.name, "status": "no_entity"})
            continue  # 无法识别主体（如数据字典/参考表），跳过
        doc_count += 1
        for rec in recs:
            root = roots_by_key.get(rec.get("_root"))
            if root is None or not rec.get(root.id_field):
                continue
            wells.append(rec)
            child_total = sum(len(rec.get(k, [])) for k in child_keys)
            source_docs.append({"name": f.name, "status": "llm" if llm_used else "ok", "segments": child_total})

    wells, conflicts = merge_records(wells, entities)
    graph = build_ontology(gold, wells if include_abox else None, pkg.ontology_iri, entities, version=pkg.version)
    swrl_graph = build_swrl(gold, pkg.ontology_iri)
    graph += swrl_graph

    out = ensure_output_dir()
    domain_out = out / pkg.id
    domain_out.mkdir(parents=True, exist_ok=True)
    prefix = safe_filename(pkg.id)
    owl_path = domain_out / f"{prefix}_ontology.owl"
    ttl_path = domain_out / f"{prefix}_ontology.ttl"
    rules_path = domain_out / f"{prefix}_rules.ttl"
    graph.serialize(destination=str(owl_path), format="xml")
    graph.serialize(destination=str(ttl_path), format="turtle")
    swrl_graph.serialize(destination=str(rules_path), format="turtle")

    shapes = build_shacl(gold, pkg.ontology_iri)
    shapes_path = domain_out / f"{prefix}_shapes.ttl"
    shapes.serialize(destination=str(shapes_path), format="turtle")

    report = build_report(gold, wells, entities)
    report["conflicts"] = conflicts
    report["conflict_count"] = len(conflicts)
    report_path = domain_out / f"{prefix}_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    shacl_result = {}
    try:
        from pyshacl import validate

        g_rt = Graph()
        g_rt.parse(str(owl_path))
        conforms, _, results_text = validate(g_rt, shacl_graph=shapes, inference="none")
        shacl_result = {"conforms": bool(conforms), "results_text": results_text[:3000]}
    except Exception as exc:
        shacl_result = {"error": str(exc)}

    evaluation = evaluate(
        gold,
        wells,
        graph,
        pkg.ontology_iri,
        shacl_result.get("conforms"),
        doc_count,
        entities,
        weights=weights,
    )

    intermediate = {
        "ontology_iri": pkg.ontology_iri,
        "prefix": pkg.prefix,
        "domain_id": pkg.id,
        "domain_name": pkg.name,
        "classes": [c.__dict__ for c in gold.classes],
        "attributes": [f.__dict__ for f in gold.attributes],
        "relations": [r.__dict__ for r in gold.relations],
        "rules": [r.__dict__ for r in gold.rules],
        "actions": [a.__dict__ for a in gold.actions],
        "object_properties": [op.__dict__ for op in gold.object_properties],
        "wells": [{k: v for k, v in w.items() if k != "_root"} for w in wells],
        "conflicts": conflicts,
    }
    json_path = domain_out / f"{prefix}_intermediate.json"
    json_path.write_text(json.dumps(intermediate, ensure_ascii=False, indent=2), encoding="utf-8")

    stats = {
        "domain": pkg.id,
        "documents": doc_count,
        "classes": len(gold.classes),
        "data_properties": len(gold.attributes),
        "relations": len(gold.relations),
        "rules": len(gold.rules),
        "actions": len(gold.actions),
        "swrl_rules": count_swrl_rules(swrl_graph),
        "triples": len(graph),
        "shacl_conforms": shacl_result.get("conforms"),
        "populated_fields": report["populated_field_count"],
        "total_fields": report["total_field_count"],
    }
    return {
        "domain": pkg.id,
        "stats": stats,
        "owl_file": str(owl_path),
        "ttl_file": str(ttl_path),
        "json_file": str(json_path),
        "shacl_file": str(shapes_path),
        "rules_file": str(rules_path),
        "report_file": str(report_path),
        "shacl_result": shacl_result,
        "evaluation": evaluation,
        "report": report,
        "intermediate": intermediate,
        "source_docs": source_docs,
        "doc_dir": str(doc_dir),
    }


def main():
    import argparse

    parser = argparse.ArgumentParser(description="领域文档 → 本体 → OWL")
    parser.add_argument("--doc-dir", default=str(DEFAULT_DOC_DIR))
    parser.add_argument("--gold-file", default=str(DEFAULT_GOLD_FILE))
    parser.add_argument("--domain-package", default=None, help="领域包 JSON 路径；缺省使用内置压裂领域包")
    parser.add_argument("--no-abox", action="store_true")
    args = parser.parse_args()

    result = run(
        domain_package_path=args.domain_package,
        doc_dir=args.doc_dir,
        gold_file=args.gold_file,
        include_abox=not args.no_abox,
    )
    print("统计：", json.dumps(result["stats"], ensure_ascii=False))
    print("OWL：", result["owl_file"])
    print("Turtle：", result["ttl_file"])
    print("SHACL：", result["shacl_file"])
    print("中间表示：", result["json_file"])


if __name__ == "__main__":
    main()
