"""生成钻井领域包 schema（参照压裂领域包格式）并保存为 JSON。

用法：
  python scripts/build_drilling_package.py <输出路径> [更多输出路径...]
"""

import json
import sys
from pathlib import Path


def C(iri, zh, phase, layer, items, reason, way="合并", src=None):
    return {
        "iri": iri,
        "zh": zh,
        "phase": phase,
        "layer": layer,
        "source_iris": src or [],
        "attribute_items": items,
        "set_way": way,
        "reason": reason,
    }


def F(code, name, cls, unit="-", dt="xsd:decimal", phase="钻井前", role="输入特征", rule="", key=False):
    return {
        "code": code,
        "name": name,
        "unit": unit,
        "datatype": dt,
        "class_iri": cls,
        "phase": phase,
        "role": role,
        "extract_rule": rule,
        "is_key": key,
    }


def OP(code, label, domain, range_, inverse="", meaning=""):
    return {"code": code, "label": label, "domain": domain, "range": range_, "inverse_of": inverse, "meaning": meaning}


def REL(name, source, target, relation_type, cardinality, meaning):
    return {
        "name": name,
        "source": source,
        "target": target,
        "relation_type": relation_type,
        "cardinality": cardinality,
        "meaning": meaning,
    }


def R(rid, name, rtype, logic, output, target, inputs):
    return {
        "rid": rid,
        "name": name,
        "rule_type": rtype,
        "logic": logic,
        "output": output,
        "target_class": target,
        "inputs": inputs,
    }


def A(aid, name, trig, cond, atype, content, target):
    return {
        "aid": aid,
        "name": name,
        "trigger_rule": trig,
        "trigger_condition": cond,
        "action_type": atype,
        "content": content,
        "target_class": target,
    }


classes = [
    C("drill:WellInfo", "井基本信息", "钻井前", "建模语义层", "井号、井别、井型、设计井深、完钻井深、目的层", "钻井施工的井对象，含基础属性与设计目标"),
    C("drill:WellboreStructure", "井身结构", "钻井前", "建模语义层", "开次、钻头尺寸、套管尺寸、钢级、壁厚、下深", "各开次井身结构设计数据"),
    C("drill:FormationInfo", "地层信息", "钻井前", "建模语义层", "层位、顶深、底深、岩性、压力系数、破裂压力、坍塌压力", "地层压力与岩性约束"),
    C("drill:DrillingFluid", "钻井液", "钻井中", "建模语义层", "密度、粘度、失水量、固相含量", "钻井液性能参数"),
    C("drill:BHA", "钻具组合", "钻井中", "建模语义层", "钻头型号、钻具组合、喷嘴组合", "钻具组合配置"),
    C("drill:DrillingParams", "钻井参数", "钻井中", "建模语义层", "转速、钻压、排量、泵压、扭矩", "实时钻井工程参数"),
    C("drill:TimeEfficiency", "钻井时效", "钻井中", "建模语义层", "进尺、纯钻时间、机械钻速", "钻井时效统计"),
    C("drill:Cementing", "固井", "钻井后", "建模语义层", "水泥浆密度、注灰量、候凝时间", "固井施工参数"),
    C("drill:LoggingData", "测井数据", "钻井后", "建模语义层", "井径、声波时差、自然伽马、电阻率、密度", "测井曲线数据"),
    C("drill:Incident", "事故复杂", "钻井中", "建模语义层", "事故类型、严重程度", "钻井事故与复杂情况"),
    C("drill:DrillingEvaluation", "钻井效果评价", "钻井后", "业务评价层", "机械钻速等级、井身质量等级、事故率", "基于施工与结果评价钻井效果", way="派生"),
    C("drill:ImprovementRecommendation", "改进措施建议", "全周期", "业务评价层", "建议类型", "后续井优化建议", way="映射"),
    C("drill:ComprehensiveEvaluation", "综合评价", "全周期", "业务评价层", "综合评价等级", "面向决策的总括评价", way="派生"),
]

