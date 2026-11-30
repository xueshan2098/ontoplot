# 领域适配度与标定合理性提升 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> 状态：Task 1–5 全部完成；后端 54 个单测通过。

## 剩余待办（后续单独做）

- [x] docx 合并单元格解析（rowspan/colspan）+ 标定侧“标题行 → 单位行 → 数据行”精确定位 —— 已于 `2026-11-25-extraction-completeness.md` 完成。
- [x] 任意多根抽取器 —— 已于 `2026-11-25-extraction-completeness.md` 完成（多根实体 + 父子嵌套，保持单根行为不变）。

**Goal:** 提升新建领域包的业务适配度与抽取标定配置的合理性，形成「生成 → 标定 → 评估」闭环。

**Architecture:** 在既有 `bootstrap.py`（启发式生成）、`llm.py`（LLM 生成）、`calibrate.py`（标定）上增量增强：标定列匹配改全局最优并输出置信度诊断；同义词词典动态化并加入向量相似匹配；生成侧做表头聚类与唯一性主键推断；LLM 生成改多阶段 + 自一致性 + few-shot；最后用 F1 驱动标定闭环。

**Tech Stack:** Python + rdflib；numpy（已有）；可选 embedding（复用既有 Embedding 配置）。

**Spec:** 本轮对话确定的五项算法优化（列匹配、同义词/向量、表头聚类、LLM 多阶段、F1 闭环）。

## Global Constraints

- 引擎保持领域无关；领域知识只在领域包 JSON 中，不得硬编码压裂专属词表。
- 后端测试从 `backend/` 运行：`python -m unittest discover -s tests`。
- 前端改动后需 `npm run build` 通过。
- 遵循 TDD：先失败测试，再最小实现，再全量回归。

## Task 1: 列匹配全局最优 + 每列置信度诊断

**Files:**
- Modify: `backend/app/calibrate.py`
- Test: `backend/tests/test_calibrate.py`（新增）

**Interfaces:**
- Produces: `assign_columns(headers, fields, match_mode, threshold) -> (dict[int, GoldField], list[dict])`
- Produces: `_score(a, b, match_mode) -> float`、`_hungarian(cost) -> list[int]`
- `calibrate_extraction` 的 `diagnostics` 增加 `column_diagnostics` 与 `matched_table_fields` 统计。

- [ ] Step 1: 写失败测试（`_score`、`_hungarian`、`assign_columns` 的最优分配与诊断）
- [ ] Step 2: 运行确认失败
- [ ] Step 3: 实现匈牙利算法与全局列分配，接入 `calibrate_extraction`
- [ ] Step 4: 运行确认通过
- [ ] Step 5: 全量回归

## Task 2: 同义词词典动态化 + embedding 相似匹配

**Files:**
- Modify: `backend/app/calibrate.py`
- Test: `backend/tests/test_calibrate.py`

**Interfaces:**
- Produces: `load_synonyms(pkg) -> list[(variant, canonical)]`（领域包内 `synonyms` 优先，引擎内置表兜底）
- Produces: `embedding_match(texts_a, texts_b, key, base, model) -> float[][]`（无 key 时回退规则评分）

- [ ] Step 1: 写失败测试（领域包自定义同义词生效；无 embedding 时规则评分兜底）
- [ ] Step 2: 运行确认失败
- [ ] Step 3: 实现动态词典 + 向量相似度加权
- [ ] Step 4: 运行确认通过
- [ ] Step 5: 全量回归

## Task 3: 表头聚类 + 唯一性主键推断

**Files:**
- Modify: `backend/app/bootstrap.py`
- Test: `backend/tests/test_bootstrap.py`（新增）

**Interfaces:**
- Produces: `cluster_headers(headers, threshold) -> list[list[str]]`
- Produces: `infer_key_column(header, rows, id_hint) -> int | None`

- [ ] Step 1: 写失败测试（同义表头合并；唯一性比率主键推断）
- [ ] Step 2: 运行确认失败
- [ ] Step 3: 实现并接入 `build_package_from_documents`
- [ ] Step 4: 运行确认通过
- [ ] Step 5: 全量回归

## Task 4: LLM 多阶段 + 自一致性 + few-shot

**Files:**
- Modify: `backend/app/llm.py`
- Test: `backend/tests/test_llm_pipeline.py`（新增，纯函数级测试，不调真实 LLM）

**Interfaces:**
- Produces: `merge_llm_drafts(drafts: list[dict]) -> dict`（多数投票/置信度合并）
- Produces: `validate_draft(draft: dict) -> list[str]`

- [ ] Step 1: 写失败测试（多份草稿合并、结构校验）
- [ ] Step 2: 运行确认失败
- [ ] Step 3: 实现多阶段与合并逻辑并接入 `generate_candidates`
- [ ] Step 4: 运行确认通过
- [ ] Step 5: 全量回归

## Task 5: F1 驱动的标定闭环

**Files:**
- Modify: `backend/app/calibrate.py`、`backend/app/evaluate.py`
- Test: `backend/tests/test_calibrate.py`

**Interfaces:**
- Produces: `suggest_calibration(pkg, uncovered_fields) -> dict`（把未覆盖字段反推为标定建议）

- [ ] Step 1: 写失败测试（未覆盖字段能产出补配建议）
- [ ] Step 2: 运行确认失败
- [ ] Step 3: 实现并接入标定诊断/评估结果
- [ ] Step 4: 运行确认通过
- [ ] Step 5: 全量回归
