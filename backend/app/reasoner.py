"""可插拔推理服务：内置 owlrl 零依赖推理 + owlready2 内置 HermiT/Pellet（外置 Java）。"""

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from rdflib import Graph, Literal

PROFILES = ("rdfs", "owl_rl", "hermit", "pellet", "elk")
EXTERNAL_PROFILES = ("hermit", "pellet", "elk")


def _semantics(profile: str):
    from owlrl import OWLRL_Semantics, RDFS_Semantics

    if profile == "owl_rl":
        return OWLRL_Semantics
    return RDFS_Semantics


def reason_in_memory(graph: Graph, profile: str = "rdfs") -> Graph:
    """在内存中做 RDFS / OWL-RL 闭包推理，返回推理后的新图。"""
    from owlrl import DeductiveClosure

    profile = (profile or "rdfs").lower()
    if profile not in ("rdfs", "owl_rl"):
        profile = "rdfs"
    out = Graph()
    for prefix, ns in graph.namespaces():
        out.bind(prefix, ns)
    for triple in graph:
        out.add(triple)
    DeductiveClosure(_semantics(profile)).expand(out)
    return out


def filter_invalid_triples(graph: Graph) -> int:
    """删除主语为字面量（Literal）的非法 RDF 三元组，返回删除数量。"""
    invalid = [t for t in graph if isinstance(t[0], Literal)]
    for t in invalid:
        graph.remove(t)
    return len(invalid)


def _java_version(path: Path) -> tuple:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    jdk_name = resolved.parent.parent.name.lower()
    m = re.search(r"(\d+(?:[._]\d+)*)", jdk_name)
    if not m:
        return (0,)
    return tuple(int(x) for x in re.split(r"[._]", m.group(1)) if x)


def _find_java() -> str | None:
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pfx = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    roots = [
        Path(pf) / "Java",
        Path(pf) / "Eclipse Adoptium",
        Path(pf) / "Microsoft",
        Path(pf) / "Zulu",
        Path(pf) / "Amazon Corretto",
        Path(pf) / "BellSoft",
        Path(pfx) / "Java",
        Path(pfx) / "Eclipse Adoptium",
        Path(pfx) / "Microsoft",
    ]
    candidates: list[Path] = []
    for root in roots:
        if root.exists():
            candidates.extend(root.glob("*/bin/java.exe"))
    which = shutil.which("java")
    if which:
        candidates.append(Path(which))
    if not candidates:
        return None
    candidates.sort(key=_java_version, reverse=True)
    return str(candidates[0])


def _ensure_java() -> str | None:
    java = _find_java()
    if java:
        try:
            import owlready2

            owlready2.JAVA_EXE = java
        except Exception:
            pass
    return java


def _reasoner_config() -> dict:
    """读取外置推理机配置：data/reasoner_config.json。"""
    from .settings import reasoner_config

    return reasoner_config()


def _profile_jar_env(profile: str) -> str:
    """读取推理机 jar 环境变量：优先 {PROFILE}_REASONER_JAR，兼容旧名 FRAC_REASONER_JAR_{PROFILE}。"""
    from .settings import reasoner_jar_env

    return reasoner_jar_env(profile)


def _jar_for(profile: str) -> str | None:
    raw = _profile_jar_env(profile) or _reasoner_config().get(f"{profile}_jar")
    if not raw:
        return None
    path = str(raw).strip().strip('"').strip("'")
    if path and Path(path).exists():
        return path
    return None


