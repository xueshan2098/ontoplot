"""FastAPI 服务：领域包管理、文档上传、流水线、SPARQL、校验、检索与导出。"""

import json
import shutil
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from rdflib import Graph

from . import pipeline
from .bootstrap import build_package_from_documents
from .config import CANDIDATES_DIR, DATA_DIR, DEFAULT_DOC_DIR, PACKAGE_VERSIONS_DIR, PACKAGES_DIR, UPLOADS_DIR, ensure_data_dirs, ensure_output_dir, safe_filename
from .docio import SUPPORTED_EXT
from .domain import (
    ENTITY_KINDS,
    DomainPackage,
    add_entity,
    delete_entity,
    edit_entity,
    list_versions,
    load_package,
    publish_version,
    rollback_version,
    save_package,
)
from .eval_history import compare_snapshots, list_snapshots, save_snapshot
from .health import assess_health
from .owlview import list_owl_files, parse_owl_summary
from .reasoner import EXTERNAL_PROFILES, filter_invalid_triples, reason_external, reason_in_memory
from .search import build_concept_index, embed_items_cached, search_concepts

app = FastAPI(title="本体语义建模平台OntoPlot", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def api_error(status_code: int, code: str, message: str, detail=None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "code": code,
            "message": message,
            "detail": detail if detail is not None else message,
        },
    )


_STATUS_CODES = {
    400: "VALIDATION_ERROR",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_ERROR",
    502: "BAD_GATEWAY",
}


@app.exception_handler(HTTPException)
async def _http_exception_handler(request: Request, exc: HTTPException):
    detail = exc.detail
    message = detail if isinstance(detail, str) else "请求处理失败"
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "code": _STATUS_CODES.get(exc.status_code, "ERROR"),
            "message": message,
            "detail": detail,
        },
    )


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"code": "VALIDATION_ERROR", "message": "请求参数校验失败", "detail": exc.errors()},
    )


@app.exception_handler(Exception)
async def _unhandled_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"code": "INTERNAL_ERROR", "message": "服务器内部错误", "detail": str(exc)},
    )

def _domain_output_prefix(domain_id: str) -> str:
    """根据领域 ID 生成输出文件前缀（领域ID_）。"""
    return safe_filename(domain_id)


def _graph(domain_id: str) -> Graph:
    out = ensure_output_dir()
    p = out / domain_id / f"{_domain_output_prefix(domain_id)}_ontology.owl"
    if not p.exists():
        path = PACKAGES_DIR / f"{domain_id}.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="领域包不存在")
        pipeline.run(domain_package_path=path)
    g = Graph()
    g.parse(str(p))
    return g


_SPARQL_STARTERS = ("SELECT", "CONSTRUCT", "DESCRIBE", "ASK", "PREFIX", "BASE")


def _run_sparql(graph: Graph, query: str) -> dict:
    """在图上执行 SPARQL；语法错误时返回 {"error": ...}，否则返回结构化结果。"""
    q = (query or "").strip()
    if not q:
        return {"error": "SPARQL 查询为空"}
    head = q.lstrip(" \t\r\n").upper()
    if not head.startswith(_SPARQL_STARTERS):
        first = q.lstrip(" \t\r\n")[:1]
        return {
            "error": (
                f"SPARQL 语法错误：查询必须以 SELECT / CONSTRUCT / DESCRIBE / ASK / PREFIX 开头，"
                f"当前首字符为“{first}”。请粘贴标准 SPARQL 语句；自然语言问题请改用“检索”功能。"
            )
        }
    try:
        res = graph.query(q)
    except Exception as exc:
        return {"error": f"SPARQL 语法错误：{exc}"}
    if res.type == "ASK":
        return {"type": "ask", "result": bool(res.askAnswer)}
    if res.type == "SELECT":
        rows = []
        for row in res:
            rows.append({str(v): str(row[v]) for v in res.vars if row[v] is not None})
        return {"type": "select", "vars": [str(v) for v in res.vars], "rows": rows}
    text = res.serialize(format="turtle")
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    return {"type": str(res.type), "result": text}


