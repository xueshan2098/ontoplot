# 抽取完备性提升实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: 使用 superpowers:executing-plans 逐任务实现（无 git 仓库，文件即记录）。步骤用 `- [ ]` 跟踪。

> **状态：Task 1–2 全部完成。** 后端 `python -m unittest discover -s tests` 76/76 通过；前端 `npm run build` 通过。执行方式：原生（inline），文件即记录。

**Goal:** 补齐标定计划遗留的两项抽取完备性缺口：docx 合并单元格解析（rowspan/colspan）+ 标定侧“标题行 → 单位行 → 数据行”精确定位；以及把抽取器从“单根 + 子实体”升级为“任意多根”模型。

**Architecture:** 引擎保持领域无关，领域知识只在领域包 JSON。docx 解析在 `docxio.py` 内展开 gridSpan/vMerge 得到矩形行列；标定侧复用并增强 `calibrate.parse_table_structure` 识别真实表头行。多根抽取在 `extract.py` 内用 `root` 标志 + `parent` 键表达森林结构，记录带内部 `_root` 标识供下游分派；owlbuild/pipeline 仅做最小分派改动，保持单根行为完全不变。

**Tech Stack:** Python 3.14 + rdflib + unittest（无 pytest；无 git 仓库；不新增外部 pip 依赖）。

**Spec:** 本计划直接对应 `docs/superpowers/plans/2026-11-19-domain-fit-calibration.md` 的“剩余待办”两条。

## Global Constraints

- 引擎不硬编码压裂词表；领域知识只在领域包 JSON 中。
- 后端测试从 `backend/` 运行：`python -m unittest discover -s tests`，全量必须绿。
- 不破坏既有 OWL/SHACL/intermediate.json 字段；只做增量新增。
- 单根领域包（现有 frac 包、既有测试）行为必须保持不变。
- 无 git 仓库：不执行 git 提交，用本文件与 `docs/superpowers/plans/progress.md` 记账。

## Review Focus

以下输入最可能咬人，每个都配测试钉死：

- 合并表头：一个标题行用 gridSpan 横跨多列，或首列用 vMerge 纵跨多行 —— 展开后必须矩形且不丢值。
- 标题行/单位行混在数据前 —— 标定必须跳过标题行、把单位行识别为单位、数据行从正确行开始。
- 多根领域包：两个以上 `root=True` 的实体各自成根，子实体挂到正确父根 —— 不能都塞到第一个根。
- 单根回归：只有一个根的既有包抽取结果必须与改造前逐字节一致（除内部 `_root` 字段外）。

---

## Task 1: docx 合并单元格解析 + 标定侧精确定位

**Files:**
- Modify: `backend/app/docxio.py`
- Modify: `backend/app/calibrate.py`
- Test: `backend/tests/test_docxio.py`（新增）、`backend/tests/test_calibrate.py`

**Interfaces:**
- Produces: `docxio._tc_spans(tc) -> tuple[int, str|None]`（返回 gridspan 与 vMerge 状态 None/restart/continue）
- Produces: `docxio._expand_rows(raw_rows: list[list[tuple[str,int,str|None]]]) -> list[list[str]]`
- Consumes: `docxio.parse_docx` 调 `_expand_rows` 后产出矩形 `Table.rows`
- Produces: `calibrate.parse_table_structure(rows) -> dict` 增强为识别“标题行→表头行→单位行→数据行”

