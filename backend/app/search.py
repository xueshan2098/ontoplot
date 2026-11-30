"""向量语义检索：优先 LLM embeddings，无 key 时降级为本地字符 n-gram 余弦。"""

import json
import hashlib
import math
import os
import urllib.error
import urllib.request
from pathlib import Path


def _tokens(text: str) -> list[str]:
    text = (text or "").strip()
    chars = list(text.replace(" ", ""))
    if not chars:
        return []
    grams = list(chars)
    grams += ["".join(chars[i : i + 2]) for i in range(len(chars) - 1)]
    return grams


def local_embed(texts: list[str]) -> list[list[float]]:
    texts = [t or "" for t in texts]
    vocab: dict[str, int] = {}
    for t in texts:
        for tok in _tokens(t):
            vocab.setdefault(tok, len(vocab))
    dim = len(vocab)
    if dim == 0:
        return [[0.0] for _ in texts]

    import numpy as np

    mat = np.zeros((len(texts), dim))
    for i, t in enumerate(texts):
        for tok in _tokens(t):
            mat[i, vocab[tok]] += 1.0
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    mat = mat / norms
    return [row.tolist() for row in mat]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def concept_fingerprint(items: list[dict], version: str = "") -> str:
    """领域包版本 + 概念内容哈希，作为 embedding 缓存键。"""
    payload = {
        "version": version or "",
        "items": [{"id": it.get("id", ""), "text": it.get("text", "")} for it in items],
    }
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def write_embedding_cache(path, fingerprint: str, vectors: list[list[float]]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps({"fingerprint": fingerprint, "vectors": vectors}, ensure_ascii=False),
        encoding="utf-8",
    )


def read_embedding_cache(path) -> tuple[str, list[list[float]]] | None:
    p = Path(path)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        fp = data.get("fingerprint", "")
        vectors = data.get("vectors")
        if isinstance(fp, str) and fp and isinstance(vectors, list):
            return fp, vectors
    except Exception:
        return None
    return None


def embed_items_cached(
    items: list[dict],
    key: str,
    base: str,
    model: str,
    cache_path,
    version: str = "",
) -> tuple[list[list[float]], bool]:
    """向量化概念列表，命中缓存时直接复用；返回 (vectors, cache_hit)。"""
    fingerprint = concept_fingerprint(items, version)
    cached = read_embedding_cache(cache_path)
    if cached and cached[0] == fingerprint:
        return cached[1], True
    vectors = embed_via_llm([it.get("text", "") for it in items], key, base, model)
    write_embedding_cache(cache_path, fingerprint, vectors)
    return vectors, False


def build_concept_index(gold) -> list[dict]:
    items: list[dict] = []
    for c in gold.classes:
        text = " ".join(x for x in [c.zh, c.definition, c.reason, c.attribute_items] if x) or c.iri
        items.append(
            {
                "id": c.iri,
                "kind": "class",
                "label": c.zh,
                "text": text,
            }
        )
    for f in gold.attributes:
        text = " ".join(x for x in [f.name, f.definition, f.class_iri, f.extract_rule] if x) or f.code
        items.append(
            {
                "id": f.code,
                "kind": "field",
                "label": f.name,
                "text": text,
            }
        )
    for r in gold.rules:
        text = " ".join(x for x in [r.name, r.logic, r.output, r.rule_type] if x) or r.rid
        items.append(
            {
                "id": r.rid,
                "kind": "rule",
                "label": r.name,
                "text": text,
            }
        )
    for a in gold.actions:
        text = " ".join(x for x in [a.name, a.content, a.action_type, a.trigger_condition] if x) or a.aid
        items.append(
            {
                "id": a.aid,
                "kind": "action",
                "label": a.name,
                "text": text,
            }
        )
    return items


def embed_via_llm(texts: list[str], key: str, base: str, model: str = "") -> list[list[float]]:
    model = model or os.environ.get("FRAC_LLM_EMBEDDING_MODEL", "text-embedding-3-small")
    base = (base or "").rstrip("/")
    if base.endswith("/embeddings"):
        base = base[: -len("/embeddings")]
    if not texts:
        return []

    vectors: list[list[float]] = []
    for i in range(0, len(texts), 10):
        chunk = texts[i : i + 10]
        payload = {"model": model, "input": chunk}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/embeddings",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                out = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")[:200]
            raise RuntimeError(f"Embedding 接口返回错误 {exc.code}：{detail}")
        except Exception as exc:
            raise RuntimeError(f"无法连接 Embedding 接口：{exc}")
        try:
            data = out.get("data", [])
            data = sorted(data, key=lambda d: d.get("index", 0))
            vectors.extend([d["embedding"] for d in data])
        except Exception as exc:
            raise RuntimeError(f"Embedding 返回解析失败：{exc}")
    return vectors


def search_concepts(
    gold,
    query: str,
    top_k: int = 10,
    key: str = "",
    base: str = "",
    model: str = "",
    item_vectors: list[list[float]] | None = None,
) -> list[dict]:
    items = build_concept_index(gold)
    if not items:
        return []
    if item_vectors is not None and len(item_vectors) == len(items):
        vectors = item_vectors
        if key:
            qv = embed_via_llm([query], key, base, model)[0]
        else:
            qv = local_embed([query])[0]
    elif key:
        qv = embed_via_llm([query], key, base, model)[0]
        vectors = embed_via_llm([it["text"] for it in items], key, base, model)
    else:
        all_vecs = local_embed([query] + [it["text"] for it in items])
        qv = all_vecs[0]
        vectors = all_vecs[1:]

    scored = [dict(it, score=round(cosine(qv, v), 6)) for it, v in zip(items, vectors)]
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[: max(1, min(top_k, len(scored)))]
