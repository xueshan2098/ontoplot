# 本体语义建模平台OntoPlot

通用“引擎 + 领域包”架构：领域包（JSON，含本体 schema + 抽取配置）驱动引擎，把业务文档解析、抽取、生成对齐到该领域的 OWL 本体，并输出 SHACL 校验形状、校验报告，支持 SPARQL 查询与检索。内置压裂全周期领域包作为参考实现。

## 核心概念：引擎 + 领域包

- 引擎（`backend/app/`）：文档解析 → 抽取 → OWL/SHACL/报告生成 → 查询/检索。不绑定具体领域。
- 领域包（JSON）：`id / name / ontology_iri / prefix` + `schema`（类/属性/关系/规则/动作）+ `extraction`（表格定位与列映射等抽取配置）。
- 参考领域包示例：[data/examples/frac_domain_package.json](D:\APP\ontoplot\data\examples\frac_domain_package.json)。把它改名、替换 schema 与 extraction，即为新领域包。

## 目录结构

```
docs/                   需求规格说明书 + 详细设计说明书
backend/app/            FastAPI 后端 + 引擎
  domain.py             领域包定义/构建/加载/保存
  gold.py               金标本体（压裂 xlsx）加载
  docxio.py             docx 解析
  extract.py            领域无关抽取器（按领域包 extraction 配置执行）
  owlbuild.py           OWL 构建
  shaclbuild.py         SHACL 形状生成
  report.py             覆盖率/结构校验报告
  pipeline.py           端到端流水线
  llm.py                可选 LLM 语义抽取（无 key 时关闭）
  main.py               FastAPI 服务
data/
  packages/             上传的领域包 JSON
  uploads/              上传的业务文档（按领域分目录）
  examples/             领域包示例（frac_domain_package.json）
frontend/               Vue3 + TypeScript + Vite 前端
scripts/inspect_docs.py 文档结构检查脚本
```

## 快速开始

依赖：Python 3.11+，`pip install -r backend/requirements.txt`。

```powershell
cd D:\APP\ontoplot\backend
python -m app.pipeline            # 内置压裂领域包 + 默认文档目录
python -m app.pipeline --domain-package D:\APP\ontoplot\data\examples\frac_domain_package.json --doc-dir <你的文档目录>
```

输出到 `backend/output/`：`<领域id>_ontology.owl`、`<领域id>_ontology.ttl`、`<领域id>_shapes.ttl`、`<领域id>_intermediate.json`、`<领域id>_report.json`。

## 启动 Web 服务

