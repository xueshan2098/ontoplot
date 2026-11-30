"""从 OWL 文件解析出可供浏览的结构化摘要（类/对象属性/数据属性/个体）。"""

import re
from pathlib import Path

from rdflib import BNode, Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS


_META_CLASSES = {
    OWL.Class,
    OWL.ObjectProperty,
    OWL.DatatypeProperty,
    OWL.AnnotationProperty,
    OWL.Ontology,
    OWL.NamedIndividual,
    RDF.Property,
    RDFS.Resource,
}

_STRUCTURAL_CLASS_LOCALS = {"SemanticEntity", "Evaluation", "BusinessRule", "BusinessAction"}


def _local(term) -> str:
    s = str(term)
    return s.split("#")[-1].split("/")[-1]


def _nat_key(s) -> tuple:
    """自然排序键：R02 < R10 < R11（数字部分按数值比较）。"""
    return tuple(int(p) if p.isdigit() else p for p in re.split(r"(\d+)", (s or "")))


def _label(g: Graph, iri) -> str:
    for o in g.objects(iri, RDFS.label):
        return str(o)
    return _local(iri)


def _comment(g: Graph, iri) -> str:
    for o in g.objects(iri, RDFS.comment):
        return str(o)
    return ""


def _one(g: Graph, s, p) -> str:
    for o in g.objects(s, p):
        return str(o)
    return ""


def _ann_value(g: Graph, s, local_name: str) -> str:
    for p, o in g.predicate_objects(s):
        if isinstance(p, URIRef) and _local(p) == local_name:
            return str(o)
    return ""


def parse_owl_summary(path) -> dict:
    """解析 OWL/RDF 文件，返回类、对象属性、数据属性与个体的结构化摘要。"""
    g = Graph()
    g.parse(str(path))

    classes = []
    for s in g.subjects(RDF.type, OWL.Class):
        if _local(s) in _STRUCTURAL_CLASS_LOCALS:
            continue
        classes.append(
            {
                "iri": str(s),
                "label": _label(g, s),
                "definition": _comment(g, s),
            }
        )

    object_properties = []
    for s in g.subjects(RDF.type, OWL.ObjectProperty):
        object_properties.append(
            {
                "iri": str(s),
                "label": _label(g, s),
                "domain": _one(g, s, RDFS.domain),
                "range": _one(g, s, RDFS.range),
            }
        )

    data_properties = []
    for s in g.subjects(RDF.type, OWL.DatatypeProperty):
        data_properties.append(
            {
                "iri": str(s),
                "label": _label(g, s),
                "domain": _one(g, s, RDFS.domain),
                "range": _one(g, s, RDFS.range),
            }
        )

    type_map: dict = {}
    for s, o in g.subject_objects(RDF.type):
        if not isinstance(s, (URIRef, BNode)):
            continue
        if o in _META_CLASSES:
            continue
        type_map.setdefault(str(s), []).append(str(o))
    individuals = [{"iri": iri, "types": sorted(types)} for iri, types in sorted(type_map.items())]

    rule_cls = None
    action_cls = None
    for s in g.subjects(RDF.type, OWL.Class):
        loc = _local(s)
        if loc == "BusinessRule":
            rule_cls = s
        elif loc == "BusinessAction":
            action_cls = s

    rules = []
    actions = []
    for s, o in g.subject_objects(RDF.type):
        if rule_cls is not None and o == rule_cls:
            rules.append(
                {
                    "rid": _ann_value(g, s, "ruleId") or _local(s),
                    "name": _label(g, s),
                    "rule_type": _ann_value(g, s, "ruleType"),
                    "logic": _ann_value(g, s, "ruleLogic"),
                    "output": _ann_value(g, s, "ruleOutput"),
                    "target_class": _ann_value(g, s, "targetClass"),
                }
            )
        elif action_cls is not None and o == action_cls:
            actions.append(
                {
                    "aid": _ann_value(g, s, "actionId") or _local(s),
                    "name": _label(g, s),
                    "action_type": _ann_value(g, s, "actionType"),
                    "trigger_rule": _ann_value(g, s, "triggerRule"),
                    "trigger_condition": _ann_value(g, s, "triggerCondition"),
                    "content": _ann_value(g, s, "actionContent"),
                    "target_class": _ann_value(g, s, "targetClass"),
                }
            )

    rules = sorted(rules, key=lambda r: _nat_key(r["rid"]))
    actions = sorted(actions, key=lambda a: _nat_key(a["aid"]))

    def by_label(items):
        return sorted(items, key=lambda x: (x["label"], x["iri"]))

    return {
        "triples": len(g),
        "classes": by_label(classes),
        "object_properties": by_label(object_properties),
        "data_properties": by_label(data_properties),
        "individuals": individuals,
        "rules": rules,
        "actions": actions,
        "counts": {
            "classes": len(classes),
            "object_properties": len(object_properties),
            "data_properties": len(data_properties),
            "individuals": len(individuals),
            "rules": len(rules),
            "actions": len(actions),
        },
    }


def list_owl_files(output_dir, domain_id: str) -> list:
    """列出某领域产物目录下的本体文件（.owl / .ttl，排除 SHACL 与 SWRL）。"""
    domain_out = Path(output_dir) / domain_id
    if not domain_out.exists():
        return []
    names = [f.name for f in domain_out.glob("*.owl")]
    names += [f.name for f in domain_out.glob("*.ttl") if not f.name.endswith(("_shapes.ttl", "_rules.ttl"))]
    files = []
    for name in sorted(set(names)):
        p = domain_out / name
        files.append({"name": name, "size": p.stat().st_size})
    return files
