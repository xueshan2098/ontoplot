"""配置与常量。"""

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# 试点文档与金标路径，可用环境变量覆盖。
DEFAULT_DOC_DIR = Path(os.environ.get("FRAC_DOC_DIR", r"D:\APP\压裂文档资料"))
DEFAULT_GOLD_FILE = Path(
    os.environ.get(
        "FRAC_GOLD_FILE",
        r"D:\APP\压裂文档资料\压裂全周期本体语义模型文档—20260825.xlsx",
    )
)

ONTOLOGY_IRI = os.environ.get("FRAC_ONTOLOGY_IRI", "https://example.org/ont/frac")
NS = f"{ONTOLOGY_IRI}#"

OUTPUT_DIR = Path(os.environ.get("FRAC_OUTPUT_DIR", str(BASE_DIR / "output")))
DATA_DIR = Path(os.environ.get("FRAC_DATA_DIR", str(BASE_DIR.parent / "data")))
PACKAGES_DIR = DATA_DIR / "packages"
UPLOADS_DIR = DATA_DIR / "uploads"
CANDIDATES_DIR = DATA_DIR / "candidates"
PACKAGE_VERSIONS_DIR = DATA_DIR / "package_versions"


def ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR


def output_dir_for(domain_id: str) -> Path:
    d = OUTPUT_DIR / domain_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_data_dirs() -> None:
    PACKAGES_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    CANDIDATES_DIR.mkdir(parents=True, exist_ok=True)
    PACKAGE_VERSIONS_DIR.mkdir(parents=True, exist_ok=True)


def safe_filename(s: str) -> str:
    """把领域名转成安全文件名片段（去掉路径分隔符与空白）。"""
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", (s or "").strip())
    return s.strip("_") or "ontology"
