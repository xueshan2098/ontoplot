"""领域包：引擎与领域解耦。领域包 = 本体 schema + 抽取配置（JSON 可加载/可上传）。"""

import json
from dataclasses import asdict, dataclass, field, fields as dc_fields
from pathlib import Path
from typing import Optional

from .config import DEFAULT_GOLD_FILE, ONTOLOGY_IRI, PACKAGE_VERSIONS_DIR, PACKAGES_DIR, ensure_data_dirs
from .gold import (
    GoldAction,
    GoldClass,
    GoldField,
    GoldObjectProperty,
    GoldRelation,
    GoldRule,
    GoldStandard,
    load_gold_standard,
)

# 压裂领域的抽取配置（引擎按此配置通用执行；新领域只需提供自己的配置）。
FRAC_EXTRACTION = {
    "model": {
        "root_class": "frac:WellInfo",
        "root_prefix": "well_",
        "root_id_field": "well_id",
        "child_class": "frac:SegmentInfo",
        "child_id_field": "stage_no",
        "link_property": "hasStage",
    },
    "well": {
        "filename_patterns": {"well_id": r"^(.+?井)"},
        "fallback_patterns": {"well_id": r"井号[：:]\s*([^\s|，,。；;]+)"},
        "meta_fields": [
            {"code": "well_kind", "pattern": r"井\s*别[：:]\s*([\u4e00-\u9fa5]+?)(?=\s|\||井型|井号|，|,|。|$)", "numeric": False},
            {"code": "well_model", "pattern": r"井\s*型[：:]\s*([\u4e00-\u9fa5]+?)(?=\s|\||井别|井型|井号|，|,|。|$)", "numeric": False},
            {"code": "technology", "pattern": r"技术名称[：:]\s*([\u4e00-\u9fa5]+)", "numeric": False},
            {"code": "total_depth", "pattern": r"完钻井深[^0-9]{0,6}(\d+(?:\.\d+)?)", "numeric": True},
        ],
        "table_fields": [
            {"code": "casing_grade", "needles": ["钢级", "壁厚"], "row_contains": "油层套管", "column": 2, "numeric": False},
            {"code": "casing_thickness", "needles": ["钢级", "壁厚"], "row_contains": "油层套管", "column": 3, "numeric": True},
        ],
        "kv_tables": [{"first": "名称", "second": "数值", "target": "design_params"}],
    },
    "segments": [
        {
            "needles": ["射孔簇顶界"],
            "skip_rows": 2,
            "num_columns": {"cluster_count": 11, "hole_count": 9, "hole_density": 10, "bottom_depth": 12},
            "top_depth": {"columns": [1, 2, 3, 4, 5, 6], "op": "min"},
        },
        {
            "needles": ["总砂量"],
            "skip_rows": 2,
            "num_columns": {"total_proppant": 4, "net_fluid": 8, "fluid_intensity": 9, "prop_intensity": 10},
            "str_columns": {"fluid_rate": 11},
        },
        {
            "needles": ["静液柱压力"],
            "skip_rows": 2,
            "num_columns": {"pump_pressure": 4},
            "str_columns": {"fluid_rate": 1},
        },
    ],
}


@dataclass
class DomainPackage:
    id: str
    name: str
    ontology_iri: str
    prefix: str
    schema: GoldStandard
    extraction: dict = field(default_factory=dict)
    synonyms: list = field(default_factory=list)
    description: str = ""
    version: str = "1.0.0"
    changelog: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "ontology_iri": self.ontology_iri,
            "prefix": self.prefix,
            "description": self.description,
            "version": self.version,
            "changelog": self.changelog,
            "synonyms": [list(p) for p in self.synonyms],
            "schema": {
                "classes": [asdict(c) for c in self.schema.classes],
                "attributes": [asdict(f) for f in self.schema.attributes],
                "relations": [asdict(r) for r in self.schema.relations],
                "rules": [asdict(r) for r in self.schema.rules],
                "actions": [asdict(a) for a in self.schema.actions],
                "object_properties": [asdict(op) for op in self.schema.object_properties],
            },
            "extraction": self.extraction,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "DomainPackage":
        return cls(
            id=d["id"],
            name=d.get("name", d["id"]),
            ontology_iri=d.get("ontology_iri", f"https://example.org/ont/{d['id']}"),
            prefix=d.get("prefix", d["id"]),
            description=d.get("description", ""),
            schema=_schema_from_dict(d.get("schema", {})),
            extraction=d.get("extraction", {}),
            synonyms=d.get("synonyms", []),
            version=d.get("version", "1.0.0"),
            changelog=d.get("changelog", []),
        )