fields = [
    F("well_id", "井号", "drill:WellInfo", "-", "xsd:string", "钻井前", "主键", "从原始井名提取并标准化井号", key=True),
    F("well_kind", "井别", "drill:WellInfo", "-", "xsd:string", "钻井前", "基础属性"),
    F("well_model", "井型", "drill:WellInfo", "-", "xsd:string", "钻井前", "基础属性"),
    F("design_depth", "设计井深", "drill:WellInfo", "m", "xsd:decimal", "钻井前", "基础属性"),
    F("total_depth", "完钻井深", "drill:WellInfo", "m", "xsd:decimal", "钻井前", "基础属性"),
    F("target_layer", "目的层", "drill:WellInfo", "-", "xsd:string", "钻井前", "基础属性"),
    F("casing_round", "开次", "drill:WellboreStructure", "次", "xsd:integer", "钻井前", "主键", "按开次序号直接取值", key=True),
    F("bit_size", "钻头尺寸", "drill:WellboreStructure", "mm", "xsd:decimal", "钻井前", "井身结构"),
    F("casing_size", "套管尺寸", "drill:WellboreStructure", "mm", "xsd:decimal", "钻井前", "井身结构"),
    F("casing_grade", "钢级", "drill:WellboreStructure", "-", "xsd:string", "钻井前", "井身结构", "直接取套管钢级"),
    F("casing_thickness", "壁厚", "drill:WellboreStructure", "mm", "xsd:decimal", "钻井前", "井身结构"),
    F("setting_depth", "下深", "drill:WellboreStructure", "m", "xsd:decimal", "钻井前", "井身结构"),
    F("formation", "层位", "drill:FormationInfo", "-", "xsd:string", "钻井前", "地层信息"),
    F("top_depth", "顶深", "drill:FormationInfo", "m", "xsd:decimal", "钻井前", "地层信息"),
    F("bottom_depth", "底深", "drill:FormationInfo", "m", "xsd:decimal", "钻井前", "地层信息"),
    F("lithology", "岩性", "drill:FormationInfo", "-", "xsd:string", "钻井前", "地层信息"),
    F("pressure_coefficient", "压力系数", "drill:FormationInfo", "-", "xsd:decimal", "钻井前", "地层信息"),
    F("fracture_pressure", "破裂压力", "drill:FormationInfo", "MPa", "xsd:decimal", "钻井前", "地层信息"),
    F("collapse_pressure", "坍塌压力", "drill:FormationInfo", "MPa", "xsd:decimal", "钻井前", "地层信息"),
    F("mud_density", "密度", "drill:DrillingFluid", "g/cm3", "xsd:decimal", "钻井中", "钻井液参数"),
    F("viscosity", "粘度", "drill:DrillingFluid", "s", "xsd:decimal", "钻井中", "钻井液参数"),
    F("fluid_loss", "失水量", "drill:DrillingFluid", "ml", "xsd:decimal", "钻井中", "钻井液参数"),
    F("solid_content", "固相含量", "drill:DrillingFluid", "%", "xsd:decimal", "钻井中", "钻井液参数"),
    F("bit_type", "钻头型号", "drill:BHA", "-", "xsd:string", "钻井中", "钻具组合"),
    F("bha_desc", "钻具组合", "drill:BHA", "-", "xsd:string", "钻井中", "钻具组合"),
    F("nozzle_desc", "喷嘴组合", "drill:BHA", "-", "xsd:string", "钻井中", "钻具组合"),
    F("rpm", "转速", "drill:DrillingParams", "r/min", "xsd:decimal", "钻井中", "钻井参数"),
    F("wob", "钻压", "drill:DrillingParams", "kN", "xsd:decimal", "钻井中", "钻井参数"),
    F("flow_rate", "排量", "drill:DrillingParams", "L/s", "xsd:decimal", "钻井中", "钻井参数"),
    F("pump_pressure", "泵压", "drill:DrillingParams", "MPa", "xsd:decimal", "钻井中", "钻井参数"),
    F("torque", "扭矩", "drill:DrillingParams", "kN·m", "xsd:decimal", "钻井中", "钻井参数"),
    F("footage", "进尺", "drill:TimeEfficiency", "m", "xsd:decimal", "钻井中", "时效"),
    F("pure_drilling_time", "纯钻时间", "drill:TimeEfficiency", "h", "xsd:decimal", "钻井中", "时效"),
    F("rop", "机械钻速", "drill:TimeEfficiency", "m/h", "xsd:decimal", "钻井中", "时效"),
    F("slurry_density", "水泥浆密度", "drill:Cementing", "g/cm3", "xsd:decimal", "钻井后", "固井参数"),
    F("slurry_volume", "注灰量", "drill:Cementing", "m3", "xsd:decimal", "钻井后", "固井参数"),
    F("waiting_time", "候凝时间", "drill:Cementing", "h", "xsd:decimal", "钻井后", "固井参数"),
    F("cal", "井径", "drill:LoggingData", "mm", "xsd:decimal", "钻井后", "测井数据"),
    F("ac", "声波时差", "drill:LoggingData", "μs/m", "xsd:decimal", "钻井后", "测井数据"),
    F("gr", "自然伽马", "drill:LoggingData", "API", "xsd:decimal", "钻井后", "测井数据"),
    F("rt", "电阻率", "drill:LoggingData", "Ω·m", "xsd:decimal", "钻井后", "测井数据"),
    F("den", "密度", "drill:LoggingData", "g/cm3", "xsd:decimal", "钻井后", "测井数据"),
    F("incident_type", "事故类型", "drill:Incident", "-", "xsd:string", "钻井中", "事故复杂"),
    F("severity", "严重程度", "drill:Incident", "-", "xsd:string", "钻井中", "事故复杂"),
    F("rop_level", "机械钻速等级", "drill:DrillingEvaluation", "-", "xsd:string", "钻井后", "评价"),
    F("wellbore_quality", "井身质量等级", "drill:DrillingEvaluation", "-", "xsd:string", "钻井后", "评价"),
    F("incident_rate", "事故率", "drill:DrillingEvaluation", "%", "xsd:decimal", "钻井后", "评价"),
    F("suggestion_type", "建议类型", "drill:ImprovementRecommendation", "-", "xsd:string", "全周期", "建议"),
    F("overall_level", "综合评价等级", "drill:ComprehensiveEvaluation", "-", "xsd:string", "全周期", "评价"),
]

