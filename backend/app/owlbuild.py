"""用 rdflib 构建本体 OWL，命名空间与建模结构均由领域包决定。"""

from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

from .config import ONTOLOGY_IRI

DATATYPE_URIS = {
    "xsd:string": XSD.string,
    "xsd:integer": XSD.integer,
    "xsd:decimal": XSD.decimal,
}

DEFAULT_MODEL = {
    "root_class": "frac:WellInfo",
    "root_prefix": "well_",
    "root_id_field": "well_id",
    "child_class": "frac:SegmentInfo",
    "child_id_field": "stage_no",
    "link_property": "hasStage",
}


def _iri(token: str, frac: Namespace) -> URIRef:
    token = (token or "").strip()
    if ":" in token:
        token = token.split(":", 1)[1]
    return URIRef(frac[token])


def _safe_id(value) -> str:
    return quote(str(value).strip(), safe="_")


def _declare_ann(g: Graph, local: str, label_zh: str, frac: Namespace):
    p = URIRef(frac[local])
    g.add((p, RDF.type, OWL.AnnotationProperty))
    g.add((p, RDFS.label, Literal(label_zh, lang="zh")))
    return p


def build_ontology(gold, wells=None, ontology_iri=ONTOLOGY_IRI, entities=None, version: str = "") -> Graph:
    frac = Namespace(ontology_iri + "#")
    g = Graph()
    for prefix, ns in [("frac", frac), ("owl", OWL), ("rdf", RDF), ("rdfs", RDFS), ("xsd", XSD)]:
        g.bind(prefix, ns)

    ont = URIRef(ontology_iri)
    g.add((ont, RDF.type, OWL.Ontology))
    g.add((ont, RDFS.label, Literal("业务领域本体", lang="zh")))
    if version:
        g.add((ont, OWL.versionInfo, Literal(version)))

    ann_phase = _declare_ann(g, "phase", "覆盖环节", frac)
    ann_layer = _declare_ann(g, "layer", "层次分类", frac)
    ann_code = _declare_ann(g, "fieldCode", "属性代码", frac)
    ann_unit = _declare_ann(g, "unit", "单位", frac)
    ann_rule = _declare_ann(g, "extractRule", "映射/提取规则", frac)

    semantic = URIRef(frac["SemanticEntity"])
    evaluation = URIRef(frac["Evaluation"])
    g.add((semantic, RDF.type, OWL.Class))
    g.add((semantic, RDFS.label, Literal("建模语义层实体", lang="zh")))
    g.add((evaluation, RDF.type, OWL.Class))
    g.add((evaluation, RDFS.label, Literal("业务评价", lang="zh")))

    # 1) 类（含领域包中声明的来源/依赖类）
    for c in gold.classes:
        ci = _iri(c.iri, frac)
        g.add((ci, RDF.type, OWL.Class))
        g.add((ci, RDFS.label, Literal(c.zh, lang="zh")))
        if c.attribute_items:
            g.add((ci, RDFS.comment, Literal(f"属性项：{c.attribute_items}", lang="zh")))
        if c.definition:
            g.add((ci, RDFS.comment, Literal(c.definition, lang="zh")))
        if c.phase:
            g.add((ci, ann_phase, Literal(c.phase)))
        if c.layer:
            g.add((ci, ann_layer, Literal(c.layer)))
            parent = evaluation if c.layer == "业务评价层" else semantic
            g.add((ci, RDFS.subClassOf, parent))

    # 2) 数据属性
    dt_map = {}
    for f in gold.attributes:
        pi = URIRef(frac[f.code])
        dt_map[f.code] = f.datatype
        g.add((pi, RDF.type, OWL.DatatypeProperty))
        g.add((pi, RDFS.label, Literal(f.name, lang="zh")))
        g.add((pi, ann_code, Literal(f.code)))
        if f.definition:
            g.add((pi, RDFS.comment, Literal(f.definition, lang="zh")))
        if f.unit:
            g.add((pi, ann_unit, Literal(f.unit)))
        if f.class_iri:
            g.add((pi, RDFS.domain, _iri(f.class_iri, frac)))
        g.add((pi, RDFS.range, DATATYPE_URIS.get(f.datatype, XSD.string)))
        if f.extract_rule:
            g.add((pi, ann_rule, Literal(f.extract_rule, lang="zh")))

    # 3) 对象属性（由领域包声明）
    op_iris = {}
    for op in gold.object_properties:
        oi = URIRef(frac[op.code])
        op_iris[op.code] = oi
        g.add((oi, RDF.type, OWL.ObjectProperty))
        g.add((oi, RDFS.label, Literal(op.label, lang="zh")))
        if op.domain:
            g.add((oi, RDFS.domain, _iri(op.domain, frac)))
        if op.range:
            g.add((oi, RDFS.range, _iri(op.range, frac)))
        if op.meaning:
            g.add((oi, RDFS.comment, Literal(op.meaning, lang="zh")))
    for op in gold.object_properties:
        if op.inverse_of and op.inverse_of in op_iris:
            g.add((op_iris[op.code], OWL.inverseOf, op_iris[op.inverse_of]))

    # 4) 业务规则与业务动作（结构化表达）
    rule_cls = URIRef(frac["BusinessRule"])
    action_cls = URIRef(frac["BusinessAction"])
    g.add((rule_cls, RDF.type, OWL.Class))
    g.add((rule_cls, RDFS.label, Literal("业务规则", lang="zh")))
    g.add((action_cls, RDF.type, OWL.Class))
    g.add((action_cls, RDFS.label, Literal("业务动作", lang="zh")))

    p_rule_id = _declare_ann(g, "ruleId", "规则编号", frac)
    p_rule_type = _declare_ann(g, "ruleType", "规则类型", frac)
    p_rule_logic = _declare_ann(g, "ruleLogic", "规则判定逻辑", frac)
    p_rule_output = _declare_ann(g, "ruleOutput", "输出结果", frac)
    p_target = _declare_ann(g, "targetClass", "对应业务评价类", frac)
    for r in gold.rules:
        ri = URIRef(frac[r.rid])
        g.add((ri, RDF.type, rule_cls))
        g.add((ri, RDFS.label, Literal(r.name, lang="zh")))
        g.add((ri, p_rule_id, Literal(r.rid)))
        g.add((ri, p_rule_type, Literal(r.rule_type, lang="zh")))
        g.add((ri, p_rule_logic, Literal(r.logic, lang="zh")))
        g.add((ri, p_rule_output, Literal(r.output, lang="zh")))
        if r.target_class:
            g.add((ri, p_target, Literal(r.target_class, lang="zh")))

    p_action_id = _declare_ann(g, "actionId", "动作编号", frac)
    p_trigger = _declare_ann(g, "triggerRule", "触发规则编号", frac)
    p_condition = _declare_ann(g, "triggerCondition", "触发条件", frac)
    p_action_type = _declare_ann(g, "actionType", "动作类型", frac)
    p_content = _declare_ann(g, "actionContent", "动作内容", frac)
    for a in gold.actions:
        ai = URIRef(frac[a.aid])
        g.add((ai, RDF.type, action_cls))
        g.add((ai, RDFS.label, Literal(a.name, lang="zh")))
        g.add((ai, p_action_id, Literal(a.aid)))
        g.add((ai, p_trigger, Literal(a.trigger_rule)))
        g.add((ai, p_condition, Literal(a.trigger_condition, lang="zh")))
        g.add((ai, p_action_type, Literal(a.action_type, lang="zh")))
        g.add((ai, p_content, Literal(a.content, lang="zh")))
        if a.target_class:
            g.add((ai, p_target, Literal(a.target_class, lang="zh")))

    # 5) 实例（ABox，可选，类型化字面量）
    def add_dp(subj, code, value):
        datatype = dt_map.get(code, "xsd:string")
        s = str(value)
        if datatype == "xsd:integer":
            try:
                lit = Literal(int(float(s)), datatype=XSD.integer)
            except (TypeError, ValueError):
                return
        elif datatype == "xsd:decimal":
            try:
                lit = Literal(Decimal(s), datatype=XSD.decimal)
            except (InvalidOperation, TypeError, ValueError):
                return
        else:
            lit = Literal(s, datatype=DATATYPE_URIS.get(datatype, XSD.string))
        g.add((subj, URIRef(frac[code]), lit))

    field_codes = {f.code for f in gold.attributes}
    field_by_code = {f.code: f for f in gold.attributes}
    emitted_dp = set()
    entities = entities or []
    children_by_parent: dict = {}
    for e in entities:
        if not e.root and e.parent:
            children_by_parent.setdefault(e.parent, []).append(e)

    def _id_valid(entity, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return False
        field = field_by_code.get(entity.id_field)
        if field is not None and field.datatype in ("xsd:decimal", "xsd:integer"):
            try:
                float(str(value))
            except (TypeError, ValueError):
                return False
        return True

    def emit(entity, record, parent_iri, parent_local):
        id_value = record.get(entity.id_field)
        if not _id_valid(entity, id_value):
            return
        cid = _safe_id(id_value)
        local = (entity.prefix or "doc_") + cid if parent_local is None else (
            parent_local + ("_s" if entity.key == "segments" else "_" + entity.key) + cid
        )
        inst = URIRef(frac[local])
        g.add((inst, RDF.type, _iri(entity.class_iri, frac)))
        if parent_iri is not None and entity.link_property:
            g.add((parent_iri, URIRef(frac[entity.link_property]), inst))
        for k, v in record.items():
            if k in field_codes and v not in (None, ""):
                code_uri = URIRef(frac[k])
                if (inst, code_uri) in emitted_dp:
                    continue
                emitted_dp.add((inst, code_uri))
                add_dp(inst, k, v)
        for child in children_by_parent.get(entity.key, []):
            for crec in record.get(child.key) or []:
                emit(child, crec, inst, local)

    for entity in entities:
        if not entity.root:
            continue
        for w in wells or []:
            if w.get("_root") is not None and w.get("_root") != entity.key:
                continue
            emit(entity, w, None, None)

    return g
