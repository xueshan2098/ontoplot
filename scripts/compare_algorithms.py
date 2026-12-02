# -*- coding: utf-8 -*-
"""新旧领域包生成算法对照（drill）。"""

import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.bootstrap import (
    _flatten_kv,
    _guess_datatype,
    _is_kv_table,
    _slug,
    _valid_prefix,
    build_package_from_documents,
)
from app.docio import SUPPORTED_EXT, parse_document
from app.docxio import Para, Table
from app.gold import GoldClass, GoldField, GoldObjectProperty, GoldRelation

DOC_DIR = Path("D:/APP/ontoplot/data/uploads/drill")
DOMAIN = "drill"
NAME = "钻井工程"


def legacy_build():
    name = NAME
    prefix = _valid_prefix(DOMAIN)
    root_iri = f"{prefix}:Document"
    classes = [GoldClass(root_iri, name, "", "建模语义层", [], "", "合并", "由文档自动识别的主体实体")]
    class_map = {root_iri: 0}
    fields = []
    object_properties = []
    relations = []
    used_codes = set()
    files = []
    for ext in SUPPORTED_EXT:
        files.extend(DOC_DIR.glob(f"*{ext}"))
    files = sorted(files)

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
            cls_local = _slug(heading, f"Table{table_no + 1}")
            cls_iri = f"{prefix}:{cls_local}"
            cls_zh = heading or f"表 {table_no + 1}"
            if cls_iri not in class_map:
                table_no += 1
                class_map[cls_iri] = len(classes)
                classes.append(GoldClass(cls_iri, cls_zh, "", "建模语义层", [], "", "合并", "由文档表格自动识别"))
                object_properties.append(
                    GoldObjectProperty(f"has{cls_local}", f"包含{cls_zh}", root_iri, cls_iri, "", "文档主体与表格实体的关联")
                )
                relations.append(
                    GoldRelation(
                        f"主体→{cls_zh}",
                        f"主体（{name}）",
                        f"{cls_zh}（表格数据）",
                        "表格关联",
                        "一对多",
                        "主体关联一个由文档表格识别的实体",
                    )
                )
            for i, h in enumerate(header):
                if not h:
                    continue
                code = _slug(h, f"col{i}")
                full_code = f"{cls_local}_{code}"
                if full_code in used_codes:
                    continue
                used_codes.add(full_code)
                vals = [r[i] if i < len(r) else "" for r in b.rows[1:30]]
                dt = _guess_datatype(vals)
                is_key = bool(re.search(r"序号|编号|^id$|名称", h, re.I))
                fields.append(GoldField(full_code, h, "-", dt, cls_iri, "", "主键" if is_key else "输入特征", "", is_key))
    return classes, fields, object_properties, relations


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    old_classes, old_fields, old_ops, old_rels = legacy_build()
    new = build_package_from_documents(DOC_DIR, DOMAIN, NAME)

    print("\n## 类对照")
    print("旧:", " | ".join(f"{c.zh}" for c in old_classes))
    print("新:", " | ".join(f"{c.zh}" for c in new.schema.classes))

    print("\n## 字段差异（同字段名对比 类型/单位/角色）")
    old_by_name = {}
    for f in old_fields:
        old_by_name.setdefault(f.name, []).append(f)
    new_by_name = {}
    for f in new.schema.fields:
        new_by_name.setdefault(f.name, []).append(f)
    names = sorted(set(old_by_name) | set(new_by_name))
    diffs = 0
    for n in names:
        o = old_by_name.get(n, [])
        nd = new_by_name.get(n, [])
        o_str = " / ".join(f"{f.datatype}|{f.unit}|{'key' if f.is_key else f.role}" for f in o)
        n_str = " / ".join(f"{f.datatype}|{f.unit}|{'key' if f.is_key else f.role}" for f in nd)
        if o_str != n_str:
            diffs += 1
            print(f"- {n}: 旧[{o_str}] → 新[{n_str}]")
    print("差异字段数:", diffs, "/", len(names))

    print("\n## 关系对照")
    print("旧:", [r.name for r in old_rels])
    print("新:", [r.name for r in new.schema.relations])


if __name__ == "__main__":
    main()