def _reason_owlready(graph: Graph, profile: str) -> tuple[bool, str, Graph | None]:
    from rdflib import BNode

    from owlready2 import get_ontology
    from owlready2.reasoning import (
        OwlReadyInconsistentOntologyError,
        sync_reasoner_hermit,
        sync_reasoner_pellet,
    )

    # 推理机只处理 OWL 公理；SWRL 规则用空白节点表示，Pellet 的 Jena 加载器会报
    # "not a URI node"，因此在送入推理机前剥离所有含空白节点的三元组。
    clean = Graph()
    for prefix, ns in graph.namespaces():
        clean.bind(prefix, ns)
    for s, p, o in graph:
        if isinstance(s, BNode) or isinstance(o, BNode):
            continue
        clean.add((s, p, o))

    with tempfile.NamedTemporaryFile(suffix=".owl", delete=False) as f:
        in_path = Path(f.name)
        clean.serialize(destination=str(in_path), format="xml")
    out_path = in_path.with_name(in_path.stem + "_reasoned.owl")
    try:
        onto = get_ontology("file://" + str(in_path).replace("\\", "/")).load()
        consistent = True
        message = ""
        try:
            if profile == "hermit":
                sync_reasoner_hermit(onto)
            else:
                sync_reasoner_pellet(onto)
        except OwlReadyInconsistentOntologyError as exc:
            consistent = False
            message = str(exc)[:2000]

        reasoned = None
        try:
            onto.save(file=str(out_path), format="rdfxml")
            reasoned = Graph()
            reasoned.parse(str(out_path))
        except Exception:
            reasoned = None
        return consistent, message, reasoned
    finally:
        in_path.unlink(missing_ok=True)
        out_path.unlink(missing_ok=True)


def _owlapi_jar() -> str | None:
    """owlready2 内置 HermiT.jar 附带 OWLAPI，可用来做语法转换。"""
    try:
        import owlready2

        hermit = Path(owlready2.__file__).parent / "hermit" / "HermiT.jar"
        if hermit.exists():
            return str(hermit)
    except Exception:
        pass
    return None


def _owl2ofn_source() -> str | None:
    src = Path(__file__).parent / "owl2ofn" / "Owl2Ofn.java"
    return str(src) if src.exists() else None


def _clean_tbox(graph: Graph) -> Graph:
    """去掉 SWRL 空白节点与 ABox 个体断言，只留 TBox 供 ELK 推理。"""
    from rdflib import BNode
    from rdflib.namespace import OWL, RDF

    classes = {s for s, p, o in graph if p == RDF.type and o == OWL.Class}
    individuals = {s for s, p, o in graph if p == RDF.type and o in classes}
    clean = Graph()
    for prefix, ns in graph.namespaces():
        clean.bind(prefix, ns)
    for s, p, o in graph:
        if isinstance(s, BNode) or isinstance(o, BNode):
            continue
        if s in individuals or o in individuals:
            continue
        clean.add((s, p, o))
    return clean


def _new_triples(base: Graph, inferred: Graph) -> int:
    """推断图中相对基础图新增的三元组数量。"""
    return len(set(inferred) - set(base))