```powershell
cd D:\APP\ontoplot\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

接口：

- `GET /api/v1/health`
- `GET /api/v1/domains`（领域包列表，含内置压裂包）
- `POST /api/v1/domains`（上传领域包 JSON，body 即领域包结构）
- `POST /api/v1/domains/new`（新建“无领域包”领域，body `{"id": "...", "name": "..."}`）
- `POST /api/v1/domains/generate`（LLM 从该领域已上传文档自动生成领域包，body `{"domain_id": "...", "name": "..."}`；未配置 LLM key 时降级为启发式草案）
- `POST /api/v1/domains/{id}/documents`（multipart 上传业务文档，字段名 `files`，支持 docx / pdf / xlsx / md / txt）
- `GET /api/v1/domains/{id}/documents`（列出已上传文档）
- `POST /api/v1/pipeline/run`（body `{"domain_id": "frac", "include_abox": true}`）
- `GET /api/v1/export/owl?domain_id=frac`、`/export/turtle`、`/export/shacl`
- `POST /api/v1/sparql`（body `{"query": "...", "reasoning": true, "domain_id": "frac"}`）
- `POST /api/v1/validate`（body `{"domain_id": "frac"}`）
- `POST /api/v1/evaluate`（body `{"domain_id": "frac"}`，金标对齐评估）
- `POST /api/v1/search`（body `{"q": "...", "mode": "concept|graph", "domain_id": "frac"}`）
- `GET /api/v1/intermediate?domain_id=frac`

前端（需 Node.js + `npm install`）：

```powershell
cd D:\APP\ontoplot\frontend
npm install
npm run dev
```

## 配置

配置统一由 `backend/app/settings.py` 读取，优先级从高到低：进程环境变量 → 项目根目录 `.env` 文件 → `data/*.json` 配置文件 → 代码默认值。示例见项目根目录 `.env`。

| 环境变量 | 默认值 |
|---|---|
| FRAC_DOC_DIR | `D:\APP\压裂文档资料` |
| FRAC_GOLD_FILE | `D:\APP\压裂文档资料\压裂全周期本体语义模型文档—20260825.xlsx` |
| FRAC_DATA_DIR | `D:\APP\ontoplot\data` |
| FRAC_OUTPUT_DIR | `D:\APP\ontoplot\backend\output` |
| FRAC_ONTOLOGY_IRI | `https://example.org/ont/frac` |
| LLM_API_KEY | 未设置（LLM 通道关闭） |
| FRAC_LLM_BASE_URL | `https://api.openai.com/v1` |
| FRAC_LLM_MODEL | `deepseek-flash`（快速抽取推荐；可选 `deepseek-v4-pro` 追求更高质量） |
| FRAC_LLM_MAX_CHUNKS | `16`（两阶段抽取的分块硬上限） |
| FRAC_LLM_MAX_WORKERS | `6`（分块并行调用线程数） |
| FRAC_LLM_CHUNK_CHARS | `8000`（单分块目标字符数） |
| FRAC_LLM_RETRIES | `2`（网络类失败重试次数） |
| FRAC_LLM_SAMPLES | `1`（每分块采样数，>1 走自洽投票） |
| EMBEDDING_API_KEY | 未设置（向量检索降级为本地近似检索） |
| FRAC_EMBEDDING_BASE_URL | 未设置 |
| FRAC_EMBEDDING_MODEL | `text-embedding-3-small` |
| ELK_REASONER_JAR | 未设置（ELK 不可用；兼容旧名 `FRAC_REASONER_JAR_ELK`，也可用 `data/reasoner_config.json` 的 `elk_jar`） |

LLM 与 Embedding 的 key 也可写入 `data/llm_config.json`（`api_key`、`base_url`、`model`、`embedding_api_key`、`embedding_base_url`、`embedding_model`）；两个 key 相互独立、不复用。

## MVP 已实现 / 待完善

已实现：引擎+领域包解耦、领域包上传与文档上传（docx/pdf/xlsx/md/txt）、多格式文档解析（含 docx 合并单元格 rowspan/colspan 展开）、领域无关抽取（支持任意多根实体 + 任意深度父子/孙级嵌套 + 子表外键拆分）、OWL 生成（含类层级/逆属性/类型化字面量）、SHACL 形状与 pyshacl 校验、SPARQL（可选 RDFS 推理）、SWRL 规则序列化、外置推理机（HermiT/Pellet/ELK）、本体可视化编辑、校验报告（覆盖率+冲突消歧）、金标对齐评估与 F1 打分（schema 对齐 + 属性覆盖 + 产出 + 综合分）、向量语义检索（无 key 本地降级）、概念/图检索、文档自动建模（无领域包时从文档归纳草案 schema，含表头聚类与主键推断）、标定列全局最优匹配与 F1 闭环、LLM 自动生成领域包（分块两阶段：逐块候选 → 跨块合并，含重试/温度/多采样/few-shot/提示词模板配置与出处强制）、LLM 实例（ABox）语义抽取（规则抽取失败时 opt-in 兜底，需配置 LLM key）、人工复核工作流（候选生成 → 逐项审核 → 通过落包 / 拒绝）、Vue 工作台。

待完善：无（当前 MVP 功能清单已全部落地）。

## Git 版本管理

### 首次使用

仓库已用 `main` 分支初始化并完成首次提交。若尚未配置提交者身份：

```powershell
cd D:\APP\ontoplot
git config user.name "你的名字"
git config user.email "你的邮箱"
```

如需全局生效，把 `git config` 换成 `git config --global`。

### 日常提交流程

```powershell
git status                      # 查看改动
git add -A                      # 暂存全部改动（或 git add <文件>）
git commit -m "类型: 说明"      # 提交
```

查看历史与差异：

```powershell
git log --oneline               # 提交历史
git diff                        # 未暂存的差异
git diff --cached               # 已暂存、未提交的差异
```

### 提交规范

提交信息用一句话，格式 `类型: 说明`。

| 类型 | 用途 |
|---|---|
| `feat` | 新功能 |
| `fix` | 修复问题 |
| `refactor` | 重构（不改变行为） |
| `docs` | 文档 |
| `test` | 测试 |
| `chore` | 配置、依赖、构建等杂项 |

示例：

```text
feat: 本体语义浏览增加搜索与分页
fix: 规则/动作编号按升序排列
refactor: fields 键统一改为 attributes
docs: 补充 Git 使用说明
```

### 已忽略的内容

`.gitignore` 已排除以下内容，不会进入版本库：

- `.env`（含 LLM / Embedding 密钥）
- `data/llm_config*.json`（可能含密钥的运行时配置）
- `backend/output/`（生成产物）
- `data/packages/`、`data/uploads/`、`data/candidates/`、`data/package_versions/`
- `frontend/node_modules/`、`frontend/dist/`
- Python 缓存、IDE 配置等

密钥请始终放在 `.env` 或环境变量中，不要提交到仓库。
