"""从文档自动标定领域包的抽取配置：多实体/多表、同义词匹配、键值表识别。"""

import re
from pathlib import Path

from .docio import SUPPORTED_EXT, parse_document
from .docxio import Para, Table


def _norm(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r"[（(].*?[)）]", "", s)
    s = re.sub(r"\s+", "", s)
    return s


# 常见同义词（变体 → 规范词），标定时用来把文档表头与属性名对齐。
SYNONYMS = [
    ("井号", "井号"), ("井名", "井号"), ("井编号", "井号"),
    ("编号", "编号"), ("序号", "编号"), ("编码", "编号"), ("id", "编号"),
    ("名称", "名称"), ("名字", "名称"),
    ("厚度", "厚度"), ("壁厚", "厚度"),
    ("长度", "长度"), ("段长", "长度"),
    ("施工压力", "压力"), ("泵压", "压力"), ("压力", "压力"),
    ("井温", "温度"), ("温度", "温度"),
]
SYNONYMS_SORTED = sorted(SYNONYMS, key=lambda x: -len(x[0]))


def _canonical(s: str, synonyms=None) -> str:
    s = _norm(s)
    syns = synonyms if synonyms is not None else SYNONYMS_SORTED
    for variant, canonical in syns:
        s = s.replace(variant, canonical)
    if s.endswith("名称"):
        s = s[:-2]
    return s


def load_synonyms(pkg=None) -> list:
    """合并引擎内置同义词表与领域包自定义同义词；领域包优先。"""
    pairs = list(SYNONYMS)
    for item in getattr(pkg, "synonyms", []) or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and item[0] and item[1]:
            pairs.append((str(item[0]), str(item[1])))
    return sorted(pairs, key=lambda x: -len(x[0]))


def _match(a: str, b: str) -> bool:
    a, b = _canonical(a), _canonical(b)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def _score(a: str, b: str, match_mode: str = "normal", synonyms=None) -> float:
    """两个名称的匹配得分（0~1）。"""
    a, b = _canonical(a, synonyms), _canonical(b, synonyms)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if match_mode == "strict":
        return 0.0
    if a in b or b in a:
        return 0.8
    if match_mode == "loose":
        ta = {a[i : i + 2] for i in range(len(a) - 1)}
        tb = {b[i : i + 2] for i in range(len(b) - 1)}
        if not ta or not tb:
            return 0.0
        inter = len(ta & tb)
        if inter:
            return 0.4 * inter / min(len(ta), len(tb))
    return 0.0