def _resolve_domain(payload: dict) -> tuple:
    """返回 (DomainPackage, domain_id, doc_dir)。"""
    payload = payload or {}
    if payload.get("domain_package"):
        pkg = DomainPackage.from_dict(payload["domain_package"])
    elif payload.get("domain_package_path"):
        pkg = load_package(payload["domain_package_path"])
    else:
        domain_id = (payload.get("domain_id") or "").strip()
        if not domain_id:
            raise HTTPException(status_code=400, detail="缺少 domain_id")
        path = PACKAGES_DIR / f"{domain_id}.json"
        if path.exists():
            pkg = load_package(path)
        else:
            up = UPLOADS_DIR / domain_id
            docs = [p for p in up.iterdir() if p.is_file()] if up.exists() else []
            if not docs:
                raise HTTPException(status_code=404, detail=f"领域包 {domain_id} 不存在，且无已上传文档")
            pkg = build_package_from_documents(up, domain_id)
    doc_dir = payload.get("doc_dir")
    if not doc_dir:
        up = UPLOADS_DIR / pkg.id
        if up.exists() and any(any(up.glob(f"*{ext}")) for ext in SUPPORTED_EXT):
            doc_dir = str(up)
        else:
            doc_dir = str(DEFAULT_DOC_DIR)
    return pkg, pkg.id, doc_dir


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/domains")
def list_domains():
    ensure_data_dirs()
    seen = set()
    out = []
    for p in sorted(PACKAGES_DIR.glob("*.json")):
        try:
            pkg = load_package(p)
            if pkg.id in seen:
                continue
            seen.add(pkg.id)
            out.append(
                {
                    "id": pkg.id,
                    "name": pkg.name,
                    "description": pkg.description,
                    "builtin": False,
                    "classes": len(pkg.schema.classes),
                    "attributes": len(pkg.schema.attributes),
                }
            )
        except Exception:
            continue
    if UPLOADS_DIR.exists():
        for d in sorted(UPLOADS_DIR.iterdir()):
            if d.is_dir() and d.name not in seen and any(f.is_file() for f in d.iterdir()):
                seen.add(d.name)
                out.append(
                    {
                        "id": d.name,
                        "name": d.name,
                        "description": "文档自动建模（尚未配置领域包）",
                        "builtin": False,
                        "auto": True,
                        "classes": 0,
                        "attributes": 0,
                    }
                )
    return out


@app.post("/api/v1/domains/new")
def new_domain(payload: dict):
    ensure_data_dirs()
    domain_id = (payload or {}).get("id", "").strip()
    if not domain_id or "/" in domain_id or "\\" in domain_id or ".." in domain_id:
        raise HTTPException(status_code=400, detail="非法领域ID")
    (UPLOADS_DIR / domain_id).mkdir(parents=True, exist_ok=True)
    return {"id": domain_id, "name": (payload or {}).get("name") or domain_id}


@app.post("/api/v1/domains/generate")
def generate_domain_package(payload: dict):
    from . import llm

    ensure_data_dirs()
    domain_id = (payload or {}).get("domain_id", "").strip()
    name = (payload or {}).get("name", "").strip() or domain_id
    if not domain_id or "/" in domain_id or "\\" in domain_id or ".." in domain_id:
        raise HTTPException(status_code=400, detail="非法领域ID")

    doc_dir = (payload or {}).get("doc_dir")
    if not doc_dir:
        up = UPLOADS_DIR / domain_id
        doc_dir = str(up) if up.exists() else ""
    if not doc_dir:
        raise HTTPException(status_code=400, detail="该领域还没有上传文档，请先在「业务文档」上传")
    up = Path(doc_dir)
    if not any(any(up.glob(f"*{ext}")) for ext in SUPPORTED_EXT):
        raise HTTPException(status_code=400, detail="文档目录中没有可解析的文档")

    try:
        from .llm import ExtractionConfig

        payload = payload or {}
        config = ExtractionConfig(
            temperature=float(payload.get("temperature") or 0.0),
            max_retries=int(payload.get("max_retries") or 2),
            samples=int(payload.get("samples") or 1),
            max_chunk_chars=int(payload.get("max_chunk_chars") or 8000),
            max_chunks=int(payload.get("max_chunks") or 16),
            max_workers=int(payload.get("max_workers") or 6),
            few_shot=str(payload.get("few_shot") or ""),
            prompt_template=str(payload.get("prompt_template") or ""),
        )
        pkg, mode, path = llm.generate_candidates(domain_id, name, str(up), config=config)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"候选生成失败：{exc}")
    return {
        "id": pkg.id,
        "name": pkg.name,
        "mode": mode,
        "review_status": "pending",
        "candidates_path": str(path),
        "saved_to": str(path),
        "schema": {
            "classes": len(pkg.schema.classes),
            "attributes": len(pkg.schema.attributes),
            "relations": len(pkg.schema.relations),
            "object_properties": len(pkg.schema.object_properties),
            "rules": len(pkg.schema.rules),
            "actions": len(pkg.schema.actions),
        },
    }


