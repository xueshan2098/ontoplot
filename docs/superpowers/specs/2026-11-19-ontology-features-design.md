# 本体平台功能完善设计（SWRL / 推理机 / 可视化编辑 / F1 / 向量检索）

| 项 | 内容 |
|---|---|
| 日期 | 2026-11-19 |
| 状态 | 待确认（设计） |
| 关联 | `README.md`、`docs/01-需求规格说明书.md`、`docs/02-详细设计说明书.md` |

## 1. 意图

按用户指定顺序补齐 README「待完善」五项能力：SWRL 规则序列化 → 外置推理机 → 本体可视化编辑 → 金标 F1 打分 → 向量语义检索。目标是让平台在“规则可导出、推理可运行、本体可编辑、质量可量化、检索可语义化”五个方向上闭环，同时保持“引擎 + 领域包”解耦架构不变。

## 2. 目标 / 非目标 / 反目标

目标：

- 规则：业务规则能序列化为 SWRL（可语法校验），阈值类规则继续落到 SHACL。
- 推理：提供可插拔推理服务，默认零依赖可运行，外置 HermiT/Pellet/ELK 在有 Java 时可用。
- 编辑：前端本体工作台支持对类/字段/关系/规则/动作做增删改，并写回领域包。
- 打分：评估接口输出统一、可读的金标对齐 F1（类/字段/关系/规则/动作各维度 + 综合）。
- 检索：新增向量语义检索模式，按概念标签/定义做近似检索，回链本体实体。

非目标：

- 不做完整的“中文自然语言 → SWRL 原子”语义翻译（见 3.1 的边界）。
- 不在本次引入 FAISS / 外部数据库；不装 Java（除非用户明确要求）。
- 不做多人协作、细粒度鉴权、BPMN 映射。

反目标（做了会判失败）：

- 破坏现有“引擎领域无关、领域包承载知识”的解耦。
- 改动现有 OWL/SHACL 输出导致已有导出结果不兼容或无法在 Protégé 打开。
- 推理/检索/编辑功能需要手工重启或额外付费密钥才能演示。

## 3. 分功能设计

### 3.1 SWRL 规则序列化（第 1 项）

现状：`owlbuild.build_ontology` 把规则仅表达为 `BusinessRule` 个体 + 注解属性，没有 SWRL 规则本体；`GoldRule` 的 `logic` 是中文自然语言，`inputs` 是类 IRI，`output` 是中文标签。

决策（我的调用，下同）：

- 新增 `backend/app/swrlbuild.py`：用 rdflib 的 SWRL 命名空间把规则序列化为 `swrl:Imp`（含 `swrl:body` / `swrl:head`、`swrl:classAtom`、变量、`swrl:individualPropertyAtom` 或 `swrl:datavaluedPropertyAtom`）。
- 规则类型映射：
  - `派生判断`：生成 SWRL 规则，body 由 `inputs` 类原子 + 领域包声明的连接对象属性组成，head 为 `target_class` 类原子；可解析的数值关系进入 SHACL 或 `swrlb` 内建函数（可解析时）。
  - `阈值判断`：优先生成 SHACL 数值约束（复用字段 `value_min/value_max`；若 `logic` 中含可解析阈值则补入）；不生成无意义 SWRL。
  - `组合判断 / 映射判断`：保留现有注解表达，并附一条 `rdfs:comment` 原样逻辑；组合判断若 `inputs` 与目标类之间有对象属性，则生成“结构占位”SWRL（类原子连线），保证规则在图中可见、语法合法。
- 输出物：`backend/output/<领域>/rules.ttl`（SWRL 独立文件）+ 在 `ontology.ttl`/`ontology.owl` 内一并嵌入 SWRL 公理；`pipeline.run` 与导出接口同步暴露。
- 明确边界：不承诺把中文 `logic` 全自动翻译成语义等价的 SWRL 数值/布尔原子；结构化、可判定、可语法校验的部分我们自动做，余下以 `rdfs:comment` 保留并标注 `auto_generated=false`。

验收：`rules.ttl` 能被 rdflib 重新解析；`owlrl` 或手工检查确认 SWRL 三元组合法；阈值规则出现在 SHACL 中。

### 3.2 外置推理机（第 2 项）

现状：SPARQL 接口已用 `owlrl` 做 RDFS 推理；无统一推理服务；无 Java。

决策：

- 新增 `backend/app/reasoner.py`：`Reasoner` 抽象 + `reason(graph, profile)`；新增 API `POST /api/v1/reason`（body 含 `domain_id`、`profile`，可选 `query`）。
- 提供三种 profile：
  - `rdfs` / `owl_rl`：内置 `owlrl`（零依赖，当前环境即可运行）——作为默认与演示基线。
  - `hermit` / `pellet` / `elk`：外置 Java 推理机，通过检测 `java` 与 jar 路径（环境变量 `{PROFILE}_REASONER_JAR`，如 `ELK_REASONER_JAR`，兼容旧名 `FRAC_REASONER_JAR_*`）调用；无 Java/jar 时返回明确诊断而非报错崩溃。
