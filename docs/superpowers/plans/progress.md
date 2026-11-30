# SDD ledger — plan: docs/superpowers/plans/2026-11-19-ontology-features.md

执行方式：原生（inline，自研；无 git 仓库，文件即记录）。

## 状态：全部完成 ✅

Ruling: 阈值规则→SHACL 复用既有字段 value_min/value_max 通道（设计 3.1 主路径），不另做中文 logic 数值解析 —— 避免脆弱正则与不可判定翻译，成本：极少数仅写在 logic 文案里的阈值不会自动进 SHACL。

Task 1: complete（swrlbuild.py + pipeline 合并 + export/swrl；tests: unittest test_swrlbuild 4/4 pass；真实 frac 包 8 规则→6 SWRL Imp）

Task 2: complete（reasoner.py + /api/v1/reason；HermiT / Pellet / ELK 三类外置推理机均实跑验证：HermiT、Pellet 返回 consistent=true 并生成 ontology_inferred.ttl；ELK 自动完成 RDF/XML→Functional Syntax 转换并执行一致性与分类；ELK 通过 ELK_REASONER_JAR（兼容旧名）/ .env / data/reasoner_config.json 配置；Java 检测取最高版本 JDK；返回 inferred_new_triples）

Task 3: complete（domain.py 实体增删改 + 3 条实体路由；tests: unittest test_entities 4/4 pass）

Ruling: 实体编辑接口只保存领域包、不在后端自动重跑流水线；由前端在保存后调用 runPipeline + loadIntermediate 触发重建 —— 等价满足设计“保存后自动重新构建”，成本：若绕过前端直接调 API，需手动再跑一次流水线。

Task 4: complete（App.vue 本体浏览编辑/删除/新增 + OntologyGraph 节点详情编辑；npm run build 通过）

Task 5: complete（evaluate.py 增加 schema_f1/coverage_f1/field_alignment/formula + uncovered_fields（status/reason/suggestion）+ 综合分 weights 可配置 + 前端 F1 卡片、明细与未覆盖标定建议；tests: unittest test_evaluate 3/3 pass）

Task 6: complete（search.py 向量/本地降级 + embedding 缓存（领域包版本 + 内容哈希）+ /api/v1/search + 前端检索框；tests: unittest test_search 4/4 pass + test_search_cache 3/3 pass）

Ruling: /api/v1/search 实现 vector 与 concept 两种模式，未实现 graph 模式 —— README 曾提及 concept|graph，但设计 3.5 只要求向量检索；成本：图检索需另做一跳/多跳路径查询。

## 后续增强（均完成）

- 统一配置入口：新增 settings.py + .env，优先级为 环境变量 > .env > data/*.json > 默认值；README 配置表已同步 ELK_REASONER_JAR、Embedding 三件套、reasoner_config.json。
- 统一 API 错误结构：{code, message, detail} + 正确 HTTP 状态码；SPARQL 语法错误返回 SPARQL_ERROR。
- SPARQL 前端呈现：SELECT 用表格、ASK 用徽标、内置查询模板；推理面板附带查询同样表格/徽标化。
- 前端性能：OntologyGraph + cytoscape 懒加载，首屏主包 594KB→137KB（gzip 192KB→47KB）。

全量测试：python -m unittest discover -s tests → 41/41 pass；前端 npm run build 通过；frac 端到端（SWRL 合并、HermiT/Pellet/ELK 推理、评估 schema_f1 1.0 / coverage_f1 0.2083 / uncovered_fields、向量检索本地降级）均通过。