def _convert_owl_syntax(java: str, owlapi_jar: str, source: str, in_path: Path, out_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [java, "-cp", owlapi_jar, source, str(in_path), str(out_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )


def _reason_elk(graph: Graph, ontology_path: str | None = None) -> dict:
    raw_env = (_profile_jar_env("elk") or "").strip().strip('"').strip("'")
    cfg_val = str(_reasoner_config().get("elk_jar") or "").strip().strip('"').strip("'")
    raw = raw_env or cfg_val
    if not raw:
        return {
            "available": False,
            "profile": "elk",
            "message": (
                "未配置 ELK：请设置环境变量 ELK_REASONER_JAR（兼容旧名 FRAC_REASONER_JAR_ELK），"
                "或在 data/reasoner_config.json 中填写 elk_jar，"
                "指向 elk-distribution-cli-0.6.0 解压后的 elk.jar（设置后需重启后端）"
            ),
        }
    jar_path = Path(raw)
    if not jar_path.exists():
        return {
            "available": False,
            "profile": "elk",
            "message": (
                f"ELK jar 路径已配置但文件不存在：{raw}"
                "（请确认已解压，路径不要带引号，且指向 elk.jar 而不是 zip）"
            ),
        }
    if jar_path.suffix.lower() == ".zip":
        return {
            "available": False,
            "profile": "elk",
            "message": "ELK_REASONER_JAR 指向了 zip 压缩包，请先解压，再指向其中的 elk.jar",
        }

    java = _find_java()
    if not java:
        return {
            "available": False,
            "profile": "elk",
            "message": "未检测到 Java（请安装 JDK 并加入 PATH，或确认 java.exe 在 PATH 中）",
        }
    owlapi_jar = _owlapi_jar()
    source = _owl2ofn_source()
    if not owlapi_jar or not source:
        return {
            "available": False,
            "profile": "elk",
            "message": "缺少 OWL 语法转换组件（HermiT.jar / Owl2Ofn.java），无法把本体转成 Functional Syntax",
        }

    clean = _clean_tbox(graph)
    tmp_dir = Path(tempfile.mkdtemp(prefix="frac_elk_"))
    in_owl = tmp_dir / "ontology.owl"
    in_ofn = tmp_dir / "ontology.ofn"
    consistency_out = tmp_dir / "consistency.txt"
    taxonomy_ofn = tmp_dir / "taxonomy.ofn"
    taxonomy_owl = tmp_dir / "taxonomy.owl"
    try:
        clean.serialize(destination=str(in_owl), format="xml")
        conv = _convert_owl_syntax(java, owlapi_jar, source, in_owl, in_ofn)
        if conv.returncode != 0 or not in_ofn.exists():
            return {
                "available": True,
                "profile": "elk",
                "error": "OWL → Functional Syntax 转换失败",
                "detail": (conv.stderr or conv.stdout)[-2000:],
            }

        proc_s = subprocess.run(
            [java, "-jar", str(jar_path), "-i", str(in_ofn), "-s", "-o", str(consistency_out), "-q"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        consistent = None
        if consistency_out.exists():
            text = consistency_out.read_text(encoding="utf-8", errors="replace")
            if "inconsistent" in text:
                consistent = False
            elif "consistent" in text:
                consistent = True

        reasoned = None
        inferred_new_triples = 0
        taxonomy_note = ""
        proc_c = subprocess.run(
            [java, "-jar", str(jar_path), "-i", str(in_ofn), "-c", "-o", str(taxonomy_ofn), "-q"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc_c.returncode == 0 and taxonomy_ofn.exists():
            back = _convert_owl_syntax(java, owlapi_jar, source, taxonomy_ofn, taxonomy_owl)
            if back.returncode == 0 and taxonomy_owl.exists():
                tax = Graph()
                tax.parse(str(taxonomy_owl))
                inferred_new_triples = _new_triples(clean, tax)
                reasoned = Graph()
                for prefix, ns in clean.namespaces():
                    reasoned.bind(prefix, ns)
                for triple in clean:
                    reasoned.add(triple)
                for triple in tax:
                    reasoned.add(triple)
                taxonomy_note = f"分类推理完成，推断本体共 {len(reasoned)} 条三元组"

        if consistent is None:
            message = "ELK 无法对该本体做可满足性检查（本体含 OWL 2 EL 之外的结构）"
        else:
            message = "本体一致" if consistent else "本体不一致"

        return {
            "available": True,
            "profile": "elk",
            "consistent": consistent,
            "message": message,
            "detail": taxonomy_note,
            "inferred_new_triples": inferred_new_triples,
            "reasoned_graph": reasoned,
            "stdout": (proc_s.stdout + proc_c.stdout)[-4000:],
            "stderr": (proc_s.stderr + proc_c.stderr)[-4000:],
        }
    except subprocess.TimeoutExpired:
        return {"available": True, "profile": "elk", "error": "推理超时（120s）"}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def reason_external(graph: Graph, profile: str, ontology_path: str | None = None) -> dict:
    """调用外置 Java 推理机做一致性检查/分类，返回结构化结果（含 reasoned_graph）。"""
    profile = (profile or "").lower()
    if profile not in EXTERNAL_PROFILES:
        return {"available": False, "profile": profile, "message": f"不支持的外置推理机：{profile}"}

    if profile == "elk":
        return _reason_elk(graph, ontology_path)

    java = _ensure_java()
    if not java:
        return {
            "available": False,
            "profile": profile,
            "message": "未检测到 Java（请安装 JDK 并加入 PATH，或确认 java.exe 在 PATH 中）",
        }

    try:
        consistent, message, reasoned = _reason_owlready(graph, profile)
    except Exception as exc:
        detail = str(exc)
        if "UnsupportedClassVersionError" in detail:
            return {
                "available": True,
                "profile": profile,
                "error": f"{profile} 的内置 jar 需要更高版本的 JDK（当前 Java 版本过低），请升级 JDK。",
                "detail": detail[:500],
            }
        return {"available": True, "profile": profile, "error": f"{type(exc).__name__}: {detail[:1000]}"}

    return {
        "available": True,
        "profile": profile,
        "consistent": consistent,
        "message": message,
        "reasoned_graph": reasoned,
    }
