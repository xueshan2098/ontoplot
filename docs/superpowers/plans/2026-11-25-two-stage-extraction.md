# 分块两阶段抽取 + 人工复核工作流实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: 使用 superpowers:executing-plans 逐任务实现（无 git 仓库，文件即记录）。步骤用 `- [ ]` 跟踪。

> **状态：Task 1–4 全部完成（含 few-shot 示例与提示词模板运行时自定义）。** 后端 `python -m unittest discover -s tests` 93/93 通过；前端 `npm run build` 通过。

**Goal:** 补齐需求 FR-012/013/014：把 LLM 本体抽取升级为“逐块候选生成（高召回）→ 跨块合并与校验（高精度）”，支持温度/重试/采样/分块大小配置，并对每条抽取项强制出处、缺出处标记待人工确认；复用既有 candidates 审核闭环。

**Architecture:** 在 `llm.py` 内新增 chunker、ExtractionConfig、带重试的调用、两阶段编排与出处校验，复用既有 `merge_llm_drafts`/`validate_draft`/`_llm_to_package`；`generate_candidates` 改为优先走两阶段，失败降级启发式。

**Tech Stack:** Python 3.14 + rdflib + unittest；LLM 走 `data/llm_config.json`；不新增外部 pip 依赖。

**Spec:** `docs/01-需求规格说明书.md` 3.2（FR-012/013/014）、`docs/02-详细设计说明书.md` 3.3。

## Global Constraints

- 引擎领域无关；不硬编码压裂词表。
- 后端测试从 `backend/` 运行：`python -m unittest discover -s tests`，全量必须绿。
- LLM 调用必须可被 mock；测试不依赖真实网络。
- 无 git 仓库：文件即记录；不破坏既有 candidates 审核接口。

## Review Focus

- 分块边界：标题/表格之间不能互相吞并；超长块按大小切分。
- 合并去重：跨块同名实体只保留置信度最高一份并合并出处。
- 重试：LLM 失败重试到上限后仍失败要降级而非崩溃。
- 出处缺失：任一抽取项 source 为空都要标记“待人工确认”。

---

## Task 1: 分块器与抽取配置

**Files:** Modify `backend/app/llm.py`
**Test:** `backend/tests/test_llm_pipeline.py`

- Produces: `Chunk(source, heading, text, index)`、`chunk_document(blocks, source, max_chars=3000) -> list[Chunk]`
- Produces: `ExtractionConfig(temperature, max_retries, samples, max_chunk_chars, few_shot)`

## Task 2: 带重试的调用 + 两阶段编排

**Files:** Modify `backend/app/llm.py`
**Test:** `backend/tests/test_llm_pipeline.py`

- Produces: `_call_llm_retry(...)`；`extract_candidates_two_stage(doc_dir, prefix, config=None) -> dict | None`

## Task 3: 出处强制校验

**Files:** Modify `backend/app/llm.py`
**Test:** `backend/tests/test_llm_pipeline.py`

- Produces: `enforce_provenance(data: dict) -> dict`（source 为空 → “待人工确认（缺出处）”）

## Task 4: 接入 generate_candidates 与 API

**Files:** Modify `backend/app/llm.py`、`backend/app/main.py`
**Test:** `backend/tests/test_llm_pipeline.py`

- `generate_candidates` 优先两阶段；`POST /api/v1/domains/generate` 透传 `temperature/max_retries/samples`

## 最终回归

Run: `python -m unittest discover -s tests`；前端 `npm run build`