object_properties = [
    OP("hasSection", "含开次", "drill:WellInfo", "drill:WellboreStructure", "sectionOfWell", "一口井包含多个开次"),
    OP("sectionOfWell", "属于井", "drill:WellboreStructure", "drill:WellInfo", "hasSection", "开次所属的井"),
    OP("hasFormation", "挂接地层信息", "drill:WellInfo", "drill:FormationInfo", "", "井挂接地层信息"),
    OP("hasMud", "挂接钻井液", "drill:WellInfo", "drill:DrillingFluid", "", "井挂接钻井液性能数据"),
    OP("hasBHA", "挂接钻具组合", "drill:WellInfo", "drill:BHA", "", "井挂接钻具组合"),
    OP("hasDrillingParams", "挂接钻井参数", "drill:WellInfo", "drill:DrillingParams", "", "井挂接实时钻井参数"),
    OP("hasTimeEfficiency", "挂接钻井时效", "drill:WellInfo", "drill:TimeEfficiency", "", "井挂接钻井时效统计"),
    OP("hasCementing", "挂接固井", "drill:WellInfo", "drill:Cementing", "", "井挂接固井施工参数"),
    OP("hasLogging", "挂接测井数据", "drill:WellInfo", "drill:LoggingData", "", "井挂接测井数据"),
    OP("hasIncident", "发生事故复杂", "drill:WellInfo", "drill:Incident", "", "井发生的事故复杂情况"),
]

