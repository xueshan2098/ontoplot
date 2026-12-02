"""加载压裂全周期金标本体（xlsx）为结构化数据。"""

from dataclasses import dataclass, field
from typing import Optional

from .xlsxio import read_sheets


@dataclass
class GoldClass:
    iri: str
    zh: str
    phase: str = ""
    layer: str = ""
    source_iris: list = field(default_factory=list)
    attribute_items: str = ""
    set_way: str = ""
    reason: str = ""
    definition: str = ""
    source: str = ""
    confidence: float = 1.0
    review_status: str = "approved"


@dataclass
class GoldField:
    code: str
    name: str
    unit: str
    datatype: str
    class_iri: str
    phase: str = ""
    role: str = ""
    extract_rule: str = ""
    is_key: bool = False
    definition: str = ""
    value_min: Optional[float] = None
    value_max: Optional[float] = None
    source: str = ""
    confidence: float = 1.0
    review_status: str = "approved"


@dataclass
class GoldRelation:
    name: str
    source: str
    target: str
    relation_type: str
    cardinality: str
    meaning: str


@dataclass
class GoldRule:
    rid: str
    name: str
    rule_type: str
    logic: str
    output: str
    target_class: str
    inputs: list = field(default_factory=list)


@dataclass
class GoldAction:
    aid: str
    name: str
    trigger_rule: str
    trigger_condition: str
    action_type: str
    content: str
    target_class: str


@dataclass
class GoldObjectProperty:
    code: str
    label: str
    domain: str
    range: str
    inverse_of: str = ""
    meaning: str = ""
    source: str = ""


@dataclass
class GoldStandard:
    classes: list
    attributes: list
    relations: list
    rules: list
    actions: list
    object_properties: list = field(default_factory=list)

    def field_map(self) -> dict:
        return {f.code: f for f in self.attributes}


def _header_index(row, *names):
    for name in names:
        if name in row:
            return row.index(name)
    return -1


def _clean_iris(text: str) -> list:
    if not text:
        return []
    return [t.strip() for t in text.replace("；", ";").split(";") if t.strip()]


def _norm_type(dt: str) -> str:
    dt = (dt or "").strip()
    if dt in ("字符串", "文本"):
        return "xsd:string"
    if dt in ("整数", "整型"):
        return "xsd:integer"
    if dt in ("数值", "数字", "小数"):
        return "xsd:decimal"
    return "xsd:string"


def load_gold_standard(path) -> GoldStandard:
    sheets = read_sheets(str(path))

    classes = []
    for row in sheets.get("本体类设计说明", [])[1:]:
        if not row or row[0].strip() == "说明项":
            break
        if row[0].strip().startswith(("备注", "说明")):
            continue
        row = row + [""] * 10
        classes.append(
            GoldClass(
                iri=row[2].strip(),
                zh=row[1].strip(),
                phase=row[0].strip(),
                layer=row[8].strip(),
                source_iris=_clean_iris(row[4]),
                attribute_items=row[5].strip(),
                set_way=row[6].strip(),
                reason=row[7].strip(),
            )
        )

    fields = []
    for row in sheets.get("特征属性定义", [])[1:]:
        if not row or row[0].strip().startswith(("备注", "说明")):
            continue
        row = row + [""] * 16
        fields.append(
            GoldField(
                code=row[6].strip(),
                name=row[5].strip(),
                unit=row[8].strip(),
                datatype=_norm_type(row[9]),
                class_iri=row[12].strip(),
                phase=row[0].strip(),
                role=row[2].strip(),
                extract_rule=row[15].strip(),
                is_key=row[10].strip() == "Y",
            )
        )

    relations = []
    for row in sheets.get("实体关联关系", [])[1:]:
        if not row or row[0].strip().startswith(("备注", "说明")):
            continue
        row = row + [""] * 7
        relations.append(
            GoldRelation(
                name=row[1].strip(),
                source=row[2].strip(),
                target=row[3].strip(),
                relation_type=row[4].strip(),
                cardinality=row[5].strip(),
                meaning=row[6].strip(),
            )
        )

    rules = []
    for row in sheets.get("业务规则设计说明", [])[1:]:
        if not row or row[0].strip().startswith(("备注", "说明")):
            continue
        row = row + [""] * 13
        rules.append(
            GoldRule(
                rid=row[1].strip(),
                name=row[2].strip(),
                rule_type=row[3].strip(),
                logic=row[6].strip(),
                output=row[8].strip(),
                target_class=row[10].strip(),
                inputs=_clean_iris(row[5]),
            )
        )

    actions = []
    for row in sheets.get("业务动作设计说明", [])[1:]:
        if not row or row[0].strip().startswith(("备注", "说明")):
            continue
        row = row + [""] * 12
        actions.append(
            GoldAction(
                aid=row[1].strip(),
                name=row[2].strip(),
                trigger_rule=row[3].strip(),
                trigger_condition=row[4].strip(),
                action_type=row[6].strip(),
                content=row[7].strip(),
                target_class=row[9].strip(),
            )
        )

    return GoldStandard(classes=classes, attributes=fields, relations=relations, rules=rules, actions=actions)