@app.get("/api/v1/domains/{domain_id}/candidates")
def get_candidates(domain_id: str):
    p = CANDIDATES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="该领域还没有待审核候选")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/v1/candidates")
def list_candidates():
    ensure_data_dirs()
    out = []
    for p in sorted(CANDIDATES_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            schema = data.get("schema", {})
            out.append(
                {
                    "id": data.get("id", p.stem),
                    "name": data.get("name", p.stem),
                    "description": data.get("description", ""),
                    "classes": len(schema.get("classes", [])),
                    "attributes": len(schema.get("attributes", [])),
                }
            )
        except Exception:
            continue
    return out


@app.post("/api/v1/domains/{domain_id}/candidates/approve")
def approve_candidates(domain_id: str, payload: dict):
    from . import llm

    package = (payload or {}).get("package")
    if not package:
        raise HTTPException(status_code=400, detail="缺少 package 字段（审核后的领域包）")
    path = llm.approve_candidates(domain_id, package)
    return {"domain_id": domain_id, "review_status": "approved", "saved_to": str(path)}


@app.delete("/api/v1/domains/{domain_id}/candidates")
def reject_candidates(domain_id: str):
    p = CANDIDATES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="候选不存在")
    p.unlink()
    return {"domain_id": domain_id, "review_status": "rejected"}


@app.post("/api/v1/domains/{domain_id}/calibrate")
def calibrate_domain(domain_id: str, payload: dict | None = None):
    from .calibrate import calibrate_extraction

    payload = payload or {}
    p = PACKAGES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="领域包不存在（仅支持已上传/生成的领域包）")
    pkg = load_package(p)
    up = UPLOADS_DIR / domain_id
    if not up.exists() or not any(any(up.glob(f"*{ext}")) for ext in SUPPORTED_EXT):
        raise HTTPException(status_code=400, detail="该领域还没有上传文档，请先在「新建领域包」上传")
    extraction, diagnostics = calibrate_extraction(
        pkg,
        up,
        match_mode=payload.get("match_mode", "normal"),
        file_types=payload.get("file_types"),
        use_embedding=bool(payload.get("use_embedding", False)),
    )
    pkg.extraction = extraction
    path = save_package(pkg)
    model = extraction.get("model", {})
    return {
        "domain_id": domain_id,
        "saved_to": str(path),
        "root_class": model.get("root_class"),
        "child_class": model.get("child_class"),
        "root_fields": len(extraction["well"].get("meta_fields", [])) + len(extraction["well"].get("table_fields", [])),
        "segments": len(extraction.get("segments", [])),
        "diagnostics": diagnostics,
    }


@app.post("/api/v1/domains/{domain_id}/calibrate/apply")
def apply_calibration_suggestions(domain_id: str, payload: dict | None = None):
    from .calibrate import apply_calibration

    p = PACKAGES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="领域包不存在")
    pkg = load_package(p)
    suggestions = (payload or {}).get("suggestions") or []
    apply_calibration(pkg, suggestions)
    path = save_package(pkg)
    return {"domain_id": domain_id, "applied": len(suggestions), "saved_to": str(path)}


@app.get("/api/v1/config/llm")
def get_llm_config():
    from .llm import _embedding_config, _llm_config

    key, base, model = _llm_config()
    ekey, ebase, emodel = _embedding_config()
    return {
        "has_key": bool(key),
        "base_url": base,
        "model": model,
        "has_embedding_key": bool(ekey),
        "embedding_base_url": ebase,
        "embedding_model": emodel,
    }