relations = [
    REL("井→井身结构开次", "井基础数据（井号）", "井身结构数据（井号+开次）", "井号相等", "一对多", "一口井包含多个开次，开次为井身结构核心实体"),
    REL("井→地层信息", "井基础数据（井号）", "地层信息（井号+层位）", "井号相等", "一对多", "一口井对应多个层位的地层信息"),
    REL("井→钻井液", "井基础数据（井号）", "钻井液数据（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一组钻井液性能数据"),
    REL("井→钻具组合", "井基础数据（井号）", "钻具组合（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一套钻具组合"),
    REL("井→钻井参数", "井基础数据（井号）", "钻井参数（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一组实时钻井参数"),
    REL("井→钻井时效", "井基础数据（井号）", "钻井时效（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一组时效统计"),
    REL("井→固井", "井基础数据（井号）", "固井数据（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一组固井施工参数"),
    REL("井→测井数据", "井基础数据（井号）", "测井数据（井号+开次）", "井号+开次相等", "一对一", "一口井各开次对应一组测井数据"),
    REL("井→事故复杂", "井基础数据（井号）", "事故复杂（井号+时间）", "井号相等", "一对多", "一口井可能发生多次事故复杂情况"),
]

rules = [
    R("D01", "地层压力异常预警规则", "阈值判断", "压力系数超出安全窗口（如大于1.3或小于0.9）判定为异常", "压力异常等级", "drill:ComprehensiveEvaluation", ["drill:FormationInfo"]),
    R("D02", "井控风险分级规则", "组合判断", "结合压力系数、地层流体、井深与邻井资料对井控风险分级", "井控风险等级", "drill:ComprehensiveEvaluation", ["drill:FormationInfo", "drill:WellInfo"]),
    R("D03", "钻井液密度匹配性规则", "阈值判断", "钻井液密度与地层压力当量密度匹配程度判定", "密度匹配性", "drill:ComprehensiveEvaluation", ["drill:DrillingFluid", "drill:FormationInfo"]),
    R("D04", "机械钻速分级规则", "阈值判断", "按机械钻速对施工效率进行高、中、低分级", "机械钻速等级", "drill:DrillingEvaluation", ["drill:TimeEfficiency"]),
    R("D05", "卡钻风险识别规则", "组合判断", "结合扭矩、摩阻与井径变化识别卡钻风险", "卡钻风险", "drill:Incident", ["drill:DrillingParams", "drill:LoggingData"]),
    R("D06", "井漏风险识别规则", "阈值判断", "钻井液漏失量或液面下降超过阈值判定井漏风险", "井漏风险", "drill:Incident", ["drill:DrillingFluid"]),
    R("D07", "井身质量评价规则", "组合判断", "结合井径扩大率与井斜对井身质量进行评价", "井身质量等级", "drill:DrillingEvaluation", ["drill:LoggingData", "drill:WellboreStructure"]),
    R("D08", "固井质量评价规则", "阈值判断", "结合水泥返深、候凝时间与注灰量评价固井质量", "固井质量等级", "drill:DrillingEvaluation", ["drill:Cementing"]),
    R("D09", "钻井效果综合评价规则", "派生判断", "综合机械钻速、井身质量与事故情况评价单井钻井效果", "钻井效果等级", "drill:DrillingEvaluation", ["drill:TimeEfficiency", "drill:Incident"]),
    R("D10", "全周期综合评价规则", "派生判断", "综合地质条件、钻井施工、固井与事故形成全周期总评", "全周期综合评价结论", "drill:ComprehensiveEvaluation", ["drill:FormationInfo", "drill:DrillingParams", "drill:Cementing", "drill:Incident"]),
    R("D11", "优化建议映射规则", "映射判断", "根据地质、施工与结果匹配建议库输出优化建议", "优化建议类型", "drill:ImprovementRecommendation", ["drill:FormationInfo", "drill:DrillingParams", "drill:DrillingEvaluation"]),
]

