"""自然语言→SPARQL：清洗 LLM 输出并生成查询（无 key 时由接口层降级检索）。"""

import json
import re
import urllib.error
import urllib.request

NLQ_SYSTEM = (
    "你是本体查询助手。根据给定的本体 schema 上下文，把用户的自然语言问题转换成一条合法的 SPARQL 查询。"
    "只输出 SPARQL 查询本身，不要任何解释、不要 markdown 代码块。"
    "查询必须以 SELECT / ASK / CONSTRUCT / DESCRIBE 开头。"
    "前缀与 schema 上下文：\n<context>"
)

_SPARQL_STARTERS = ("SELECT", "ASK", "CONSTRUCT", "DESCRIBE", "PREFIX", "BASE")


def extract_sparql(text: str) -> str:
    """从 LLM 输出中提取 SPARQL：剥掉 markdown 代码块与前置说明文字。"""
    text = (text or "").strip()
    m = re.search(r"```(?:sparql)?\s*\n?(.*?)```", text, re.DOTALL | re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().upper().startswith(_SPARQL_STARTERS):
            return "\n".join(lines[i:]).strip()
    return text


def build_schema_context(pkg) -> str:
    """生成供 LLM 参考的紧凑 schema 上下文。"""
    lines = [f"prefix {pkg.prefix}: <{pkg.ontology_iri}#>"]
    lines.append("类：")
    for c in pkg.schema.classes:
        defn = f"（{c.definition}）" if c.definition else ""
        lines.append(f"  {c.iri} {c.zh}{defn}")
    lines.append("数据属性：")
    for f in pkg.schema.attributes:
        defn = f" 定义={f.definition}" if f.definition else ""
        lines.append(f"  {pkg.prefix}:{f.code} 名称={f.name} 类型={f.datatype} 类={f.class_iri}{defn}")
    lines.append("对象属性：")
    for op in pkg.schema.object_properties:
        lines.append(f"  {pkg.prefix}:{op.code} 名称={op.label} domain={op.domain} range={op.range}")
    return "\n".join(lines)


def _call_llm_text(text: str, key: str, base: str, model: str, system: str, temperature: float = 0.0, timeout: float = 60) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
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
        raise RuntimeError(f"LLM 接口错误 {exc.code}：{exc.read().decode('utf-8', 'ignore')[:300]}")
    except Exception as exc:
        raise RuntimeError(f"无法连接 LLM 接口：{exc}")
    try:
        return out["choices"][0]["message"]["content"]
    except Exception as exc:
        raise RuntimeError(f"LLM 返回内容解析失败：{exc}")


def generate_sparql(q: str, schema_context: str, prefix: str, key: str, base: str, model: str) -> str:
    """生成并清洗 SPARQL。"""
    system = NLQ_SYSTEM.replace("<prefix>", prefix).replace("<context>", schema_context)
    content = _call_llm_text(q, key, base, model, system)
    return extract_sparql(content)
