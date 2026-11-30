"""文档自动引导建模：从文档表格/标题归纳本体 schema（草案，无 LLM）。"""

import re
from pathlib import Path

from .docio import SUPPORTED_EXT, parse_document
from .docxio import Para, Table
from .domain import DomainPackage
from .gold import GoldClass, GoldField, GoldObjectProperty, GoldRelation, GoldStandard


def _valid_prefix(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_]", "", s or "")
    if not s or s[0].isdigit():
        s = "doc_" + s
    return s or "doc"


def _slug(s: str, fallback: str) -> str:
    s = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5]+", "_", (s or "").strip()).strip("_")
    return s or fallback


def _guess_datatype(values) -> str:
    nums = non = 0
    for v in values:
        v = str(v).strip().replace(",", "")
        if not v or v in ("/", "-", "—"):
            continue
        if re.fullmatch(r"-?\d+(\.\d+)?", v):
            nums += 1
        else:
            non += 1
    return "xsd:decimal" if nums > non else "xsd:string"


_UNIT_SUFFIX_RE = re.compile(r"[（(]([^）)]+)[）)]\s*$")
_FIELD_ID_RE = re.compile(r"编号|序号|井号|井名|段号|期次|^id$|^no$", re.I)
_FIELD_TIME_RE = re.compile(r"日期|时间|年月|date|time", re.I)
_FIELD_PCT_RE = re.compile(r"占比|比率|百分比|%", re.I)