- [ ] **Step 1: 写失败测试** `tests/test_docxio.py`：
  - `test_expand_gridspan`：`_expand_rows([[("A",2,None),("B",1,None)]])` → `[["A","A","B"]]`
  - `test_expand_vmerge`：restart 行 + continue 行 → 首列纵跨两行取 restart 值
  - `test_expand_combined`：gridSpan=2 且 vMerge restart/continue 的单元格正确展开
  - `test_expand_irregular_widths_pads`：不等宽行补齐为空串
  - `test_parse_docx_merges`：构造最小 docx（含 gridSpan + vMerge），`parse_docx` 返回矩形表

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_docxio -v`（在 `backend/`）
Expected: FAIL（`_tc_spans`/`_expand_rows` 未定义）

- [ ] **Step 3: 实现 `docxio._tc_spans` 与 `_expand_rows`，接入 `parse_docx`**

算法：`_tc_spans` 读 `w:tcPr/w:gridSpan`（`w:val`）与 `w:tcPr/w:vMerge`（无 val/continue 视为 continue，restart 视为 restart）。`_expand_rows` 先按每行 gridSpan 求和算最大列数，再用 grid 数组逐单元格填值：restart 填值并记 `vmerge_active[col]=text`，continue 从 `vmerge_active` 取父值填，普通单元格直接填。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_docxio -v`
Expected: PASS

- [ ] **Step 5: 增强 `calibrate.parse_table_structure` 并接入 `calibrate_extraction`**

在 `test_calibrate.py` 新增：`test_parse_table_structure_skips_title_row`（首行为跨列合并标题、次行为表头、再次行为单位行 → header=次行、units 正确、data_start=3）；`test_parse_table_structure_no_title`（无标题行，行为与旧版一致）。`calibrate_extraction` 用 `parse_table_structure` 返回的真实 `header` 替代 `table.rows[0]` 做列匹配。

- [ ] **Step 6: 运行测试确认通过**

Run: `python -m unittest tests.test_calibrate -v`
Expected: PASS

## Task 2: 任意多根抽取器

**Files:**
- Modify: `backend/app/extract.py`
- Modify: `backend/app/pipeline.py`
- Modify: `backend/app/owlbuild.py`
- Modify: `backend/app/evaluate.py`
- Test: `backend/tests/test_extract.py`（新增）

**Interfaces:**
- Produces: `extract_entities(blocks, filename, entities) -> list[dict]`：每个 `root=True` 实体都抽取记录，记录带 `_root=实体.key`；子实体按 `parent` 挂到对应根记录
- Consumes: `merge_records` 按 `(_root, 根 id)` 合并；`build_ontology` 按 `_root` 分派根实例；`pipeline.run` 按记录 `_root` 过滤

- [ ] **Step 1: 写失败测试** `tests/test_extract.py`：
  - `test_extract_two_roots`：两个 `root=True` 实体 + 各自一个子表，断言返回 2 条根记录、`_root` 分别为两实体 key、子实体挂到正确父根
  - `test_merge_records_multi_root`：两份文档的两个根各合并，不跨根串台
  - `test_build_ontology_multi_root`：两根本体各自生成实例，子实例用正确对象属性连到各自父根
  - `test_single_root_unchanged`：单根抽取结果（除 `_root` 外）与既有字段一致

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m unittest tests.test_extract -v`（在 `backend/`）
Expected: FAIL（多根只返回第一个根，或 `_root` 缺失）

- [ ] **Step 3: 实现 `extract_entities` 多根 + `merge_records`/`build_ontology`/`pipeline.run` 分派**

`extract_entities`：`roots=[e for e in entities if e.root]`，对每个 root 走既有“root.tables 或 extract_well”路径并打 `_root`；`children` 按 `parent` 挂到匹配的根记录。`merge_records` 分组键改为 `(_root, root.id_field)`。`build_ontology` 根循环过滤 `w.get("_root")==entity.key`。`pipeline.run` 的 `rec.get(root.id_field)` 过滤改为按记录 `_root` 查对应根 id_field。`intermediate["wells"]` 序列化前剥掉 `_root`。

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m unittest tests.test_extract -v`
Expected: PASS

- [ ] **Step 5: 修正 `evaluate.py` 多根 entity_counts，跑全量回归**

Run: `python -m unittest discover -s tests`
Expected: 全量绿（65+ 新增）