@app.post("/api/v1/config/llm")
def set_llm_config(payload: dict):
    ensure_data_dirs()
    cfg_path = DATA_DIR / "llm_config.json"
    cfg = {}
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
    api_key = (payload or {}).get("api_key", "").strip()
    if api_key:
        cfg["api_key"] = api_key
    base_url = (payload or {}).get("base_url", "").strip()
    if base_url:
        cfg["base_url"] = base_url
    model = (payload or {}).get("model", "").strip()
    if model:
        cfg["model"] = model
    embedding_api_key = (payload or {}).get("embedding_api_key", "").strip()
    if embedding_api_key:
        cfg["embedding_api_key"] = embedding_api_key
    embedding_base_url = (payload or {}).get("embedding_base_url", "").strip()
    if embedding_base_url:
        cfg["embedding_base_url"] = embedding_base_url
    embedding_model = (payload or {}).get("embedding_model", "").strip()
    if embedding_model:
        cfg["embedding_model"] = embedding_model
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "has_key": bool(cfg.get("api_key")),
        "base_url": cfg.get("base_url", "https://api.openai.com/v1"),
        "model": cfg.get("model", "gpt-4o-mini"),
        "has_embedding_key": bool(cfg.get("embedding_api_key")),
        "embedding_base_url": cfg.get("embedding_base_url", ""),
        "embedding_model": cfg.get("embedding_model", "text-embedding-3-small"),
    }


@app.post("/api/v1/domains")
def create_domain(payload: dict):
    ensure_data_dirs()
    pkg = DomainPackage.from_dict(payload)
    path = save_package(pkg)
    return {"id": pkg.id, "name": pkg.name, "saved_to": str(path)}


@app.get("/api/v1/domains/{domain_id}/package")
def get_domain_package(domain_id: str):
    p = PACKAGES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="领域包不存在")
    return load_package(p).to_dict()


@app.get("/api/v1/domains/{domain_id}/package/export")
def export_domain_package(domain_id: str):
    p = PACKAGES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="领域包不存在，请先上传或发布版本")
    return FileResponse(str(p), media_type="application/json", filename=f"{domain_id}_package.json")


@app.put("/api/v1/domains/{domain_id}/package")
def update_domain_package(domain_id: str, payload: dict):
    pkg = DomainPackage.from_dict(payload)
    pkg.id = domain_id
    path = save_package(pkg)
    return {"domain_id": domain_id, "saved_to": str(path)}


def _load_editable_package(domain_id: str) -> DomainPackage:
    p = PACKAGES_DIR / f"{domain_id}.json"
    if not p.exists():
        raise HTTPException(status_code=404, detail="领域包不存在")
    return load_package(p)


@app.patch("/api/v1/domains/{domain_id}/entities/{kind}/{key}")
def patch_entity(domain_id: str, kind: str, key: str, payload: dict):
    if kind not in ENTITY_KINDS:
        raise HTTPException(status_code=400, detail=f"不支持的实体类型 {kind}")
    pkg = _load_editable_package(domain_id)
    try:
        edit_entity(pkg, kind, key, payload or {})
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    path = save_package(pkg)
    return {"domain_id": domain_id, "kind": kind, "key": key, "saved_to": str(path)}


@app.post("/api/v1/domains/{domain_id}/entities/{kind}")
def post_entity(domain_id: str, kind: str, payload: dict):
    if kind not in ENTITY_KINDS:
        raise HTTPException(status_code=400, detail=f"不支持的实体类型 {kind}")
    pkg = _load_editable_package(domain_id)
    add_entity(pkg, kind, payload or {})
    path = save_package(pkg)
    return {"domain_id": domain_id, "kind": kind, "saved_to": str(path)}


@app.delete("/api/v1/domains/{domain_id}/entities/{kind}/{key}")
def delete_entity_route(domain_id: str, kind: str, key: str):
    if kind not in ENTITY_KINDS:
        raise HTTPException(status_code=400, detail=f"不支持的实体类型 {kind}")
    pkg = _load_editable_package(domain_id)
    try:
        _, conflicts = delete_entity(pkg, kind, key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if conflicts:
        raise HTTPException(status_code=409, detail={"conflicts": conflicts})
    path = save_package(pkg)
    return {"domain_id": domain_id, "kind": kind, "key": key, "deleted": True, "saved_to": str(path)}


@app.get("/api/v1/domains/{domain_id}/health")
def domain_health(domain_id: str):
    pkg, _, _ = _resolve_domain({"domain_id": domain_id})
    return assess_health(pkg)


@app.get("/api/v1/domains/{domain_id}/versions")
def domain_versions(domain_id: str):
    if not (PACKAGES_DIR / f"{domain_id}.json").exists():
        raise HTTPException(status_code=404, detail="领域包不存在")
    return list_versions(domain_id)


@app.post("/api/v1/domains/{domain_id}/versions")
def publish_domain_version(domain_id: str, payload: dict):
    if not (PACKAGES_DIR / f"{domain_id}.json").exists():
        raise HTTPException(status_code=404, detail="领域包不存在")
    pkg = publish_version(
        domain_id,
        (payload or {}).get("version", ""),
        (payload or {}).get("note", ""),
    )
    return {"domain_id": domain_id, "version": pkg.version, "saved_to": str(PACKAGES_DIR / f"{domain_id}.json")}


@app.post("/api/v1/domains/{domain_id}/versions/{version}/rollback")
def rollback_domain_version(domain_id: str, version: str):
    try:
        pkg = rollback_version(domain_id, version)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"版本 {version} 不存在")
    return {"domain_id": domain_id, "version": pkg.version, "restored": True}


