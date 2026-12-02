"""端到端流水线：领域包加载 → 文档解析抽取 → OWL/SHACL/报告生成 → 导出。"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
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
from .shaclreport import parse_shacl_report
from .swrlbuild import build_swrl, count_swrl_rules

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


ABOX_MAX_CHARS = 8000
ABOX_MAX_SOURCE_CHARS = 100_000
ABOX_MAX_WORKERS = 3


def validate_shacl(data_graph, shapes_graph) -> dict:
    """运行 pyshacl 并返回结构化校验结果（conforms / violations / results_text）。"""
    from pyshacl import validate

    conforms, results_graph, results_text = validate(data_graph, shacl_graph=shapes_graph, inference="none")
    return {
        "conforms": bool(conforms),
        "violations": parse_shacl_report(results_graph),
        "results_text": (results_text or "")[:3000],
    }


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


def _llm_abox_fallback(text, entities, pkg):
    from .llm import extract_abox_via_llm

    return extract_abox_via_llm(text, entities, pkg.ontology_iri, pkg.prefix, gold=pkg.schema) or []


def _plan_abox(recs, blocks, use_llm_abox):
    """决定单个文档是否走 LLM 补全，并返回截断后的文本。

    仅当：勾选了 LLM 补全、规则抽取没有产出实例、且文档文本不超过跳过阈值时才调用 LLM。
    返回 (llm_text, llm_skipped)；llm_text 为 None 表示不调用 LLM。
    """
    if not use_llm_abox or recs:
        return None, False
    text = _blocks_text(blocks)
    if len(text) > ABOX_MAX_SOURCE_CHARS:
        return None, True
    return text[:ABOX_MAX_CHARS], False


def _run_llm_abox_batch(tasks, entities, pkg, max_workers=ABOX_MAX_WORKERS):
    """有界并发地执行 LLM 实例补全，返回 {任务序号: 记录列表}。"""
    if not tasks:
        return {}

    def _run(task):
        idx, text = task
        return idx, _llm_abox_fallback(text, entities, pkg)

    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for idx, recs in executor.map(_run, tasks):
            results[idx] = recs
    return results


def _accept_records(recs, roots_by_key, child_keys, wells):
    """把通过根实体校验的记录追加到 wells，返回 (采纳主体数, 子项总数)。"""
    roots = 0
    segments = 0
    for rec in recs:
        root = roots_by_key.get(rec.get("_root"))
        if root is None or not rec.get(root.id_field):
            continue
        wells.append(rec)
        roots += 1
        segments += sum(len(rec.get(k, [])) for k in child_keys)
    return roots, segments


def _finalize_documents(plan, llm_results, roots_by_key, child_keys):
    """按文档生成最终来源状态：只有实际采纳了根主体的文档才算“已识别”。"""
    wells = []
    doc_count = 0
    source_docs = []
    for idx, item in enumerate(plan):
        if item["skip_gold"]:
            source_docs.append({"name": item["name"], "status": "skipped_gold"})
            continue
        recs = item["recs"]
        if not recs and item["llm_text"] is not None and not item["llm_skipped"]:
            recs = llm_results.get(idx) or []
        roots, segments = _accept_records(recs, roots_by_key, child_keys, wells)
        if roots == 0:
            status = "llm_skipped" if item["llm_skipped"] else "no_entity"
            source_docs.append({"name": item["name"], "status": status})
            continue
        doc_count += 1
        used_llm = bool(not item["recs"] and item["llm_text"] is not None and not item["llm_skipped"])
        status = "llm" if used_llm else "ok"
        source_docs.append({"name": item["name"], "status": status, "roots": roots, "segments": segments})
    return wells, doc_count, source_docs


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

    files = []
    for ext in SUPPORTED_EXT:
        files.extend(doc_dir.glob(f"*{ext}"))
    files = sorted(files)
    gold_path = Path(DEFAULT_GOLD_FILE).resolve()
    entities = normalize_extraction(pkg.extraction)
    roots_by_key = {e.key: e for e in entities if e.root}
    child_keys = [e.key for e in entities if not e.root]

    plan = []
    for f in files:
        if f.resolve() == gold_path:
            plan.append({"name": f.name, "skip_gold": True})
            continue
        blocks = parse_document(f)
        recs = extract_entities(blocks, f.name, entities)
        llm_text, llm_skipped = _plan_abox(recs, blocks, use_llm_abox)
        plan.append(
            {
                "name": f.name,
                "skip_gold": False,
                "recs": recs,
                "llm_text": llm_text,
                "llm_skipped": llm_skipped,
            }
        )

    pending = [
        (idx, item["llm_text"])
        for idx, item in enumerate(plan)
        if not item["skip_gold"] and item["llm_text"] is not None
    ]
    llm_results = _run_llm_abox_batch(pending, entities, pkg) if pending else {}

    wells, doc_count, source_docs = _finalize_documents(plan, llm_results, roots_by_key, child_keys)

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
        g_rt = Graph()
        g_rt.parse(str(owl_path))
        shacl_result = validate_shacl(g_rt, shapes)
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
