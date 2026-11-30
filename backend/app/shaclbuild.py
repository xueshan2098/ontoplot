"""从金标属性生成 SHACL 校验形状。"""

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, XSD

from .config import ONTOLOGY_IRI

SH = Namespace("http://www.w3.org/ns/shacl#")

DATATYPE_URIS = {
    "xsd:string": XSD.string,
    "xsd:integer": XSD.integer,
    "xsd:decimal": XSD.decimal,
}


def _iri(token: str, frac: Namespace) -> URIRef:
    token = (token or "").strip()
    if ":" in token:
        token = token.split(":", 1)[1]
    return URIRef(frac[token])


def _range_literal(value, datatype: str):
    if datatype == "xsd:integer":
        return Literal(int(value), datatype=XSD.integer)
    return Literal(float(value), datatype=XSD.decimal)


def build_shacl(gold, ontology_iri=ONTOLOGY_IRI) -> Graph:
    frac = Namespace(ontology_iri + "#")
    g = Graph()
    g.bind("frac", frac)
    g.bind("sh", SH)
    g.bind("xsd", XSD)

    by_class: dict = {}
    for f in gold.attributes:
        by_class.setdefault(f.class_iri, []).append(f)

    for c in gold.classes:
        fields = by_class.get(c.iri, [])
        if not fields:
            continue
        shape = URIRef(frac[c.iri.split(":")[-1] + "Shape"])
        g.add((shape, RDF.type, SH.NodeShape))
        g.add((shape, SH.targetClass, _iri(c.iri, frac)))
        for f in fields:
            node = BNode()
            g.add((shape, SH.property, node))
            g.add((node, SH.path, URIRef(frac[f.code])))
            g.add((node, SH.datatype, DATATYPE_URIS.get(f.datatype, XSD.string)))
            g.add((node, SH.maxCount, Literal(1)))
            if f.is_key:
                g.add((node, SH.minCount, Literal(1)))
            if f.definition:
                g.add((node, SH.description, Literal(f.definition, lang="zh")))
            if f.datatype in ("xsd:decimal", "xsd:integer"):
                if f.value_min is not None:
                    g.add((node, SH.minInclusive, _range_literal(f.value_min, f.datatype)))
                if f.value_max is not None:
                    g.add((node, SH.maxInclusive, _range_literal(f.value_max, f.datatype)))
    return g