actions = [
    A("DA01", "压力异常预警动作", "D01", "压力异常等级=异常", "预警", "提示现场核查地层压力与钻井液密度，加密监测", "drill:ComprehensiveEvaluation"),
    A("DA02", "井控风险复核动作", "D02", "井控风险等级=高", "复核", "复核井控装置与应急措施，必要时调整钻井液密度", "drill:ComprehensiveEvaluation"),
    A("DA03", "钻井液密度调整动作", "D03", "密度匹配性=不匹配", "调整", "调整钻井液密度至地层压力窗口", "drill:ImprovementRecommendation"),
    A("DA04", "机械钻速优化动作", "D04", "机械钻速等级=低", "建议", "优化钻压、转速与钻头选型", "drill:ImprovementRecommendation"),
    A("DA05", "卡钻风险处置动作", "D05", "输出结果=卡钻风险", "处置", "调整钻具活动、改善井眼清洁，必要时起钻", "drill:Incident"),
    A("DA06", "井漏处置动作", "D06", "输出结果=井漏风险", "处置", "降排量、加堵漏材料，必要时停钻处理", "drill:Incident"),
    A("DA07", "井身质量复核动作", "D07", "井身质量等级=差", "复核", "复核井径与井斜，评估是否需要纠斜或扩眼", "drill:DrillingEvaluation"),
    A("DA08", "固井质量复核动作", "D08", "固井质量等级=差", "复核", "复核水泥返深与候凝时间，必要时补注水泥", "drill:DrillingEvaluation"),
    A("DA09", "钻井效果复盘动作", "D09", "钻井效果等级=差", "复盘", "复盘施工执行与事故，形成问题清单", "drill:DrillingEvaluation"),
    A("DA10", "后续井优化反馈动作", "D10", "输出结果=全周期综合评价结论", "建议", "将评价结论反馈至后续井设计，形成优化闭环", "drill:ImprovementRecommendation"),
]

package = {
    "id": "drilling",
    "name": "钻井全周期",
    "ontology_iri": "https://example.org/ont/drilling",
    "prefix": "drill",
    "description": "钻井施工领域：钻井前/钻井中/钻井后/完井全周期本体（井身结构、地层、钻井液、钻具组合、钻井参数、时效、固井、测井、事故复杂与业务规则/动作）。抽取配置为模板，需按实际钻井文档表格调整 needles 与列号。",
    "schema": {
        "classes": classes,
        "fields": fields,
        "relations": relations,
        "rules": rules,
        "actions": actions,
        "object_properties": object_properties,
    },
    "extraction": {
        "model": {
            "root_class": "drill:WellInfo",
            "root_prefix": "well_",
            "root_id_field": "well_id",
            "child_class": "drill:WellboreStructure",
            "child_id_field": "casing_round",
            "link_property": "hasSection",
        },
        "well": {
            "filename_patterns": {"well_id": r"^(.+?井)"},
            "meta_fields": [
                {"code": "well_kind", "pattern": r"井\s*别[：:]\s*([\u4e00-\u9fa5]+?)(?=\s|\||井型|井号|，|,|。|$)", "numeric": False},
                {"code": "well_model", "pattern": r"井\s*型[：:]\s*([\u4e00-\u9fa5]+?)(?=\s|\||井别|井型|井号|，|,|。|$)", "numeric": False},
                {"code": "design_depth", "pattern": r"设计井深[^0-9]{0,6}(\d+(?:\.\d+)?)", "numeric": True},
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
                "needles": ["开次"],
                "skip_rows": 2,
                "num_columns": {
                    "casing_round": 0,
                    "bit_size": 1,
                    "casing_size": 2,
                    "casing_thickness": 3,
                    "setting_depth": 4,
                },
                "str_columns": {},
            }
        ],
    },
}


def main():
    if len(sys.argv) < 2:
        print("用法：python scripts/build_drilling_package.py <输出路径> [更多路径]")
        sys.exit(1)
    text = json.dumps(package, ensure_ascii=False, indent=2)
    for path in sys.argv[1:]:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        print("saved:", p)


if __name__ == "__main__":
    main()
