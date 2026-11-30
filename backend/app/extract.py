"""领域无关的抽取器：按领域包中的抽取配置执行（支持多实体/多表）。"""

import re
from dataclasses import dataclass, field
from typing import Optional

from .docxio import Para, Table


@dataclass
class EntityExtraction:
    key: str
    class_iri: str
    id_field: str
    root: bool = False
    parent: Optional[str] = None
    link_property: str = ""
    prefix: str = ""
    filename_patterns: dict = field(default_factory=dict)
    fallback_patterns: dict = field(default_factory=dict)
    meta_fields: list = field(default_factory=list)
    table_fields: list = field(default_factory=list)
    kv_tables: list = field(default_factory=list)
    tables: list = field(default_factory=list)


def normalize_extraction(extraction: dict) -> list:
    """把旧「根+子」配置或新「entities」配置统一为 EntityExtraction 列表。"""
    extraction = extraction or {}
    if extraction.get("entities"):
        out = []
        for e in extraction["entities"]:
            id_from = e.get("id_from") or {}
            fields_cfg = e.get("fields") or {}
            out.append(
                EntityExtraction(
                    key=e.get("key") or e.get("class_iri", "doc:Document").split(":")[-1],
                    class_iri=e.get("class_iri", "doc:Document"),
                    id_field=e.get("id_field", "id"),
                    root=bool(e.get("root", False)),
                    parent=e.get("parent"),
                    link_property=e.get("link_property", ""),
                    prefix=e.get("prefix", ""),
                    filename_patterns=id_from.get("filename_patterns") or {},
                    fallback_patterns=id_from.get("fallback_patterns") or {},
                    meta_fields=fields_cfg.get("meta_fields") or [],
                    table_fields=fields_cfg.get("table_fields") or [],
                    kv_tables=fields_cfg.get("kv_tables") or [],
                    tables=e.get("tables") or [],
                )
            )
        return out

    model = extraction.get("model") or {}
    well = extraction.get("well") or {}
    segments = extraction.get("segments") or []
    root = EntityExtraction(
        key="well",
        class_iri=model.get("root_class", "doc:Document"),
        id_field=model.get("root_id_field", "id"),
        root=True,
        prefix=model.get("root_prefix", "doc_"),
        filename_patterns=well.get("filename_patterns") or {},
        fallback_patterns=well.get("fallback_patterns") or {},
        meta_fields=well.get("meta_fields") or [],
        table_fields=well.get("table_fields") or [],
        kv_tables=well.get("kv_tables") or [],
    )
    out = [root]
    child_class = model.get("child_class")
    if child_class:
        out.append(
            EntityExtraction(
                key="segments",
                class_iri=child_class,
                id_field=model.get("child_id_field", "id"),
                parent="well",
                link_property=model.get("link_property", ""),
                prefix=model.get("root_prefix", "doc_"),
                tables=segments,
            )
        )
    return out


def _all_text(blocks) -> str:
    parts = []
    for b in blocks:
        if isinstance(b, Para):
            parts.append(b.text)
        else:
            for r in b.rows:
                parts.append(" ".join(r))
    return "\n".join(parts)


def _to_float(val):
    if val is None:
        return None
    val = str(val).strip().replace("，", ",")
    if val in ("", "/", "-", "—"):
        return None
    m = re.search(r"-?\d+(?:\.\d+)?", val.replace(",", ""))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _find_table(blocks, needles):
    for b in blocks:
        if isinstance(b, Table) and b.rows:
            head = " ".join(" ".join(r) for r in b.rows[:3])
            if any(n in head for n in needles):
                return b
    return None


def _stage_no(cell):
    m = re.search(r"(\d+)", str(cell))
    return int(m.group(1)) if m else None


def _cell_id(cell):
    s = str(cell).strip()
    if not s:
        return None
    if re.fullmatch(r"\d+", s):
        return int(s)
    if re.search(r"[A-Za-z]", s) and re.search(r"\d", s):
        return s
    m = re.search(r"\d+", s)
    if m:
        return int(m.group(0))
    return None


