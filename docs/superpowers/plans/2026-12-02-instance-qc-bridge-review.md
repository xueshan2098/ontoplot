# 实例质检报告面板 + 自动桥接复核 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在"校验报告"面板展示 SHACL 违规明细，并在"候选审核"中把自动桥接关系单独列出、支持保留/删除/改名称。

**Architecture:** 后端新增 `shaclreport.py` 解析 pyshacl 返回的 `results_graph`，`pipeline.py` 新增 `validate_shacl()` 产出结构化违规；领域包 `GoldObjectProperty` 增加 `source` 字段标记自动桥接；前端校验面板与候选审核面板消费这些结构化数据。

**Tech Stack:** Python 3.11+ / FastAPI / rdflib / pyshacl；Vue 3 + TypeScript + Vite。

**Spec:** 本计划直接实现用户 2026-12-02 确认的两条功能建议，需求如下：

1. 实例质检报告面板：流水线 SHACL 校验后，把违规明细（严重级别、主体 focus node、属性 path、值 value、中文说明）结构化并在"校验报告"面板以表格展示，指出是哪条数据导致 maxCount / 数值 / 类型违规。
2. 自动桥接复核：候选审核中把 `_link_orphan_classes` 生成的自动桥接关系（`meaning` 以"自动推断"开头）单独列出，支持保留、删除、改 label。

## Global Constraints

- 不引入新依赖；沿用 rdflib、pyshacl、Vue 3 + vue-tsc。
- 后端单测沿用 `python -m unittest discover -s tests`（在 `backend/` 下），前端验证用 `npm run build`。
- SHACL `results_text` 字段保持兼容，不删除。
- 领域包 JSON 向后兼容：旧包无 `source` 字段仍可加载。

## Review Focus

- 数据图无任何违规时，`parse_shacl_report` 返回空列表而非抛错。
- SHACL `results_graph` 可能同时含多个 result 节点，需全部解析。
- `focus_node` / `resultPath` / `value` 为 None 时不得崩溃（应输出空字符串或可读占位）。
- 旧候选包（无 `source` 字段）在前端仍应被识别为自动桥接（按 `meaning` 前缀兜底）。
- 自动桥接被删除（取消勾选）后，approve 提交的 `object_properties` 不得再包含它。

---

### Task 1: SHACL 报告解析器

**Files:**
- Create: `backend/app/shaclreport.py`
- Test: `backend/tests/test_shaclreport.py`

**Interfaces:**
- Produces: `parse_shacl_report(results_graph: rdflib.Graph) -> list[dict]`，每项键：`severity`、`focus_node`、`path`、`value`、`message`、`source_constraint`、`source_shape`、`constraint_label`。

- [ ] **Step 1: 写失败测试**

在 `backend/tests/test_shaclreport.py` 中构造数据图（同一主体重复 `t:depth` 三元组违反 maxCount=1）+ `build_shacl` 形状，运行 `pyshacl.validate`，断言 `parse_shacl_report(results_graph)` 返回 1 条，且 `focus_node` 含 `Well`、`path` 含 `depth`、`constraint_label` 为"同一属性重复赋值（超过 maxCount=1）"。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_shaclreport -v`
Expected: FAIL（`ModuleNotFoundError: app.shaclreport`）

- [ ] **Step 3: 实现 `parse_shacl_report(results_graph: Graph) -> list[dict]` 于 `backend/app/shaclreport.py`**

遍历 `SH.ValidationReport` 的 `SH.result`，读取 `SH.resultSeverity / SH.focusNode / SH.resultPath / SH.value / SH.resultMessage / SH.sourceConstraintComponent / SH.sourceShape`；用 `_constraint_label` 把 MaxCount/MinCount/MinInclusive/MaxInclusive/Datatype 约束映射为中文说明；值取 Literal 文本，None 取空串。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_shaclreport -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/shaclreport.py backend/tests/test_shaclreport.py
git commit -m "feat: 解析 SHACL 校验报告为结构化违规明细"
```

### Task 2: pipeline 结构化 SHACL 校验

**Files:**
- Modify: `backend/app/pipeline.py`
- Test: `backend/tests/test_shaclreport.py`

**Interfaces:**
- Consumes: `parse_shacl_report(results_graph)`（Task 1）
- Produces: `validate_shacl(data_graph: Graph, shapes_graph: Graph) -> dict`，键 `conforms`、`violations`、`results_text`。

- [ ] **Step 1: 写失败测试**