def _schema_from_dict(d: dict) -> GoldStandard:
    def _pick(item: dict, cls) -> dict:
        names = {f.name for f in dc_fields(cls)}
        return {k: v for k, v in item.items() if k in names}

    return GoldStandard(
        classes=[GoldClass(**_pick(x, GoldClass)) for x in d.get("classes", [])],
        attributes=[GoldField(**_pick(x, GoldField)) for x in d.get("attributes", d.get("attributes", []))],
        relations=[GoldRelation(**_pick(x, GoldRelation)) for x in d.get("relations", [])],
        rules=[GoldRule(**_pick(x, GoldRule)) for x in d.get("rules", [])],
        actions=[GoldAction(**_pick(x, GoldAction)) for x in d.get("actions", [])],
        object_properties=[GoldObjectProperty(**_pick(x, GoldObjectProperty)) for x in d.get("object_properties", [])],
    )


FRAC_SOURCE_CLASSES = [
    GoldClass("frac:LogData", "测井解释数据", "压前", "建模语义层", [], "", "", "测井曲线解释得到的储层物性、岩石力学和地应力参数"),
    GoldClass("frac:ReservoirGeologyData", "储层地质数据", "压前", "建模语义层", [], "", "", "岩心/岩屑实验分析得到的储层地质与地球化学参数"),
    GoldClass("frac:CurveData", "施工曲线数据", "压中", "建模语义层", [], "", "", "压裂施工过程中实时采集的工程曲线数据"),
    GoldClass("frac:FractureData", "高频压力监测解释成果数据", "压中→压后", "建模语义层", [], "", "", "高频压力监测或裂缝诊断解释得到的裂缝几何形态参数"),
]

FRAC_OBJECT_PROPERTIES = [
    GoldObjectProperty("hasStage", "含压裂段", "frac:WellInfo", "frac:SegmentInfo", "stageOfWell", "一口井包含多个压裂段"),
    GoldObjectProperty("stageOfWell", "属于井", "frac:SegmentInfo", "frac:WellInfo", "hasStage", "压裂段所属的井"),
    GoldObjectProperty("hasLogData", "挂接测井解释数据", "frac:SegmentInfo", "frac:LogData", "", "压裂段挂接测井解释数据"),
    GoldObjectProperty("hasReservoirData", "挂接储层地质数据", "frac:SegmentInfo", "frac:ReservoirGeologyData", "", "压裂段挂接储层地质数据"),
    GoldObjectProperty("hasCurveData", "挂接施工曲线数据", "frac:SegmentInfo", "frac:CurveData", "", "压裂段挂接施工曲线数据"),
    GoldObjectProperty("hasFractureData", "挂接高频压力监测解释成果数据", "frac:SegmentInfo", "frac:FractureData", "", "压裂段挂接高频压力监测解释成果数据"),
    GoldObjectProperty("hasProductionData", "挂接返排生产数据", "frac:SegmentInfo", "frac:ProductivityParam", "", "压裂段挂接返排生产数据"),
]


def build_frac_package(gold_file=None) -> DomainPackage:
    """由金标 xlsx + 内置压裂抽取配置构建领域包。"""
    schema = load_gold_standard(gold_file or DEFAULT_GOLD_FILE)
    schema.classes = list(schema.classes) + FRAC_SOURCE_CLASSES
    schema.object_properties = FRAC_OBJECT_PROPERTIES
    return DomainPackage(
        id="frac",
        name="压裂全周期",
        ontology_iri=ONTOLOGY_IRI,
        prefix="frac",
        schema=schema,
        extraction=FRAC_EXTRACTION,
        description="压裂施工领域：压前/压中/压后全周期本体（含井、段、射孔、施工参数与业务规则/动作）。",
    )


def save_package(pkg: DomainPackage, path: Optional[Path] = None) -> Path:
    ensure_data_dirs()
    path = Path(path) if path else PACKAGES_DIR / f"{pkg.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pkg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_package(path) -> DomainPackage:
    return DomainPackage.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def list_packages() -> list:
    ensure_data_dirs()
    out = []
    for p in sorted(PACKAGES_DIR.glob("*.json")):
        try:
            out.append(load_package(p))
        except Exception:
            continue
    return out


def _version_dir(domain_id: str) -> Path:
    d = PACKAGE_VERSIONS_DIR / domain_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def publish_version(domain_id: str, version: str, note: str = "") -> DomainPackage:
    """把当前领域包发布为一个语义化版本快照，并更新 changelog。"""
    from datetime import datetime, timezone

    pkg = load_package(PACKAGES_DIR / f"{domain_id}.json")
    version = (version or "").strip() or pkg.version
    ts = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    pkg.version = version
    pkg.changelog.append({"version": version, "note": note, "timestamp": ts})
    snapshot = {"version": version, "note": note, "timestamp": ts, "package": pkg.to_dict()}
    path = _version_dir(domain_id) / f"{version}.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    save_package(pkg)
    return pkg


