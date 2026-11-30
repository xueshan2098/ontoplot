"""领域包健康度评估（GOALSONG 14.6 简化版）。"""


def assess_health(pkg) -> dict:
    classes = pkg.schema.classes
    fields = pkg.schema.attributes
    ops = pkg.schema.object_properties
    declared = {c.iri for c in classes}
    n_cls = len(classes)
    n_fld = len(fields)

    def pct(n, total):
        return round(100 * n / total, 1) if total else 100.0

    cls_with_def = sum(1 for c in classes if (c.definition or c.reason))
    fld_with_def = sum(1 for f in fields if f.definition)
    fld_with_source = sum(1 for f in fields if f.source)
    fld_with_range = sum(1 for f in fields if f.value_min is not None or f.value_max is not None)
    pending = sum(1 for x in list(classes) + list(fields) if getattr(x, "review_status", "") == "pending")
    dangling = sum(1 for f in fields if f.class_iri and f.class_iri not in declared)

    connected = set()
    for op in ops:
        connected.add(op.domain)
        connected.add(op.range)
    orphans = sum(1 for c in classes if c.iri not in connected)

    entities = (pkg.extraction or {}).get("entities") or []
    calibrated = bool(entities)

    dimensions = {
        "class_definition": pct(cls_with_def, n_cls),
        "field_definition": pct(fld_with_def, n_fld),
        "source_coverage": pct(fld_with_source, n_fld),
        "value_range_coverage": pct(fld_with_range, n_fld),
        "orphan_ratio": pct(orphans, n_cls),
        "dangling_fields": dangling,
        "pending_review": pending,
        "calibrated": calibrated,
    }

    score = round(
        0.15 * dimensions["class_definition"]
        + 0.20 * dimensions["field_definition"]
        + 0.20 * dimensions["source_coverage"]
        + 0.10 * dimensions["value_range_coverage"]
        + 0.20 * (100 - dimensions["orphan_ratio"])
        + 0.15 * (100 if calibrated else 0),
        1,
    )
    score = max(0.0, min(100.0, score))

    return {
        "score": score,
        "version": pkg.version,
        "changelog": pkg.changelog,
        "dimensions": dimensions,
    }