在 `test_shaclreport.py` 增加 `test_validate_shacl_returns_violations`：对上述违反 maxCount 的数据图调用 `app.pipeline.validate_shacl`，断言 `conforms is False` 且 `violations` 非空。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_shaclreport -v`
Expected: FAIL（`AttributeError: module 'app.pipeline' has no attribute 'validate_shacl'`）

- [ ] **Step 3: 在 `backend/app/pipeline.py` 实现 `validate_shacl(data_graph, shapes_graph)` 并接入 `run()`**

函数内调用 `pyshacl.validate(data_graph, shacl_graph=shapes_graph, inference="none")`，返回 `{"conforms": bool, "violations": parse_shacl_report(results_graph), "results_text": results_text[:3000]}`；`run()` 中把现有内联校验替换为 `shacl_result = validate_shacl(g_rt, shapes)`，异常分支保留 `{"error": str(exc)}`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_shaclreport -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/pipeline.py backend/tests/test_shaclreport.py
git commit -m "feat: 流水线产出结构化 SHACL 违规明细"
```

### Task 3: 校验报告面板展示违规明细

**Files:**
- Modify: `frontend/src/App.vue`

**Interfaces:**
- Consumes: `/api/v1/validate` 返回的 `shacl.violations`（Task 2）。

- [ ] **Step 1: 扩展 `validate` ref 类型与 `runValidate` 映射**

`validate` ref 增加 `violations: { severity: string; focus_node: string; path: string; value: string; constraint_label: string; message: string }[]`；`runValidate` 的 `shacl` 类型加 `violations?`，并写入 `violations: data.shacl.violations ?? []`。

- [ ] **Step 2: 在 validate 面板渲染违规表格**

在"值域越界"表格之后新增"SHACL 违规明细"小节：`violations.length` 时显示表头（严重级别 / 主体 / 属性 / 值 / 说明），否则不渲染该节。

- [ ] **Step 3: 运行前端构建验证**

Run: `npm run build`（在 `frontend/` 下）
Expected: 构建成功、无 TypeScript 错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/App.vue
git commit -m "feat: 校验报告面板展示 SHACL 违规明细"
```

### Task 4: 领域包标记自动桥接来源

**Files:**
- Modify: `backend/app/gold.py`
- Modify: `backend/app/llm.py`
- Test: `backend/tests/test_features.py`

**Interfaces:**
- Produces: `GoldObjectProperty.source: str = ""`；自动桥接写入 `source="自动推断"`。

- [ ] **Step 1: 写失败测试**

在 `test_features.py` 的 `TestLlmCandidates` 增加 `test_link_orphan_classes_marks_source`：3 个类、无对象属性，调用 `_link_orphan_classes` 后，所有 `meaning.startswith("自动推断")` 的桥接 `source == "自动推断"`；并做一次 `DomainPackage.to_dict/from_dict` 往返断言 `source` 保留。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_features -v`
Expected: FAIL（`AttributeError: 'GoldObjectProperty' object has no attribute 'source'`）

- [ ] **Step 3: 实现 `source` 字段并标记**

`GoldObjectProperty` 末尾新增 `source: str = ""`；`_link_orphan_classes` 构造桥接时传 `source="自动推断"`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_features -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/gold.py backend/app/llm.py backend/tests/test_features.py
git commit -m "feat: 领域包对象属性标记自动桥接来源"
```

### Task 5: 候选审核自动桥接复核

**Files:**
- Modify: `frontend/src/App.vue`

**Interfaces:**
- Consumes: 候选包 `object_properties[].source` 与 `meaning`（Task 4）。

- [ ] **Step 1: 类型与识别辅助**

`CandidateObjectProperty` 增加 `source?: string`；新增 `isAutoBridge(op)`（`source === '自动推断'` 或 `meaning` 以"自动推断"开头）；新增计算属性 `autoBridgeRows`（`{ index, op }[]`）与 `normalObjectPropRows`。

- [ ] **Step 2: 渲染自动桥接复核区**

在候选审核"关系"标签页顶部新增"自动桥接（待人工复核）"小节：每条显示保留勾选、可编辑 label 输入框（绑定 `updateBridgeLabel(index, value)`）、code/domain→range、meaning，以及"移除"按钮（`removeBridge(index)` 从 `keepObjectProps` 删除对应 key）；原"类间关系"表格只渲染 `normalObjectPropRows`。`approveCandidate` 中 `object_properties` 的过滤逻辑不变（label 已就地修改）。

- [ ] **Step 3: 运行前端构建验证**

Run: `npm run build`（在 `frontend/` 下）
Expected: 构建成功、无 TypeScript 错误

- [ ] **Step 4: Commit**

```bash
git add frontend/src/App.vue
git commit -m "feat: 候选审核支持自动桥接保留/删除/改名称"
```
