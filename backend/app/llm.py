"""LLM 从文档自动抽取领域本体 schema，生成领域包；无 key 时降级为启发式草案。"""

import json
import math
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .bootstrap import _valid_prefix, build_package_from_documents
from .config import CANDIDATES_DIR
from .docio import SUPPORTED_EXT, parse_document
from .docxio import Para, Table
from .domain import DomainPackage, save_package
from .gold import GoldAction, GoldClass, GoldField, GoldObjectProperty, GoldRelation, GoldRule, GoldStandard


class LLMHttpError(RuntimeError):
    """LLM 接口返回 4xx/5xx（配置类错误），不应重试。"""

    def __init__(self, status: int, detail: str):
        self.status = status
        super().__init__(f"LLM 接口返回错误 {status}：{detail}")

SYSTEM_PROMPT = (
    "你是资深本体工程师。请从给定业务文档中抽取领域本体，并仅输出一个 JSON 对象，"
    "字段为：name（领域名）、classes（数组，元素含 iri/zh/phase/layer/definition/source/confidence）、"
    "data_properties（数组，元素含 code/name/unit/datatype/class_iri/is_key/definition/"
    "value_min/value_max/source/confidence）、"
    "object_properties（数组，元素含 code/label/domain/range/inverse_of/meaning）、"
    "relations（数组，元素含 name/source/target/relation_type/cardinality/meaning）、"
    "rules（数组，元素含 rid/name/rule_type/logic/output/target_class/inputs）、"
    "actions（数组，元素含 aid/name/trigger_rule/trigger_condition/action_type/content/target_class）。"
    "source 为该条目在文档中的依据（章节或表格名）；confidence 为 0 到 1 的可信度小数；"
    "value_min/value_max 仅在数值属性给出业务量程时输出，否则省略。"
    "data_properties 的 name 必须直接使用文档表格中的真实表头/属性标签（如“业务活动”“操作岗位/部门”），不要改成抽象近义词。"
    "如果文档中存在“一行一条记录”的表格（首列通常是编号/序号），请把这些列作为同一个记录类的 data_properties，"
    "并把首列作为该类的 is_key 属性（name 用“编号”或“序号”）；不要把同一行的不同列分散到不同类。"
    "object_properties 必须覆盖所有类：每个类至少要作为一条 object_properties 的 domain 或 range 出现，形成连通关系图，不要留下孤立类。"
    "iri 使用前缀 <prefix>（如 <prefix>:WellInfo）；datatype 仅用 xsd:string/xsd:decimal/xsd:integer；"
    "rule_type 仅用 阈值判断/组合判断/派生判断/映射判断；action_type 仅用 预警/处置/建议/复核/调整/复盘/输出。"
    "actions 的 trigger_rule 应填写触发该动作的规则 rid（若该动作由某条规则触发），尽量不为空。"
    "只抽取文档中出现过的概念，宁缺毋滥。"
    "示例（钻井领域，仅示意结构，不要照抄内容）："
    '{"name":"钻井","classes":[{"iri":"drill:WellInfo","zh":"井基本信息","definition":"一口井的基础信息","source":"井信息表","confidence":0.9}],'
    '"data_properties":[{"code":"well_id","name":"井号","unit":"-","datatype":"xsd:string","class_iri":"drill:WellInfo","is_key":true,"definition":"井的唯一编号","source":"井信息表","confidence":0.95}],'
    '"object_properties":[{"code":"hasSegment","label":"含井段","domain":"drill:WellInfo","range":"drill:SegmentInfo","inverse_of":"segmentOfWell","meaning":"一口井包含多个井段"}],'
    '"relations":[{"name":"井→井段","source":"井","target":"井段","relation_type":"组成关系","cardinality":"一对多","meaning":"一口井包含多个井段"}],"rules":[],"actions":[]}'
)


def _doc_text(path) -> str:
    blocks = parse_document(path)
    lines = []
    for b in blocks:
        if isinstance(b, Para):
            lines.append(b.text)
        elif isinstance(b, Table):
            for r in b.rows:
                lines.append(" | ".join(r))
    return "\n".join(lines)


