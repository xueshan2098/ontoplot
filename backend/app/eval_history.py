"""评估基线快照：按领域持久化评估结果并支持两两对比。"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA_DIR, ensure_data_dirs

_METRIC_KEYS = (
    "overall",
    "schema_f1",
    "coverage_f1",
    "coverage_rate",
    "populated_field_count",
    "total_fields",
    "conflict_count",
)


def _history_dir(base_dir=None) -> Path:
    d = Path(base_dir) if base_dir else DATA_DIR / "evaluation_history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _history_path(domain_id: str, base_dir=None) -> Path:
    return _history_dir(base_dir) / f"{domain_id}.json"


def _load(domain_id: str, base_dir=None) -> list:
    p = _history_path(domain_id, base_dir)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(domain_id: str, items: list, base_dir=None) -> None:
    p = _history_path(domain_id, base_dir)
    p.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def save_snapshot(domain_id: str, evaluation: dict, stats: dict | None = None, version: str = "", base_dir=None) -> dict:
    """保存一次评估快照，返回快照（含自增 id 与时间戳）。"""
    if base_dir is None:
        ensure_data_dirs()
    populated = evaluation.get("populated_fields") or {}
    snapshot = {
        "id": uuid.uuid4().hex[:8],
        "timestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "version": version or (stats or {}).get("version", ""),
        "overall": evaluation.get("overall"),
        "schema_f1": evaluation.get("schema_f1"),
        "coverage_f1": evaluation.get("coverage_f1"),
        "shacl_conforms": evaluation.get("shacl_conforms"),
        "coverage_rate": evaluation.get("coverage_rate"),
        "populated_field_count": len(populated),
        "total_fields": evaluation.get("total_fields"),
        "conflict_count": evaluation.get("conflict_count"),
        "yield": evaluation.get("yield"),
    }
    items = _load(domain_id, base_dir)
    items.append(snapshot)
    items = items[-50:]
    _save(domain_id, items, base_dir)
    return snapshot


def list_snapshots(domain_id: str, base_dir=None) -> list:
    """返回该领域的评估快照，最新在前。"""
    return list(reversed(_load(domain_id, base_dir)))


def _delta(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return round(b - a, 4)
    return None


def compare_snapshots(domain_id: str, a_id: str, b_id: str, base_dir=None) -> dict:
    """对比两个快照：b 相对 a 的差值。"""
    snaps = _load(domain_id, base_dir)
    by_id = {s["id"]: s for s in snaps}
    if a_id not in by_id or b_id not in by_id:
        raise KeyError("snapshot not found")
    a, b = by_id[a_id], by_id[b_id]
    deltas = {k: _delta(a.get(k), b.get(k)) for k in _METRIC_KEYS}
    return {"a": a, "b": b, "deltas": deltas}