@app.delete("/api/v1/domains/{domain_id}/package")
def delete_domain_package(domain_id: str):
    deleted = []
    p = PACKAGES_DIR / f"{domain_id}.json"
    if p.exists():
        p.unlink()
        deleted.append(str(p))
    vd = PACKAGE_VERSIONS_DIR / domain_id
    if vd.exists():
        shutil.rmtree(vd)
        deleted.append(str(vd))
    out = ensure_output_dir() / domain_id
    if out.exists():
        shutil.rmtree(out)
        deleted.append(str(out))
    up = UPLOADS_DIR / domain_id
    if up.exists():
        shutil.rmtree(up)
        deleted.append(str(up))
    if not deleted:
        raise HTTPException(status_code=404, detail="领域不存在")
    return {"domain_id": domain_id, "deleted": deleted}


@app.get("/api/v1/domains/{domain_id}/documents")
def list_documents(domain_id: str):
    dest = UPLOADS_DIR / domain_id
    if not dest.exists():
        return {"domain_id": domain_id, "documents": []}
    docs = [{"name": f.name, "size": f.stat().st_size} for f in sorted(dest.iterdir()) if f.is_file()]
    return {"domain_id": domain_id, "documents": docs}


@app.post("/api/v1/domains/{domain_id}/documents")
async def upload_documents(domain_id: str, files: list[UploadFile] = File(...)):
    ensure_data_dirs()
    dest = UPLOADS_DIR / domain_id
    dest.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        p = dest / f.filename
        p.write_bytes(await f.read())
        saved.append(f.filename)
    return {"domain_id": domain_id, "saved": saved, "count": len(saved)}


@app.delete("/api/v1/domains/{domain_id}/documents/{filename}")
def delete_document(domain_id: str, filename: str):
    dest = (UPLOADS_DIR / domain_id).resolve()
    p = (dest / filename).resolve()
    if not str(p).startswith(str(dest) + "\\") or not p.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    p.unlink()
    return {"domain_id": domain_id, "deleted": filename}


@app.patch("/api/v1/domains/{domain_id}/documents/{filename}")
def rename_document(domain_id: str, filename: str, payload: dict):
    new_name = (payload or {}).get("new_name", "").strip()
    if not new_name or "/" in new_name or "\\" in new_name or ".." in new_name:
        raise HTTPException(status_code=400, detail="非法的新文件名")
    dest = (UPLOADS_DIR / domain_id).resolve()
    p = (dest / filename).resolve()
    if not str(p).startswith(str(dest) + "\\") or not p.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    p.rename(dest / new_name)
    return {"domain_id": domain_id, "old_name": filename, "new_name": new_name}


@app.post("/api/v1/pipeline/run")
def run_pipeline(payload: dict | None = None):
    pkg, domain_id, doc_dir = _resolve_domain(payload or {})
    result = pipeline.run(
        domain_package=pkg,
        doc_dir=doc_dir,
        include_abox=(payload or {}).get("include_abox", True),
        use_llm_abox=bool((payload or {}).get("use_llm_abox", False)),
    )
    return {
        "domain": result["domain"],
        "stats": result["stats"],
        "owl_file": result["owl_file"],
        "ttl_file": result["ttl_file"],
        "shacl_file": result["shacl_file"],
        "rules_file": result["rules_file"],
        "json_file": result["json_file"],
        "report_file": result["report_file"],
        "doc_dir": result["doc_dir"],
        "source_docs": result["source_docs"],
    }


