# 本体平台功能完善实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: 使用 superpowers:executing-plans 逐任务实现（无 git 仓库，适配为“文件即提交”，用 progress.md 记账）。步骤用 `- [ ]` 跟踪。

**Goal:** 按顺序补齐 SWRL 序列化、外置推理机、本体可视化编辑、金标 F1、向量语义检索五项能力。

**Architecture:** 引擎保持领域无关，领域知识只存领域包 JSON；新增能力作为独立模块（swrlbuild / reasoner / search）挂在 `backend/app/`，编辑能力作为领域包实体增删改接口 + 前端表单，F1 增强在既有 evaluate 之上。

**Tech Stack:** Python 3.14 + FastAPI + rdflib + owlrl + numpy（无 pytest，用 unittest；无 Java/FAISS）。

**Spec:** `docs/superpowers/specs/2026-11-19-ontology-features-design.md`

## Global Constraints

- Python 3.14.8；rdflib 7.6 / owlrl 7.6.2 / numpy 2.5.3 已装；不新增外部 pip 依赖。
- 后端包路径 `app.*`，测试放 `backend/tests/`，用 `python -m unittest` 从 `backend/` 运行。
- 不破坏现有 OWL/SHACL/intermediate.json 字段；只做增量新增。
- 领域知识只出现在 `data/packages/*.json`，引擎代码不硬编码压裂知识。
- 无 git 仓库：不执行 git 提交，用 `docs/superpowers/plans/progress.md` 记账。

## Review Focus

以下输入最可能咬人，每个都配测试钉死：

- 规则 `inputs` 里引用了不存在的类 IRI：SWRL 生成不得崩溃，跳过该输入并继续。
- 没有声明连接对象属性的规则：跳过 SWRL，规则仍保留注解表达。
- 无 Java 时请求 HermiT/Pellet/ELK：返回可读诊断，不 500。
- 实体删除时被字段/关系引用：返回明确冲突列表，不静默删除造成悬空引用。
- 检索无 LLM key：降级为本地词袋余弦，仍返回 top-k。

---

## Task 1: SWRL 规则序列化

**Files:**
- Create: `backend/app/swrlbuild.py`
- Modify: `backend/app/pipeline.py`（调用 swrlbuild、写 rules.ttl、合并进 ontology graph）
- Modify: `backend/app/main.py`（`GET /api/v1/export/swrl`）
- Test: `backend/tests/test_swrlbuild.py`

**Interfaces:**
- Produces: `build_swrl(gold, ontology_iri=ONTOLOGY_IRI) -> Graph`；`count_swrl_rules(graph) -> int`
- Consumes: `GoldStandard`（classes/fields/rules/object_properties，见 `app/gold.py`）

- [ ] **Step 1: 写失败测试** `tests/test_swrlbuild.py`：
  - `test_builds_imp_for_connected_rule`：构造 1 类 1 规则（inputs 含该类）+ 1 object_property（domain=target, range=input），断言结果含 1 个 `swrl:Imp`，其 body 含 `swrl:ClassAtom`、head 含 `swrl:ClassAtom`，`count_swrl_rules` 返回 1。
  - `test_skips_rule_without_connection`：规则无 object_property 连接时，断言 0 个 Imp。
  - `test_unknown_input_class_ignored`：inputs 含不存在类，不崩溃且 Imp 仍为 0 或跳过该输入。
  - `test_serialize_roundtrip`：build_swrl 结果可 `serialize(format="turtle")` 并 `rdflib.Graph().parse` 重新解析。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_swrlbuild -v`（在 `backend/`）
Expected: FAIL（`ModuleNotFoundError: app.swrlbuild` 或函数未定义）

- [ ] **Step 3: 实现 `build_swrl(gold, ontology_iri) -> Graph`**

算法：SWRL 命名空间 + 对每条 rule，找 `connecting_ops` = object_properties 中 domain==target_class 且 range in inputs；无则跳过；有则生成一个 `swrl:Imp`（head=target_class 的 ClassAtom；body=每个 input 的 ClassAtom + 对应连接 op 的 IndividualPropertyAtom）。变量用 BNode 并标 `swrl:Variable`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_swrlbuild -v`
Expected: PASS

- [ ] **Step 5: 接入 pipeline 与导出**

`pipeline.run` 中生成 swrl 图、写 `rules.ttl`、合并进 ontology graph（`g += swrl`）；`main.py` 加 `GET /api/v1/export/swrl`（复用 `_export`）。重新跑 Step 4 测试保持绿。

## Task 2: 外置推理服务

**Files:**
- Create: `backend/app/reasoner.py`
- Modify: `backend/app/main.py`（`POST /api/v1/reason`）
- Test: `backend/tests/test_reasoner.py`

**Interfaces:**
- Produces: `reason_in_memory(graph, profile="rdfs") -> Graph`；`reason_external(graph, profile, ontology_path=None) -> dict`
- Consumes: rdflib `Graph`；owlrl `DeductiveClosure`