- 推理结果：新增“推理后图”序列化为 `ontology_inferred.ttl`，API 返回新增三元组数量与一致性结论。
- 环境现实：当前机器未安装 Java。默认先用 `owlrl` 打通闭环；外置推理机代码与文档就绪，装上 Java 与对应 jar 后即用。

验收：`owlrl` 推理可跑通并产出可查询的蕴含闭包；无 Java 时 `hermit` 返回可读提示；有 Java 时能对同一本体做一致性检查。

### 3.3 本体可视化编辑（第 3 项）

现状：`App.vue` 有「本体语义浏览」（只读表格）与「本体模型图谱」（Cytoscape 只读图）；后端有 `PUT /api/v1/domains/{id}/package`（整包覆盖）可写。

决策：

- 后端新增细粒度实体编辑接口（都走领域包，保存即 `save_package`，版本化由现有 `versions` 接口承接）：
  - `PATCH /api/v1/domains/{id}/entities/{kind}/{key}`：编辑单个类/字段/关系/规则/动作（kind ∈ classes/fields/relations/rules/actions/object_properties）。
  - `POST /api/v1/domains/{id}/entities/{kind}`：新增。
  - `DELETE /api/v1/domains/{id}/entities/{kind}/{key}`：删除（先校验无悬空引用，给警告）。
- 前端：在「本体语义浏览」表格加“编辑/删除/新增”按钮与行内编辑表单；在「本体模型图谱」节点点击弹出详情面板，支持编辑标签/定义并保存；新增节点通过表单选择类型。
- 范围限制：不做拖拽建边（cytoscape 拖拽重排保留）；层级/关系修改通过表单完成，避免误操作。
- 保存后自动触发重新构建（`pipeline.run`）与图谱/浏览视图刷新。

验收：增删改后刷新页面数据仍在；编辑结果写回 `data/packages/<id>.json`；重新导出的 OWL 反映修改。

### 3.4 金标 F1 打分（第 4 项）

现状：`evaluate.py` 已对 schema 各维度算 precision/recall/f1，但前端展示弱、缺统一综合口径与逐字段对齐明细。

决策：

- 保留现有 `_prf` 结构，新增 `evaluate.py` 输出：
  - 逐维度 F1 表（classes / data_properties / object_properties / rules / actions）；
  - 字段级对齐明细（每字段：是否在生成本体中出现、是否被抽取填充、覆盖状态）；
  - 统一的 `schema_f1`、`coverage_f1`（以“被抽取填充的字段”为 TP 的微观 F1）、`overall` 综合分（权重重新标定为 `0.5*schema_f1 + 0.35*coverage_f1 + 0.15*shacl_ok`，并在结果里注明公式）。
- 前端「金标对齐评估」面板增加 F1 卡片与明细表。

验收：`POST /api/v1/evaluate` 返回字段级明细与统一 F1；前端可见；数值口径在返回 JSON 中自解释。

### 3.5 向量语义检索（第 5 项）

现状：`POST /api/v1/search` 只有 `concept|graph` 两种模式（注：README 提到 search，但当前 `main.py` 中未见该路由，需先补上/确认）。

决策：

- 新增 `backend/app/search.py`：构建概念索引（类、字段、规则、动作的 `zh/label` + `definition/meaning/logic` 文本），向量化后用余弦相似度检索。
- 向量来源优先级：LLM embeddings（`/embeddings`，复用 `config/llm` 的 key/base）→ 无 key 时 numpy 本地词袋/TF-IDF 近似（保证零依赖可演示）。
- 索引缓存到 `backend/output/<领域>/search_index.json`，随流水线重建；检索接口 `POST /api/v1/search`（`mode=vector`）返回 top-k 概念与对应类/字段，回链本体实体与源。

验收：有 embedding 时语义相近概念召回正确；无 key 时仍可返回字面/词频近似结果；结果可回链本体实体。

## 4. 约束

- 环境：Python 3.14.8；rdflib 7.6 / owlready2 0.51 / pyshacl / owlrl / numpy 已装；无 Java、无 FAISS；无 git 仓库（直接编辑文件，不做提交）。
- 架构：引擎保持领域无关，领域知识只存在于领域包 JSON；新代码全部落在 `backend/app/` 与 `frontend/src/`。
- 兼容：现有 OWL/SHACL/中间表示 JSON 的字段与输出文件保持不变，只做增量新增。

## 5. 验证方式

- 每个功能用现有 `frac` 领域包跑通后端自测（`python -m app.pipeline` 或接口调用）。
- 前端 `npm run build`（vue-tsc）通过，并在本地 `npm run dev` 目视关键交互。
- 输出断言：`rules.ttl` 可解析；`/reason` 返回结果；实体编辑持久化；`/evaluate` 返回明细；`/search` 返回 top-k。

## 6. 待用户确认

- 外置推理机：是否接受“默认 owlrl 零依赖 + HermiT/Pellet/ELK 需装 Java/jar 后启用”，还是希望本次直接安装 Java 与 jar。
- SWRL：是否接受“结构化/阈值部分自动、中文逻辑原文保留为注释”的边界，还是另有机器可读 SWRL 源。