@app.get("/api/v1/intermediate")
def intermediate(domain_id: str):
    out = ensure_output_dir()
    jf = out / domain_id / f"{_domain_output_prefix(domain_id)}_intermediate.json"
    if not jf.exists():
        pkg, _, doc_dir = _resolve_domain({"domain_id": domain_id})
        pipeline.run(domain_package=pkg, doc_dir=doc_dir)
    data = json.loads(jf.read_text(encoding="utf-8"))
    if not data.get("object_properties"):
        pkg, _, _ = _resolve_domain({"domain_id": domain_id})
        data["object_properties"] = [op.__dict__ for op in pkg.schema.object_properties]
    return data


@app.get("/api/v1/domains/{domain_id}/owl-files")
def domain_owl_files(domain_id: str):
    """列出某领域产物目录下的本体文件。"""
    files = list_owl_files(ensure_output_dir(), domain_id)
    return {"domain_id": domain_id, "files": files}


@app.get("/api/v1/owl/parse")
def parse_owl(domain_id: str, file: str):
    """解析某领域的本体文件，返回类/对象属性/数据属性/个体摘要。"""
    name = (file or "").strip()
    if not name or name != Path(name).name or name.startswith(".") or ".." in name:
        return api_error(400, "VALIDATION_ERROR", "非法文件名")
    out = ensure_output_dir()
    path = out / domain_id / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="本体文件不存在")
    summary = parse_owl_summary(path)
    summary["domain_id"] = domain_id
    summary["file"] = name
    return summary


@app.post("/api/v1/owl/parse-upload")
async def parse_owl_upload(file: UploadFile = File(...)):
    """接收上传的 OWL/RDF 文件并解析为摘要。"""
    import tempfile

    filename = file.filename or "ontology.owl"
    suffix = Path(filename).suffix or ".owl"
    if suffix.lower() not in (".owl", ".ttl", ".rdf", ".xml", ".nt", ".n3", ".jsonld"):
        return api_error(400, "VALIDATION_ERROR", "不支持的 ontology 文件格式")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(await file.read())
        tmp_path = Path(tmp.name)
    try:
        summary = parse_owl_summary(tmp_path)
    except Exception as exc:
        return api_error(400, "PARSE_ERROR", "本体文件解析失败，请确认是有效的 OWL/RDF 文件", str(exc))
    finally:
        tmp_path.unlink(missing_ok=True)
    summary["file"] = filename
    return summary


def _export(domain_id: str, suffix: str, filename: str, media_type: str):
    out = ensure_output_dir()
    p = out / domain_id / suffix
    if not p.exists():
        pkg, _, doc_dir = _resolve_domain({"domain_id": domain_id})
        pipeline.run(domain_package=pkg, doc_dir=doc_dir)
    return FileResponse(str(p), media_type=media_type, filename=filename)


@app.get("/api/v1/export/owl")
def export_owl(domain_id: str):
    prefix = _domain_output_prefix(domain_id)
    return _export(domain_id, f"{prefix}_ontology.owl", f"{prefix}_ontology.owl", "application/rdf+xml")


@app.get("/api/v1/export/turtle")
def export_turtle(domain_id: str):
    prefix = _domain_output_prefix(domain_id)
    return _export(domain_id, f"{prefix}_ontology.ttl", f"{prefix}_ontology.ttl", "text/turtle")


@app.get("/api/v1/export/shacl")
def export_shacl(domain_id: str):
    prefix = _domain_output_prefix(domain_id)
    return _export(domain_id, f"{prefix}_shapes.ttl", f"{prefix}_shapes.ttl", "text/turtle")


@app.get("/api/v1/export/swrl")
def export_swrl(domain_id: str):
    prefix = _domain_output_prefix(domain_id)
    return _export(domain_id, f"{prefix}_rules.ttl", f"{prefix}_rules.ttl", "text/turtle")


@app.get("/api/v1/export/excel")
def export_excel(domain_id: str):
    from .excel_export import ontology_to_xlsx_bytes

    pkg, _, _ = _resolve_domain({"domain_id": domain_id})
    data = ontology_to_xlsx_bytes(pkg)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={domain_id}_ontology.xlsx"},
    )