- [ ] **Step 1: 写失败测试** `tests/test_reasoner.py`：
  - `test_rdfs_reasoning_derives_subclass_type`：A subClassOf B，a rdf:type A → `reason_in_memory(g, "rdfs")` 后断言 (a, type, B) 在图中。
  - `test_external_without_java_returns_diagnostic`：`reason_external(g, "hermit")` 返回 dict 且含 `available: False` 与可读 message（环境无 java）。

- [ ] **Step 2: 运行测试确认失败**
- [ ] **Step 3: 实现 reasoner 模块**

rdfs/owl_rl 用 `DeductiveClosure(RDFS_Semantics/OWLRL_Semantics).expand(g)`；hermit/pellet/elk 检测 `java` 与 `{PROFILE}_REASONER_JAR` 环境变量（如 `ELK_REASONER_JAR`，兼容旧名 `FRAC_REASONER_JAR_*`），缺失返回诊断。

- [ ] **Step 4: 运行测试确认通过**
- [ ] **Step 5: 接入 `POST /api/v1/reason`**

body `{domain_id, profile, query?}`；加载图、推理、写 `ontology_inferred.ttl`、返回 `{profile, inferred_triples, available, query_result?}`。

## Task 3: 本体实体增删改（后端）

**Files:**
- Modify: `backend/app/domain.py`（`edit_entity / add_entity / delete_entity`）
- Modify: `backend/app/main.py`（PATCH/POST/DELETE 实体路由）
- Test: `backend/tests/test_entities.py`

**Interfaces:**
- Produces: `edit_entity(pkg, kind, key, patch) -> DomainPackage`；`add_entity(pkg, kind, item) -> DomainPackage`；`delete_entity(pkg, kind, key) -> (DomainPackage, list[str])`
- kind ∈ `classes/fields/relations/rules/actions/object_properties`；key 分别为 iri/code/name/rid/aid/code。

- [ ] **Step 1: 写失败测试**：构造小 DomainPackage，分别断言 edit 改字段、add 新增、delete 删除且返回空冲突；删除被字段引用的类时返回冲突列表且不删除。
- [ ] **Step 2: 运行测试确认失败**
- [ ] **Step 3: 实现 domain.py 三函数**（仅更新 dataclass 已有字段，复用 `_pick` 思路）
- [ ] **Step 4: 运行测试确认通过**
- [ ] **Step 5: 接入路由**：`PATCH/POST/DELETE /api/v1/domains/{id}/entities/{kind}[/{key}]`，保存后返回 `saved_to`（不在接口内自动重跑流水线，前端负责刷新）。

## Task 4: 本体可视化编辑（前端）

**Files:**
- Modify: `frontend/src/App.vue`（语义浏览表格加编辑/删除/新增 + 调实体接口）
- Modify: `frontend/src/components/OntologyGraph.vue`（节点点击详情面板，可编辑类标签/定义并保存）

**Interfaces:**
- Consumes: Task 3 的实体接口（PATCH/POST/DELETE）；`loadIntermediate` / `runPipeline`

- [ ] **Step 1: 语义浏览支持行内编辑、删除、新增**（类/字段/关系/规则/动作五个 tab）
- [ ] **Step 2: 图谱节点点击弹详情面板并支持保存类编辑**
- [ ] **Step 3: `npm run build` 通过（vue-tsc + vite）**

## Task 5: 金标 F1 打分增强

**Files:**
- Modify: `backend/app/evaluate.py`（字段级明细 + coverage_f1 + 重标定 overall）
- Modify: `frontend/src/App.vue`（评估面板 F1 卡片与明细表）
- Test: `backend/tests/test_evaluate.py`

**Interfaces:**
- Produces: `evaluate(...)` 新增键 `schema_f1`、`coverage_f1`、`field_alignment`（逐字段明细）

- [ ] **Step 1: 写失败测试**：合成 gold/wells/graph，断言返回含 `schema_f1`、`coverage_f1`、`field_alignment`，数值 ∈ [0,1]。
- [ ] **Step 2: 运行测试确认失败**
- [ ] **Step 3: 实现并保持既有键兼容**
- [ ] **Step 4: 运行测试确认通过**
- [ ] **Step 5: 前端评估面板展示**

## Task 6: 向量语义检索

**Files:**
- Create: `backend/app/search.py`
- Modify: `backend/app/main.py`（`POST /api/v1/search`）
- Modify: `frontend/src/App.vue`（语义浏览面板加检索框）
- Test: `backend/tests/test_search.py`

**Interfaces:**
- Produces: `build_concept_index(gold) -> list[dict]`；`local_embed(texts) -> list[list[float]]`；`cosine(a, b) -> float`；`search_concepts(gold, query, top_k=10) -> list[dict]`
- Consumes: numpy；LLM embeddings（`/embeddings`，无 key 走 local_embed）

- [ ] **Step 1: 写失败测试**：`local_embed` 返回向量维度一致；`cosine` 对相同向量=1、正交=0；`search_concepts` 对“井基本信息”把 WellInfo 排第一（构造含“井基本信息”的类）。
- [ ] **Step 2: 运行测试确认失败**
- [ ] **Step 3: 实现 search 模块**
- [ ] **Step 4: 运行测试确认通过**
- [ ] **Step 5: 接入 `/api/v1/search`（mode=vector/concept）+ 前端检索框**

