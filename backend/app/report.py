"""校验报告与金标对齐指标（属性集合由领域包 entities 配置推导）。"""

from .extract import iter_records, normalize_extraction

DEFAULT_MODEL = {"root_class": "frac:WellInfo", "child_class": "frac:SegmentInfo"}


def build_report(gold, records, model=None) -> dict:
    entities = model if isinstance(model, list) else normalize_extraction({"model": model or DEFAULT_MODEL})
    field_by_code = {f.code: f for f in gold.attributes}
    class_iris = {c.iri for c in gold.classes}

    coverage = {f.code: {"name": f.name, "class": f.class_iri, "populated": 0, "total": 0} for f in gold.attributes}

    def _records(entity):
        for ent, rec in iter_records(records, entities):
            if ent.key == entity.key:
                yield rec

    for entity in entities:
        for rec in _records(entity):
            for code, value in rec.items():
                if code in coverage:
                    coverage[code]["total"] += 1
                    if value not in (None, ""):
                        coverage[code]["populated"] += 1

    issues = []
    for f in gold.attributes:
        if f.class_iri and f.class_iri not in class_iris:
            issues.append(f"属性 {f.code}({f.name}) 引用了未声明的类 {f.class_iri}")

    populated_fields = [c for c in coverage.values() if c["populated"] > 0]

    def _num(value):
        try:
            return float(str(value).strip())
        except (TypeError, ValueError):
            return None

    violations = []

    def check_range(code, value, record_id, entity_key):
        f = field_by_code.get(code)
        if not f or value in (None, ""):
            return
        if f.value_min is None and f.value_max is None:
            return
        num = _num(value)
        if num is None:
            return
        if (f.value_min is not None and num < f.value_min) or (f.value_max is not None and num > f.value_max):
            violations.append(
                {
                    "code": code,
                    "value": value,
                    "min": f.value_min,
                    "max": f.value_max,
                    "entity": entity_key,
                    "record": record_id,
                }
            )

    for entity in entities:
        for rec in _records(entity):
            rid = rec.get(entity.id_field)
            for code, value in rec.items():
                if code in field_by_code:
                    check_range(code, value, rid, entity.key)

    def _prov(items):
        total = len(items)
        with_source = sum(1 for x in items if getattr(x, "source", ""))
        pending = sum(1 for x in items if getattr(x, "review_status", "") == "pending")
        rejected = sum(1 for x in items if getattr(x, "review_status", "") == "rejected")
        confs = [getattr(x, "confidence", 1.0) for x in items]
        avg = (sum(confs) / len(confs)) if confs else 1.0
        return {
            "total": total,
            "with_source": with_source,
            "pending": pending,
            "rejected": rejected,
            "avg_confidence": round(avg, 3),
        }

    return {
        "issues": issues,
        "issue_count": len(issues),
        "populated_field_count": len(populated_fields),
        "total_field_count": len(gold.attributes),
        "coverage": coverage,
        "provenance": {"classes": _prov(gold.classes), "fields": _prov(gold.attributes)},
        "value_range_violations": violations,
    }