def list_versions(domain_id: str) -> list:
    d = PACKAGE_VERSIONS_DIR / domain_id
    if not d.exists():
        return []
    out = []
    for p in d.glob("*.json"):
        try:
            s = json.loads(p.read_text(encoding="utf-8"))
            out.append(
                {"version": s.get("version", p.stem), "note": s.get("note", ""), "timestamp": s.get("timestamp", "")}
            )
        except Exception:
            continue
    out.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return out


def rollback_version(domain_id: str, version: str) -> DomainPackage:
    p = PACKAGE_VERSIONS_DIR / domain_id / f"{version}.json"
    if not p.exists():
        raise FileNotFoundError(version)
    s = json.loads(p.read_text(encoding="utf-8"))
    pkg = DomainPackage.from_dict(s["package"])
    pkg.id = domain_id
    save_package(pkg)
    return pkg


ENTITY_KINDS = ("classes", "attributes", "relations", "rules", "actions", "object_properties")

_CLASS_BY_KIND = {
    "classes": GoldClass,
    "attributes": GoldField,
    "relations": GoldRelation,
    "rules": GoldRule,
    "actions": GoldAction,
    "object_properties": GoldObjectProperty,
}


def _entity_key(kind: str, item) -> str:
    if kind == "classes":
        return item.iri
    if kind == "attributes":
        return item.code
    if kind == "relations":
        return item.name
    if kind == "rules":
        return item.rid
    if kind == "actions":
        return item.aid
    if kind == "object_properties":
        return item.code
    return ""


def _schema_items(pkg: DomainPackage, kind: str) -> list:
    return getattr(pkg.schema, kind)


def _known_fields(cls) -> set:
    return {f.name for f in dc_fields(cls)}


def edit_entity(pkg: DomainPackage, kind: str, key: str, patch: dict) -> DomainPackage:
    cls = _CLASS_BY_KIND[kind]
    allowed = _known_fields(cls) - {_ENTITY_ID_FIELD[kind]}
    for item in _schema_items(pkg, kind):
        if _entity_key(kind, item) == key:
            for k, v in (patch or {}).items():
                if k in allowed:
                    setattr(item, k, v)
            return pkg
    raise KeyError(f"{kind}/{key} 不存在")


def add_entity(pkg: DomainPackage, kind: str, item: dict) -> DomainPackage:
    cls = _CLASS_BY_KIND[kind]
    known = _known_fields(cls)
    obj = cls(**{k: v for k, v in (item or {}).items() if k in known})
    _schema_items(pkg, kind).append(obj)
    return pkg


def delete_entity(pkg: DomainPackage, kind: str, key: str) -> tuple[DomainPackage, list[str]]:
    items = _schema_items(pkg, kind)
    target = next((i for i in items if _entity_key(kind, i) == key), None)
    if target is None:
        raise KeyError(f"{kind}/{key} 不存在")

    conflicts: list[str] = []
    if kind == "classes":
        iri = target.iri
        conflicts += [f"属性 {f.code} 引用类 {iri}" for f in pkg.schema.attributes if f.class_iri == iri]
        conflicts += [
            f"对象属性 {op.code} 引用类 {iri}"
            for op in pkg.schema.object_properties
            if op.domain == iri or op.range == iri
        ]
        conflicts += [
            f"规则 {r.rid} 引用类 {iri}"
            for r in pkg.schema.rules
            if r.target_class == iri or iri in (r.inputs or [])
        ]
        conflicts += [f"动作 {a.aid} 引用类 {iri}" for a in pkg.schema.actions if a.target_class == iri]
    elif kind == "attributes":
        model = (pkg.extraction or {}).get("model", {})
        for field_name in ("root_id_field", "child_id_field"):
            if model.get(field_name) == target.code:
                conflicts.append(f"抽取配置 model.{field_name} 引用属性 {target.code}")
    elif kind == "object_properties":
        model = (pkg.extraction or {}).get("model", {})
        if model.get("link_property") == target.code:
            conflicts.append(f"抽取配置 model.link_property 引用对象属性 {target.code}")

    if conflicts:
        return pkg, conflicts
    items.remove(target)
    return pkg, []


_ENTITY_ID_FIELD = {
    "classes": "iri",
    "attributes": "code",
    "relations": "name",
    "rules": "rid",
    "actions": "aid",
    "object_properties": "code",
}
