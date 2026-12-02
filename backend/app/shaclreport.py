"""把 pyshacl 返回的 SHACL 校验报告解析为结构化违规明细。"""

from rdflib import RDF
from rdflib.namespace import SH


_CONSTRAINT_LABELS = {
    "MaxCountConstraintComponent": "同一属性重复赋值（超过 maxCount=1）",
    "MinCountConstraintComponent": "缺少必填字段",
    "MinInclusiveConstraintComponent": "数值低于下限",
    "MaxInclusiveConstraintComponent": "数值高于上限",
    "DatatypeConstraintComponent": "数据类型不符",
}

_SEVERITY_LABELS = {
    "Violation": "违规",
    "Warning": "警告",
    "Info": "提示",
}


def _local_name(term) -> str:
    s = str(term)
    if "#" in s:
        return s.rsplit("#", 1)[1]
    return s.rsplit("/", 1)[-1]


def _to_str(value) -> str:
    if value is None:
        return ""
    return str(value)


def _constraint_label(component) -> str:
    name = _local_name(component)
    return _CONSTRAINT_LABELS.get(name, name)


def parse_shacl_report(results_graph) -> list:
    """解析 SHACL 校验结果图，返回违规明细列表。"""
    violations = []
    for report in results_graph.subjects(RDF.type, SH.ValidationReport):
        for result in results_graph.objects(report, SH.result):
            component = results_graph.value(result, SH.sourceConstraintComponent)
            violations.append(
                {
                    "severity": _SEVERITY_LABELS.get(
                        _local_name(results_graph.value(result, SH.resultSeverity)),
                        _local_name(results_graph.value(result, SH.resultSeverity)),
                    ),
                    "focus_node": _to_str(results_graph.value(result, SH.focusNode)),
                    "path": _to_str(results_graph.value(result, SH.resultPath)),
                    "value": _to_str(results_graph.value(result, SH.value)),
                    "message": _to_str(results_graph.value(result, SH.resultMessage)),
                    "source_constraint": _to_str(component),
                    "source_shape": _to_str(results_graph.value(result, SH.sourceShape)),
                    "constraint_label": _constraint_label(component),
                }
            )
    return violations