def _collect_text(doc_dir, max_chars=16000) -> str:
    files = []
    for ext in SUPPORTED_EXT:
        files.extend(Path(doc_dir).glob(f"*{ext}"))
    files = sorted(files)
    text = ""
    for f in files:
        try:
            t = _doc_text(f)
        except Exception:
            continue
        text += f"\n\n=== 文档：{f.name} ===\n{t}"
        if len(text) >= max_chars:
            break
    return text[:max_chars]


ABOX_LLM_TIMEOUT = 30


def _llm_config():
    """读取 LLM 配置：统一走 settings（环境变量/.env 优先，其次 data/llm_config.json）。"""
    from .settings import llm_config

    return llm_config()


def _embedding_config():
    """读取独立的 Embedding 配置；不复用主 LLM 的 key/base。"""
    from .settings import embedding_config

    return embedding_config()


def _call_llm(text: str, prefix: str, key: str, base: str, model: str, system: str = None, temperature: float = 0.0, timeout: float = 90) -> dict:
    system_prompt = (system or SYSTEM_PROMPT).replace("<prefix>", prefix)
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        "response_format": {"type": "json_object"},
    }
    if temperature is not None:
        payload["temperature"] = temperature
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{base.rstrip('/')}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:400]
        raise LLMHttpError(exc.code, detail)
    except Exception as exc:
        raise RuntimeError(f"无法连接 LLM 接口（请检查 Base URL 与网络）：{exc}")
    try:
        return json.loads(out["choices"][0]["message"]["content"])
    except Exception as exc:
        raise RuntimeError(f"LLM 返回内容解析失败：{exc}")