def extract_well(blocks, filename, well_cfg) -> dict:
    text = _all_text(blocks)
    out = {}

    for code, pattern in (well_cfg.get("filename_patterns") or {}).items():
        m = re.match(pattern, filename or "")
        if m:
            out[code] = m.group(1)

    for code, pattern in (well_cfg.get("fallback_patterns") or {}).items():
        if not out.get(code):
            m = re.search(pattern, text)
            if m:
                out[code] = m.group(1).strip()

    for mf in well_cfg.get("meta_fields", []):
        m = re.search(mf["pattern"], text)
        if not m:
            continue
        val = m.group(1).strip()
        out[mf["code"]] = _to_float(val) if mf.get("numeric") else val

    for tf in well_cfg.get("table_fields", []):
        tbl = _find_table(blocks, tf["needles"])
        if not tbl:
            continue
        for r in tbl.rows:
            if r and tf.get("row_contains", "") in r[0]:
                if len(r) > tf["column"]:
                    val = r[tf["column"]].strip()
                    if val:
                        out[tf["code"]] = _to_float(val) if tf.get("numeric") else val

    for kv in well_cfg.get("kv_tables", []):
        target = kv.get("target", "design_params")
        out.setdefault(target, {})
        for b in blocks:
            if (
                isinstance(b, Table)
                and b.rows
                and len(b.rows[0]) > 1
                and b.rows[0][0].strip() == kv.get("first")
                and b.rows[0][1].strip() == kv.get("second")
            ):
                for r in b.rows[1:]:
                    if len(r) >= 3 and r[0].strip():
                        out[target][r[0].strip()] = r[1].strip()
                        if len(r) >= 6 and r[3].strip():
                            out[target][r[3].strip()] = r[4].strip()
    return out


def _extract_child_records(blocks, entity: EntityExtraction) -> list:
    out = {}
    for spec in entity.tables:
        tbl = _find_table(blocks, spec.get("needles", []))
        if not tbl:
            continue
        for r in tbl.rows[spec.get("skip_rows", 2):]:
            if not r:
                continue
            rid = _cell_id(r[0]) if r[0] else None
            if rid is None:
                continue
            rec = out.setdefault(str(rid), {entity.id_field: rid})
            pk = spec.get("parent_key_column")
            if pk is not None and pk < len(r) and r[pk].strip():
                rec["__parent_id"] = r[pk].strip()
            for code, col in (spec.get("num_columns") or {}).items():
                if col < len(r):
                    v = _to_float(r[col])
                    if v is not None:
                        rec[code] = v
            for code, col in (spec.get("str_columns") or {}).items():
                if col < len(r) and r[col].strip():
                    rec[code] = r[col].strip()
            for code, d in (spec.get("derive") or {}).items():
                vals = [_to_float(r[c]) for c in d.get("columns", []) if c < len(r)]
                vals = [x for x in vals if x is not None]
                if vals:
                    op = d.get("op", "min")
                    rec[code] = min(vals) if op == "min" else max(vals) if op == "max" else sum(vals)
    return sorted(out.values(), key=lambda x: str(x[entity.id_field]))