def _hungarian(cost: list[list[float]]) -> list[int]:
    """Kuhn-Munkres 最小代价指派（方阵），返回每行分配到的列下标。"""
    n = len(cost)
    INF = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [INF] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = INF
            j1 = 0
            for j in range(1, n + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    assignment = [-1] * n
    for j in range(1, n + 1):
        if p[j] != 0:
            assignment[p[j] - 1] = j - 1
    return assignment


def assign_columns(
    headers: list[str],
    fields,
    match_mode: str = "normal",
    threshold: float = 0.4,
    synonyms=None,
    embedder=None,
) -> tuple[dict[int, object], list[dict]]:
    """对一张表的表头与候选属性做最大权二分图匹配。返回 (列下标→属性, 每列诊断)。"""
    headers = [h or "" for h in headers]
    n = len(headers)
    m = len(fields)
    mapping: dict[int, object] = {}
    if n == 0:
        return mapping, []
    if m == 0:
        return mapping, [
            {"column": i, "header": h, "field": None, "score": 0.0, "status": "unmatched"}
            for i, h in enumerate(headers)
        ]

    size = max(n, m)
    cost = [[1.0] * size for _ in range(size)]
    emb = None
    if embedder is not None:
        try:
            emb = embedder(headers, [f.name for f in fields])
        except Exception:
            emb = None
    for i in range(n):
        for j in range(m):
            sim = _score(headers[i], fields[j].name, match_mode, synonyms)
            if emb is not None and i < len(emb) and j < len(emb[i]):
                sim = 0.5 * sim + 0.5 * max(0.0, min(1.0, emb[i][j]))
            cost[i][j] = 1.0 - sim
    assignment = _hungarian(cost)

    diagnostics = []
    for i in range(n):
        j = assignment[i]
        if 0 <= j < m:
            score = _score(headers[i], fields[j].name, match_mode, synonyms)
            if emb is not None and i < len(emb) and j < len(emb[i]):
                score = 0.5 * score + 0.5 * max(0.0, min(1.0, emb[i][j]))
            if score >= threshold:
                mapping[i] = fields[j]
                status = (
                    "exact"
                    if _canonical(headers[i], synonyms) == _canonical(fields[j].name, synonyms)
                    else "fuzzy"
                )
                diagnostics.append(
                    {
                        "column": i,
                        "header": headers[i],
                        "field": fields[j].code,
                        "score": round(score, 4),
                        "status": status,
                    }
                )
                continue
        diagnostics.append(
            {"column": i, "header": headers[i], "field": None, "score": 0.0, "status": "unmatched"}
        )
    return mapping, diagnostics


def embedding_match(texts_a: list[str], texts_b: list[str], key: str, base: str, model: str):
    """返回 texts_a × texts_b 的余弦相似度矩阵；无 key/base 或失败时返回 None。"""
    if not key or not base:
        return None
    try:
        from .search import cosine, embed_via_llm

        va = embed_via_llm(texts_a, key, base, model)
        vb = embed_via_llm(texts_b, key, base, model)
    except Exception:
        return None
    return [
        [max(0.0, min(1.0, cosine(a, b))) for b in vb]
        for a in va
    ]


def _make_embedder(field_names, headers_seen, key: str, base: str, model: str):
    """预计算属性与表头向量，返回快速 embedder 闭包（每表不再请求网络）。"""
    if not key or not base or not field_names or not headers_seen:
        return None
    from .search import cosine, embed_via_llm

    field_names = list(field_names)
    headers_seen = list(headers_seen)
    field_vecs = embed_via_llm(field_names, key, base, model)
    header_vecs = embed_via_llm(headers_seen, key, base, model)
    field_index = {name: i for i, name in enumerate(field_names)}
    header_index = {h: i for i, h in enumerate(headers_seen)}

    def embedder(hs, fnames):
        mat = []
        for h in hs:
            hi = header_index.get(h, -1)
            hv = header_vecs[hi] if hi >= 0 else None
            row = []
            for fn in fnames:
                fi = field_index.get(fn, -1)
                fv = field_vecs[fi] if fi >= 0 else None
                if hv is not None and fv is not None:
                    row.append(max(0.0, min(1.0, cosine(hv, fv))))
                else:
                    row.append(0.0)
            mat.append(row)
        return mat

    return embedder


def _find_field_candidates(field_name, tables, match_mode: str = "normal", threshold: float = 0.4, synonyms=None) -> list:
    """在若干表里定位一个属性可能对应的列，返回候选列表。"""
    out = []
    for heading, rows in tables:
        if not rows:
            continue
        header = [str(c or "").strip() for c in rows[0]]
        best_i, best_s = None, 0.0
        for i, h in enumerate(header):
            if not h:
                continue
            s = _score(field_name, h, match_mode, synonyms)
            if s > best_s:
                best_i, best_s = i, s
        if best_i is not None and best_s >= threshold:
            out.append(
                {
                    "heading": heading or "",
                    "column": best_i,
                    "header": header[best_i],
                    "score": round(best_s, 4),
                    "needles": [x for x in header if x][:2],
                }
            )
    return out


def suggest_calibration(pkg, uncovered_fields, doc_dir=None, match_mode: str = "normal") -> list:
    """把评估产出的未覆盖属性转成可执行的标定建议（F1 驱动闭环）。"""
    schema = getattr(pkg, "schema", None)
    fields = getattr(schema, "attributes", []) if schema else []
    fields_by_code = {f.code: f for f in fields}
    syns = load_synonyms(pkg)
    tables = []
    if doc_dir:
        for ext in SUPPORTED_EXT:
            for fpath in sorted(Path(doc_dir).glob(f"*{ext}")):
                try:
                    blocks = parse_document(fpath)
                except Exception:
                    continue
                for heading, table in _iter_tables(blocks):
                    tables.append((heading, table.rows))
    suggestions = []
    for u in uncovered_fields or []:
        code = u.get("code", "")
        status = u.get("status", "")
        if status == "defined_unpopulated":
            field = fields_by_code.get(code)
            candidates = (
                _find_field_candidates(field.name, tables, match_mode, synonyms=syns)
                if field and doc_dir
                else []
            )
            suggestions.append(
                {
                    "code": code,
                    "name": u.get("name", ""),
                    "class": u.get("class", ""),
                    "action": "recalibrate_column",
                    "message": "属性已定义但未抽取到值，请重新标定对应表头/列映射（needles、column、row_contains）",
                    "candidates": candidates,
                }
            )
        elif status == "missing_in_ontology":
            suggestions.append(
                {
                    "code": code,
                    "name": u.get("name", ""),
                    "class": u.get("class", ""),
                    "action": "add_field_then_calibrate",
                    "message": "属性未在本体定义，请先在 schema.attributes 补充定义，再重新标定抽取配置",
                    "candidates": [],
                }
            )
    return suggestions


def apply_calibration(pkg, suggestions) -> object:
    """把标定建议一键回填到领域包的抽取配置（entities 结构）。"""
    entities = (pkg.extraction or {}).get("entities")
    if not entities:
        return pkg
    fields_by_code = {f.code: f for f in getattr(pkg.schema, "attributes", [])}
    for s in suggestions or []:
        if s.get("action") != "recalibrate_column" or not s.get("candidates"):
            continue
        field = fields_by_code.get(s.get("code"))
        if not field:
            continue
        cand = s["candidates"][0]
        numeric = field.datatype != "xsd:string"
        needles = cand.get("needles") or [cand.get("header", "")]
        entity = next((e for e in entities if e.get("class_iri") == field.class_iri), None)
        if not entity:
            continue
        if entity.get("root"):
            table_fields = entity.setdefault("fields", {}).setdefault("table_fields", [])
            if not any(t.get("code") == field.code for t in table_fields):
                table_fields.append(
                    {
                        "code": field.code,
                        "needles": needles,
                        "row_contains": "",
                        "column": cand["column"],
                        "numeric": numeric,
                    }
                )
        else:
            tables = entity.setdefault("tables", [])
            table = next((t for t in tables if t.get("needles") == needles), None)
            if table is None:
                table = {"needles": needles, "skip_rows": 2, "num_columns": {}, "str_columns": {}}
                tables.append(table)
            bucket = "str_columns" if not numeric else "num_columns"
            table.setdefault(bucket, {})[field.code] = cand["column"]
    return pkg


def _is_id_name(name: str) -> bool:
    return bool(re.search(r"井号|井名|编号|序号|名称|开次|段号|期次|^id$|^no$", _norm(name), re.I))


def _iter_tables(blocks):
    heading = ""
    for b in blocks:
        if isinstance(b, Para):
            heading = b.text.strip().lstrip("#").strip()
        elif isinstance(b, Table):
            yield heading, b


_UNIT_CELL_RE = re.compile(
    r"^(m|km|cm|mm|μm|MPa|kPa|℃|°C|%|t|kg|g|m3|m³|L|mL|min|s|h|元|万元|m/h|m/min)$",
    re.I,
)
_KV_HEADER_HINTS = {"名称", "数值", "值", "单位", "参数", "项目", "指标", "内容", "量", "参数名", "参数值"}


def _is_title_row(cells) -> bool:
    """标题行：多个非空单元格且内容完全相同（跨列合并的标题）。"""
    nonempty = [c for c in cells if c]
    return len(nonempty) >= 2 and len(set(nonempty)) == 1


def _is_unit_row(cells) -> bool:
    nonempty = [c for c in cells if c]
    return bool(nonempty) and all(_UNIT_CELL_RE.match(c) for c in nonempty)


def parse_table_structure(rows) -> dict:
    """识别真实表头与单位行：返回 {header, units, data_start}。"""
    rows = [list(r) for r in (rows or [])]
    if not rows:
        return {"header": [], "units": {}, "data_start": 0}
    idx = 0
    while idx < len(rows) - 1 and _is_title_row([str(c or "").strip() for c in rows[idx]]):
        idx += 1
    header = [str(c or "").strip() for c in rows[idx]]
    units = {}
    data_start = idx + 1
    if idx + 1 < len(rows):
        second = [str(c or "").strip() for c in rows[idx + 1]]
        if _is_unit_row(second):
            for i, c in enumerate(second):
                if c and i < len(header) and header[i]:
                    units[header[i]] = c
            data_start = idx + 2
    return {"header": header, "units": units, "data_start": data_start}


def _skip_rows(rows) -> int:
    info = parse_table_structure(rows)
    return max(1, info["data_start"])


def is_kv_layout(rows) -> str | None:
    first = [str(c or "").strip() for c in (rows[0] if rows else [])]
    width = len([c for c in first if c])
    if width == 2:
        return "two_col"
    if width == 3:
        return "triple"
    if width >= 4 and width % 2 == 0:
        return "paired"
    return None


def _is_kv_table(rows) -> bool:
    return is_kv_layout(rows) is not None


def flatten_kv_generic(rows) -> list:
    """泛化键值表解析：支持两列、名-值-名-值成对、参数名+值+单位三列式。"""
    pairs = []
    for r in (rows or []):
        r = [str(c or "").strip() for c in r]
        nonempty = [c for c in r if c]
        if not nonempty:
            continue
        if all(c in _KV_HEADER_HINTS for c in nonempty):
            continue
        width = len(nonempty)
        if width == 2:
            if r[0]:
                pairs.append({"key": r[0], "value": r[1] if len(r) > 1 else "", "unit": ""})
        elif width == 3:
            if r[0]:
                pairs.append({"key": r[0], "value": r[1] if len(r) > 1 else "", "unit": r[2] if len(r) > 2 else ""})
        else:
            for i in range(0, len(r) - 1, 2):
                k = r[i]
                if k:
                    pairs.append({"key": k, "value": r[i + 1] if i + 1 < len(r) else "", "unit": ""})
    return pairs


_KEY_HINT_RE = re.compile(r"编号|序号|井号|井名|段号|期次|^id$|^no$", re.I)


def _key_header(header) -> str:
    header = [str(h or "").strip() for h in (header or [])]
    for h in header:
        if _KEY_HINT_RE.search(h):
            return h
    return header[0] if header else ""


def _infer_parent_key_column(header, parent_id_field_name, synonyms=None, threshold: float = 0.4):
    """在子表表头中定位父 id 属性所在列（外键列）；找不到返回 None。"""
    for i, h in enumerate(header or []):
        h = str(h or "").strip()
        if h and _score(parent_id_field_name, h, "normal", synonyms) >= threshold:
            return i
    return None


def infer_parent_children(tables) -> list:
    """按“子表包含父表主键表头”推断父子关系，返回 (父标题, 子标题) 边列表。"""
    tables = list(tables or [])
    key_by_heading = {t.get("heading") or "": _key_header(t.get("header") or []) for t in tables}
    edges = []
    for a in tables:
        pa = a.get("heading") or ""
        ka = key_by_heading.get(pa, "")
        if not ka:
            continue
        for b in tables:
            pb = b.get("heading") or ""
            if pb == pa:
                continue
            if ka in {str(h or "").strip() for h in (b.get("header") or [])}:
                edges.append((pa, pb))
    return list(dict.fromkeys(edges))


def _slug_key(iri: str) -> str:
    local = (iri or "").split(":")[-1]
    s = re.sub(r"[^A-Za-z0-9_]", "_", local).strip("_")
    if not s or s[0].isdigit():
        s = "entity_" + s
    return s or "entity"


def calibrate_extraction(
    pkg,
    doc_dir,
    match_mode: str = "normal",
    file_types=None,
    use_embedding: bool = False,
) -> tuple:
    """返回 (extraction, diagnostics)。extraction 同时含通用 entities 与兼容 model/well/segments。"""
    schema = pkg.schema
    fields_by_class: dict = {}
    for f in schema.attributes:
        fields_by_class.setdefault(f.class_iri, []).append(f)

    declared = {c.iri for c in schema.classes}
    warnings = []
    for f in schema.attributes:
        if f.class_iri and f.class_iri not in declared:
            warnings.append(f"属性 {f.code}（{f.name}）引用了未声明的类 {f.class_iri}")

    files = []
    for ext in SUPPORTED_EXT:
        files.extend(Path(doc_dir).glob(f"*{ext}"))
    if file_types:
        allowed = {t.lstrip(".").lower() for t in file_types}
        files = [f for f in files if f.suffix.lstrip(".").lower() in allowed]
    files = sorted(files)

    syns = load_synonyms(pkg)
    try:
        from .llm import _embedding_config

        ekey, ebase, emodel = _embedding_config()
    except Exception:
        ekey = ebase = emodel = ""
    embedder = None
    if use_embedding and ekey and ebase:
        try:
            field_names = [f.name for f in schema.attributes]
            headers_seen = []
            for fpath in files:
                try:
                    blocks = parse_document(fpath)
                except Exception:
                    continue
                for _, table in _iter_tables(blocks):
                    if not table.rows:
                        continue
                    for h in table.rows[0]:
                        h = str(h or "").strip()
                        if h and h not in headers_seen:
                            headers_seen.append(h)
            embedder = _make_embedder(field_names, headers_seen, ekey, ebase, emodel)
        except Exception:
            embedder = None

    table_hits = []
    kv_hits = []
    column_diagnostics = []
    table_count = 0
    prose_hits = set()
    for fpath in files:
        try:
            blocks = parse_document(fpath)
        except Exception:
            continue
        lines = []
        for b in blocks:
            if isinstance(b, Para):
                lines.append(b.text)
            elif isinstance(b, Table):
                table_count += 1
                for r in b.rows:
                    lines.append(" ".join(r))
        text = "\n".join(lines)
        for field in schema.attributes:
            if field.name and field.name in text:
                prose_hits.add(field.code)

        for heading, table in _iter_tables(blocks):
            header = parse_table_structure(table.rows)["header"] if table.rows else []
            if not any(header):
                continue
            col_field, col_diag = assign_columns(
                header,
                list(schema.attributes),
                match_mode,
                synonyms=syns,
                embedder=embedder,
            )
            for d in col_diag:
                d["table"] = heading or fpath.name
                column_diagnostics.append(d)
            if col_field:
                table_hits.append({"heading": heading, "header": header, "rows": table.rows, "col_field": col_field})
            elif _is_kv_table(table.rows):
                kv_hits.append({"heading": heading, "header": header})

    matched_table_fields = sorted({f.code for th in table_hits for f in th["col_field"].values()})

    def id_field_of(iri):
        for f in fields_by_class.get(iri, []):
            if _is_id_name(f.name):
                return f
        return None

    root_class = None
    root_id_field = None
    with_fields = [c for c in schema.classes if fields_by_class.get(c.iri)]
    for c in with_fields:
        f = id_field_of(c.iri)
        if f:
            root_class = c.iri
            root_id_field = f
            break
    if not root_class and with_fields:
        root_class = max(with_fields, key=lambda c: len(fields_by_class.get(c.iri, []))).iri
        root_id_field = fields_by_class[root_class][0]
    if not root_class and schema.classes:
        root_class = schema.classes[0].iri
        warnings.append("根类没有任何属性，根属性抽取将为空")

    class_table_count: dict = {}
    for th in table_hits:
        score: dict = {}
        for field in th["col_field"].values():
            score[field.class_iri] = score.get(field.class_iri, 0) + 1
        if not score:
            continue
        best = max(score, key=score.get)
        th["class_iri"] = best
        class_table_count[best] = class_table_count.get(best, 0) + 1

    child_classes = [iri for iri, _ in sorted(class_table_count.items(), key=lambda x: -x[1]) if iri != root_class]
    if not child_classes:
        others = [c.iri for c in schema.classes if c.iri != root_class]
        if others:
            child_classes = [max(others, key=lambda iri: len(fields_by_class.get(iri, [])))]

    root_fields = fields_by_class.get(root_class, []) if root_class else []
    table_cols_root: dict = {}
    for th in table_hits:
        if th.get("class_iri") != root_class:
            continue
        needles = [h for h in th["header"] if h][:2]
        for i, field in th["col_field"].items():
            if field.class_iri == root_class:
                table_cols_root[field.code] = (needles, i)

    root_tables = []
    seen_root_needles = set()
    for th in table_hits:
        if th.get("class_iri") != root_class:
            continue
        needles = [h for h in th["header"] if h][:2]
        if not needles:
            needles = [th["heading"]]
        key = tuple(_norm(n) for n in needles)
        if key in seen_root_needles:
            continue
        seen_root_needles.add(key)
        num_columns, str_columns = {}, {}
        for i, field in th["col_field"].items():
            if field.datatype == "xsd:string":
                str_columns[field.code] = i
            else:
                num_columns[field.code] = i
        root_tables.append(
            {
                "needles": needles,
                "skip_rows": _skip_rows(th["rows"]),
                "num_columns": num_columns,
                "str_columns": str_columns,
            }
        )

    fallback_patterns, meta_fields, table_fields = {}, [], []
    if root_tables:
        # 根实体本身是“一行一条记录”的表格：根标识来自首列，其余正文命中属性走 meta_fields
        for f in root_fields:
            if root_id_field and f.code == root_id_field.code:
                continue
            if f.code in prose_hits:
                meta_fields.append({"code": f.code, "pattern": rf"{re.escape(f.name)}[：:]?\s*([^\s|，,。；;]+)", "numeric": f.datatype != "xsd:string"})
    else:
        for f in root_fields:
            pattern = rf"{re.escape(f.name)}[：:]?\s*([^\s|，,。；;]+)"
            if f.code in table_cols_root:
                needles, col = table_cols_root[f.code]
                table_fields.append(
                    {"code": f.code, "needles": needles, "row_contains": "", "column": col, "numeric": f.datatype != "xsd:string"}
                )
            elif root_id_field and f.code == root_id_field.code:
                fallback_patterns[f.code] = pattern
            elif f.code in prose_hits:
                meta_fields.append({"code": f.code, "pattern": pattern, "numeric": f.datatype != "xsd:string"})

    kv_tables = []
    for kv in kv_hits:
        first = kv["header"][0] if len(kv["header"]) > 0 else "名称"
        second = kv["header"][1] if len(kv["header"]) > 1 else "数值"
        kv_tables.append({"first": first, "second": second, "target": "params"})

    root_key = _slug_key(root_class)
    entities = [
        {
            "key": root_key,
            "class_iri": root_class,
            "id_field": root_id_field.code if root_id_field else "id",
            "root": True,
            "prefix": "doc_",
            "id_from": {"filename_patterns": {}, "fallback_patterns": fallback_patterns},
            "fields": {"meta_fields": meta_fields, "table_fields": table_fields, "kv_tables": kv_tables},
            "tables": root_tables,
        }
    ]

    for child_class in child_classes:
        child_id_field = id_field_of(child_class)
        if not child_id_field and fields_by_class.get(child_class):
            child_id_field = fields_by_class[child_class][0]
        link = ""
        for op in schema.object_properties:
            if op.domain == root_class and op.range == child_class:
                link = op.code
                break
        if not link:
            link = "has" + child_class.split(":")[-1]
        tables = []
        seen_needles = set()
        for th in table_hits:
            if th.get("class_iri") != child_class:
                continue
            needles = [h for h in th["header"] if h][:2]
            if not needles:
                needles = [th["heading"]]
            key = tuple(_norm(n) for n in needles)
            if key in seen_needles:
                continue
            seen_needles.add(key)
            num_columns, str_columns = {}, {}
            for i, field in th["col_field"].items():
                if field.class_iri != child_class:
                    continue
                if field.datatype == "xsd:string":
                    str_columns[field.code] = i
                else:
                    num_columns[field.code] = i
            table_spec = {
                "needles": needles,
                "skip_rows": _skip_rows(th["rows"]),
                "num_columns": num_columns,
                "str_columns": str_columns,
            }
            if root_id_field is not None:
                pk = _infer_parent_key_column(th["header"], root_id_field.name, syns)
                if pk is not None:
                    table_spec["parent_key_column"] = pk
            tables.append(table_spec)
        entities.append(
            {
                "key": _slug_key(child_class),
                "class_iri": child_class,
                "id_field": child_id_field.code if child_id_field else "id",
                "parent": root_key,
                "link_property": link,
                "prefix": "doc_",
                "id_from": {"filename_patterns": {}, "fallback_patterns": {}},
                "fields": {"meta_fields": [], "table_fields": [], "kv_tables": []},
                "tables": tables,
            }
        )

    first_child = entities[1] if len(entities) > 1 else None
    model = {
        "root_class": root_class,
        "root_prefix": "doc_",
        "root_id_field": root_id_field.code if root_id_field else "id",
        "child_class": first_child["class_iri"] if first_child else None,
        "child_id_field": first_child["id_field"] if first_child else "id",
        "link_property": first_child["link_property"] if first_child else "",
    }
    well = {
        "filename_patterns": {},
        "fallback_patterns": fallback_patterns,
        "meta_fields": meta_fields,
        "table_fields": table_fields,
        "kv_tables": kv_tables,
    }
    segments = first_child["tables"] if first_child else []
    extraction = {"version": 2, "entities": entities, "model": model, "well": well, "segments": segments}

    if not files:
        warnings.append("文档目录中没有可解析的文档")
    elif table_count == 0:
        warnings.append("文档中未发现表格，已按文本正则兜底标定根属性")
    if root_fields and not (meta_fields or table_fields or fallback_patterns):
        warnings.append("根类属性在文档中没有匹配到任何表格列或文本")

    diagnostics = {
        "documents": len(files),
        "tables": table_count,
        "table_hits": len(table_hits),
        "kv_tables": len(kv_tables),
        "matched_table_fields": matched_table_fields,
        "column_diagnostics": column_diagnostics,
        "inferred_links": infer_parent_children(
            [{"heading": th["heading"], "header": th["header"]} for th in table_hits]
        ),
        "prose_fields": sorted(prose_hits),
        "entities": len(entities),
        "warnings": warnings,
    }
    return extraction, diagnostics