def classify_field(name: str, values, unit: str = "") -> dict:
    """属性语义分型：identifier / measure / dimension / time / percentage / text。"""
    name = (name or "").strip()
    values = [str(v or "").strip() for v in (values or [])]
    unit = (unit or "").strip()
    m = _UNIT_SUFFIX_RE.search(name)
    if m and not unit:
        unit = m.group(1)
    base = _UNIT_SUFFIX_RE.sub("", name).strip()

    if _FIELD_ID_RE.search(base):
        return {"role": "identifier", "datatype": "xsd:string", "unit": unit}
    if _FIELD_TIME_RE.search(base):
        return {"role": "time", "datatype": "xsd:string", "unit": unit}
    if _FIELD_PCT_RE.search(base) or unit == "%":
        return {"role": "percentage", "datatype": "xsd:decimal", "unit": "%"}
    numeric = _guess_datatype(values) == "xsd:decimal"
    if numeric:
        return {"role": "measure", "datatype": "xsd:decimal", "unit": unit}
    distinct = {v for v in values if v}
    if len(distinct) <= max(3, len(values) // 2):
        return {"role": "dimension", "datatype": "xsd:string", "unit": unit}
    return {"role": "text", "datatype": "xsd:string", "unit": unit}


def _value_like(cell: str) -> bool:
    cell = (cell or "").strip()
    if not cell:
        return False
    return len(cell) > 12 or bool(re.fullmatch(r"-?\d+(\.\d+)?%?", cell.replace(",", "")))


def _is_kv_table(rows) -> bool:
    first = rows[0] if rows else []
    width = len([c for c in first if c.strip()])
    if width <= 2:
        return True
    value_like = total = 0
    for i, c in enumerate(first):
        if not c.strip():
            continue
        if i % 2 == 1:
            total += 1
            if _value_like(c):
                value_like += 1
    return total >= 2 and value_like >= total * 0.5


def _flatten_kv(rows):
    pairs = []
    for r in rows:
        for i in range(0, len(r) - 1, 2):
            k = r[i].strip()
            v = r[i + 1].strip() if i + 1 < len(r) else ""
            if k:
                pairs.append((k, v))
    return pairs


def _header_sim(a: str, b: str) -> float:
    a = re.sub(r"\s+", "", str(a or "")).lower()
    b = re.sub(r"\s+", "", str(b or "")).lower()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.8
    ta = {a[i : i + 2] for i in range(len(a) - 1)}
    tb = {b[i : i + 2] for i in range(len(b) - 1)}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def cluster_headers(headers, threshold: float = 0.5) -> list:
    """对表头做单链聚类，合并描述同一业务实体的同义表头。"""
    clusters: list = []
    for h in headers:
        placed = False
        for cl in clusters:
            if any(_header_sim(h, member) >= threshold for member in cl):
                cl.append(h)
                placed = True
                break
        if not placed:
            clusters.append([h])
    return clusters


_ID_HINT_RE = re.compile(r"编号|序号|井号|井名|开次|段号|期次|^id$|^no$", re.I)


def infer_key_column(header, rows, id_hint: bool = True):
    """按唯一性比率推断主键列；优先编号/ID 类表头。"""
    header = [str(h or "").strip() for h in header]
    rows = list(rows)
    best = None
    best_score = -1.0
    for i, h in enumerate(header):
        if not h:
            continue
        vals = [str(r[i]).strip() if i < len(r) else "" for r in rows]
        vals = [v for v in vals if v]
        if not vals:
            continue
        uniq = len(set(vals)) / len(vals)
        score = uniq + (0.3 if id_hint and _ID_HINT_RE.search(h) else 0.0)
        if score > best_score:
            best, best_score = i, score
    if best is not None and best_score >= 0.9:
        return best
    return None


def build_package_from_documents(doc_dir, domain_id, name=None, ontology_iri=None) -> DomainPackage:
    name = name or domain_id
    prefix = _valid_prefix(domain_id)
    ontology_iri = ontology_iri or f"https://example.org/ont/{domain_id}"
    doc_dir = Path(doc_dir)

    root_iri = f"{prefix}:Document"
    classes = [GoldClass(root_iri, name, "", "建模语义层", [], "", "合并", "由文档自动识别的主体实体")]
    class_map = {root_iri: 0}
    fields = []
    object_properties = []
    relations = []
    used_codes = set()
    table_infos = []

    files = []
    for ext in SUPPORTED_EXT:
        files.extend(doc_dir.glob(f"*{ext}"))
    files = sorted(files)

    # 预扫描：收集所有非 KV 表标题并聚类，把同义表头合并为同一类
    all_headings = []
    for f in files:
        try:
            blocks = parse_document(f)
        except Exception:
            continue
        hd = ""
        for b in blocks:
            if isinstance(b, Para):
                hd = b.text.strip().lstrip("#").strip()
            elif isinstance(b, Table) and b.rows and not _is_kv_table(b.rows):
                all_headings.append(hd or f"表{len(all_headings) + 1}")
    heading_cls = {}
    for idx, cluster in enumerate(cluster_headers(all_headings)):
        canonical = cluster[0]
        cls_local = _slug(canonical, f"Table{idx + 1}")
        for h in cluster:
            heading_cls[h] = (f"{prefix}:{cls_local}", canonical)

    heading = ""
    table_no = 0
    for f in files:
        try:
            blocks = parse_document(f)
        except Exception:
            continue
        for b in blocks:
            if isinstance(b, Para):
                heading = b.text.strip().lstrip("#").strip()
                continue
            if not isinstance(b, Table) or not b.rows:
                continue

            if _is_kv_table(b.rows):
                for k, v in _flatten_kv(b.rows):
                    code = _slug(k, f"attr_{len(fields)}")
                    if code in used_codes:
                        continue
                    used_codes.add(code)
                    dt = _guess_datatype([v]) if v else "xsd:string"
                    fields.append(GoldField(code, k, "-", dt, root_iri, "", "输入特征", "", False))
                continue

            header = [c.strip() for c in b.rows[0]]
            key = heading or f"表{table_no + 1}"
            cls_iri, cls_zh = heading_cls.get(
                key, (f"{prefix}:{_slug(key, f'Table{table_no + 1}')}", key)
            )
            table_infos.append({"heading": key, "header": header})
            cls_local = cls_iri.split(":")[-1]
            if cls_iri not in class_map:
                table_no += 1
                class_map[cls_iri] = len(classes)
                classes.append(GoldClass(cls_iri, cls_zh, "", "建模语义层", [], "", "合并", "由文档表格自动识别"))
                object_properties.append(
                    GoldObjectProperty(f"has{cls_local}", f"包含{cls_zh}", root_iri, cls_iri, "", "文档主体与表格实体的关联")
                )
                relations.append(
                    GoldRelation(f"主体→{cls_zh}", f"主体（{name}）", f"{cls_zh}（表格数据）", "表格关联", "一对多", "主体关联一个由文档表格识别的实体")
                )

            key_col = infer_key_column(header, b.rows[1:30])
            for i, h in enumerate(header):
                if not h:
                    continue
                code = _slug(h, f"col{i}")
                full_code = f"{cls_local}_{code}"
                if full_code in used_codes:
                    continue
                used_codes.add(full_code)
                vals = [r[i] if i < len(r) else "" for r in b.rows[1:30]]
                info = classify_field(h, vals)
                is_key = i == key_col
                fields.append(
                    GoldField(
                        full_code,
                        h,
                        info["unit"] or "-",
                        info["datatype"],
                        cls_iri,
                        "",
                        "主键" if is_key else info["role"],
                        "",
                        is_key,
                    )
                )

    from .calibrate import infer_parent_children

    existing_links = {(op.domain, op.range) for op in object_properties}
    for parent_heading, child_heading in infer_parent_children(table_infos):
        parent_iri = heading_cls.get(parent_heading, (None, ""))[0]
        child_iri = heading_cls.get(child_heading, (None, ""))[0]
        if not parent_iri or not child_iri or parent_iri == child_iri:
            continue
        if (parent_iri, child_iri) in existing_links:
            continue
        child_local = child_iri.split(":")[-1]
        code = f"has{child_local}"
        while any(op.code == code for op in object_properties):
            code += "X"
        object_properties.append(
            GoldObjectProperty(code, f"包含{child_heading}", parent_iri, child_iri, "", "由外键包含关系自动推断")
        )
        relations.append(
            GoldRelation(
                f"{parent_heading}→{child_heading}",
                parent_heading,
                child_heading,
                "外键包含",
                "一对多",
                "子表包含父表主键，自动推断为父子关系",
            )
        )
        existing_links.add((parent_iri, child_iri))

    child_class = f"{prefix}:Table1"
    link_property = f"hasTable1"
    if object_properties:
        child_class = object_properties[0].range
        link_property = object_properties[0].code
    extraction = {
        "model": {
            "root_class": root_iri,
            "root_prefix": "doc_",
            "root_id_field": "doc_id",
            "child_class": child_class,
            "child_id_field": "id",
            "link_property": link_property,
        },
        "well": {"filename_patterns": {}, "meta_fields": [], "table_fields": [], "kv_tables": []},
        "segments": [],
    }

    return DomainPackage(
        id=domain_id,
        name=name,
        ontology_iri=ontology_iri,
        prefix=prefix,
        description="由文档自动生成的草案领域包（启发式归纳，未经人工审核；建议人工复核或接入 LLM 精化）。",
        schema=GoldStandard(classes, fields, relations, [], [], object_properties),
        extraction=extraction,
    )
