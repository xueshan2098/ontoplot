"""集中配置入口：.env 文件 + 环境变量 + data/*.json 配置文件。

优先级（从高到低）：
1. 进程环境变量 os.environ
2. 项目根目录 .env 文件
3. data/<name>.json 配置文件中的配置项
4. 代码内默认值
"""

import json
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BASE_DIR = PROJECT_ROOT / "backend"


def load_dotenv(paths) -> dict:
    """解析 .env 文件（支持注释、等号赋值、引号包裹），返回 dict。"""
    values: dict[str, str] = {}
    for path in paths:
        p = Path(path)
        if not p.exists():
            continue
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if key and value:
                values[key] = value
    return values


_DOTENV = load_dotenv((PROJECT_ROOT / ".env", BASE_DIR / ".env"))
for _key, _value in _DOTENV.items():
    os.environ.setdefault(_key, _value)


def env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    if value:
        return value
    return _DOTENV.get(name, default)


def json_file_config(name: str) -> dict:
    data_dir = Path(env("FRAC_DATA_DIR", str(PROJECT_ROOT / "data")))
    path = data_dir / name
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def llm_config() -> tuple[str, str, str]:
    cfg = json_file_config("llm_config.json")
    key = env("LLM_API_KEY") or env("OPENAI_API_KEY") or env("FRAC_LLM_API_KEY") or cfg.get("api_key", "")
    base = env("FRAC_LLM_BASE_URL") or cfg.get("base_url", "https://api.openai.com/v1")
    model = env("FRAC_LLM_MODEL") or cfg.get("model", "gpt-4o-mini")
    return key, base, model


def embedding_config() -> tuple[str, str, str]:
    cfg = json_file_config("llm_config.json")
    ekey = env("EMBEDDING_API_KEY") or env("FRAC_EMBEDDING_API_KEY") or cfg.get("embedding_api_key", "")
    ebase = env("FRAC_EMBEDDING_BASE_URL") or cfg.get("embedding_base_url", "")
    emodel = env("FRAC_EMBEDDING_MODEL") or cfg.get("embedding_model", "") or "text-embedding-3-small"
    return ekey, ebase, emodel


def reasoner_config() -> dict:
    return json_file_config("reasoner_config.json")


def reasoner_jar_env(profile: str) -> str:
    name = f"{profile.upper()}_REASONER_JAR"
    legacy = f"FRAC_REASONER_JAR_{profile.upper()}"
    for var in (name, legacy):
        value = os.environ.get(var)
        if value:
            return value
    for var in (name, legacy):
        value = _DOTENV.get(var)
        if value:
            return value
    return ""