@app.post("/api/v1/export/excel-summary")
def export_excel_summary(payload: dict | None = None):
    """把前端加载的 OWL 摘要导出为 Excel（随所选 OWL 本体文件变化）。"""
    from .excel_export import summary_to_xlsx_bytes

    summary = (payload or {}).get("summary")
    if not isinstance(summary, dict):
        return api_error(400, "VALIDATION_ERROR", "缺少 summary 字段")
    name = str(summary.get("file") or "ontology").rsplit(".", 1)[0] or "ontology"
    data = summary_to_xlsx_bytes(summary)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={name}.xlsx"},
    )


@app.post("/api/v1/sparql")
def sparql(payload: dict):
    query = (payload or {}).get("query", "")
    if not query:
        return api_error(400, "VALIDATION_ERROR", "缺少 query 字段")
    domain_id = (payload or {}).get("domain_id", "")
    if not domain_id:
        return api_error(400, "VALIDATION_ERROR", "缺少 domain_id 字段")
    filter_invalid = bool((payload or {}).get("filter_invalid", True))
    g = _graph(domain_id)
    if (payload or {}).get("reasoning"):
        from owlrl import DeductiveClosure, RDFS_Semantics

        DeductiveClosure(RDFS_Semantics).expand(g)
        if filter_invalid:
            filter_invalid_triples(g)
    qr = _run_sparql(g, query)
    if "error" in qr:
        return api_error(400, "SPARQL_ERROR", "SPARQL 查询失败", qr["error"])
    return qr


@app.post("/api/v1/reason")
def reason(payload: dict | None = None):
    payload = payload or {}
    domain_id = (payload.get("domain_id") or "").strip()
    if not domain_id:
        return api_error(400, "VALIDATION_ERROR", "缺少 domain_id 字段")
    profile = (payload.get("profile") or "rdfs").strip().lower()
    filter_invalid = bool(payload.get("filter_invalid", True))
    g = _graph(domain_id)
    query = (payload.get("query") or "").strip()

    if profile in EXTERNAL_PROFILES:
        result = reason_external(g, profile)
        reasoned = result.pop("reasoned_graph", None)
        if reasoned is not None:
            removed = filter_invalid_triples(reasoned) if filter_invalid else 0
            out = ensure_output_dir()
            inferred_path = out / domain_id / f"{_domain_output_prefix(domain_id)}_ontology_inferred.ttl"
            reasoned.serialize(destination=str(inferred_path), format="turtle")
            result["inferred_file"] = str(inferred_path)
            result["total_triples"] = len(reasoned)
            if removed:
                result["removed_invalid_triples"] = removed
            if query:
                qr = _run_sparql(reasoned, query)
                if "error" in qr:
                    result["query_error"] = qr["error"]
                else:
                    result["query_result"] = qr
    else:
        before = len(g)
        inferred = reason_in_memory(g, profile or "rdfs")
        removed = filter_invalid_triples(inferred) if filter_invalid else 0
        after = len(inferred)
        out = ensure_output_dir()
        inferred_path = out / domain_id / f"{_domain_output_prefix(domain_id)}_ontology_inferred.ttl"
        inferred.serialize(destination=str(inferred_path), format="turtle")
        result = {
            "available": True,
            "profile": profile or "rdfs",
            "inferred_triples": after - before,
            "total_triples": after,
            "removed_invalid_triples": removed,
            "inferred_file": str(inferred_path),
        }
        if query:
            qr = _run_sparql(inferred, query)
            if "error" in qr:
                result["query_error"] = qr["error"]
            else:
                result["query_result"] = qr
    return result


