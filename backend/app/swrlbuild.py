"""把领域包中的业务规则序列化为 SWRL 规则（结构化可判定部分自动生成）。"""

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, RDFS

from .config import ONTOLOGY_IRI

SWRL = Namespace("http://www.w3.org/2003/11/swrl#")


def _local(token: str) -> str:
    token = (token or "").strip()
    if ":" in token:
        token = token.split(":", 1)[1]
    return token


def _iri(token: str, frac: Namespace) -> URIRef:
    return URIRef(frac[_local(token)])


def count_swrl_rules(g: Graph) -> int:
    return sum(1 for _ in g.subjects(RDF.type, SWRL.Imp))


def build_swrl(gold, ontology_iri=ONTOLOGY_IRI) -> Graph:
    frac = Namespace(ontology_iri + "#")
    g = Graph()
    for prefix, ns in [("frac", frac), ("swrl", SWRL), ("rdf", RDF), ("rdfs", RDFS)]:
        g.bind(prefix, ns)

    declared_classes = {_local(c.iri) for c in gold.classes}

    def _new_var() -> BNode:
        v = BNode()
        g.add((v, RDF.type, SWRL.Variable))
        return v

    def _class_atom(class_iri: URIRef, var) -> BNode:
        atom = BNode()
        g.add((atom, RDF.type, SWRL.ClassAtom))
        g.add((atom, SWRL.classPredicate, class_iri))
        g.add((atom, SWRL.argument1, var))
        return atom

    def _individual_property_atom(prop_iri: URIRef, subject_var, object_var) -> BNode:
        atom = BNode()
        g.add((atom, RDF.type, SWRL.IndividualPropertyAtom))
        g.add((atom, SWRL.propertyPredicate, prop_iri))
        g.add((atom, SWRL.argument1, subject_var))
        g.add((atom, SWRL.argument2, object_var))
        return atom

    for rule in gold.rules:
        target_local = _local(rule.target_class)
        if not target_local:
            continue
        inputs = [_local(i) for i in (rule.inputs or []) if _local(i)]
        connecting_ops = [
            op
            for op in gold.object_properties
            if _local(op.domain) == target_local and _local(op.range) in inputs and _local(op.range) in declared_classes
        ]
        if not connecting_ops:
            continue

        imp = BNode()
        g.add((imp, RDF.type, SWRL.Imp))
        g.add((imp, RDFS.comment, Literal(f"{rule.rid} {rule.name}：{rule.logic}", lang="zh")))

        target_var = _new_var()
        body_atoms = []
        for op in connecting_ops:
            input_var = _new_var()
            body_atoms.append(_class_atom(_iri(op.range, frac), input_var))
            body_atoms.append(_individual_property_atom(_iri(op.code, frac), target_var, input_var))

        head_atoms = [_class_atom(_iri(rule.target_class, frac), target_var)]

        g.add((imp, SWRL.body, Collection(g, BNode(), body_atoms).uri))
        g.add((imp, SWRL.head, Collection(g, BNode(), head_atoms).uri))

    return g
