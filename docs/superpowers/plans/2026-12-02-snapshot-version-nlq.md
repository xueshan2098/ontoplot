# 评估基线快照 + 领域包导出 + 自然语言检索 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 依次实现三个增量：评估基线快照对比、领域包 JSON 下载导出、自然语言→SPARQL 检索闭环。

**Architecture:** 新增 `eval_history.py` 持久化评估快照并对比；新增 `nlq.py` 生成/清洗 SPARQL；领域包导出复用现有 `PACKAGES_DIR` 文件；前端评估/领域选择/语义浏览面板消费这些新能力。

**Tech Stack:** Python 3.11+ / FastAPI / rdflib；Vue 3 + TypeScript + Vite。

**Spec:** 用户 2026-12-02 依次确认的三项功能（无独立 spec 文档，需求写在本计划内）。

## Global Constraints

- 不引入新依赖。
- 后端单测沿用 `python -m unittest discover -s tests`（`backend/` 下）；前端验证 `npm run build`。
- 快照与版本历史写入 `data/`，不进入 git。
- 无 LLM key 时 NLQ 必须降级为本地语义检索，不得报错。

## Review Focus

- 快照目录不存在时保存/列表/对比不得崩溃。
- 对比两个快照时指标可能为 None（旧快照缺字段），差值需安全计算。
- `extract_sparql` 需处理 markdown 代码块、前缀说明、LLM 直接返回纯查询三种情况。
- NLQ 生成的 SPARQL 语法错误时必须返回可读错误并带 `sparql` 原文，不得让接口 500。
- 领域包导出对未落盘的内置领域返回 404 中文提示。

---

### Task 1: 评估快照持久化与对比

**Files:**
- Create: `backend/app/eval_history.py`
- Test: `backend/tests/test_eval_history.py`

**Interfaces:**
- Produces: `save_snapshot(domain_id: str, evaluation: dict, stats: dict) -> dict`、`list_snapshots(domain_id: str) -> list`、`compare_snapshots(domain_id: str, a_id: str, b_id: str) -> dict`。

- [ ] **Step 1: 写失败测试**

在 `test_eval_history.py` 中：`save_snapshot` 两次（不同 overall）→ `list_snapshots` 返回两条且最新在前；`compare_snapshots("t", 旧id, 新id)` 返回 `a/b/deltas`，`deltas.overall` 等于新减旧。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_eval_history -v` → FAIL（ModuleNotFoundError）

- [ ] **Step 3: 实现三个函数于 `eval_history.py`**

快照存 `data/evaluation_history/{domain_id}.json`，字段：`id/timestamp/version/overall/schema_f1/coverage_f1/shacl_conforms/coverage_rate/populated_field_count/total_fields/conflict_count/yield`；`save_snapshot` 追加并截断最近 50 条；`compare_snapshots` 对数值指标求差。

- [ ] **Step 4: 运行测试确认通过** → PASS

- [ ] **Step 5: Commit**

### Task 2: 评估接口写入快照

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_eval_history.py`

**Interfaces:**
- Consumes: Task 1 的 `save_snapshot/list_snapshots/compare_snapshots`。
- Produces: `POST /api/v1/evaluate` 返回 `snapshot` 与 `history`；`GET /api/v1/evaluate/snapshots?domain_id=`；`GET /api/v1/evaluate/snapshots/compare?domain_id=&a=&b=`。

- [ ] **Step 1: 写失败测试（TestClient 调 snapshot 列表接口）** → FAIL（路由不存在）
- [ ] **Step 2: 实现路由并让 evaluate 保存快照**：evaluate 成功后 `save_snapshot`，返回值加 `snapshot`；两个 GET 路由分别调 `list_snapshots` / `compare_snapshots`。
- [ ] **Step 3: 运行测试确认通过** → PASS
- [ ] **Step 4: Commit**

### Task 3: 评估面板快照对比 UI

**Files:**
- Modify: `frontend/src/App.vue`

- [ ] **Step 1: 扩展 `evaluation` 相关 ref（`evalSnapshots`、`evalCompare`）与 `runEvaluate` 映射**
- [ ] **Step 2: 在评估面板渲染"基线快照"列表与"最近对比"表（overall/schema_f1/coverage_f1 的 Δ）**
- [ ] **Step 3: `npm run build` 通过**
- [ ] **Step 4: Commit**

### Task 4: 领域包 JSON 下载导出

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_errors.py`

- [ ] **Step 1: 写失败测试**：`GET /api/v1/domains/{id}/package/export` 对不存在的领域返回 404 → FAIL（路由不存在）
- [ ] **Step 2: 实现路由**：文件存在则 FileResponse（attachment），否则 404 中文提示
- [ ] **Step 3: 运行测试确认通过** → PASS
- [ ] **Step 4: Commit**

### Task 5: 领域选择面板导出按钮

**Files:**
- Modify: `frontend/src/App.vue`

- [ ] **Step 1: 在 domains_select 面板"编辑领域包"旁加 `<a>` 下载按钮指向 `/package/export`**
- [ ] **Step 2: `npm run build` 通过**
- [ ] **Step 3: Commit**

### Task 6: NLQ SPARQL 生成与清洗

**Files:**
- Create: `backend/app/nlq.py`
- Test: `backend/tests/test_nlq.py`

**Interfaces:**
- Produces: `extract_sparql(text: str) -> str`、`build_schema_context(pkg) -> str`、`generate_sparql(q, schema_context, prefix, key, base, model) -> str`。

- [ ] **Step 1: 写失败测试**：`extract_sparql` 对 markdown 代码块/纯查询返回 SELECT；`build_schema_context` 含类与属性 code → FAIL
- [ ] **Step 2: 实现**：`generate_sparql` 内部调 `llm._call_llm`，系统提示词要求只输出 SPARQL。
- [ ] **Step 3: 运行测试确认通过** → PASS
- [ ] **Step 4: Commit**

### Task 7: NLQ 检索接口

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_nlq.py`

- [ ] **Step 1: 写失败测试（TestClient，mock `_llm_config` 无 key → engine=local）** → FAIL
- [ ] **Step 2: 实现 `POST /api/v1/nlq`**：有 key 则生成 SPARQL 并执行；无 key 或失败则回退 `search_concepts`，带 `fallback_reason`。
- [ ] **Step 3: 运行测试确认通过** → PASS
- [ ] **Step 4: Commit**

### Task 8: 语义浏览面板 NLQ 入口

**Files:**
- Modify: `frontend/src/App.vue`

- [ ] **Step 1: `searchMode` 增加 `nlq` 选项，`runSearch` 对 nlq 调 `/api/v1/nlq`，存储 `nlqSparql/nlqResult`**
- [ ] **Step 2: 渲染生成的 SPARQL 与结果表**
- [ ] **Step 3: `npm run build` 通过**
- [ ] **Step 4: Commit**