@app.post("/api/v1/search")
def search(payload: dict | None = None):
    payload = payload or {}
    q = (payload.get("q") or "").strip()
    if not q:
        return api_error(400, "VALIDATION_ERROR", "缺少 q 字段")
    domain_id = (payload.get("domain_id") or "").strip()
    if not domain_id:
        return api_error(400, "VALIDATION_ERROR", "缺少 domain_id 字段")
    mode = (payload.get("mode") or "vector").strip().lower()
    top_k = int(payload.get("top_k") or 10)
    pkg, _, _ = _resolve_domain({"domain_id": domain_id})

    if mode == "concept":
        items = [
            it
            for it in build_concept_index(pkg.schema)
            if q.lower() in (it["label"] + " " + it["text"]).lower()
        ]
        return {"mode": mode, "query": q, "engine": "lexical", "results": items[: max(1, top_k)]}

    if mode == "vector":
        from .llm import _embedding_config

        key, base, model = _embedding_config()
        if key and base:
            items = build_concept_index(pkg.schema)
            cache_path = ensure_output_dir() / domain_id / "embedding_cache.json"
            try:
                item_vectors, cache_hit = embed_items_cached(
                    items, key, base, model, cache_path, pkg.version
                )
                results = search_concepts(
                    pkg.schema,
                    q,
                    top_k=top_k,
                    key=key,
                    base=base,
                    model=model,
                    item_vectors=item_vectors,
                )
                return {
                    "mode": mode,
                    "query": q,
                    "engine": "llm",
                    "embedding_cache_hit": cache_hit,
                    "results": results,
                }
            except Exception as exc:
                results = search_concepts(pkg.schema, q, top_k=top_k)
                return {
                    "mode": mode,
                    "query": q,
                    "engine": "local",
                    "fallback_reason": str(exc),
                    "results": results,
                }
        else:
            results = search_concepts(pkg.schema, q, top_k=top_k)
            return {
                "mode": mode,
                "query": q,
                "engine": "local",
                "fallback_reason": "未配置独立的 Embedding Key 与 Base URL",
                "results": results,
            }

    return api_error(400, "VALIDATION_ERROR", "不支持的检索模式", f"不支持 mode={mode}（可选 vector / concept）")


@app.post("/api/v1/nlq")
def nlq(payload: dict | None = None):
    """自然语言→SPARQL 检索：有 LLM key 时生成并执行 SPARQL，否则降级为概念检索。"""
    q = (payload or {}).get("q", "").strip()
    if not q:
        return api_error(400, "VALIDATION_ERROR", "缺少 q 字段")
    domain_id = (payload or {}).get("domain_id", "").strip()
    if not domain_id:
        return api_error(400, "VALIDATION_ERROR", "缺少 domain_id 字段")

    pkg, _, _ = _resolve_domain({"domain_id": domain_id})
    from .llm import _llm_config

    key, base, model = _llm_config()
    fallback_reason = ""
    if key and base:
        try:
            from .nlq import build_schema_context, generate_sparql

            sparql = generate_sparql(q, build_schema_context(pkg), pkg.prefix, key, base, model)
            qr = _run_sparql(_graph(domain_id), sparql)
            if "error" in qr:
                return {"engine": "llm", "query": q, "sparql": sparql, "error": qr["error"]}
            return {"engine": "llm", "query": q, "sparql": sparql, "result": qr}
        except Exception as exc:
            fallback_reason = str(exc)
    else:
        fallback_reason = "未配置 LLM Key 与 Base URL"

    results = search_concepts(pkg.schema, q, top_k=10)
    return {"engine": "local", "query": q, "results": results, "fallback_reason": fallback_reason}


@app.post("/api/v1/validate")
def validate(payload: dict | None = None):
    pkg, _, doc_dir = _resolve_domain(payload or {})
    result = pipeline.run(domain_package=pkg, doc_dir=doc_dir, include_abox=(payload or {}).get("include_abox", True))
    return {"domain": result["domain"], "stats": result["stats"], "report": result["report"], "shacl": result["shacl_result"]}


@app.post("/api/v1/evaluate")
def evaluate_domain(payload: dict | None = None):
    pkg, _, doc_dir = _resolve_domain(payload or {})
    result = pipeline.run(
        domain_package=pkg,
        doc_dir=doc_dir,
        include_abox=(payload or {}).get("include_abox", True),
        weights=(payload or {}).get("weights"),
    )
    from .calibrate import suggest_calibration

    suggestions = suggest_calibration(
        pkg,
        (result["evaluation"] or {}).get("uncovered_fields", []),
        doc_dir=doc_dir,
    )
    snapshot = save_snapshot(result["domain"], result["evaluation"], result["stats"], version=pkg.version)
    return {
        "domain": result["domain"],
        "evaluation": result["evaluation"],
        "stats": result["stats"],
        "snapshot": snapshot,
        "history": list_snapshots(result["domain"]),
        "calibration_suggestions": suggestions,
    }


@app.get("/api/v1/evaluate/snapshots")
def evaluate_snapshots(domain_id: str):
    return list_snapshots(domain_id)


@app.get("/api/v1/evaluate/snapshots/compare")
def evaluate_snapshots_compare(domain_id: str, a: str, b: str):
    try:
        return compare_snapshots(domain_id, a, b)
    except KeyError:
        raise HTTPException(status_code=404, detail="快照不存在")


