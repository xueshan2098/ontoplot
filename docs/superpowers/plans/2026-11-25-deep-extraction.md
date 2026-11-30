# 深层抽取增强实现计划（孙级嵌套 + 外键拆分 + LLM 实例抽取）

> **For agentic workers:** REQUIRED SUB-SKILL: 使用 superpowers:executing-plans 逐任务实现（无 git 仓库，文件即记录）。步骤用 `- [ ]` 跟踪。

> **状态：Task 1–5 全部完成。** 后端 `python -m unittest discover -s tests` 86/86 通过；前端 `npm run build` 通过。

**Goal:** 在上一轮多根抽取基础上，把抽取模型升级为任意深度的“根 → 子 → 孙”嵌套树，并支持子表按外键列拆分到对应父记录；同时补上缺 key 一直被搁置的 LLM 实例（ABox）语义抽取。

**Architecture:** 抽取器先按实体各自抽平铺记录，再用统一的“父 id 外键 join / 整表挂接”递归组装成嵌套树；本体构建、覆盖率统计、评估计数改为递归遍历同一条树。LLM 实例抽取作为规则抽取失败时的兜底路径（opt-in），复用既有 `_call_llm` 与 settings 配置。

**Tech Stack:** Python 3.14 + rdflib + unittest；LLM 走 `data/llm_config.json`（deepseek）；不新增外部 pip 依赖。

**Spec:** `docs/01-需求规格说明书.md` 3.2（FR-015 实例抽取）、`docs/02-详细设计说明书.md` 3.3；上一轮 `docs/superpowers/plans/2026-11-25-extraction-completeness.md`。

## Global Constraints

- 引擎领域无关，领域知识只在领域包 JSON；不硬编码压裂词表。
- 后端测试从 `backend/` 运行：`python -m unittest discover -s tests`，全量必须绿。
- 不破坏既有 OWL/SHACL/intermediate.json 字段；单根两级（root+child）行为保持不变。
- 无 git 仓库：文件即记录；LLM 调用必须可被 mock，测试不依赖真实网络。

## Review Focus

- 孙级嵌套：子实体再含子实体时，本体实例、覆盖率、评估计数都要递归到孙级，不能只算一层。
- 外键拆分：子表携带父 id 字段时按值拆分；不带时仍整表挂接（兼容旧行为）。
- 共享子表：同一子表被多个父记录引用且无外键列时，保持整表挂接的旧行为。
- LLM 兜底：LLM 失败或返回非法结构时回退规则抽取，不抛 500；数值字段按 datatype 强转。

---

## Task 1: 抽取器统一递归组装（孙级嵌套 + 外键拆分）

**Files:**
- Modify: `backend/app/extract.py`
- Test: `backend/tests/test_extract.py`

**Interfaces:**
- Produces: `extract_entities(blocks, filename, entities) -> list[dict]` 改为递归组装嵌套树
- Produces: `iter_records(records, entities)` 深度优先 yield `(entity, record)`

- [ ] **Step 1: 写失败测试**：`test_extract_grandchild`（子实体再挂孙实体）、`test_extract_foreign_key_split`（子表含父 id 列，按父 id 拆分到多个父记录）、`test_extract_no_fk_keeps_attach_all`
- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现递归组装 + `iter_records`**
- [ ] **Step 4: 运行确认通过**

## Task 2: 本体构建递归到孙级

**Files:**
- Modify: `backend/app/owlbuild.py`
- Test: `backend/tests/test_extract.py`

**Interfaces:**
- Consumes: 嵌套 records（`rec[child.key]` 可继续含孙级）
- Produces: ABox 实例递归生成，实例 IRI 用 `父本地名 + 后缀 + 子 id` 组合

- [ ] **Step 1: 写失败测试**：`test_build_ontology_grandchild`（孙子实例挂到子实例、对象属性链正确）
- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现递归 ABox 构建**
- [ ] **Step 4: 运行确认通过**

## Task 3: 覆盖率与评估计数递归

**Files:**
- Modify: `backend/app/report.py`、`backend/app/evaluate.py`
- Test: `backend/tests/test_extract.py`

**Interfaces:**
- Consumes: `extract.iter_records`
- Produces: `build_report` 覆盖统计与 `evaluate` 的 entity_counts 递归到孙级

- [ ] **Step 1: 写失败测试**：孙级字段出现在 coverage 与 yield 计数里
- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 接入 `iter_records`**
- [ ] **Step 4: 运行确认通过**

## Task 4: 标定侧生成外键列映射

**Files:**
- Modify: `backend/app/calibrate.py`
- Test: `backend/tests/test_calibrate.py`

**Interfaces:**
- Consumes: `infer_parent_children` 的父子边
- Produces: 子实体 `tables[*].str_columns` 补上父 id 字段列映射（供 Task 1 外键拆分使用）

- [ ] **Step 1: 写失败测试**：标定结果中子表配置含父 id 字段的列映射
- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现外键列映射回填**
- [ ] **Step 4: 运行确认通过**

## Task 5: LLM 实例（ABox）语义抽取

**Files:**
- Modify: `backend/app/llm.py`、`backend/app/pipeline.py`、`backend/app/main.py`
- Test: `backend/tests/test_llm_pipeline.py`

**Interfaces:**
- Produces: `llm.extract_abox_via_llm(doc_text, entities, ontology_iri, prefix) -> list[dict] | None`
- Consumes: `_call_llm`、`_llm_config`；`pipeline.run(..., use_llm_abox=False)`

- [ ] **Step 1: 写失败测试**：mock `_call_llm` 返回合法记录，函数返回结构化根记录；非法/失败返回 None
- [ ] **Step 2: 运行确认失败**
- [ ] **Step 3: 实现 LLM 实例抽取 + 数值强转 + 结构校验；接入 pipeline 兜底**
- [ ] **Step 4: 运行确认通过**

## 最终回归

Run: `python -m unittest discover -s tests`；前端 `npm run build`
Expected: 全量绿