def extract_entities(blocks, filename, entities: list) -> list:
    """返回根实体记录列表；任意深度嵌套，子实体按 parent 外键或整表挂接。"""
    entities = list(entities)
    by_key = {e.key: e for e in entities}
    roots = [e for e in entities if e.root]
    if not roots:
        return []

    records_by_key = {}
    for entity in entities:
        if entity.tables:
            recs = _extract_child_records(blocks, entity)
            for rec in recs:
                rec["source"] = filename
            records_by_key[entity.key] = recs
        elif entity.root:
            record = extract_well(
                blocks,
                filename,
                {
                    "filename_patterns": entity.filename_patterns,
                    "fallback_patterns": entity.fallback_patterns,
                    "meta_fields": entity.meta_fields,
                    "table_fields": entity.table_fields,
                    "kv_tables": entity.kv_tables,
                },
            )
            if record.get(entity.id_field):
                record["source"] = filename
                records_by_key[entity.key] = [record]
            else:
                records_by_key[entity.key] = []
        else:
            records_by_key[entity.key] = []

    def children_of(parent):
        return [e for e in entities if not e.root and e.parent == parent.key]

    def populate(parent_rec, parent_entity):
        pid_field = parent_entity.id_field
        for child in children_of(parent_entity):
            child_recs = records_by_key.get(child.key, [])
            has_fk = any(spec.get("parent_key_column") is not None for spec in child.tables)
            if has_fk:
                matches = [
                    dict(c) for c in child_recs
                    if str(c.get("__parent_id")) == str(parent_rec.get(pid_field))
                ]
            else:
                matches = [dict(c) for c in child_recs]
            for m in matches:
                m.pop("__parent_id", None)
                populate(m, child)
            parent_rec[child.key] = matches

    out = []
    for root in roots:
        for rec in records_by_key.get(root.key, []):
            rec = dict(rec)
            rec["_root"] = root.key
            populate(rec, root)
            out.append(rec)
    return out


def iter_records(records, entities):
    """深度优先遍历嵌套记录树，yield (entity, record)。"""
    entities = list(entities)
    children_by_parent: dict = {}
    for e in entities:
        if not e.root and e.parent:
            children_by_parent.setdefault(e.parent, []).append(e)

    def walk(recs, entity):
        for r in recs:
            yield entity, r
            for child in children_by_parent.get(entity.key, []):
                yield from walk(r.get(child.key) or [], child)

    for e in entities:
        if not e.root:
            continue
        for r in records:
            if r.get("_root") is not None and r.get("_root") != e.key:
                continue
            yield e, r
            for child in children_by_parent.get(e.key, []):
                yield from walk(r.get(child.key) or [], child)


def merge_records(records: list, entities: list) -> tuple:
    """按根实体标识合并多版文档；冲突记录到 conflicts。"""
    roots = {e.key: e for e in entities if e.root}
    if not roots:
        return records, []
    child_keys = {e.key: e.id_field for e in entities if not e.root}
    merged = {}
    conflicts = []
    for r in records:
        root_key = r.get("_root")
        root = roots.get(root_key) if root_key else None
        if root is None:
            root = next(iter(roots.values()))
            root_key = root.key
        rid = r[root.id_field]
        merge_key = (root_key, rid)
        if merge_key not in merged:
            base = dict(r)
            for k in child_keys:
                base[k] = list(r.get(k, []))
            base["sources"] = [r["source"]]
            merged[merge_key] = base
            continue
        base = merged[merge_key]
        base["sources"].append(r["source"])
        for key in r.keys():
            if key in child_keys or key in ("source", "sources", "_root", root.id_field):
                continue
            old, new = base.get(key), r.get(key)
            if old not in (None, "") and new not in (None, "") and old != new:
                conflicts.append(
                    {
                        "root": root_key,
                        "entity": rid,
                        "field": key,
                        "values": [old, new],
                        "sources": [base["sources"][-2], r["source"]],
                    }
                )
                base[key] = new
            elif old in (None, "") and new not in (None, ""):
                base[key] = new
        for ck, idf in child_keys.items():
            seen = {s[idf] for s in base.get(ck, []) if idf in s}
            for s in r.get(ck, []):
                if s.get(idf) not in seen:
                    base.setdefault(ck, []).append(s)
                    seen.add(s[idf])
    return list(merged.values()), conflicts


def extract_segments(blocks, seg_cfg) -> list:
    """兼容旧接口：返回以 stage_no 为标识的子实体列表。"""
    entity = EntityExtraction(
        key="segments",
        class_iri="doc:Child",
        id_field="stage_no",
        tables=seg_cfg,
    )
    return _extract_child_records(blocks, entity)
