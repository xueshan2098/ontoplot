"""把领域包导出为多 sheet 的 Excel 工作簿（openpyxl）。"""

from io import BytesIO

from openpyxl import Workbook


def ontology_sheets(pkg) -> dict:
    schema = pkg.schema
    sheets = {}
    sheets["类"] = [["IRI", "名称", "阶段", "层级", "定义", "来源", "置信度", "审核状态"]]
    for c in schema.classes:
        sheets["类"].append(
            [c.iri, c.zh, c.phase, c.layer, c.definition or c.reason, c.source, c.confidence, c.review_status]
        )

    sheets["属性"] = [
        ["编码", "名称", "单位", "数据类型", "所属类", "是否主键", "定义", "最小值", "最大值", "来源", "置信度"]
    ]
    for f in schema.attributes:
        sheets["属性"].append(
            [f.code, f.name, f.unit, f.datatype, f.class_iri, "是" if f.is_key else "否", f.definition, f.value_min, f.value_max, f.source, f.confidence]
        )

    sheets["关系"] = [["名称", "源", "目标", "关系类型", "基数", "含义"]]
    for r in schema.relations:
        sheets["关系"].append([r.name, r.source, r.target, r.relation_type, r.cardinality, r.meaning])

    sheets["规则"] = [["RID", "名称", "类型", "逻辑", "输出", "目标类", "输入"]]
    for r in schema.rules:
        sheets["规则"].append([r.rid, r.name, r.rule_type, r.logic, r.output, r.target_class, ";".join(r.inputs or [])])

    sheets["动作"] = [["AID", "名称", "触发规则", "触发条件", "类型", "内容", "目标类"]]
    for a in schema.actions:
        sheets["动作"].append([a.aid, a.name, a.trigger_rule, a.trigger_condition, a.action_type, a.content, a.target_class])

    sheets["依赖"] = [["编码", "名称", "域", "值域", "逆属性", "含义"]]
    for op in schema.object_properties:
        sheets["依赖"].append([op.code, op.label, op.domain, op.range, op.inverse_of, op.meaning])

    return sheets


def ontology_to_xlsx_bytes(pkg) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in ontology_sheets(pkg).items():
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def summary_to_xlsx_bytes(summary: dict) -> bytes:
    """把 parse_owl_summary 的结构化摘要导出为多 sheet 的 Excel 工作簿。"""
    sheets = {
        "类": [["IRI", "名称", "定义"]],
        "数据属性": [["IRI", "名称", "定义域", "值域"]],
        "对象属性": [["IRI", "名称", "定义域", "值域"]],
        "规则": [["RID", "名称", "类型", "逻辑", "输出", "目标类"]],
        "动作": [["AID", "名称", "类型", "触发规则", "触发条件", "内容", "目标类"]],
        "个体": [["IRI", "类型"]],
    }
    for c in summary.get("classes", []) or []:
        sheets["类"].append([c.get("iri", ""), c.get("label", ""), c.get("definition", "")])
    for p in summary.get("data_properties", []) or []:
        sheets["数据属性"].append([p.get("iri", ""), p.get("label", ""), p.get("domain", ""), p.get("range", "")])
    for p in summary.get("object_properties", []) or []:
        sheets["对象属性"].append([p.get("iri", ""), p.get("label", ""), p.get("domain", ""), p.get("range", "")])
    for r in summary.get("rules", []) or []:
        sheets["规则"].append(
            [r.get("rid", ""), r.get("name", ""), r.get("rule_type", ""), r.get("logic", ""), r.get("output", ""), r.get("target_class", "")]
        )
    for a in summary.get("actions", []) or []:
        sheets["动作"].append(
            [
                a.get("aid", ""),
                a.get("name", ""),
                a.get("action_type", ""),
                a.get("trigger_rule", ""),
                a.get("trigger_condition", ""),
                a.get("content", ""),
                a.get("target_class", ""),
            ]
        )
    for ind in summary.get("individuals", []) or []:
        sheets["个体"].append([ind.get("iri", ""), ";".join(ind.get("types", []) or [])])

    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