def _to_float_opt(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _to_confidence(v):
    try:
        c = float(v)
    except (TypeError, ValueError):
        return 0.5
    return max(0.0, min(1.0, c))


def _llm_to_package(data: dict, domain_id: str, name: str, ontology_iri: str) -> DomainPackage:
    prefix = _valid_prefix(domain_id)

    classes = [
        GoldClass(
            iri=c.get("iri") or f"{prefix}:{c.get('zh', '')}",
            zh=c.get("zh", ""),
            phase=c.get("phase", ""),
            layer=c.get("layer", "建模语义层"),
            source_iris=[],
            attribute_items="",
            set_way="合并",
            reason=c.get("definition", ""),
            definition=c.get("definition", ""),
            source=c.get("source", ""),
            confidence=_to_confidence(c.get("confidence")),
            review_status="pending",
        )
        for c in data.get("classes", [])
    ]
    local_map = {c.iri.split(":")[-1]: c.iri for c in classes}

    def _qualify(ref: str) -> str:
        ref = (ref or "").strip()
        if not ref:
            return ""
        if ":" in ref:
            return ref
        return local_map.get(ref, ref)

    fields = [
        GoldField(
            code=f.get("code", ""),
            name=f.get("name", ""),
            unit=f.get("unit", "-"),
            datatype=f.get("datatype", "xsd:string"),
            class_iri=_qualify(f.get("class_iri", "")),
            phase=f.get("phase", ""),
            role="主键" if f.get("is_key") else "输入特征",
            extract_rule="",
            is_key=bool(f.get("is_key")),
            definition=f.get("definition", ""),
            value_min=_to_float_opt(f.get("value_min")),
            value_max=_to_float_opt(f.get("value_max")),
            source=f.get("source", ""),
            confidence=_to_confidence(f.get("confidence")),
            review_status="pending",
        )
        for f in data.get("data_properties", [])
    ]
    declared = {c.iri for c in classes}
    for f in fields:
        if f.class_iri and f.class_iri not in declared:
            classes.append(
                GoldClass(
                    iri=f.class_iri,
                    zh=f.class_iri.split(":")[-1],
                    phase="",
                    layer="建模语义层",
                    source_iris=[],
                    attribute_items="",
                    set_way="合并",
            reason="由属性引用自动补全的类",
                    definition="",
                    source=f.source,
                    confidence=f.confidence,
                    review_status="pending",
                )
            )
            declared.add(f.class_iri)
    object_properties = [
        GoldObjectProperty(
            op.get("code", ""),
            op.get("label", ""),
            _qualify(op.get("domain", "")),
            _qualify(op.get("range", "")),
            op.get("inverse_of", ""),
            op.get("meaning", ""),
        )
        for op in data.get("object_properties", [])
    ]
    relations = [
        GoldRelation(
            r.get("name", ""),
            r.get("source", ""),
            r.get("target", ""),
            r.get("relation_type", ""),
            r.get("cardinality", ""),
            r.get("meaning", ""),
        )
        for r in data.get("relations", [])
    ]
    rules = [
        GoldRule(
            r.get("rid", ""),
            r.get("name", ""),
            r.get("rule_type", ""),
            r.get("logic", ""),
            r.get("output", ""),
            _qualify(r.get("target_class", "")),
            [_qualify(x) for x in r.get("inputs", [])],
        )
        for r in data.get("rules", [])
    ]
    actions = [
        GoldAction(
            a.get("aid", ""),
            a.get("name", ""),
            a.get("trigger_rule", ""),
            a.get("trigger_condition", ""),
            a.get("action_type", ""),
            a.get("content", ""),
            _qualify(a.get("target_class", "")),
        )
        for a in data.get("actions", [])
    ]

    # 规则/动作编号统一重排：按名称排序后连续编号，并重映射动作的触发规则引用
    rules = sorted(rules, key=lambda r: (r.name or "", r.rid or ""))
    rid_map = {}
    for i, r in enumerate(rules, 1):
        rid_map[r.rid] = f"R{i:02d}"
        r.rid = f"R{i:02d}"
    _ensure_unique_rule_names(rules)

    actions = sorted(actions, key=lambda a: (a.name or "", a.aid or ""))
    for i, a in enumerate(actions, 1):
        a.aid = f"A{i:02d}"
        if a.trigger_rule in rid_map:
            a.trigger_rule = rid_map[a.trigger_rule]

    root_class = classes[0].iri if classes else f"{prefix}:Document"
    child_class = classes[1].iri if len(classes) > 1 else root_class
    link = object_properties[0].code if object_properties else ""
    extraction = {
        "model": {
            "root_class": root_class,
            "root_prefix": "doc_",
            "root_id_field": "doc_id",
            "child_class": child_class,
            "child_id_field": "id",
            "link_property": link,
        },
        "well": {"filename_patterns": {}, "meta_fields": [], "table_fields": [], "kv_tables": []},
        "segments": [],
    }

    return DomainPackage(
        id=domain_id,
        name=name or data.get("name", domain_id),
        ontology_iri=ontology_iri,
        prefix=prefix,
        description="由 LLM 从文档自动生成的领域包（建议人工复核，抽取配置需按实际文档标定）。",
        schema=GoldStandard(classes, fields, relations, rules, actions, object_properties),
        extraction=extraction,
    )


def _mark_review(pkg: DomainPackage, status: str) -> DomainPackage:
    for c in pkg.schema.classes:
        c.review_status = status
    for f in pkg.schema.attributes:
        f.review_status = status
    return pkg


def _link_orphan_classes(pkg: DomainPackage) -> DomainPackage:
    """为不连通的类/类簇补一条指向根类的低置信桥接关联。"""
    classes = pkg.schema.classes
    if not classes:
        return pkg
    root = classes[0].iri
    class_iris = {c.iri for c in classes}
    adj = {c.iri: set() for c in classes}
    for op in pkg.schema.object_properties:
        if op.domain in class_iris and op.range in class_iris:
            adj[op.domain].add(op.range)
            adj[op.range].add(op.domain)
    used_codes = {op.code for op in pkg.schema.object_properties}

    seen = set()
    components = []
    for c in classes:
        if c.iri in seen:
            continue
        stack = [c.iri]
        seen.add(c.iri)
        comp = []
        while stack:
            x = stack.pop()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        components.append(comp)

    by_iri = {c.iri: c for c in classes}
    for comp in components:
        if root in comp:
            continue
        target = next((iri for iri in comp if iri != root), comp[0])
        tc = by_iri.get(target)
        if tc is None:
            continue
        local = target.split(":")[-1]
        code = "has" + local
        while code in used_codes:
            code += "X"
        used_codes.add(code)
        pkg.schema.object_properties.append(
            GoldObjectProperty(
                code=code,
                label=f"关联{tc.zh}",
                domain=root,
                range=target,
                inverse_of="",
                meaning="自动推断：补齐跨章节关联，待人工复核",
                source="自动推断",
            )
        )
    return pkg


def validate_draft(draft: dict) -> list:
    """校验 LLM 生成的领域包草稿结构，返回错误列表（空列表表示通过）。"""
    if not isinstance(draft, dict):
        return ["draft 必须是 JSON 对象"]
    errors = []
    for key in ("classes", "data_properties", "object_properties"):
        if not isinstance(draft.get(key), list):
            errors.append(f"缺少 {key} 数组")
    return errors


def _is_check_detail_target(target_class: str) -> bool:
    text = (target_class or "").lower()
    return any(k in text for k in ("checkdetail", "rulecheck", "校验明细"))


def _ensure_unique_rule_names(rules) -> list:
    """确保业务规则名在包内唯一；校验明细类目标规则优先加“（校验明细）”。"""
    if not rules:
        return rules
    for r in rules:
        if not (r.name or "").strip():
            r.name = "未命名规则"

    groups: dict = {}
    for r in rules:
        groups.setdefault(r.name.strip(), []).append(r)

    ordered = []
    for name, group in groups.items():
        ordered.extend(group)
        if len(group) <= 1:
            continue
        for r in group:
            if _is_check_detail_target(r.target_class):
                r.name = f"{name}（校验明细）"

    used = set()
    for r in ordered:
        base = r.name.strip()
        candidate = base
        n = 1
        while candidate in used:
            n += 1
            candidate = f"{base}（{n}）"
        r.name = candidate
        used.add(candidate)
    return rules


def _merge_by_key(items: list) -> list:
    merged: dict = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        key = item.get("__key__")
        if not key:
            continue
        try:
            conf = float(item.get("confidence") or 0.5)
        except (TypeError, ValueError):
            conf = 0.5
        if key not in merged:
            merged[key] = item
            continue
        try:
            cur = float(merged[key].get("confidence") or 0.0)
        except (TypeError, ValueError):
            cur = 0.0
        if conf > cur:
            merged[key] = item
    return list(merged.values())


def merge_llm_drafts(drafts: list) -> dict:
    """对多份 LLM 草稿做多数/置信度合并：同名实体保留置信度最高的一份。"""
    acc = {
        "name": "",
        "classes": [],
        "data_properties": [],
        "object_properties": [],
        "relations": [],
        "rules": [],
        "actions": [],
    }
    for d in drafts:
        if not isinstance(d, dict):
            continue
        acc["name"] = acc["name"] or d.get("name", "")
        for key, key_field in (
            ("classes", ("iri", "zh")),
            ("data_properties", ("code", "name")),
            ("object_properties", ("code", "label")),
            ("relations", ("name",)),
            ("rules", ("rid", "name")),
            ("actions", ("aid", "name")),
        ):
            for item in d.get(key, []) or []:
                if not isinstance(item, dict):
                    continue
                item = dict(item)
                item["__key__"] = next((item.get(f) for f in key_field if item.get(f)), "")
                acc[key].append(item)

    out: dict = {"name": acc["name"]}
    for key in ("classes", "data_properties", "object_properties", "relations", "rules", "actions"):
        out[key] = [
            {k: v for k, v in it.items() if k != "__key__"}
            for it in _merge_by_key(acc[key])
        ]
    return out


def generate_candidates(domain_id: str, name: str, doc_dir, ontology_iri=None, config=None):
    """生成待审核候选领域包，写入 data/candidates/{id}.json。返回 (pkg, mode, path)。"""
    ontology_iri = ontology_iri or f"https://example.org/ont/{domain_id}"
    key, base, model = _llm_config()
    if not key:
        pkg = build_package_from_documents(doc_dir, domain_id, name, ontology_iri)
        mode = "heuristic"
        for c in pkg.schema.classes:
            c.confidence = 0.5
        for f in pkg.schema.attributes:
            f.confidence = 0.5
        pkg.description = "未配置 LLM key，已用启发式从文档归纳候选领域包（待人工审核）。"
    else:
        config = config or _extraction_config_from_env()
        data = extract_candidates_two_stage(doc_dir, _valid_prefix(domain_id), config)
        if data is None:
            # 两阶段失败时回退到整篇单次抽取 + 多采样自洽
            text = _collect_text(doc_dir)
            drafts = []
            for _ in range(config.samples):
                try:
                    d = _call_llm(
                        text, _valid_prefix(domain_id), key, base, model,
                        system=_build_system_prompt(config), temperature=config.temperature,
                    )
                except Exception:
                    continue
                if not validate_draft(d):
                    drafts.append(d)
            data = merge_llm_drafts(drafts) if len(drafts) > 1 else (drafts[0] if drafts else None)
        if data is None:
            pkg = build_package_from_documents(doc_dir, domain_id, name, ontology_iri)
            mode = "heuristic"
            for c in pkg.schema.classes:
                c.confidence = 0.5
            for f in pkg.schema.attributes:
                f.confidence = 0.5
            pkg.description = "LLM 生成失败，已用启发式从文档归纳候选领域包（待人工审核）。"
        else:
            data = enforce_provenance(data)
            pkg = _llm_to_package(data, domain_id, name, ontology_iri)
            mode = "llm"
    _link_orphan_classes(pkg)
    _mark_review(pkg, "pending")
    CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)
    path = CANDIDATES_DIR / f"{domain_id}.json"
    path.write_text(json.dumps(pkg.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return pkg, mode, path


def approve_candidates(domain_id: str, package_dict: dict, packages_dir=None, candidates_dir=None):
    """人工审核通过后落包：全部条目标记 approved 并保存，同时移除候选文件。"""
    pkg = DomainPackage.from_dict(package_dict)
    pkg.id = domain_id
    _mark_review(pkg, "approved")
    pkg_path = Path(packages_dir) / f"{domain_id}.json" if packages_dir else None
    path = save_package(pkg, pkg_path)
    cd = Path(candidates_dir) if candidates_dir else CANDIDATES_DIR
    cand = cd / f"{domain_id}.json"
    if cand.exists():
        cand.unlink()
    return path


def generate_package(domain_id: str, name: str, doc_dir, ontology_iri=None):
    """向后兼容包装：返回 (DomainPackage, mode)，mode 为 'llm' 或 'heuristic'。"""
    pkg, mode, _ = generate_candidates(domain_id, name, doc_dir, ontology_iri)
    return pkg, mode


ABOX_SYSTEM = (
    "你是本体实例抽取器。请从文档文本中抽取符合给定实体结构的实例记录，仅输出一个 JSON 对象："
    '{"records": [...]}。每个根实体记录包含 "entity_key"（根实体 key，必须是实体结构中 root=true 的 key）、'
    "该根实体的 id 属性值，以及子实体列表（子实体 key 作为列表名，元素为子记录对象）。"
    "请优先从正文（段落、叙述性文字，而非表格）中抽取字段值：每个字段已给出 code/name/definition/unit，"
    "输出时用 code 作为键、值为抽取到的内容；数值字段直接输出数字（不加单位）。"
    "id 字段必须是简短标识（如井号、段号），严禁输出整段文字、表头、单位或描述。"
    "数值字段只输出数字；遇到单位、表头、描述性文字时，请省略该字段，而不是把文本填进去。"
    "只抽取文档中真实出现的值，宁缺毋滥。"
    "实体结构：<structure>"
)


def _abox_structure(entities, gold=None) -> list:
    """构建 LLM 抽取用的实体结构；提供 gold 时按 schema 字段对齐。"""
    fields_by_class: dict = {}
    if gold is not None:
        for f in getattr(gold, "attributes", []):
            fields_by_class.setdefault(f.class_iri, []).append(f)
    out = []
    for e in entities:
        item = {
            "key": e.key,
            "class_iri": e.class_iri,
            "id_field": e.id_field,
            "root": bool(e.root),
            "parent": e.parent,
        }
        if gold is not None:
            item["fields"] = [
                {
                    "code": f.code,
                    "name": f.name,
                    "unit": f.unit,
                    "datatype": f.datatype,
                    "definition": f.definition,
                }
                for f in fields_by_class.get(e.class_iri, [])
            ]
        else:
            item["numeric_fields"] = sorted({c for t in (e.tables or []) for c in ((t or {}).get("num_columns") or {})})
            item["string_fields"] = sorted({c for t in (e.tables or []) for c in ((t or {}).get("str_columns") or {})})
        out.append(item)
    return out


def _looks_narrative(value) -> bool:
    s = (str(value) if value is not None else "").strip()
    if not s:
        return False
    if len(s) > 80:
        return True
    return any(ch in s for ch in "。，；：！？、\n\r")


def _valid_abox_id(value, datatype) -> bool:
    if value is None:
        return False
    s = str(value).strip()
    if not s:
        return False
    if datatype in ("xsd:decimal", "xsd:integer"):
        try:
            float(s)
            return True
        except (TypeError, ValueError):
            return False
    return not _looks_narrative(s)


def extract_abox_via_llm(doc_text, entities, ontology_iri, prefix, gold=None):
    """用 LLM 从文档文本抽取实例（ABox），返回根记录列表；失败或无 key 返回 None。"""
    entities = list(entities or [])
    roots = {e.key: e for e in entities if e.root}
    if not roots:
        return None
    key, base, model = _llm_config()
    if not key:
        return None

    structure = json.dumps(_abox_structure(entities, gold), ensure_ascii=False)
    if gold is not None:
        numeric_codes = {f.code for f in getattr(gold, "attributes", []) if f.datatype in ("xsd:decimal", "xsd:integer")}
        field_datatypes = {f.code: f.datatype for f in getattr(gold, "attributes", [])}
    else:
        numeric_codes = {c for e in entities for t in (e.tables or []) for c in ((t or {}).get("num_columns") or {})}
        field_datatypes = {}
    children_by_parent = {}
    for e in entities:
        if not e.root and e.parent:
            children_by_parent.setdefault(e.parent, []).append(e)
    system = ABOX_SYSTEM.replace("<structure>", structure)
    try:
        data = _call_llm(doc_text, prefix, key, base, model, system=system, timeout=ABOX_LLM_TIMEOUT)
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        return None

    def coerce(rec):
        if not isinstance(rec, dict):
            return None
        out = {}
        for k, v in rec.items():
            if k in numeric_codes:
                if v in (None, ""):
                    continue
                try:
                    out[k] = float(v)
                    continue
                except (TypeError, ValueError):
                    continue
            if isinstance(v, dict):
                v = coerce(v)
                if v is None:
                    return None
            elif isinstance(v, list):
                items = []
                for x in v:
                    if isinstance(x, dict):
                        x = coerce(x)
                        if x is None:
                            return None
                    items.append(x)
                v = items
            out[k] = v
        return out

    def prune(node, entity):
        if not isinstance(node, dict):
            return None
        if not _valid_abox_id(node.get(entity.id_field), field_datatypes.get(entity.id_field)):
            return None
        for child in children_by_parent.get(entity.key, []):
            lst = node.get(child.key)
            if isinstance(lst, list):
                kept = []
                for item in lst:
                    item = prune(item, child)
                    if item is not None:
                        kept.append(item)
                node[child.key] = kept
        return node

    result = []
    for rec in data["records"]:
        if not isinstance(rec, dict):
            return None
        root_key = rec.get("entity_key")
        root = roots.get(root_key)
        if root is None:
            return None
        rec = coerce(rec)
        if rec is None:
            return None
        rec = prune(rec, root)
        if rec is None:
            continue
        rec.pop("entity_key", None)
        rec["_root"] = root_key
        rec.setdefault("source", "llm")
        result.append(rec)
    return result


def merge_abox_records(rule_records, llm_records, entities) -> list:
    """把 LLM 抽取的记录合并进规则抽取记录：按根实体 id 对齐，补齐缺失字段。"""
    by_key = {e.key: e for e in entities}
    child_keys = {e.key for e in entities if not e.root}
    out = [dict(r) for r in (rule_records or [])]

    index = {}
    for r in out:
        entity = by_key.get(r.get("_root"))
        if entity is not None and r.get(entity.id_field) not in (None, ""):
            index[(r["_root"], str(r[entity.id_field]))] = r

    for lr in llm_records or []:
        entity = by_key.get(lr.get("_root"))
        if entity is None:
            continue
        rid = lr.get(entity.id_field)
        key = (lr.get("_root"), str(rid)) if rid not in (None, "") else None
        target = index.get(key) if key else None
        if target is None:
            merged = {k: v for k, v in lr.items()}
            merged.setdefault("source", "")
            out.append(merged)
            if key:
                index[key] = merged
            continue
        for k, v in lr.items():
            if k == "_root":
                continue
            if k in child_keys:
                existing = list(target.get(k) or [])
                child_entity = by_key.get(k)
                seen = {
                    str(s.get(child_entity.id_field))
                    for s in existing
                    if child_entity is not None and s.get(child_entity.id_field) is not None
                }
                for s in v or []:
                    cid = s.get(child_entity.id_field) if child_entity is not None else None
                    if cid is None or str(cid) not in seen:
                        existing.append(s)
                        if cid is not None:
                            seen.add(str(cid))
                target[k] = existing
            elif target.get(k) in (None, ""):
                target[k] = v
    return out


@dataclass
class Chunk:
    source: str
    heading: str
    text: str
    index: int


@dataclass
class ExtractionConfig:
    temperature: float = 0.0
    max_retries: int = 2
    samples: int = 1
    max_chunk_chars: int = 8000
    max_chunks: int = 16
    max_workers: int = 6
    few_shot: str = ""
    prompt_template: str = ""


def chunk_document(blocks, source, max_chars: int = 3000) -> list:
    """按标题（# 开头）与大小把文档块切成若干分块。"""
    chunks: list = []
    heading = ""
    buffer: list = []
    buf_len = 0

    def flush():
        nonlocal buffer, buf_len
        if buffer:
            chunks.append(Chunk(source=source, heading=heading, text="\n".join(buffer), index=len(chunks)))
            buffer, buf_len = [], 0

    for b in blocks:
        if isinstance(b, Para):
            text = (b.text or "").strip()
            if not text:
                continue
            if text.startswith("#"):
                flush()
                heading = text.lstrip("#").strip()
                continue
            buffer.append(text)
            buf_len += len(text)
        elif isinstance(b, Table):
            for r in b.rows:
                line = " | ".join(r)
                buffer.append(line)
                buf_len += len(line)
        if buf_len >= max_chars:
            flush()
    flush()
    return chunks


def _merge_chunks(chunks, target: int) -> list:
    """按顺序把若干小块合并到不超过 target 个，保持文档顺序与总量。"""
    if len(chunks) <= target:
        return chunks
    total = sum(len(c.text) for c in chunks) or 1
    per = math.ceil(total / target)
    out: list = []
    buf: list = []
    buf_len = 0
    sources: list = []
    heading = ""
    for c in chunks:
        if buf and buf_len >= per:
            out.append(Chunk(source="、".join(sources), heading=heading, text="\n\n".join(buf), index=len(out)))
            buf, buf_len, sources = [], 0, []
        buf.append(c.text)
        buf_len += len(c.text)
        if c.source and c.source not in sources:
            sources.append(c.source)
        heading = heading or c.heading
    if buf:
        out.append(Chunk(source="、".join(sources), heading=heading, text="\n\n".join(buf), index=len(out)))
    return out


def _call_llm_retry(text, prefix, key, base, model, system=None, temperature=0.0, max_retries=2) -> dict:
    last = None
    for _ in range(max_retries + 1):
        try:
            return _call_llm(text, prefix, key, base, model, system=system, temperature=temperature)
        except LLMHttpError as exc:
            if exc.status < 500 and exc.status != 429:
                raise
            last = exc
        except Exception as exc:
            last = exc
    raise RuntimeError(f"LLM 调用失败（已重试 {max_retries} 次）：{last}")


CANDIDATE_SYSTEM = SYSTEM_PROMPT + (
    "\n本次输入是文档的一个分块，来源：<source>。只抽取该分块中真实出现的概念；"
    "每条抽取项的 source 字段填该分块的来源（章节或表格名）。"
)


def _build_system_prompt(config, source=None) -> str:
    """按配置组装 system 提示词：模板覆盖优先，再追加 few-shot 示例。"""
    base = config.prompt_template or (CANDIDATE_SYSTEM if source else SYSTEM_PROMPT)
    if source:
        base = base.replace("<source>", source)
    if config.few_shot:
        base += "\n\nFew-shot 示例：\n" + config.few_shot
    return base


def enforce_provenance(data: dict) -> dict:
    """强制出处：source 为空/缺失的抽取项标记为待人工确认。"""
    if not isinstance(data, dict):
        return data
    for key in ("classes", "data_properties", "object_properties", "relations", "rules", "actions"):
        for item in data.get(key) or []:
            if isinstance(item, dict) and not item.get("source"):
                item["source"] = "待人工确认（缺出处）"
    return data


def _extraction_config_from_env() -> ExtractionConfig:
    from .settings import env

    def _num(name, default):
        raw = env(name, str(default)) or default
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default

    return ExtractionConfig(
        temperature=_num("FRAC_LLM_TEMPERATURE", 0.0),
        max_retries=max(0, int(_num("FRAC_LLM_RETRIES", 2))),
        samples=max(1, int(_num("FRAC_LLM_SAMPLES", 1))),
        max_chunk_chars=max(500, int(_num("FRAC_LLM_CHUNK_CHARS", 8000))),
        max_chunks=max(1, int(_num("FRAC_LLM_MAX_CHUNKS", 16))),
        max_workers=max(1, int(_num("FRAC_LLM_MAX_WORKERS", 6))),
    )


def extract_candidates_two_stage(doc_dir, prefix, config=None, ontology_iri=None) -> dict:
    """两阶段抽取：逐分块候选生成（高召回）→ 跨块合并（高精度）。"""
    config = config or _extraction_config_from_env()
    key, base, model = _llm_config()
    if not key:
        return None
    files = []
    for ext in SUPPORTED_EXT:
        files.extend(Path(doc_dir).glob(f"*{ext}"))
    files = sorted(files)

    parsed = []
    for f in files:
        try:
            parsed.append((f, parse_document(f)))
        except Exception:
            continue

    def make_chunks(size):
        chunks = []
        for f, blocks in parsed:
            chunks.extend(chunk_document(blocks, f.name, size))
        return chunks

    # 分块硬上限：超量时放大分块尺寸；标题边界仍超量则截断，保证 LLM 调用次数有界。
    chunks = make_chunks(config.max_chunk_chars)
    if len(chunks) > config.max_chunks:
        total_chars = sum(len(c.text) for c in chunks) or 1
        eff = max(config.max_chunk_chars, math.ceil(total_chars / config.max_chunks))
        chunks = make_chunks(eff)[: config.max_chunks]
    chunks = _merge_chunks(chunks, max(1, config.max_workers))

    def do(chunk):
        system = _build_system_prompt(config, source=f"{chunk.source}#{chunk.heading}")
        chunk_drafts = []
        for _ in range(config.samples):
            try:
                raw = _call_llm_retry(
                    chunk.text, prefix, key, base, model,
                    system=system, temperature=config.temperature, max_retries=config.max_retries,
                )
            except LLMHttpError as exc:
                if exc.status < 500 and exc.status != 429:
                    raise
                continue
            except Exception:
                continue
            if validate_draft(raw):
                continue
            chunk_drafts.append(raw)
        return merge_llm_drafts(chunk_drafts) if len(chunk_drafts) > 1 else (chunk_drafts[0] if chunk_drafts else None)

    try:
        with ThreadPoolExecutor(max_workers=max(1, config.max_workers)) as ex:
            drafts = [d for d in ex.map(do, chunks) if d]
    except LLMHttpError:
        return None
    if not drafts:
        return None
    merged = merge_llm_drafts(drafts) if len(drafts) > 1 else drafts[0]
    return enforce_provenance(merged)
