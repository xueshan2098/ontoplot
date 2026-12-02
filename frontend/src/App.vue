<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'

const OntologyGraph = defineAsyncComponent(() => import('./components/OntologyGraph.vue'))

const API = 'http://127.0.0.1:8000'

interface Stats {
  documents: number
  classes: number
  data_properties: number
  relations: number
  rules: number
  swrl_rules: number
  actions: number
  triples: number
  shacl_conforms: boolean | null
  populated_fields: number
  total_fields: number
}

interface Intermediate {
  classes: { iri: string; zh: string; phase: string; layer: string; definition?: string; source_iris?: string[] }[]
  attributes: { code: string; name: string; class_iri: string; unit?: string; datatype?: string; definition?: string; extract_rule?: string }[]
  relations: { name: string; source: string; target: string; relation_type: string; cardinality: string; meaning?: string }[]
  rules: { rid: string; name: string; rule_type: string; logic?: string; output?: string; target_class?: string; inputs?: string[] }[]
  actions: { aid: string; name: string; action_type: string; target_class?: string; trigger_rule?: string; trigger_condition?: string; content?: string }[]
  object_properties?: { code: string; label: string; domain: string; range: string }[]
}

interface EvalMetric {
  expected: number
  found: number
  tp: number
  fp: number
  fn: number
  precision: number
  recall: number
  f1: number
}

interface Evaluation {
  overall: number
  formula?: string
  schema: Record<string, EvalMetric>
  schema_f1?: number
  coverage_f1?: number
  coverage_rate: number
  populated_fields: Record<string, { name: string; class: string; populated: number; total: number }>
  field_alignment?: {
    code: string
    name: string
    class: string
    in_ontology: boolean
    populated: boolean
    total: number
    status?: string
    reason?: string
    suggestion?: string
  }[]
  uncovered_fields?: {
    code: string
    name: string
    class: string
    status: string
    reason: string
    suggestion: string
  }[]
  weights?: Record<string, number>
  total_fields: number
  conflicts: { entity: string; field: string; values: unknown[] }[]
  conflict_count: number
  yield: { documents: number; root_entities: number; child_entities: number; entities?: Record<string, number> }
  shacl_conforms: boolean | null
}

interface CalibrationSuggestion {
  code: string
  name: string
  class: string
  action: string
  message: string
  candidates?: { heading: string; column: number; header: string; score: number; needles: string[] }[]
}

interface MenuEntry {
  key: string
  label: string
  d: string
  children?: { key: string; label: string; d: string }[]
}

const menu: MenuEntry[] = [
  {
    key: 'group_domains',
    label: '领域包设计',
    d: 'M21 8l-9-4-9 4v8l9 4 9-4V8zM3 8l9 4 9-4M12 12v10',
    children: [
      { key: 'domains_new', label: '新建领域包', d: 'M12 8v8M8 12h8M12 21a9 9 0 100-18 9 9 0 000 18z' },
      { key: 'candidates', label: '候选审核', d: 'M9 12l2 2 4-4M12 21a9 9 0 100-18 9 9 0 000 18z' },
      { key: 'calibrate', label: '标定抽取配置', d: 'M12 21a9 9 0 100-18 9 9 0 000 18zM12 15a3 3 0 100-6 3 3 0 000 6z' },
    ],
  },
  { key: 'domains_select', label: '领域包选择', d: 'M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2V7z' },
  { key: 'pipeline', label: '本体构建流水线', d: 'M8 5v14l11-7z' },
  { key: 'validate', label: '校验报告', d: 'M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3zM9 12l2 2 4-4' },
  { key: 'evaluate', label: '评估', d: 'M4 20h16M6 16v-4M10 16V8M14 16v-6M18 16V4' },
  { key: 'sparql', label: 'SPARQL 查询', d: 'M12 3c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 9v3c0 1.7 3.6 3 8 3s8-1.3 8-3V9M4 12v3c0 1.7 3.6 3 8 3s8-1.3 8-3v-3' },
  { key: 'reason', label: '推理', d: 'M13 2L3 14h7l-1 8 10-12h-7l1-8z' },
  { key: 'ontology', label: '本体语义浏览', d: 'M12 3l8 4-8 4-8-4 8-4zM4 11l8 4 8-4M4 15l8 4 8-4' },
  { key: 'ontology_graph', label: '本体模型图谱', d: 'M5 5a2 2 0 100 4 2 2 0 000-4zM19 5a2 2 0 100 4 2 2 0 000-4zM12 19a2 2 0 100 4 2 2 0 000-4zM7 7l10 10M17 7L7 17' },
  { key: 'export', label: '导出', d: 'M12 3v12M7 10l5 5 5-5M4 21h16' },
  {
    key: 'group_settings',
    label: '系统配置',
    d: 'M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6',
    children: [{ key: 'settings_llm', label: 'LLM 配置', d: 'M12 3l1.8 4.8L18 9l-4.2 1.2L12 15l-1.8-4.8L6 9l4.2-1.2L12 3z' }],
  },
]

const active = ref('domains_new')
const openGroups = ref<Record<string, boolean>>({ group_domains: true, group_settings: true })

function toggleGroup(key: string) {
  openGroups.value[key] = !openGroups.value[key]
}
const stats = ref<Stats | null>(null)
const running = ref(false)
const includeAbox = ref(true)
const useLlmAbox = ref(false)
const error = ref('')
const sourceDocs = ref<{ name: string; status: string; roots?: number; segments?: number }[]>([])
const docDir = ref('')

const DEFAULT_SPARQL =
  'SELECT ?s ?p ?o WHERE {\n' +
  '  ?s ?p ?o .\n' +
  '} LIMIT 20'
const sparqlQuery = ref(DEFAULT_SPARQL)
const sparqlReasoning = ref(false)
const sparqlFilterInvalid = ref(true)
const sparqlResult = ref('')
const sparqlAsk = ref<boolean | null>(null)
const sparqlRows = ref<Record<string, string>[]>([])
const sparqlVars = ref<string[]>([])
const sparqlHint = ref('')
const sparqlTemplate = ref('')
const sparqlIsDefault = computed(() => sparqlQuery.value === DEFAULT_SPARQL)
const reasonProfile = ref<'rdfs' | 'owl_rl' | 'hermit' | 'pellet' | 'elk'>('rdfs')
const reasonQuery = ref('')
const reasonResult = ref('')
const reasonData = ref<Record<string, unknown> | null>(null)
const reasonQueryError = ref('')
const reasoning = ref(false)
const reasonFilterInvalid = ref(true)

const SPARQL_TEMPLATES = [
  { label: '统计三元组数量', query: 'SELECT (COUNT(*) AS ?count) WHERE { ?s ?p ?o }' },
  {
    label: '列出所有类',
    query: 'SELECT ?class WHERE { ?class a <http://www.w3.org/2002/07/owl#Class> } LIMIT 20'
  },
  {
    label: '查看类层级',
    query:
      'SELECT ?sub ?super WHERE { ?sub <http://www.w3.org/2000/01/rdf-schema#subClassOf> ?super } LIMIT 50'
  },
  {
    label: '是否存在层级关系（ASK）',
    query: 'ASK WHERE { ?s <http://www.w3.org/2000/01/rdf-schema#subClassOf> ?o }'
  }
]

const reasonQueryResult = computed(() => {
  const qr = (reasonData.value as Record<string, unknown> | null)?.query_result as
    | { vars?: string[]; rows?: Record<string, string>[] }
    | undefined
  if (qr && Array.isArray(qr.vars) && Array.isArray(qr.rows)) {
    return { vars: qr.vars, rows: qr.rows }
  }
  return null
})

const reasonQueryAsk = computed(() => {
  const qr = (reasonData.value as Record<string, unknown> | null)?.query_result as
    | { ask?: boolean }
    | undefined
  return qr && typeof qr.ask === 'boolean' ? qr.ask : null
})

const validate = ref<{
  conforms: boolean | null
  conflicts: { entity: string; field: string; values: unknown[] }[]
  coverage: Record<string, { name: string; class: string; populated: number; total: number }>
  provenance: { classes: { total: number; with_source: number; pending: number; avg_confidence: number }; fields: { total: number; with_source: number; pending: number; avg_confidence: number } }
  value_range_violations: { code: string; value: unknown; min: number | null; max: number | null; entity?: string; record?: unknown }[]
  violations: { severity: string; focus_node: string; path: string; value: string; constraint_label: string; message: string }[]
} | null>(null)
const evaluation = ref<Evaluation | null>(null)
const calibrationSuggestions = ref<CalibrationSuggestion[]>([])
const evalSnapshots = ref<{
  id: string
  timestamp: string
  version?: string
  overall?: number
  schema_f1?: number
  coverage_f1?: number
  shacl_conforms?: boolean
}[]>([])
const evalCompare = ref<{
  a: { timestamp: string; overall?: number; schema_f1?: number; coverage_f1?: number }
  b: { timestamp: string; overall?: number; schema_f1?: number; coverage_f1?: number }
  deltas: { overall: number | null; schema_f1: number | null; coverage_f1: number | null }
} | null>(null)
const intermediate = ref<Intermediate | null>(null)
const ontoTab = ref<'classes' | 'attributes' | 'relations' | 'rules' | 'actions'>('classes')
const ontoSearch = ref('')
const ontoPage = ref(1)
const ONTO_PAGE_SIZE = 20
const owlFileSelected = ref('')
const owlLoading = ref(false)
const owlFileInput = ref<HTMLInputElement | null>(null)
const owlSummary = ref<Record<string, unknown> | null>(null)

interface DomainMeta {
  id: string
  name: string
  description: string
  builtin: boolean
  classes: number
  attributes: number
}

interface CandidateClass {
  iri: string
  zh: string
  phase?: string
  layer?: string
  definition?: string
  reason?: string
  source?: string
  confidence?: number
  review_status?: string
}

interface CandidateField {
  code: string
  name: string
  unit?: string
  datatype?: string
  class_iri?: string
  definition?: string
  value_min?: number
  value_max?: number
  source?: string
  confidence?: number
  review_status?: string
}

interface CandidateObjectProperty {
  code: string
  label: string
  domain: string
  range: string
  inverse_of?: string
  meaning?: string
  source?: string
}

interface CandidateRelation {
  name: string
  source: string
  target: string
  relation_type?: string
  cardinality?: string
  meaning?: string
}

interface CandidateRule {
  rid: string
  name: string
  rule_type?: string
  logic?: string
  output?: string
  target_class?: string
  inputs?: string[]
}

interface CandidateAction {
  aid: string
  name: string
  action_type?: string
  trigger_rule?: string
  trigger_condition?: string
  content?: string
  target_class?: string
}

interface CandidatePackage {
  id: string
  name: string
  ontology_iri: string
  prefix: string
  description?: string
  schema: {
    classes: CandidateClass[]
    attributes: CandidateField[]
    relations: CandidateRelation[]
    rules: CandidateRule[]
    actions: CandidateAction[]
    object_properties: CandidateObjectProperty[]
  }
  extraction?: unknown
}

interface CalDiagnostics {
  documents: number
  tables: number
  table_hits: number
  kv_tables: number
  entities: number
  matched_table_fields: string[]
  prose_fields: string[]
  warnings: string[]
}

const currentDomain = ref('')
const domains = ref<DomainMeta[]>([])
const domainMsg = ref('')
const packageSample = ref('')
const pkgEditing = ref(false)
const pkgSaving = ref(false)
const pkgEditDraft = ref('')
const pkgHealth = ref<{
  score: number
  version: string
  changelog: { version: string; note: string; timestamp: string }[]
  dimensions: Record<string, number | boolean>
} | null>(null)
const pkgVersions = ref<{ version: string; note: string; timestamp: string }[]>([])
const currentVersion = ref('')
const newPkgVersion = ref('')
const newPkgNote = ref('')
const versionMsg = ref('')
const genDomainId = ref('')
const genDomainName = ref('')
const generating = ref(false)
const calibrating = ref(false)
const genMsg = ref('')
const genResult = ref('')
const genSample = ref('')
const calMsg = ref('')
const calOk = ref(false)
const calDomainId = ref('')
const calDiag = ref<CalDiagnostics | null>(null)
const calMatchMode = ref<'strict' | 'normal' | 'loose'>('normal')
const calDocScope = ref<'all' | 'table' | 'docx' | 'xlsx'>('all')
const calUseEmbedding = ref(false)
const genDocs = ref<{ name: string; size: number }[]>([])
const genEditingName = ref('')
const genEditDraft = ref('')
const llmKey = ref('')
const llmBase = ref('')
const llmModel = ref('')
const llmEmbedKey = ref('')
const llmEmbedBase = ref('')
const llmEmbedModel = ref('')
const llmMsg = ref('')

const candidates = ref<{ id: string; name: string; description?: string; classes: number; attributes: number }[]>([])
const candMsg = ref('')
const candLoading = ref(false)
const candSaving = ref(false)
const candTab = ref<'classes' | 'attributes' | 'relations' | 'rules' | 'actions'>('classes')
const activeCandidate = ref<CandidatePackage | null>(null)
const keepClasses = ref<Set<string>>(new Set())
const keepFields = ref<Set<string>>(new Set())
const keepObjectProps = ref<Set<string>>(new Set())
const keepRelations = ref<Set<string>>(new Set())
const keepRules = ref<Set<string>>(new Set())
const keepActions = ref<Set<string>>(new Set())

function isAutoBridge(op: CandidateObjectProperty): boolean {
  return op.source === '自动推断' || (op.meaning || '').startsWith('自动推断')
}

const autoBridgeRows = computed(() =>
  (activeCandidate.value?.schema.object_properties || [])
    .map((op, index) => ({ index, op }))
    .filter(({ op }) => isAutoBridge(op))
)

const normalObjectPropRows = computed(() =>
  (activeCandidate.value?.schema.object_properties || [])
    .map((op, index) => ({ index, op }))
    .filter(({ op }) => !isAutoBridge(op))
)

const statLabels: Record<string, string> = {
  documents: '文档数',
  classes: '本体类',
  data_properties: '数据属性',
  relations: '关系',
  rules: '业务规则',
  swrl_rules: 'SWRL 规则',
  actions: '业务动作',
  triples: '三元组',
  shacl_conforms: 'SHACL 校验',
  populated_fields: '已填充属性',
  total_fields: '属性总数'
}

const schemaStatKeys = ['classes', 'data_properties', 'relations', 'rules', 'actions', 'swrl_rules'] as const
const instanceStatKeys = ['documents', 'populated_fields', 'triples', 'shacl_conforms'] as const

const populatedCoverage = computed(() => {
  if (!validate.value) return []
  return Object.entries(validate.value.coverage)
    .filter(([, v]) => v.populated > 0)
    .map(([code, v]) => ({ code, ...v }))
})

const currentDomainLabel = computed(
  () => domains.value.find((d) => d.id === currentDomain.value)?.name ?? currentDomain.value
)
const currentDomainMeta = computed(() => domains.value.find((d) => d.id === currentDomain.value) ?? null)
const calibratableDomains = computed(() => domains.value.filter((d) => !d.builtin))
const availableVersions = computed(() => {
  const cur = pkgHealth.value?.version
  const list = pkgVersions.value.map((v) => v.version)
  if (cur && !list.includes(cur)) list.unshift(cur)
  return [...new Set(list)]
})

const FETCH_TIMEOUT_MS = 180_000

async function fetchWithTimeout(url: string, init: RequestInit, timeoutMs = 0): Promise<Response> {
  const controller = new AbortController()
  const timer = timeoutMs > 0 ? window.setTimeout(() => controller.abort(), timeoutMs) : undefined
  try {
    return await fetch(url, { ...init, signal: controller.signal })
  } catch (e) {
    if (controller.signal.aborted) {
      throw new Error(`请求超时（超过 ${Math.round(timeoutMs / 1000)} 秒未响应）`)
    }
    throw new Error('无法连接后端服务，请确认后端已在 http://127.0.0.1:8000 启动')
  } finally {
    if (timer !== undefined) window.clearTimeout(timer)
  }
}

async function post<T>(url: string, body: unknown, timeoutMs = 0): Promise<T> {
  const full = `${API}${url}`
  const res = await fetchWithTimeout(full, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  }, timeoutMs)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      if (data && typeof data.message === 'string') detail = data.message
      else if (data && typeof data.detail === 'string') detail = data.detail
    } catch {
      /* ignore */
    }
    throw new Error(`HTTP ${res.status} ${detail}`)
  }
  return (await res.json()) as T
}

async function put<T>(url: string, body: unknown, timeoutMs = 0): Promise<T> {
  const full = `${API}${url}`
  const res = await fetchWithTimeout(full, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  }, timeoutMs)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      if (data && typeof data.message === 'string') detail = data.message
      else if (data && typeof data.detail === 'string') detail = data.detail
    } catch {
      /* ignore */
    }
    throw new Error(`HTTP ${res.status} ${detail}`)
  }
  return (await res.json()) as T
}

async function requestJson<T>(url: string, method: string, body?: unknown, timeoutMs = 0): Promise<T> {
  const full = `${API}${url}`
  const res = await fetchWithTimeout(full, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body)
  }, timeoutMs)
  if (!res.ok) {
    let detail: unknown = res.statusText
    try {
      const data = await res.json()
      if (data && typeof data.message === 'string') detail = data.message
      else if (data && data.detail !== undefined) detail = data.detail
    } catch {
      /* ignore */
    }
    const text = typeof detail === 'string' ? detail : JSON.stringify(detail)
    throw new Error(`HTTP ${res.status} ${text}`)
  }
  return (await res.json()) as T
}

function sourceDocLabel(s: { status: string; roots?: number; segments?: number }): string {
  if (s.status === 'ok' || s.status === 'llm') {
    const roots = s.roots ?? 0
    const segs = s.segments ?? 0
    const body = `已识别 ${roots} 个主体` + (segs > 0 ? `、${segs} 个子项` : '')
    return s.status === 'llm' ? `LLM ${body}` : body
  }
  if (s.status === 'no_entity') return '未识别出主体'
  if (s.status === 'llm_skipped') return '文档过大，已跳过 LLM 补全'
  return '金标文件已跳过'
}

async function runPipeline() {
  running.value = true
  error.value = ''
  try {
    const data = await post<{ stats: Stats; source_docs: { name: string; status: string; roots?: number; segments?: number }[]; doc_dir: string }>(
      '/api/v1/pipeline/run',
      { domain_id: currentDomain.value, include_abox: includeAbox.value, use_llm_abox: useLlmAbox.value },
      FETCH_TIMEOUT_MS
    )
    stats.value = data.stats
    sourceDocs.value = data.source_docs
    docDir.value = data.doc_dir
  } catch (e) {
    error.value = String(e)
  } finally {
    running.value = false
  }
}

async function runValidate() {
  running.value = true
  error.value = ''
  try {
    const data = await post<{
      stats: Stats
      shacl: { conforms?: boolean; violations?: { severity: string; focus_node: string; path: string; value: string; constraint_label: string; message: string }[] }
      report: {
        conflicts: { entity: string; field: string; values: unknown[] }[]
        coverage: Record<string, { name: string; class: string; populated: number; total: number }>
        provenance: { classes: { total: number; with_source: number; pending: number; avg_confidence: number }; fields: { total: number; with_source: number; pending: number; avg_confidence: number } }
        value_range_violations: { code: string; value: unknown; min: number | null; max: number | null; entity?: string; record?: unknown }[]
      }
    }>('/api/v1/validate', { domain_id: currentDomain.value, include_abox: includeAbox.value })
    stats.value = data.stats
    validate.value = {
      conforms: data.shacl.conforms ?? null,
      conflicts: data.report.conflicts,
      coverage: data.report.coverage,
      provenance: data.report.provenance,
      value_range_violations: data.report.value_range_violations,
      violations: data.shacl.violations ?? []
    }
  } catch (e) {
    error.value = String(e)
  } finally {
    running.value = false
  }
}

async function runEvaluate() {
  running.value = true
  error.value = ''
  calibrationSuggestions.value = []
  try {
    const data = await post<{
      stats: Stats
      evaluation: Evaluation
      calibration_suggestions: CalibrationSuggestion[]
      snapshot: { id: string; timestamp: string; version?: string; overall?: number; schema_f1?: number; coverage_f1?: number; shacl_conforms?: boolean }
      history: { id: string; timestamp: string; version?: string; overall?: number; schema_f1?: number; coverage_f1?: number; shacl_conforms?: boolean }[]
    }>('/api/v1/evaluate', {
      domain_id: currentDomain.value,
      include_abox: includeAbox.value
    })
    stats.value = data.stats
    evaluation.value = data.evaluation
    calibrationSuggestions.value = data.calibration_suggestions ?? []
    evalSnapshots.value = data.history ?? []
    const hist = evalSnapshots.value
    if (hist.length >= 2) {
      const a = hist[1]
      const b = hist[0]
      evalCompare.value = {
        a,
        b,
        deltas: {
          overall: deltaNum(a.overall, b.overall),
          schema_f1: deltaNum(a.schema_f1, b.schema_f1),
          coverage_f1: deltaNum(a.coverage_f1, b.coverage_f1)
        }
      }
    } else {
      evalCompare.value = null
    }
  } catch (e) {
    error.value = String(e)
  } finally {
    running.value = false
  }
}

function deltaNum(a: number | undefined, b: number | undefined): number | null {
  if (a === undefined || b === undefined) return null
  return Math.round((b - a) * 10000) / 10000
}

function fmtDelta(d: number | null): string {
  if (d === null) return '—'
  if (d > 0) return `↑ +${(d * 100).toFixed(1)}%`
  if (d < 0) return `↓ ${(d * 100).toFixed(1)}%`
  return '0'
}

async function applyCalibration() {
  error.value = ''
  const suggestions = calibrationSuggestions.value.filter((s) => s.action === 'recalibrate_column' && s.candidates?.length)
  if (!suggestions.length) {
    error.value = '没有可回填的列映射建议（需存在“已定义未填充”且文档中能找到候选列）'
    return
  }
  try {
    const data = await post<{ applied: number; saved_to: string }>(
      `/api/v1/domains/${currentDomain.value}/calibrate/apply`,
      { suggestions }
    )
    error.value = ''
    calibrationSuggestions.value = []
    runPipeline()
    alert(`已回填 ${data.applied} 条列映射建议`)
  } catch (e) {
    error.value = String(e)
  }
}

function sparqlLooksNatural(query: string): boolean {
  const q = (query || '').trim()
  if (!q) return false
  return !/\b(prefix|select|ask|construct|describe|where|filter|optional|union|order\s+by|group\s+by|bind|values|limit|offset)\b/i.test(q)
}

async function runSparql() {
  error.value = ''
  sparqlAsk.value = null
  sparqlRows.value = []
  sparqlVars.value = []
  sparqlResult.value = ''
  sparqlHint.value = ''
  try {
    const data = await post<{ type: string; result?: boolean; rows?: Record<string, string>[]; vars?: string[] }>(
      '/api/v1/sparql',
      { query: sparqlQuery.value, reasoning: sparqlReasoning.value, filter_invalid: sparqlFilterInvalid.value, domain_id: currentDomain.value }
    )
    if (data.type === 'ask') {
      sparqlAsk.value = Boolean(data.result)
    } else if (Array.isArray(data.rows) && Array.isArray(data.vars)) {
      sparqlRows.value = data.rows
      sparqlVars.value = data.vars
    } else {
      sparqlResult.value = JSON.stringify(data, null, 2)
    }
  } catch (e) {
    error.value = String(e)
    sparqlHint.value = sparqlLooksNatural(sparqlQuery.value)
      ? '检测到自然语言输入：请到「本体语义浏览」面板的检索框做语义检索，或改用 SPARQL 语法。'
      : ''
  }
}

function applySparqlTemplate() {
  const t = SPARQL_TEMPLATES.find((x) => x.label === sparqlTemplate.value)
  if (t) sparqlQuery.value = t.query
}

function resetSparql() {
  sparqlQuery.value = DEFAULT_SPARQL
  sparqlTemplate.value = ''
  sparqlAsk.value = null
  sparqlRows.value = []
  sparqlVars.value = []
  sparqlResult.value = ''
}

async function runReason() {
  error.value = ''
  reasoning.value = true
  reasonResult.value = ''
  reasonData.value = null
  reasonQueryError.value = ''
  try {
    const data = await post<Record<string, unknown>>('/api/v1/reason', {
      domain_id: currentDomain.value,
      profile: reasonProfile.value,
      filter_invalid: reasonFilterInvalid.value,
      query: reasonQuery.value.trim() || undefined
    })
    reasonData.value = data
    reasonResult.value = JSON.stringify(data, null, 2)
    const qe = data.query_error
    if (typeof qe === 'string' && qe) {
      const prefix = sparqlLooksNatural(reasonQuery.value)
        ? '附带查询疑似自然语言，请改用「本体语义浏览」面板的检索框；'
        : '附带 SPARQL 查询执行失败：'
      reasonQueryError.value = prefix + qe
    }
  } catch (e) {
    error.value = String(e)
  } finally {
    reasoning.value = false
  }
}

async function loadIntermediate() {
  error.value = ''
  try {
    const res = await fetch(`${API}/api/v1/intermediate?domain_id=${encodeURIComponent(currentDomain.value)}`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    let data = await res.json()
    // 兼容旧后端把 JSON 双重编码为字符串的情况
    if (typeof data === 'string') {
      data = JSON.parse(data)
    }
    if (data && typeof data === 'object') {
      intermediate.value = data as Intermediate
    } else {
      throw new Error('本体数据格式异常')
    }
  } catch (e) {
    error.value = String(e)
  }
}

function localName(iri: string) {
  return iri.split('#').pop()?.split('/').pop() || iri
}

function owlToIntermediate(s: any): Intermediate {
  return {
    classes: s.classes.map((c: any) => ({ iri: c.iri, zh: c.label || localName(c.iri), phase: '', layer: '' })),
    attributes: s.data_properties.map((p: any) => ({
      code: p.iri,
      name: p.label || localName(p.iri),
      class_iri: p.domain,
      unit: '-',
      datatype: localName(p.range)
    })),
    relations: s.object_properties.map((p: any) => ({
      name: p.label || localName(p.iri),
      source: p.domain,
      target: p.range,
      relation_type: '对象属性',
      cardinality: '',
      meaning: ''
    })),
    rules: (s.rules || []).map((r: any) => ({
      rid: r.rid,
      name: r.name,
      rule_type: r.rule_type,
      logic: r.logic,
      output: r.output,
      target_class: r.target_class,
      inputs: r.inputs || []
    })),
    actions: (s.actions || []).map((a: any) => ({
      aid: a.aid,
      name: a.name,
      action_type: a.action_type,
      target_class: a.target_class,
      trigger_rule: a.trigger_rule,
      trigger_condition: a.trigger_condition,
      content: a.content
    })),
    object_properties: s.object_properties.map((p: any) => ({
      code: p.iri,
      label: p.label || localName(p.iri),
      domain: p.domain,
      range: p.range
    }))
  }
}

function pickOwlFile() {
  owlFileInput.value?.click()
}

function selectPanel(key: string) {
  active.value = key
  error.value = ''
}

async function onOwlFilePicked(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const form = new FormData()
  form.append('file', file)
  owlLoading.value = true
  try {
    const res = await fetch(`${API}/api/v1/owl/parse-upload`, { method: 'POST', body: form })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const summary = await res.json()
    owlFileSelected.value = file.name
    owlSummary.value = summary
    intermediate.value = owlToIntermediate(summary)
  } catch (e) {
    owlFileSelected.value = ''
    owlSummary.value = null
    intermediate.value = null
    error.value = String(e)
  } finally {
    owlLoading.value = false
    input.value = ''
  }
}

async function exportOwlExcel() {
  if (!owlSummary.value) {
    error.value = '请先选择 OWL 本体文件'
    return
  }
  try {
    const res = await fetch(`${API}/api/v1/export/excel-summary`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ summary: owlSummary.value })
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    const base = String(owlSummary.value.file || 'ontology').replace(/\.[^.]+$/, '') || 'ontology'
    a.download = `${base}.xlsx`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    error.value = String(e)
  }
}

type OntoTab = 'classes' | 'attributes' | 'relations' | 'rules' | 'actions'

const ONTO_TAB_LABELS: Record<OntoTab, string> = {
  classes: '类',
  attributes: '属性',
  relations: '关系',
  rules: '规则',
  actions: '动作'
}

const ONTO_EDITABLE_FIELDS: Record<OntoTab, string[]> = {
  classes: ['zh', 'phase', 'layer', 'definition'],
  attributes: ['name', 'unit', 'datatype', 'class_iri', 'definition'],
  relations: ['name', 'source', 'target', 'relation_type', 'cardinality', 'meaning'],
  rules: ['name', 'rule_type', 'logic', 'output', 'target_class'],
  actions: ['name', 'action_type', 'trigger_rule', 'trigger_condition', 'content']
}

const ONTO_NEW_FIELDS: Record<OntoTab, string[]> = {
  classes: ['iri', 'zh', 'phase', 'layer', 'definition'],
  attributes: ['code', 'name', 'unit', 'datatype', 'class_iri', 'definition'],
  relations: ['name', 'source', 'target', 'relation_type', 'cardinality', 'meaning'],
  rules: ['rid', 'name', 'rule_type', 'logic', 'output', 'target_class'],
  actions: ['aid', 'name', 'action_type', 'trigger_rule', 'trigger_condition', 'content']
}

const ONTO_KEY_FIELD: Record<OntoTab, string> = {
  classes: 'iri',
  attributes: 'code',
  relations: 'name',
  rules: 'rid',
  actions: 'aid'
}

const ONTO_FIELD_LABELS: Record<OntoTab, Record<string, string>> = {
  classes: { iri: 'IRI', zh: '名称', phase: '环节', layer: '层次', definition: '定义' },
  attributes: { code: '代码', name: '属性名', unit: '单位', datatype: '类型', class_iri: '所属类', definition: '定义' },
  relations: { name: '关系名', source: '源实体', target: '目标实体', relation_type: '关系类型', cardinality: '基数', meaning: '含义' },
  rules: { rid: '编号', name: '规则名', rule_type: '类型', logic: '判定逻辑', output: '输出', target_class: '对应评价类' },
  actions: { aid: '编号', name: '动作名', action_type: '类型', trigger_rule: '触发规则', trigger_condition: '触发条件', content: '动作内容' }
}

const ontoEdit = ref<{ kind: OntoTab; key: string; draft: Record<string, string> } | null>(null)
const ontoNew = ref(false)
const ontoNewDraft = ref<Record<string, string>>({})
const ontoEditError = ref('')

function ontoCurrentList(): any[] {
  const im = intermediate.value
  if (!im) return []
  const raw = (im as any)[ontoTab.value] ?? []
  const q = ontoSearch.value.trim().toLowerCase()
  if (!q) return raw
  return raw.filter((it: any) =>
    Object.values(it).some((v) => typeof v === 'string' && v.toLowerCase().includes(q))
  )
}

const ontoTotalPages = computed(() =>
  Math.max(1, Math.ceil(ontoCurrentList().length / ONTO_PAGE_SIZE))
)

function ontoPagedList(): any[] {
  const start = (ontoPage.value - 1) * ONTO_PAGE_SIZE
  return ontoCurrentList().slice(start, start + ONTO_PAGE_SIZE)
}

function setOntoTab(tab: OntoTab) {
  ontoTab.value = tab
  ontoPage.value = 1
  ontoSearch.value = ''
}

function ontoGoPage(page: number) {
  ontoPage.value = Math.min(Math.max(1, page), ontoTotalPages.value)
}

function entityKey(kind: OntoTab, entity: Record<string, unknown>): string {
  return String(entity[ONTO_KEY_FIELD[kind]] ?? '')
}

function startEntityEdit(kind: OntoTab, key: string) {
  const list = (intermediate.value as unknown as Record<string, Record<string, unknown>[]> | null)?.[kind] ?? []
  const entity = list.find((e) => entityKey(kind, e) === key)
  if (!entity) return
  ontoEdit.value = { kind, key, draft: { ...entity } as Record<string, string> }
  ontoEditError.value = ''
}

function startEntityNew(kind: OntoTab) {
  ontoNew.value = true
  ontoNewDraft.value = {}
  ontoEditError.value = ''
}

function pickFields(draft: Record<string, string>, kind: OntoTab): Record<string, string> {
  const out: Record<string, string> = {}
  for (const k of ONTO_EDITABLE_FIELDS[kind]) {
    if (draft[k] !== undefined) out[k] = draft[k]
  }
  return out
}

async function refreshOntology() {
  await runPipeline()
  await loadIntermediate()
}

async function saveEntityEdit() {
  const e = ontoEdit.value
  if (!e) return
  ontoEditError.value = ''
  try {
    await requestJson(
      `/api/v1/domains/${encodeURIComponent(currentDomain.value)}/entities/${e.kind}/${encodeURIComponent(e.key)}`,
      'PATCH',
      pickFields(e.draft, e.kind)
    )
    ontoEdit.value = null
    await refreshOntology()
  } catch (err) {
    ontoEditError.value = String(err)
  }
}

async function saveEntityNew(kind: OntoTab) {
  ontoEditError.value = ''
  try {
    await requestJson(
      `/api/v1/domains/${encodeURIComponent(currentDomain.value)}/entities/${kind}`,
      'POST',
      ontoNewDraft.value
    )
    ontoNew.value = false
    ontoNewDraft.value = {}
    await refreshOntology()
  } catch (err) {
    ontoEditError.value = String(err)
  }
}

async function removeEntity(kind: OntoTab, key: string) {
  if (!window.confirm(`确认删除「${ONTO_TAB_LABELS[kind]}」${key} 吗？`)) return
  ontoEditError.value = ''
  try {
    await requestJson(
      `/api/v1/domains/${encodeURIComponent(currentDomain.value)}/entities/${kind}/${encodeURIComponent(key)}`,
      'DELETE'
    )
    await refreshOntology()
  } catch (err) {
    ontoEditError.value = String(err)
  }
}

const searchQ = ref('')
const searchMode = ref<'vector' | 'concept' | 'nlq'>('vector')
const searchResults = ref<{ id: string; kind: string; label: string; score?: number }[]>([])
const searchMsg = ref('')
const searching = ref(false)
const nlqSparql = ref('')
const nlqResult = ref<{ type?: string; result?: boolean; vars?: string[]; rows?: Record<string, string>[] } | null>(null)
const nlqMsg = ref('')

async function runSearch() {
  if (!searchQ.value.trim()) return
  searching.value = true
  searchMsg.value = ''
  nlqSparql.value = ''
  nlqResult.value = null
  nlqMsg.value = ''
  searchResults.value = []
  try {
    if (searchMode.value === 'nlq') {
      const data = await post<{
        engine: string
        sparql?: string
        result?: { type?: string; result?: boolean; vars?: string[]; rows?: Record<string, string>[] }
        results?: { id: string; kind: string; label: string; score?: number }[]
        fallback_reason?: string
      }>('/api/v1/nlq', {
        q: searchQ.value.trim(),
        domain_id: currentDomain.value
      })
      if (data.sparql) nlqSparql.value = data.sparql
      if (data.result) nlqResult.value = data.result
      if (data.results) searchResults.value = data.results
      if (data.engine === 'llm' && data.sparql) searchMsg.value = '已生成 SPARQL 并执行'
      if (data.fallback_reason) nlqMsg.value = `已降级为语义检索（${data.fallback_reason}）`
    } else {
      const data = await post<{
        mode: string
        engine?: string
        fallback_reason?: string
        results: { id: string; kind: string; label: string; score?: number }[]
      }>('/api/v1/search', {
        q: searchQ.value.trim(),
        mode: searchMode.value,
        domain_id: currentDomain.value,
        top_k: 10
      })
      searchResults.value = data.results
      if (data.engine) {
        searchMsg.value = data.engine === 'llm' ? '检索引擎：向量（LLM Embedding）' : '检索引擎：本地近似检索'
      }
      if (data.fallback_reason) searchMsg.value += `（${data.fallback_reason}）`
    }
  } catch (e) {
    searchMsg.value = String(e)
    searchResults.value = []
  } finally {
    searching.value = false
  }
}

onMounted(async () => {
  await loadDomains()
  loadPackageSample()
  loadLlmConfig()
  loadCandidates()
})

async function loadPackageSample() {
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(currentDomain.value)}/package`)
    if (res.status === 404) {
      packageSample.value = '（该领域暂无领域包，可在上方生成或上传）'
      return
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = await res.json()
    packageSample.value = JSON.stringify(data, null, 2)
  } catch (e) {
    error.value = String(e)
  }
}

watch(currentDomain, () => {
  loadPackageSample()
  loadHealth()
  loadVersions()
})

async function loadDomains() {
  try {
    const res = await fetch(`${API}/api/v1/domains`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    domains.value = (await res.json()) as DomainMeta[]
    if (!currentDomain.value || !domains.value.some((d) => d.id === currentDomain.value)) {
      currentDomain.value = domains.value[0]?.id ?? ''
    }
    const first = domains.value.find((d) => !d.builtin)
    if (first && !domains.value.some((d) => d.id === calDomainId.value)) {
      calDomainId.value = first.id
    }
  } catch (e) {
    error.value = String(e)
  }
}

async function generatePackage() {
  const id = genDomainId.value.trim()
  if (!id) return
  generating.value = true
  genMsg.value = ''
  genResult.value = ''
  genSample.value = ''
  try {
    const data = await post<{ id: string; name: string; mode: string; saved_to: string; schema: Record<string, number> }>(
      '/api/v1/domains/generate',
      { domain_id: id, name: genDomainName.value.trim() || id }
    )
    genMsg.value = `已生成候选领域包「${data.name}」（${data.id}，${data.mode === 'llm' ? 'LLM 抽取' : '启发式草案'}），请在候选审核中人工确认。`
    genResult.value = JSON.stringify(data.schema, null, 2)
    await loadCandidates()
    active.value = 'candidates'
    candMsg.value = `已生成候选「${data.name}」，请勾选保留的类与属性后保存或驳回。`
    await openCandidate(data.id)
    genSample.value = JSON.stringify(activeCandidate.value, null, 2)
  } catch (e) {
    genMsg.value = `生成失败：${String(e)}`
  } finally {
    generating.value = false
  }
}

async function calibratePackage() {
  const id = calDomainId.value.trim() || currentDomain.value
  calibrating.value = true
  calOk.value = false
  calMsg.value = ''
  calDiag.value = null
  try {
    const fileTypes =
      calDocScope.value === 'all' ? undefined : calDocScope.value === 'table' ? ['docx', 'xlsx'] : [calDocScope.value]
    const data = await post<{ root_class: string; child_class: string; root_fields: number; segments: number; diagnostics: CalDiagnostics }>(
      `/api/v1/domains/${encodeURIComponent(id)}/calibrate`,
      { match_mode: calMatchMode.value, file_types: fileTypes, use_embedding: calUseEmbedding.value }
    )
    calOk.value = true
    calMsg.value = `✓ 抽取配置标定完成：根类 ${data.root_class}，子类 ${data.child_class}，根属性 ${data.root_fields} 个，子表 ${data.segments} 个`
    calDiag.value = data.diagnostics
  } catch (e) {
    calOk.value = false
    calMsg.value = `标定失败：${String(e)}`
  } finally {
    calibrating.value = false
  }
}

async function uploadGenDocs(e: Event) {
  const input = e.target as HTMLInputElement
  const files = input.files
  if (!files || files.length === 0) return
  const target = genDomainId.value.trim() || currentDomain.value
  genMsg.value = ''
  try {
    const form = new FormData()
    for (const f of Array.from(files)) form.append('files', f)
    const url = `${API}/api/v1/domains/${encodeURIComponent(target)}/documents`
    const res = await fetch(url, {
      method: 'POST',
      body: form
    })
    if (!res.ok) throw new Error(`HTTP ${res.status} ${res.statusText} @ ${url}`)
    const data = (await res.json()) as { count: number }
    if (genDomainId.value.trim()) {
      currentDomain.value = target
      await loadDomains()
    }
    await loadGenDocs()
    genMsg.value = `已上传 ${data.count} 份文档到领域「${target}」（当前共 ${genDocs.value.length} 份）`
  } catch (err) {
    genMsg.value = `上传失败：${String(err)}`
  } finally {
    input.value = ''
  }
}

async function loadGenDocs() {
  const target = genDomainId.value.trim() || currentDomain.value
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(target)}/documents`)
    if (!res.ok) return
    const data = (await res.json()) as { documents: (string | { name: string; size: number })[] }
    genDocs.value = (data.documents || []).map((d) => (typeof d === 'string' ? { name: d, size: 0 } : d))
  } catch {
    genDocs.value = []
  }
}

async function deleteGenDoc(d: { name: string; size: number }) {
  const target = genDomainId.value.trim() || currentDomain.value
  if (!window.confirm(`确认删除“${d.name}”？`)) return
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(target)}/documents/${encodeURIComponent(d.name)}`, {
      method: 'DELETE'
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    await loadGenDocs()
  } catch (e) {
    genMsg.value = `删除失败：${String(e)}`
  }
}

function startGenEdit(d: { name: string; size: number }) {
  genEditingName.value = d.name
  genEditDraft.value = d.name
}

function cancelGenEdit() {
  genEditingName.value = ''
  genEditDraft.value = ''
}

async function saveGenEdit() {
  const next = genEditDraft.value.trim()
  if (!next || next === genEditingName.value) {
    cancelGenEdit()
    return
  }
  const target = genDomainId.value.trim() || currentDomain.value
  try {
    const res = await fetch(
      `${API}/api/v1/domains/${encodeURIComponent(target)}/documents/${encodeURIComponent(genEditingName.value)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_name: next })
      }
    )
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    cancelGenEdit()
    await loadGenDocs()
  } catch (e) {
    genMsg.value = `重命名失败：${String(e)}`
  }
}

async function loadLlmConfig() {
  try {
    const res = await fetch(`${API}/api/v1/config/llm`)
    if (!res.ok) return
    const data = (await res.json()) as {
      has_key: boolean
      base_url: string
      model: string
      has_embedding_key: boolean
      embedding_base_url: string
      embedding_model: string
    }
    llmBase.value = data.base_url || ''
    llmModel.value = data.model || ''
    llmEmbedBase.value = data.embedding_base_url || ''
    llmEmbedModel.value = data.embedding_model || ''
    llmMsg.value =
      (data.has_key ? '已配置 LLM Key' : '未配置 LLM Key') +
      (data.has_embedding_key ? '；已配置 Embedding Key' : '；未单独配置 Embedding Key')
  } catch {
    /* ignore */
  }
}

async function saveLlmConfig() {
  llmMsg.value = ''
  try {
    const data = await post<{ has_key: boolean; has_embedding_key: boolean }>('/api/v1/config/llm', {
      api_key: llmKey.value.trim(),
      base_url: llmBase.value.trim(),
      model: llmModel.value.trim(),
      embedding_api_key: llmEmbedKey.value.trim(),
      embedding_base_url: llmEmbedBase.value.trim(),
      embedding_model: llmEmbedModel.value.trim()
    })
    llmMsg.value = data.has_key ? 'LLM 配置已保存' : '未保存（未填写 LLM Key）'
    llmKey.value = ''
    llmEmbedKey.value = ''
  } catch (e) {
    llmMsg.value = `保存失败：${String(e)}`
  }
}

watch(genDomainId, loadGenDocs)

async function uploadPackage(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  domainMsg.value = ''
  try {
    const pkg = JSON.parse(await file.text())
    const data = await post<{ id: string; name: string }>('/api/v1/domains', pkg)
    currentDomain.value = data.id
    await loadDomains()
  } catch (err) {
    domainMsg.value = `上传失败：${String(err)}`
  } finally {
    input.value = ''
  }
}

function startPackageEdit() {
  if (packageSample.value.startsWith('（该领域暂无')) {
    domainMsg.value = '该领域还没有领域包，无法编辑。'
    return
  }
  if (!packageSample.value) return
  pkgEditDraft.value = packageSample.value
  pkgEditing.value = true
  domainMsg.value = ''
}

function cancelPackageEdit() {
  pkgEditing.value = false
  pkgEditDraft.value = ''
}

async function savePackageEdit() {
  pkgSaving.value = true
  domainMsg.value = ''
  try {
    const pkg = JSON.parse(pkgEditDraft.value)
    const data = await put<{ domain_id: string; saved_to: string }>(
      `/api/v1/domains/${encodeURIComponent(currentDomain.value)}/package`,
      pkg
    )
    domainMsg.value = `✓ 已保存：${data.saved_to}`
    pkgEditing.value = false
    await loadPackageSample()
    await loadDomains()
  } catch (e) {
    domainMsg.value = `保存失败：${String(e)}`
  } finally {
    pkgSaving.value = false
  }
}

async function loadHealth() {
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(currentDomain.value)}/health`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = (await res.json()) as {
      score: number
      version: string
      changelog: { version: string; note: string; timestamp: string }[]
      dimensions: Record<string, number | boolean>
    }
    pkgHealth.value = data
    currentVersion.value = data.version
  } catch {
    pkgHealth.value = null
  }
}

async function loadVersions() {
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(currentDomain.value)}/versions`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    pkgVersions.value = (await res.json()) as { version: string; note: string; timestamp: string }[]
  } catch {
    pkgVersions.value = []
  }
}

async function publishVersion() {
  versionMsg.value = ''
  try {
    const data = await post<{ version: string }>(`/api/v1/domains/${encodeURIComponent(currentDomain.value)}/versions`, {
      version: newPkgVersion.value.trim(),
      note: newPkgNote.value.trim()
    })
    versionMsg.value = `✓ 已发布版本 ${data.version}`
    newPkgVersion.value = ''
    newPkgNote.value = ''
    await loadHealth()
    await loadVersions()
    await loadPackageSample()
  } catch (e) {
    versionMsg.value = `发布失败：${String(e)}`
  }
}

async function rollbackVersion(version: string) {
  if (!window.confirm(`确认回滚到版本 ${version}？当前领域包将被覆盖。`)) return
  versionMsg.value = ''
  try {
    await post(`/api/v1/domains/${encodeURIComponent(currentDomain.value)}/versions/${encodeURIComponent(version)}/rollback`, {})
    versionMsg.value = `✓ 已回滚到版本 ${version}`
    await loadHealth()
    await loadVersions()
    await loadPackageSample()
    await loadDomains()
  } catch (e) {
    versionMsg.value = `回滚失败：${String(e)}`
  }
}

async function switchVersion() {
  if (!pkgHealth.value || !currentVersion.value) return
  if (currentVersion.value === pkgHealth.value.version) return
  await rollbackVersion(currentVersion.value)
}

async function deleteDomain() {
  const id = currentDomain.value
  if (!id) return
  if (!window.confirm(`确认删除领域「${currentDomainLabel.value}（${id}）」？将删除领域包、版本历史、生成产物和已上传文档，且不可恢复。`)) return
  domainMsg.value = ''
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(id)}/package`, { method: 'DELETE' })
    if (!res.ok) {
      let detail = res.statusText
      try {
        const data = await res.json()
        if (data && typeof data.detail === 'string') detail = data.detail
      } catch {
        /* ignore */
      }
      throw new Error(`HTTP ${res.status} ${detail}`)
    }
    domainMsg.value = '✓ 已删除领域包'
    await loadDomains()
    currentDomain.value = domains.value[0]?.id ?? ''
  } catch (e) {
    domainMsg.value = `删除失败：${String(e)}`
  }
}

function formatSize(n: number): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '—'
  if (n >= 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`
  if (n >= 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${n} B`
}

function confidenceClass(c?: number): string {
  const v = Number(c ?? 1)
  if (v >= 0.8) return 'ok'
  if (v >= 0.5) return 'warn'
  return 'low'
}

function confPct(c?: number): string {
  return `${Math.round(Number(c ?? 1) * 100)}%`
}

async function loadCandidates() {
  candMsg.value = ''
  try {
    const res = await fetch(`${API}/api/v1/candidates`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    candidates.value = (await res.json()) as {
      id: string
      name: string
      description?: string
      classes: number
      attributes: number
    }[]
  } catch (e) {
    candMsg.value = `加载候选失败：${String(e)}`
  }
}

async function openCandidate(id: string) {
  candLoading.value = true
  candMsg.value = ''
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(id)}/candidates`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const data = (await res.json()) as CandidatePackage
    activeCandidate.value = data
    keepClasses.value = new Set(data.schema.classes.map((c) => c.iri))
    keepFields.value = new Set(data.schema.attributes.map((f) => f.code))
    keepObjectProps.value = new Set((data.schema.object_properties || []).map((op, i) => `${i}:${op.code}`))
    keepRelations.value = new Set((data.schema.relations || []).map((r) => r.name))
    keepRules.value = new Set((data.schema.rules || []).map((r) => r.rid))
    keepActions.value = new Set((data.schema.actions || []).map((a) => a.aid))
    candTab.value = 'classes'
  } catch (e) {
    candMsg.value = `打开候选失败：${String(e)}`
  } finally {
    candLoading.value = false
  }
}

function toggleClass(iri: string) {
  const next = new Set(keepClasses.value)
  if (next.has(iri)) next.delete(iri)
  else next.add(iri)
  keepClasses.value = next
}

function toggleField(code: string) {
  const next = new Set(keepFields.value)
  if (next.has(code)) next.delete(code)
  else next.add(code)
  keepFields.value = next
}

function toggleObjectProp(key: string) {
  const next = new Set(keepObjectProps.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  keepObjectProps.value = next
}

function updateBridgeLabel(index: number, event: Event) {
  const c = activeCandidate.value
  if (!c) return
  const op = c.schema.object_properties[index]
  if (!op) return
  op.label = (event.target as HTMLInputElement).value
}

function removeBridge(index: number) {
  const c = activeCandidate.value
  if (!c) return
  const op = c.schema.object_properties[index]
  if (!op) return
  const key = `${index}:${op.code}`
  const next = new Set(keepObjectProps.value)
  next.delete(key)
  keepObjectProps.value = next
}

function toggleRelation(name: string) {
  const next = new Set(keepRelations.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  keepRelations.value = next
}

function toggleRule(rid: string) {
  const next = new Set(keepRules.value)
  if (next.has(rid)) next.delete(rid)
  else next.add(rid)
  keepRules.value = next
}

function toggleAction(aid: string) {
  const next = new Set(keepActions.value)
  if (next.has(aid)) next.delete(aid)
  else next.add(aid)
  keepActions.value = next
}

async function approveCandidate() {
  const c = activeCandidate.value
  if (!c) return
  candSaving.value = true
  candMsg.value = ''
  try {
    const pkg = {
      ...c,
      schema: {
        ...c.schema,
        classes: c.schema.classes.filter((x) => keepClasses.value.has(x.iri)),
        attributes: c.schema.attributes.filter((x) => keepFields.value.has(x.code)),
        relations: (c.schema.relations || []).filter((r) => keepRelations.value.has(r.name)),
        rules: (c.schema.rules || []).filter((r) => keepRules.value.has(r.rid)),
        actions: (c.schema.actions || []).filter((a) => keepActions.value.has(a.aid)),
        object_properties: (c.schema.object_properties || []).filter((op, i) => keepObjectProps.value.has(`${i}:${op.code}`))
      }
    }
    const data = await post<{ domain_id: string; review_status: string; saved_to: string }>(
      `/api/v1/domains/${encodeURIComponent(c.id)}/candidates/approve`,
      { package: pkg }
    )
    candMsg.value = `✓ 已通过并保存为领域包：${data.saved_to}`
    activeCandidate.value = null
    await loadCandidates()
    await loadDomains()
    if (currentDomain.value === c.id) {
      await loadPackageSample()
    }
  } catch (e) {
    candMsg.value = `保存失败：${String(e)}`
  } finally {
    candSaving.value = false
  }
}

async function rejectCandidate() {
  const c = activeCandidate.value
  if (!c) return
  if (!window.confirm(`确认驳回并删除候选「${c.name}」？`)) return
  candSaving.value = true
  candMsg.value = ''
  try {
    const res = await fetch(`${API}/api/v1/domains/${encodeURIComponent(c.id)}/candidates`, {
      method: 'DELETE'
    })
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    candMsg.value = `已驳回候选「${c.name}」`
    activeCandidate.value = null
    await loadCandidates()
  } catch (e) {
    candMsg.value = `驳回失败：${String(e)}`
  } finally {
    candSaving.value = false
  }
}

watch(active, (v) => {
  // “本体语义浏览/图谱”已改为选择 OWL 文件后显示，不再自动加载领域包 schema。
})

watch(ontoSearch, () => {
  ontoPage.value = 1
})
</script>

<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        <svg class="brand-mark" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <path d="M12 3l8 4-8 4-8-4 8-4z" />
          <path d="M4 11l8 4 8-4" />
          <path d="M4 15l8 4 8-4" />
        </svg>
<h1 class="title">本体语义建模平台OntoPlot</h1>
      </div>
      <p class="tagline">领域业务文档 → 本体抽取 → OWL / SHACL / SPARQL</p>
    </header>

    <div class="body">
      <aside class="sidebar">
        <nav aria-label="功能菜单">
          <template v-for="item in menu" :key="item.key">
            <template v-if="item.children">
              <button
                class="menu-group"
                :aria-expanded="openGroups[item.key] ?? false"
                @click="toggleGroup(item.key)"
              >
                <svg class="chevron" :class="{ open: openGroups[item.key] }" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                  <path d="M9 6l6 6-6 6" />
                </svg>
                <span>{{ item.label }}</span>
              </button>
              <template v-if="openGroups[item.key]">
                <button
                  v-for="child in item.children"
                  :key="child.key"
                  class="menu-item sub"
                  :class="{ active: active === child.key }"
                  :aria-current="active === child.key ? 'page' : undefined"
                  @click="selectPanel(child.key)"
                >
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                    <path :d="child.d" />
                  </svg>
                  <span>{{ child.label }}</span>
                </button>
              </template>
            </template>
            <button
              v-else
              class="menu-item"
              :class="{ active: active === item.key }"
              :aria-current="active === item.key ? 'page' : undefined"
              @click="selectPanel(item.key)"
            >
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                <path :d="item.d" />
              </svg>
              <span>{{ item.label }}</span>
            </button>
          </template>
        </nav>
      </aside>

      <main class="workspace">
        <p v-if="error" class="error" role="alert">{{ error }}</p>

        <section v-else-if="active === 'pipeline'" class="panel" aria-labelledby="panel-pipeline">
          <h2 id="panel-pipeline">流水线</h2>
          <p class="domain-context">当前领域包：<strong>{{ currentDomainLabel }}</strong>（<code>{{ currentDomain }}</code>）</p>
          <p class="desc">加载当前领域包（本体 schema + 抽取规则），解析该领域文档并按规则抽取实例数据，生成完整 OWL。</p>
          <div class="actions">
            <label class="check"><input v-model="includeAbox" type="checkbox" /> 生成实例数据（ABox）</label>
            <label class="check"><input v-model="useLlmAbox" type="checkbox" /> 启用 LLM 实例抽取（正文补全）</label>
            <button class="btn primary" :disabled="running" @click="runPipeline">{{ running ? '处理中…' : '运行流水线' }}</button>
            <button class="btn" :disabled="running" @click="runValidate">执行校验</button>
          </div>
          <div v-if="stats">
            <h3>本体 schema</h3>
            <table class="stats">
              <tbody>
                <tr v-for="key in schemaStatKeys" :key="key">
                  <td>{{ statLabels[key] }}</td>
                  <td>{{ stats[key] }}</td>
                </tr>
              </tbody>
            </table>
            <h3>实例抽取结果</h3>
            <table class="stats">
              <tbody>
                <tr v-for="key in instanceStatKeys" :key="key">
                  <td>{{ statLabels[key] }}</td>
                  <td>
                    <template v-if="key === 'shacl_conforms'">
                      <span class="badge" :class="stats[key] ? 'ok' : 'warn'">{{ stats[key] ? '通过' : '未通过' }}</span>
                    </template>
                    <template v-else-if="key === 'populated_fields'">{{ stats[key] }} / {{ stats.total_fields }}</template>
                    <template v-else>{{ stats[key] }}</template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <template v-if="sourceDocs.length">
            <h3>本次处理的文档（来源：{{ docDir }}）</h3>
            <table class="stats source-docs">
              <thead><tr><th>文件名</th><th>状态</th></tr></thead>
              <tbody>
                <tr v-for="s in sourceDocs" :key="s.name">
                  <td>{{ s.name }}</td>
                  <td>
                    <span class="badge" :class="s.status === 'ok' || s.status === 'llm' ? 'ok' : 'warn'">
                      {{ sourceDocLabel(s) }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </template>
        </section>

        <section v-else-if="active === 'validate'" class="panel" aria-labelledby="panel-validate">
          <h2 id="panel-validate">校验报告</h2>
          <p class="domain-context">当前领域包：<strong>{{ currentDomainLabel }}</strong>（<code>{{ currentDomain }}</code>）</p>
          <p class="desc">对当前领域包生成的本体执行 SHACL 约束校验，并对同实体多版数据的冲突进行消歧。</p>
          <div class="actions">
            <button class="btn primary" :disabled="running" @click="runValidate">{{ running ? '校验中…' : '执行校验' }}</button>
          </div>
          <template v-if="validate">
            <div class="summary">
              <span class="badge" :class="validate.conforms ? 'ok' : 'warn'">
                SHACL：{{ validate.conforms ? '通过' : '未通过' }}
              </span>
              <span class="badge" :class="validate.conflicts.length ? 'warn' : 'ok'">冲突：{{ validate.conflicts.length }} 处</span>
            </div>
            <h3 v-if="validate.conflicts.length">冲突明细</h3>
            <ul v-if="validate.conflicts.length" class="conflicts">
              <li v-for="(c, i) in validate.conflicts" :key="i">
                {{ c.entity }} · {{ c.field }}：{{ c.values.join(' vs ') }}
              </li>
            </ul>
            <div class="summary">
              <span class="badge">属性溯源：{{ validate.provenance.fields.with_source }}/{{ validate.provenance.fields.total }} 有来源</span>
              <span class="badge">平均置信度：{{ (validate.provenance.fields.avg_confidence * 100).toFixed(0) }}%</span>
              <span class="badge" :class="validate.provenance.fields.pending ? 'warn' : 'ok'">待审核属性：{{ validate.provenance.fields.pending }}</span>
            </div>
            <h3 v-if="validate.value_range_violations.length">值域越界</h3>
            <table v-if="validate.value_range_violations.length" class="stats">
              <thead><tr><th>属性</th><th>值</th><th>允许范围</th><th>实体</th><th>记录</th></tr></thead>
              <tbody>
                <tr v-for="(v, i) in validate.value_range_violations" :key="i">
                  <td><code>{{ v.code }}</code></td>
                  <td>{{ v.value }}</td>
                  <td>{{ v.min ?? '−∞' }} ~ {{ v.max ?? '+∞' }}</td>
                  <td>{{ v.entity || '—' }}</td>
                  <td>{{ v.record ?? '—' }}</td>
                </tr>
              </tbody>
            </table>
            <h3 v-if="validate.violations.length">SHACL 违规明细</h3>
            <table v-if="validate.violations.length" class="stats">
              <thead><tr><th>级别</th><th>主体</th><th>属性</th><th>值</th><th>说明</th></tr></thead>
              <tbody>
                <tr v-for="(v, i) in validate.violations" :key="i">
                  <td><span class="badge" :class="v.severity === '违规' ? 'warn' : 'ok'">{{ v.severity || '—' }}</span></td>
                  <td><code>{{ localName(v.focus_node) || '—' }}</code></td>
                  <td><code>{{ localName(v.path) || '—' }}</code></td>
                  <td>{{ v.value || '—' }}</td>
                  <td>{{ v.constraint_label || v.message || '—' }}</td>
                </tr>
              </tbody>
            </table>
            <h3>已填充属性</h3>
            <table class="stats">
              <thead>
                <tr><th>属性</th><th>属性名</th><th>所属类</th><th>覆盖</th></tr>
              </thead>
              <tbody>
                <tr v-for="c in populatedCoverage" :key="c.code">
                  <td><code>{{ c.code }}</code></td>
                  <td>{{ c.name }}</td>
                  <td>{{ c.class }}</td>
                  <td>{{ c.populated }}/{{ c.total }}</td>
                </tr>
              </tbody>
            </table>
          </template>
          <p v-else class="hint">点击“执行校验”查看报告。</p>
        </section>

        <section v-else-if="active === 'evaluate'" class="panel" aria-labelledby="panel-evaluate">
          <h2 id="panel-evaluate">评估</h2>
          <p class="domain-context">当前领域包：<strong>{{ currentDomainLabel }}</strong>（<code>{{ currentDomain }}</code>）</p>
          <p class="desc">生成本体与金标的对齐评估：schema 完整性、属性覆盖率、文档产出与 SHACL 一致性。</p>
          <div class="actions">
            <button class="btn primary" :disabled="running" @click="runEvaluate">{{ running ? '评估中…' : '执行评估' }}</button>
            <button
              class="btn"
              :disabled="!calibrationSuggestions.some((s) => s.action === 'recalibrate_column' && s.candidates?.length)"
              @click="applyCalibration"
            >一键回填标定建议</button>
          </div>
          <template v-if="evaluation">
            <div class="summary">
              <span class="badge ok">综合对齐度 {{ (evaluation.overall * 100).toFixed(1) }}%</span>
              <span v-if="evaluation.schema_f1 !== undefined" class="badge">Schema F1 {{ (evaluation.schema_f1 * 100).toFixed(1) }}%</span>
              <span v-if="evaluation.coverage_f1 !== undefined" class="badge">属性覆盖 F1 {{ (evaluation.coverage_f1 * 100).toFixed(1) }}%</span>
              <span class="badge">属性覆盖率 {{ (evaluation.coverage_rate * 100).toFixed(1) }}%（{{ Object.keys(evaluation.populated_fields).length }}/{{ evaluation.total_fields }}）</span>
              <span class="badge" :class="evaluation.shacl_conforms ? 'ok' : 'warn'">SHACL {{ evaluation.shacl_conforms ? '通过' : '未通过' }}</span>
              <span class="badge" :class="evaluation.conflict_count ? 'warn' : 'ok'">冲突 {{ evaluation.conflict_count }} 处</span>
            </div>
            <p v-if="evaluation.formula" class="hint">{{ evaluation.formula }}</p>

            <h3>Schema 对齐（精确率 / 召回率 / F1）</h3>
            <table class="stats">
              <thead><tr><th>类别</th><th>期望</th><th>生成</th><th>精确率</th><th>召回率</th><th>F1</th></tr></thead>
              <tbody>
                <tr v-for="(m, k) in evaluation.schema" :key="k">
                  <td>{{ k }}</td>
                  <td>{{ m.expected }}</td>
                  <td>{{ m.found }}</td>
                  <td>{{ (m.precision * 100).toFixed(1) }}%</td>
                  <td>{{ (m.recall * 100).toFixed(1) }}%</td>
                  <td>{{ (m.f1 * 100).toFixed(1) }}%</td>
                </tr>
              </tbody>
            </table>

            <h3 v-if="evaluation.field_alignment">属性级对齐明细</h3>
            <table v-if="evaluation.field_alignment" class="stats">
              <thead><tr><th>属性</th><th>属性名</th><th>所属类</th><th>在本体中</th><th>已抽取填充</th></tr></thead>
              <tbody>
                <tr v-for="f in evaluation.field_alignment" :key="f.code">
                  <td><code>{{ f.code }}</code></td>
                  <td>{{ f.name }}</td>
                  <td>{{ f.class }}</td>
                  <td>{{ f.in_ontology ? '是' : '否' }}</td>
                  <td>{{ f.populated ? '是' : '否' }}</td>
                </tr>
              </tbody>
            </table>

            <h3 v-if="evaluation.uncovered_fields && evaluation.uncovered_fields.length">未覆盖属性与标定建议</h3>
            <table v-if="evaluation.uncovered_fields && evaluation.uncovered_fields.length" class="stats">
              <thead><tr><th>属性</th><th>属性名</th><th>所属类</th><th>状态</th><th>原因</th><th>标定建议</th></tr></thead>
              <tbody>
                <tr v-for="u in evaluation.uncovered_fields" :key="u.code">
                  <td><code>{{ u.code }}</code></td>
                  <td>{{ u.name }}</td>
                  <td>{{ u.class }}</td>
                  <td>{{ u.status === 'defined_unpopulated' ? '已定义未填充' : '本体未定义' }}</td>
                  <td>{{ u.reason }}</td>
                  <td>{{ u.suggestion }}</td>
                </tr>
              </tbody>
            </table>

            <h3>数据产出</h3>
            <table class="stats">
              <thead><tr><th>文档</th><th>根实体实例</th><th>子实体实例</th></tr></thead>
              <tbody>
                <tr>
                  <td>{{ evaluation.yield.documents }}</td>
                  <td>{{ evaluation.yield.root_entities }}</td>
                  <td>{{ evaluation.yield.child_entities }}</td>
                </tr>
              </tbody>
            </table>
            <div v-if="evaluation.yield.entities" class="summary">
              <span v-for="(count, key) in evaluation.yield.entities" :key="key" class="badge">{{ key }}：{{ count }}</span>
            </div>
            <h3 v-if="evalCompare">最近两次对比（较上一次）</h3>
            <table v-if="evalCompare" class="stats">
              <thead><tr><th>指标</th><th>上一次</th><th>本次</th><th>变化</th></tr></thead>
              <tbody>
                <tr>
                  <td>综合对齐度</td>
                  <td>{{ ((evalCompare.a.overall ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ ((evalCompare.b.overall ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ fmtDelta(evalCompare.deltas.overall) }}</td>
                </tr>
                <tr>
                  <td>Schema F1</td>
                  <td>{{ ((evalCompare.a.schema_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ ((evalCompare.b.schema_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ fmtDelta(evalCompare.deltas.schema_f1) }}</td>
                </tr>
                <tr>
                  <td>属性覆盖 F1</td>
                  <td>{{ ((evalCompare.a.coverage_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ ((evalCompare.b.coverage_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ fmtDelta(evalCompare.deltas.coverage_f1) }}</td>
                </tr>
              </tbody>
            </table>
            <h3 v-if="evalSnapshots.length">基线快照</h3>
            <table v-if="evalSnapshots.length" class="stats">
              <thead><tr><th>时间</th><th>版本</th><th>综合</th><th>Schema F1</th><th>覆盖 F1</th><th>SHACL</th></tr></thead>
              <tbody>
                <tr v-for="s in evalSnapshots" :key="s.id">
                  <td>{{ s.timestamp }}</td>
                  <td>{{ s.version || '—' }}</td>
                  <td>{{ ((s.overall ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ ((s.schema_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ ((s.coverage_f1 ?? 0) * 100).toFixed(1) }}%</td>
                  <td>{{ s.shacl_conforms ? '通过' : '未通过' }}</td>
                </tr>
              </tbody>
            </table>
          </template>
          <p v-else class="hint">点击“执行评估”查看结果。</p>
        </section>

        <section v-else-if="active === 'sparql'" class="panel" aria-labelledby="panel-sparql">
          <h2 id="panel-sparql">SPARQL 查询</h2>
          <p class="desc">对当前本体（{{ currentDomainLabel }}）执行 SPARQL 查询，可开启 RDFS 推理。</p>
          <div class="actions">
            <label class="hint" for="sparql-template">查询模板</label>
            <select id="sparql-template" v-model="sparqlTemplate" class="owl-select" aria-label="SPARQL 查询模板" @change="applySparqlTemplate">
              <option value="" disabled>选择模板…</option>
              <option v-for="t in SPARQL_TEMPLATES" :key="t.label" :value="t.label">{{ t.label }}</option>
            </select>
          </div>
          <textarea v-model="sparqlQuery" rows="7" aria-label="SPARQL 查询语句"></textarea>
          <div class="actions">
            <label class="check"><input v-model="sparqlReasoning" type="checkbox" /> 开启 RDFS 推理</label>
            <label class="check"><input v-model="sparqlFilterInvalid" type="checkbox" /> 过滤非法三元组</label>
            <button class="btn primary" @click="runSparql">执行查询</button>
            <button class="btn" :disabled="sparqlIsDefault" @click="resetSparql">恢复默认查询</button>
          </div>
          <p v-if="sparqlHint" class="hint">{{ sparqlHint }}</p>
          <p v-if="sparqlAsk !== null" class="ask-badge" :class="sparqlAsk ? 'ask-true' : 'ask-false'">
            {{ sparqlAsk ? '是（True）' : '否（False）' }}
          </p>
          <table v-else-if="sparqlRows.length" class="stats">
            <thead>
              <tr><th v-for="v in sparqlVars" :key="v">{{ v }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in sparqlRows" :key="i">
                <td v-for="v in sparqlVars" :key="v">{{ row[v] ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
          <pre v-else-if="sparqlResult" class="result">{{ sparqlResult }}</pre>
        </section>

        <section v-else-if="active === 'reason'" class="panel" aria-labelledby="panel-reason">
          <h2 id="panel-reason">推理</h2>
          <p class="desc">对当前本体（{{ currentDomainLabel }}）执行推理生成蕴含闭包；可附带 SPARQL 查询在推理后的图上执行。</p>
          <div class="actions">
            <label class="hint" for="reason-profile">推理机</label>
            <select id="reason-profile" v-model="reasonProfile" class="owl-select" aria-label="推理机">
              <option value="rdfs">RDFS（内置）</option>
              <option value="owl_rl">OWL-RL（内置）</option>
              <option value="hermit">HermiT（需 Java）</option>
              <option value="pellet">Pellet（需 Java）</option>
              <option value="elk">ELK（需 Java）</option>
            </select>
            <label class="check"><input v-model="reasonFilterInvalid" type="checkbox" /> 过滤非法三元组</label>
            <button class="btn primary" :disabled="reasoning" @click="runReason">{{ reasoning ? '推理中…' : '执行推理' }}</button>
          </div>
          <textarea v-model="reasonQuery" rows="4" placeholder="可选：在推理后的图上执行的 SPARQL 查询（留空则只返回推理统计）"></textarea>
          <p v-if="reasonQueryAsk !== null" class="ask-badge" :class="reasonQueryAsk ? 'ask-true' : 'ask-false'">
            附带查询结果：{{ reasonQueryAsk ? '是（True）' : '否（False）' }}
          </p>
          <table v-else-if="reasonQueryResult" class="stats">
            <thead>
              <tr><th v-for="v in reasonQueryResult.vars" :key="v">{{ v }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in reasonQueryResult.rows" :key="i">
                <td v-for="v in reasonQueryResult.vars" :key="v">{{ row[v] ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="reasonQueryError" class="error">{{ reasonQueryError }}</p>
          <pre v-if="reasonResult" class="result">{{ reasonResult }}</pre>
        </section>

        <section v-else-if="active === 'ontology'" class="panel" aria-labelledby="panel-ontology">
          <h2 id="panel-ontology">本体语义浏览</h2>
          <p class="desc">查看并编辑当前 OWL 本体文件的类、属性、关系、规则与动作；保存后会自动重新构建本体。</p>
          <div class="actions">
            <button class="btn small" @click="pickOwlFile">选择owl本体文件</button>
            <span v-if="owlFileSelected" class="hint">已加载：{{ owlFileSelected }}</span>
            <span v-else class="hint">←请先选择 OWL 本体文件</span>
          </div>
          <div class="actions search-row">
            <input
              v-model="searchQ"
              placeholder="输入概念关键词，如 井号 / 泵压"
              class="search-input"
              aria-label="语义检索关键词"
              @keyup.enter="runSearch"
            />
            <select v-model="searchMode" class="owl-select" aria-label="检索模式">
              <option value="vector">向量语义</option>
              <option value="concept">概念匹配</option>
              <option value="nlq">自然语言→SPARQL</option>
            </select>
            <button class="btn small primary" :disabled="searching" @click="runSearch">
              {{ searching ? '检索中…' : '检索' }}
            </button>
            <button class="btn small" :disabled="!owlSummary" @click="exportOwlExcel">导出Excel</button>
          </div>
          <p v-if="searchMsg" class="hint">{{ searchMsg }}</p>
          <p v-if="nlqMsg" class="hint">{{ nlqMsg }}</p>
          <pre v-if="nlqSparql" class="result">{{ nlqSparql }}</pre>
          <table v-if="nlqResult && nlqResult.vars && nlqResult.rows" class="stats">
            <thead><tr><th v-for="v in nlqResult.vars" :key="v">{{ v }}</th></tr></thead>
            <tbody>
              <tr v-for="(row, i) in nlqResult.rows" :key="i">
                <td v-for="v in nlqResult.vars" :key="v">{{ row[v] ?? '—' }}</td>
              </tr>
            </tbody>
          </table>
          <p v-if="nlqResult && nlqResult.type === 'ask'" class="ask-badge" :class="nlqResult.result ? 'ask-true' : 'ask-false'">
            {{ nlqResult.result ? '是（True）' : '否（False）' }}
          </p>
          <table v-if="searchResults.length" class="stats">
            <thead><tr><th>类型</th><th>标识</th><th>名称</th><th>相似度</th></tr></thead>
            <tbody>
              <tr v-for="r in searchResults" :key="r.kind + r.id">
                <td>{{ r.kind }}</td>
                <td><code>{{ r.id }}</code></td>
                <td>{{ r.label }}</td>
                <td>{{ r.score !== undefined ? r.score.toFixed(4) : '—' }}</td>
              </tr>
            </tbody>
          </table>
          <template v-if="owlFileSelected && intermediate">
            <div class="tabs" role="tablist" aria-label="本体内容分类">
              <button role="tab" :aria-selected="ontoTab === 'classes'" class="tab" :class="{ active: ontoTab === 'classes' }" @click="setOntoTab('classes')">类 {{ intermediate.classes.length }}</button>
              <button role="tab" :aria-selected="ontoTab === 'attributes'" class="tab" :class="{ active: ontoTab === 'attributes' }" @click="setOntoTab('attributes')">属性 {{ intermediate.attributes.length }}</button>
              <button role="tab" :aria-selected="ontoTab === 'relations'" class="tab" :class="{ active: ontoTab === 'relations' }" @click="setOntoTab('relations')">关系 {{ intermediate.relations.length }}</button>
              <button role="tab" :aria-selected="ontoTab === 'rules'" class="tab" :class="{ active: ontoTab === 'rules' }" @click="setOntoTab('rules')">规则 {{ intermediate.rules.length }}</button>
              <button role="tab" :aria-selected="ontoTab === 'actions'" class="tab" :class="{ active: ontoTab === 'actions' }" @click="setOntoTab('actions')">动作 {{ intermediate.actions.length }}</button>
              <button class="btn small tab-add" @click="startEntityNew(ontoTab)">新增{{ ONTO_TAB_LABELS[ontoTab] }}</button>
            </div>
            <div class="actions search-row">
              <input
                v-model="ontoSearch"
                placeholder="搜索当前列表（名称 / 编号 / IRI 等）"
                class="search-input"
                aria-label="搜索本体列表"
              />
              <span class="hint">共 {{ ontoCurrentList().length }} 条 · 第 {{ ontoPage }} / {{ ontoTotalPages }} 页</span>
              <button class="btn small" :disabled="ontoPage <= 1" @click="ontoGoPage(ontoPage - 1)">上一页</button>
              <button class="btn small" :disabled="ontoPage >= ontoTotalPages" @click="ontoGoPage(ontoPage + 1)">下一页</button>
            </div>

            <table v-if="ontoTab === 'classes'" class="stats">
              <thead><tr><th>IRI</th><th>名称</th><th>环节</th><th>层次</th><th>定义</th><th class="col-actions"></th></tr></thead>
              <tbody>
                <tr v-for="c in ontoPagedList()" :key="c.iri">
                  <td><code>{{ c.iri }}</code></td>
                  <td>{{ c.zh }}</td>
                  <td>{{ c.phase }}</td>
                  <td>{{ c.layer }}</td>
                  <td>{{ c.definition || '—' }}</td>
                  <td class="col-actions">
                    <button class="btn small" @click="startEntityEdit('classes', c.iri)">编辑</button>
                    <button class="btn small danger" @click="removeEntity('classes', c.iri)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="ontoTab === 'attributes'" class="stats">
              <thead><tr><th>代码</th><th>属性名</th><th>单位</th><th>类型</th><th>所属类</th><th>定义</th><th class="col-actions"></th></tr></thead>
              <tbody>
                <tr v-for="f in ontoPagedList()" :key="f.code">
                  <td><code>{{ f.code }}</code></td>
                  <td>{{ f.name }}</td>
                  <td>{{ f.unit || '—' }}</td>
                  <td>{{ f.datatype || '—' }}</td>
                  <td><code>{{ f.class_iri }}</code></td>
                  <td>{{ f.definition || '—' }}</td>
                  <td class="col-actions">
                    <button class="btn small" @click="startEntityEdit('attributes', f.code)">编辑</button>
                    <button class="btn small danger" @click="removeEntity('attributes', f.code)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="ontoTab === 'relations'" class="stats">
              <thead><tr><th>关系名</th><th>源实体</th><th>目标实体</th><th>关系类型</th><th>基数</th><th>含义</th><th class="col-actions"></th></tr></thead>
              <tbody>
                <tr v-for="r in ontoPagedList()" :key="r.name">
                  <td>{{ r.name }}</td>
                  <td>{{ r.source }}</td>
                  <td>{{ r.target }}</td>
                  <td>{{ r.relation_type }}</td>
                  <td>{{ r.cardinality }}</td>
                  <td>{{ r.meaning || '—' }}</td>
                  <td class="col-actions">
                    <button class="btn small" @click="startEntityEdit('relations', r.name)">编辑</button>
                    <button class="btn small danger" @click="removeEntity('relations', r.name)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="ontoTab === 'rules'" class="stats">
              <thead><tr><th>编号</th><th>规则名</th><th>类型</th><th>输出</th><th>对应评价类</th><th class="col-actions"></th></tr></thead>
              <tbody>
                <tr v-for="r in ontoPagedList()" :key="r.rid">
                  <td><code>{{ r.rid }}</code></td>
                  <td>{{ r.name }}</td>
                  <td>{{ r.rule_type }}</td>
                  <td>{{ r.output }}</td>
                  <td>{{ r.target_class || '—' }}</td>
                  <td class="col-actions">
                    <button class="btn small" @click="startEntityEdit('rules', r.rid)">编辑</button>
                    <button class="btn small danger" @click="removeEntity('rules', r.rid)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="ontoTab === 'actions'" class="stats">
              <thead><tr><th>编号</th><th>动作名</th><th>类型</th><th>触发规则</th><th>触发条件</th><th class="col-actions"></th></tr></thead>
              <tbody>
                <tr v-for="a in ontoPagedList()" :key="a.aid">
                  <td><code>{{ a.aid }}</code></td>
                  <td>{{ a.name }}</td>
                  <td>{{ a.action_type }}</td>
                  <td>{{ a.trigger_rule || '—' }}</td>
                  <td>{{ a.trigger_condition || '—' }}</td>
                  <td class="col-actions">
                    <button class="btn small" @click="startEntityEdit('actions', a.aid)">编辑</button>
                    <button class="btn small danger" @click="removeEntity('actions', a.aid)">删除</button>
                  </td>
                </tr>
              </tbody>
            </table>

            <div v-if="ontoEdit && ontoEdit.kind === ontoTab" class="edit-form">
              <h3>编辑{{ ONTO_TAB_LABELS[ontoTab] }} · {{ ontoEdit.key }}</h3>
              <div class="form-grid">
                <label v-for="f in ONTO_EDITABLE_FIELDS[ontoTab]" :key="f" class="form-field">
                  <span>{{ ONTO_FIELD_LABELS[ontoTab][f] || f }}</span>
                  <input v-model="ontoEdit.draft[f]" />
                </label>
              </div>
              <div class="actions">
                <button class="btn small primary" @click="saveEntityEdit">保存</button>
                <button class="btn small" @click="ontoEdit = null">取消</button>
              </div>
            </div>

            <div v-if="ontoNew" class="edit-form">
              <h3>新增{{ ONTO_TAB_LABELS[ontoTab] }}</h3>
              <div class="form-grid">
                <label v-for="f in ONTO_NEW_FIELDS[ontoTab]" :key="f" class="form-field">
                  <span>{{ ONTO_FIELD_LABELS[ontoTab][f] || f }}</span>
                  <input v-model="ontoNewDraft[f]" />
                </label>
              </div>
              <div class="actions">
                <button class="btn small primary" @click="saveEntityNew(ontoTab)">创建</button>
                <button class="btn small" @click="ontoNew = false">取消</button>
              </div>
            </div>

            <p v-if="ontoEditError" class="error">{{ ontoEditError }}</p>

          </template>
        </section>

        <section v-else-if="active === 'ontology_graph'" class="panel" aria-labelledby="panel-graph">
          <h2 id="panel-graph">本体模型图谱</h2>
          <p class="desc">本体模型的知识图谱：按颜色区分类、关系、属性、规则与动作，点击类节点可展开或收缩其下属内容。</p>
          <div class="actions">
            <button class="btn small" @click="pickOwlFile">选择owl本体文件</button>
            <span v-if="owlFileSelected" class="hint">已加载：{{ owlFileSelected }}</span>
            <span v-else class="hint">←请先选择 OWL 本体文件</span>
          </div>
          <OntologyGraph v-if="owlFileSelected && intermediate" :data="intermediate" :domain-id="currentDomain" @saved="refreshOntology" />
        </section>

        <section v-else-if="active === 'domains_new'" class="panel" aria-labelledby="panel-domains-new">
          <p class="desc desc-title">新建领域包（上传文档，LLM 自动抽取文档内容生成原始的候审领域包）</p>
          <div class="row">
            <input v-model="genDomainId" placeholder="领域ID（如 reservior）" aria-label="生成领域ID" />
            <input v-model="genDomainName" placeholder="领域名称（如 油藏工程）" aria-label="生成领域名称" />
            <label class="btn file upload">
              上传文档
              <input type="file" accept=".docx,.pdf,.xlsx,.md,.txt" multiple @change="uploadGenDocs" hidden />
            </label>
            <button class="btn primary" :disabled="generating" @click="generatePackage">{{ generating ? '生成中…' : '生成领域包' }}</button>
          </div>
          <p v-if="genMsg" class="hint">{{ genMsg }}</p>
          <table v-if="genDocs.length" class="stats source-docs">
            <thead><tr><th>已上传文档（{{ genDocs.length }}）</th><th>大小</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="d in genDocs" :key="d.name">
                <td>
                  <template v-if="genEditingName === d.name">
                    <input v-model="genEditDraft" class="edit-input" aria-label="新文件名" />
                  </template>
                  <template v-else>{{ d.name }}</template>
                </td>
                <td>{{ formatSize(d.size) }}</td>
                <td class="doc-actions">
                  <template v-if="genEditingName === d.name">
                    <button class="btn small" @click="saveGenEdit">保存</button>
                    <button class="btn small" @click="cancelGenEdit">取消</button>
                  </template>
                  <template v-else>
                    <button class="btn small" @click="startGenEdit(d)">编辑</button>
                    <button class="btn small danger" @click="deleteGenDoc(d)">删除</button>
                  </template>
                </td>
              </tr>
            </tbody>
          </table>
          <pre v-if="genResult" class="schema-sample">{{ genResult }}</pre>

          <template v-if="genResult">
            <h3>{{ (genDomainName.trim() || genDomainId.trim() || currentDomainLabel) }} 领域包 · 本体 schema 样例</h3>
            <pre v-if="genSample" class="schema-sample">{{ genSample }}</pre>
          </template>

        </section>

        <section v-else-if="active === 'domains_select'" class="panel" aria-labelledby="panel-domains-select">
          <div class="inline-row">
            <div class="inline-col">
              <h3>选择领域包</h3>
              <label class="btn file">
                选择领域包 JSON
                <input type="file" accept=".json,application/json" @change="uploadPackage" hidden />
              </label>
            </div>
            <div class="inline-col">
              <h3>当前领域</h3>
              <select v-model="currentDomain" class="domain-select" aria-label="选择领域包">
                <option v-for="d in domains" :key="d.id" :value="d.id">
                  {{ d.name }}（{{ d.id }}）{{ d.builtin ? '· 内置' : '' }}
                </option>
              </select>
            </div>
            <div class="inline-col">
              <h3>当前版本</h3>
              <select v-model="currentVersion" class="domain-select" aria-label="选择版本" @change="switchVersion">
                <option v-for="v in availableVersions" :key="v" :value="v">
                  {{ v }}{{ v === pkgHealth?.version ? ' · 当前' : '' }}
                </option>
              </select>
            </div>
          </div>
          <p v-if="domainMsg" class="error">{{ domainMsg }}</p>

          <table v-if="currentDomainMeta" class="stats">
            <thead><tr><th>ID</th><th>名称</th><th>类</th><th>属性</th><th>来源</th></tr></thead>
            <tbody>
              <tr>
                <td><code>{{ currentDomainMeta.id }}</code></td>
                <td>{{ currentDomainMeta.name }}</td>
                <td>{{ currentDomainMeta.classes }}</td>
                <td>{{ currentDomainMeta.attributes }}</td>
                <td>{{ currentDomainMeta.builtin ? '内置' : '已上传' }}</td>
              </tr>
            </tbody>
          </table>

          <h3>{{ currentDomainLabel }} 领域包 · 本体 schema</h3>
          <pre v-if="packageSample" class="schema-sample">{{ packageSample }}</pre>
          <p v-else class="hint">加载中…</p>
          <div class="actions">
            <button class="btn" @click="startPackageEdit">编辑领域包（JSON）</button>
            <a class="btn" :href="`${API}/api/v1/domains/${encodeURIComponent(currentDomain)}/package/export`" target="_blank">导出领域包 JSON</a>
            <button class="btn danger" @click="deleteDomain">删除领域包</button>
          </div>
          <template v-if="pkgEditing">
            <textarea v-model="pkgEditDraft" rows="16" aria-label="领域包 JSON 编辑"></textarea>
            <div class="actions">
              <button class="btn primary" :disabled="pkgSaving" @click="savePackageEdit">{{ pkgSaving ? '保存中…' : '保存修改' }}</button>
              <button class="btn" @click="cancelPackageEdit">取消</button>
            </div>
          </template>

          <h3>版本与健康度</h3>
          <template v-if="pkgHealth">
            <div class="summary">
              <span class="badge" :class="pkgHealth.score >= 80 ? 'ok' : pkgHealth.score >= 50 ? 'warn' : 'low'">健康度 {{ pkgHealth.score.toFixed(1) }}</span>
              <span class="badge">版本 {{ pkgHealth.version }}</span>
              <span class="badge" :class="pkgHealth.dimensions.pending_review ? 'warn' : 'ok'">待审核 {{ pkgHealth.dimensions.pending_review }}</span>
              <span class="badge" :class="pkgHealth.dimensions.calibrated ? 'ok' : 'warn'">{{ pkgHealth.dimensions.calibrated ? '已标定抽取配置' : '未标定抽取配置' }}</span>
            </div>
            <p class="hint">类定义 {{ pkgHealth.dimensions.class_definition }}% · 属性定义 {{ pkgHealth.dimensions.field_definition }}% · 来源覆盖 {{ pkgHealth.dimensions.source_coverage }}% · 值域覆盖 {{ pkgHealth.dimensions.value_range_coverage }}% · 孤立类 {{ pkgHealth.dimensions.orphan_ratio }}% · 未声明类属性 {{ pkgHealth.dimensions.dangling_fields }}</p>
          </template>
          <div class="row">
            <input v-model="newPkgVersion" placeholder="新版本号（如 1.1.0）" aria-label="新版本号" />
            <input v-model="newPkgNote" placeholder="版本说明" aria-label="版本说明" />
            <button class="btn" @click="publishVersion">发布新版本</button>
          </div>
          <p v-if="versionMsg" class="hint">{{ versionMsg }}</p>
          <table v-if="pkgVersions.length" class="stats">
            <thead><tr><th>版本</th><th>说明</th><th>时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="v in pkgVersions" :key="v.version">
                <td><code>{{ v.version }}</code></td>
                <td>{{ v.note || '—' }}</td>
                <td>{{ v.timestamp }}</td>
                <td><button class="btn small" @click="rollbackVersion(v.version)">回滚</button></td>
              </tr>
            </tbody>
          </table>
        </section>

        <section v-else-if="active === 'candidates'" class="panel" aria-labelledby="panel-candidates">
          <h2 id="panel-candidates">候选审核</h2>
          <p class="desc">LLM / 启发式生成的领域包先进入候选区，人工确认保留内容后才会成为正式领域包。</p>
          <div class="actions">
            <button class="btn" :disabled="candLoading" @click="loadCandidates">{{ candLoading ? '加载中…' : '刷新候选' }}</button>
          </div>
          <p v-if="candMsg" class="hint">{{ candMsg }}</p>

          <table v-if="candidates.length && !activeCandidate" class="stats">
            <thead><tr><th>领域</th><th>名称</th><th>类</th><th>属性</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="c in candidates" :key="c.id">
                <td><code>{{ c.id }}</code></td>
                <td>{{ c.name }}</td>
                <td>{{ c.classes }}</td>
                <td>{{ c.attributes }}</td>
                <td><button class="btn small" @click="openCandidate(c.id)">审核</button></td>
              </tr>
            </tbody>
          </table>
          <p v-else-if="!activeCandidate" class="hint">暂无待审核候选。</p>

          <template v-if="activeCandidate">
            <div class="section-head">
              <h3>{{ activeCandidate.name }}（{{ activeCandidate.id }}）</h3>
              <span class="badge warn">待审核</span>
            </div>
            <div class="tabs" role="tablist" aria-label="候选内容分类">
              <button role="tab" :aria-selected="candTab === 'classes'" class="tab" :class="{ active: candTab === 'classes' }" @click="candTab = 'classes'">类 {{ activeCandidate.schema.classes.length }}</button>
              <button role="tab" :aria-selected="candTab === 'attributes'" class="tab" :class="{ active: candTab === 'attributes' }" @click="candTab = 'attributes'">属性 {{ activeCandidate.schema.attributes.length }}</button>
              <button role="tab" :aria-selected="candTab === 'relations'" class="tab" :class="{ active: candTab === 'relations' }" @click="candTab = 'relations'">关系 {{ activeCandidate.schema.object_properties.length + activeCandidate.schema.relations.length }}</button>
              <button role="tab" :aria-selected="candTab === 'rules'" class="tab" :class="{ active: candTab === 'rules' }" @click="candTab = 'rules'">规则 {{ activeCandidate.schema.rules.length }}</button>
              <button role="tab" :aria-selected="candTab === 'actions'" class="tab" :class="{ active: candTab === 'actions' }" @click="candTab = 'actions'">动作 {{ activeCandidate.schema.actions.length }}</button>
            </div>

            <table v-if="candTab === 'classes'" class="stats">
              <thead><tr><th>保留</th><th>IRI</th><th>名称</th><th>定义</th><th>依据</th><th>置信度</th></tr></thead>
              <tbody>
                <tr v-for="c in activeCandidate.schema.classes" :key="c.iri">
                  <td><input type="checkbox" :checked="keepClasses.has(c.iri)" @change="toggleClass(c.iri)" :aria-label="`保留类 ${c.zh}`" /></td>
                  <td><code>{{ c.iri }}</code></td>
                  <td>{{ c.zh }}</td>
                  <td>{{ c.definition || c.reason || '—' }}</td>
                  <td>{{ c.source || '—' }}</td>
                  <td><span class="badge" :class="confidenceClass(c.confidence)">{{ confPct(c.confidence) }}</span></td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="candTab === 'attributes'" class="stats">
              <thead><tr><th>保留</th><th>代码</th><th>名称</th><th>类型</th><th>单位</th><th>值域</th><th>依据</th><th>置信度</th></tr></thead>
              <tbody>
                <tr v-for="f in activeCandidate.schema.attributes" :key="f.code">
                  <td><input type="checkbox" :checked="keepFields.has(f.code)" @change="toggleField(f.code)" :aria-label="`保留属性 ${f.name}`" /></td>
                  <td><code>{{ f.code }}</code></td>
                  <td>{{ f.name }}</td>
                  <td>{{ f.datatype || '—' }}</td>
                  <td>{{ f.unit || '—' }}</td>
                  <td>
                    <template v-if="f.value_min != null || f.value_max != null">{{ f.value_min ?? '—' }} ~ {{ f.value_max ?? '—' }}</template>
                    <template v-else>—</template>
                  </td>
                  <td>{{ f.source || '—' }}</td>
                  <td><span class="badge" :class="confidenceClass(f.confidence)">{{ confPct(f.confidence) }}</span></td>
                </tr>
              </tbody>
            </table>

            <template v-else-if="candTab === 'relations'">
              <h3>自动桥接（待人工复核）</h3>
              <p v-if="!autoBridgeRows.length" class="hint">无自动补全的关系。</p>
              <table v-else class="stats">
                <thead><tr><th>保留</th><th>名称（可改）</th><th>关系</th><th>定义域</th><th>值域</th><th>说明</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="row in autoBridgeRows" :key="row.index">
                    <td><input type="checkbox" :checked="keepObjectProps.has(`${row.index}:${row.op.code}`)" @change="toggleObjectProp(`${row.index}:${row.op.code}`)" :aria-label="`保留自动桥接 ${row.op.label}`" /></td>
                    <td><input class="edit-input" :value="row.op.label" @input="updateBridgeLabel(row.index, $event)" :aria-label="`自动桥接名称 ${row.op.label}`" /></td>
                    <td><code>{{ row.op.code }}</code></td>
                    <td><code>{{ row.op.domain }}</code></td>
                    <td><code>{{ row.op.range }}</code></td>
                    <td>{{ row.op.meaning || '—' }}</td>
                    <td><button class="btn small" @click="removeBridge(row.index)">移除</button></td>
                  </tr>
                </tbody>
              </table>
              <h3>类间关系</h3>
              <table class="stats">
                <thead><tr><th>保留</th><th>关系</th><th>名称</th><th>定义域</th><th>值域</th><th>含义</th></tr></thead>
                <tbody>
                  <tr v-for="row in normalObjectPropRows" :key="row.index">
                    <td><input type="checkbox" :checked="keepObjectProps.has(`${row.index}:${row.op.code}`)" @change="toggleObjectProp(`${row.index}:${row.op.code}`)" :aria-label="`保留关系 ${row.op.label}`" /></td>
                    <td><code>{{ row.op.code }}</code></td>
                    <td>{{ row.op.label }}</td>
                    <td><code>{{ row.op.domain }}</code></td>
                    <td><code>{{ row.op.range }}</code></td>
                    <td>{{ row.op.meaning || '—' }}</td>
                  </tr>
                </tbody>
              </table>
              <template v-if="activeCandidate.schema.relations.length">
                <h3>数据关联</h3>
                <table class="stats">
                  <thead><tr><th>保留</th><th>名称</th><th>源</th><th>目标</th><th>类型</th><th>基数</th></tr></thead>
                  <tbody>
                    <tr v-for="r in activeCandidate.schema.relations" :key="r.name">
                      <td><input type="checkbox" :checked="keepRelations.has(r.name)" @change="toggleRelation(r.name)" :aria-label="`保留关联 ${r.name}`" /></td>
                      <td>{{ r.name }}</td>
                      <td>{{ r.source }}</td>
                      <td>{{ r.target }}</td>
                      <td>{{ r.relation_type || '—' }}</td>
                      <td>{{ r.cardinality || '—' }}</td>
                    </tr>
                  </tbody>
                </table>
              </template>
            </template>

            <table v-else-if="candTab === 'rules'" class="stats">
              <thead><tr><th>保留</th><th>编号</th><th>规则名</th><th>类型</th><th>输出</th><th>目标类</th></tr></thead>
              <tbody>
                <tr v-for="r in activeCandidate.schema.rules" :key="r.rid">
                  <td><input type="checkbox" :checked="keepRules.has(r.rid)" @change="toggleRule(r.rid)" :aria-label="`保留规则 ${r.name}`" /></td>
                  <td><code>{{ r.rid }}</code></td>
                  <td>{{ r.name }}</td>
                  <td>{{ r.rule_type || '—' }}</td>
                  <td>{{ r.output || '—' }}</td>
                  <td><code>{{ r.target_class || '—' }}</code></td>
                </tr>
              </tbody>
            </table>

            <table v-else-if="candTab === 'actions'" class="stats">
              <thead><tr><th>保留</th><th>编号</th><th>动作名</th><th>类型</th><th>触发规则</th><th>目标类</th></tr></thead>
              <tbody>
                <tr v-for="a in activeCandidate.schema.actions" :key="a.aid">
                  <td><input type="checkbox" :checked="keepActions.has(a.aid)" @change="toggleAction(a.aid)" :aria-label="`保留动作 ${a.name}`" /></td>
                  <td><code>{{ a.aid }}</code></td>
                  <td>{{ a.name }}</td>
                  <td>{{ a.action_type || '—' }}</td>
                  <td>{{ a.trigger_rule || '—' }}</td>
                  <td><code>{{ a.target_class || '—' }}</code></td>
                </tr>
              </tbody>
            </table>

            <div class="actions">
              <button class="btn primary" :disabled="candSaving" @click="approveCandidate">{{ candSaving ? '保存中…' : '通过并保存为领域包' }}</button>
              <button class="btn danger" :disabled="candSaving" @click="rejectCandidate">驳回并删除候选</button>
              <button class="btn" @click="activeCandidate = null">返回列表</button>
            </div>
          </template>
        </section>

        <section v-else-if="active === 'calibrate'" class="panel" aria-labelledby="panel-calibrate">
          <h2 id="panel-calibrate">标定抽取配置</h2>
          <p class="desc">根据已审核通过的领域包 schema 与该领域的业务文档，自动识别表格与列，生成文档抽取规则（根类/子类、根属性、子表映射）。</p>
          <div class="row nowrap">
            <select v-model="calDomainId" aria-label="选择待标定的领域包">
              <option v-for="d in calibratableDomains" :key="d.id" :value="d.id">{{ d.name }}（{{ d.id }}）</option>
            </select>
            <select v-model="calMatchMode" aria-label="匹配强度">
              <option value="normal">匹配强度：常规</option>
              <option value="strict">匹配强度：严格</option>
              <option value="loose">匹配强度：宽松</option>
            </select>
            <select v-model="calDocScope" aria-label="文档类型">
              <option value="all">文档类型：全部</option>
              <option value="table">文档类型：仅表格</option>
              <option value="docx">文档类型：仅 Word</option>
              <option value="xlsx">文档类型：仅 Excel</option>
            </select>
            <span class="cal-run">
              <button class="btn accent" :disabled="calibrating || !calDomainId" @click="calibratePackage">{{ calibrating ? '标定中…' : '运行标定' }}</button>
              <label class="check cal-embed"><input v-model="calUseEmbedding" type="checkbox" />Embedding 匹配（慢）</label>
            </span>
          </div>
          <p v-if="calMsg" class="hint" :class="calOk ? 'cal-ok' : 'cal-err'">{{ calMsg }}</p>
          <div v-if="calDiag" class="cal-diag">
            <p class="hint">文档 {{ calDiag.documents }} 份，表格 {{ calDiag.tables }} 个；实体 {{ calDiag.entities }} 个，键值表 {{ calDiag.kv_tables }} 个；命中表格属性 {{ calDiag.matched_table_fields.length }} 个，文本命中属性 {{ calDiag.prose_fields.length }} 个。</p>
            <ul v-if="calDiag.warnings.length" class="hint">
              <li v-for="(w, i) in calDiag.warnings" :key="i">{{ w }}</li>
            </ul>
          </div>
          <p v-if="!calibratableDomains.length" class="hint">还没有可标定的领域包，请先在「候选审核」通过一个候选，或上传领域包。</p>
        </section>

        <section v-else-if="active === 'export'" class="panel" aria-labelledby="panel-export">
          <h2 id="panel-export">导出</h2>
          <p class="desc">下载生成的 OWL、Turtle、SHACL 校验形状与 SWRL 规则。</p>
          <div class="actions">
            <a class="btn primary" :href="`${API}/api/v1/export/owl?domain_id=${currentDomain}`" target="_blank">本体 OWL</a>
            <a class="btn" :href="`${API}/api/v1/export/turtle?domain_id=${currentDomain}`" target="_blank">本体 Turtle</a>
            <a class="btn" :href="`${API}/api/v1/export/shacl?domain_id=${currentDomain}`" target="_blank">SHACL 形状</a>
            <a class="btn" :href="`${API}/api/v1/export/swrl?domain_id=${currentDomain}`" target="_blank">SWRL 规则</a>
          </div>
          <p class="hint">产物目录：backend/output/&lt;领域ID&gt;/（&lt;领域ID&gt;_ontology.owl、&lt;领域ID&gt;_ontology.ttl、&lt;领域ID&gt;_shapes.ttl、&lt;领域ID&gt;_rules.ttl、&lt;领域ID&gt;_intermediate.json、&lt;领域ID&gt;_report.json）</p>
        </section>

        <section v-else-if="active === 'settings_llm'" class="panel" aria-labelledby="panel-settings-llm">
          <h2 id="panel-settings-llm">LLM 配置</h2>
          <p class="desc">配置用于自动生成领域包的大模型接口（OpenAI 兼容）。</p>
          <div class="row">
            <input v-model="llmKey" type="password" placeholder="LLM API Key（sk-...）" aria-label="LLM Key" />
          </div>
          <div class="row" style="margin-top: 8px">
            <input v-model="llmBase" placeholder="Base URL（默认 https://api.openai.com/v1）" aria-label="LLM Base URL" />
            <input v-model="llmModel" placeholder="模型（默认 gpt-4o-mini）" aria-label="LLM 模型" />
          </div>
          <h3>Embedding（向量语义检索）</h3>
          <div class="row">
            <input v-model="llmEmbedKey" type="password" placeholder="Embedding API Key（独立，必须单独填写）" aria-label="Embedding Key" />
          </div>
          <div class="row" style="margin-top: 8px">
            <input v-model="llmEmbedBase" placeholder="Embedding Base URL（独立填写）" aria-label="Embedding Base URL" />
            <input v-model="llmEmbedModel" placeholder="Embedding 模型（默认 text-embedding-3-small）" aria-label="Embedding 模型" />
          </div>
          <div class="row" style="margin-top: 8px">
            <button class="btn primary" @click="saveLlmConfig">保存配置</button>
          </div>
          <p v-if="llmMsg" class="hint">{{ llmMsg }}</p>
        </section>
      </main>
    </div>
  </div>
  <input ref="owlFileInput" type="file" accept=".owl,.ttl,.rdf,.xml" style="display: none" @change="onOwlFilePicked" />
</template>

<style>
:root {
  --color-primary: #1e40af;
  --color-primary-foreground: #ffffff;
  --color-accent: #d97706;
  --color-background: #f8fafc;
  --color-card: #ffffff;
  --color-foreground: #0f172a;
  --color-muted-foreground: #475569;
  --color-border: #e2e8f0;
  --color-destructive: #dc2626;
  --color-ok: #15803d;
}
* {
  box-sizing: border-box;
}
html,
body,
#app {
  height: 100%;
  margin: 0;
}
body {
  font-family: 'Fira Sans', -apple-system, 'Segoe UI', 'Microsoft YaHei', 'PingFang SC', sans-serif;
  color: var(--color-foreground);
  background: var(--color-background);
  font-size: 14px;
  line-height: 1.5;
}
button,
input,
select,
textarea {
  font: inherit;
}
button:focus-visible,
a:focus-visible,
input:focus-visible,
select:focus-visible,
textarea:focus-visible {
  outline: 3px solid var(--color-primary);
  outline-offset: 2px;
}
code {
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 12px;
}
</style>

<style scoped>
.app {
  display: flex;
  flex-direction: column;
  height: 100vh;
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 24px;
  height: 64px;
  background: var(--color-primary);
  color: var(--color-primary-foreground);
  flex-shrink: 0;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.brand-mark {
  width: 28px;
  height: 28px;
  color: #fff;
}
.title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  letter-spacing: 0.5px;
}
.tagline {
  margin: 0;
  font-size: 13px;
  color: rgba(255, 255, 255, 0.85);
}
.body {
  display: flex;
  flex: 1;
  min-height: 0;
}
.sidebar {
  width: 220px;
  flex-shrink: 0;
  background: var(--color-card);
  border-right: 1px solid var(--color-border);
  padding: 16px 12px;
  overflow-y: auto;
}
.menu-item {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--color-muted-foreground);
  cursor: pointer;
  text-align: left;
  transition: background 0.15s ease, color 0.15s ease;
}
.menu-item svg {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
}
.menu-group {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-height: 36px;
  padding: 8px 14px;
  border: 0;
  background: transparent;
  font-size: 14px;
  font-weight: 600;
  color: #94a3b8;
  letter-spacing: 0.5px;
  cursor: pointer;
  text-align: left;
}
.menu-group:hover {
  color: var(--color-muted-foreground);
}
.chevron {
  width: 14px;
  height: 14px;
  flex-shrink: 0;
  transition: transform 0.15s ease;
}
.chevron.open {
  transform: rotate(90deg);
}
.menu-item.sub {
  padding-left: 30px;
}
.menu-item:hover {
  background: var(--color-background);
}
.menu-item.active {
  background: var(--color-primary);
  color: var(--color-primary-foreground);
}
.workspace {
  flex: 1;
  min-width: 0;
  overflow: auto;
  padding: 24px 28px;
}
.panel h2 {
  margin: 0 0 4px;
  font-size: 20px;
}
.desc {
  margin: 0 0 16px;
  color: var(--color-muted-foreground);
}
.domain-context {
  margin: 0 0 14px;
  padding: 8px 12px;
  border: 1px solid var(--color-border);
  border-left: 4px solid var(--color-primary);
  border-radius: 6px;
  background: var(--color-card);
  color: var(--color-muted-foreground);
}
.domain-context strong {
  color: var(--color-foreground);
}
.desc-title {
  font-weight: 600;
  color: var(--color-foreground);
}
.hint {
  color: var(--color-muted-foreground);
}
.cal-ok {
  color: #15803d;
  font-weight: 600;
}
.cal-err {
  color: #dc2626;
}
.actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin: 12px 0 20px;
}
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 8px 18px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
  color: var(--color-foreground);
  cursor: pointer;
  text-decoration: none;
  transition: background 0.15s ease;
}
.btn:hover {
  background: var(--color-background);
}
.btn.primary {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: var(--color-primary-foreground);
}
.btn.primary:hover {
  background: #1e3a8a;
}
.btn.upload {
  background: #16a34a;
  border-color: #16a34a;
  color: #ffffff;
}
.btn.upload:hover {
  background: #15803d;
}
.btn.accent {
  background: #d97706;
  border-color: #d97706;
  color: #ffffff;
}
.btn.accent:hover {
  background: #b45309;
}
.btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.error {
  color: var(--color-destructive);
  padding: 12px 16px;
  border: 1px solid #fecaca;
  background: #fef2f2;
  border-radius: 8px;
}
.stats {
  width: 100%;
  border-collapse: collapse;
  background: var(--color-card);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  overflow: hidden;
}
.stats th,
.stats td {
  text-align: left;
  padding: 10px 14px;
  border-bottom: 1px solid var(--color-border);
}
.stats tr:last-child td {
  border-bottom: 0;
}
.stats th {
  background: var(--color-background);
  font-weight: 600;
}
.stats td:first-child {
  font-weight: 600;
  width: 160px;
}
.source-docs td {
  white-space: nowrap;
}
.source-docs td:first-child {
  width: auto;
}
.summary {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin: 8px 0 16px;
}
.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 4px 0 16px;
  border-bottom: 1px solid var(--color-border);
}
.tab-add {
  margin-left: auto;
  align-self: center;
  margin-bottom: 6px;
}
.tab {
  min-height: 44px;
  padding: 8px 16px;
  border: 0;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: var(--color-muted-foreground);
  cursor: pointer;
  font-weight: 500;
  transition: color 0.15s ease, border-color 0.15s ease;
}
.tab:hover {
  color: var(--color-foreground);
}
.tab.active {
  color: var(--color-primary);
  border-bottom-color: var(--color-primary);
}
.badge {
  display: inline-flex;
  align-items: center;
  min-height: 26px;
  padding: 2px 10px;
  border-radius: 999px;
  background: var(--color-background);
  border: 1px solid var(--color-border);
  color: var(--color-muted-foreground);
  font-size: 13px;
}
.badge.ok {
  background: #ecfdf5;
  border-color: #a7f3d0;
  color: var(--color-ok);
}
.badge.warn {
  background: #fffbeb;
  border-color: #fde68a;
  color: #92400e;
}
.badge.low {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
}
.panel h3 {
  margin: 20px 0 8px;
  font-size: 15px;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 16px 0 8px;
}
.section-head h3 {
  margin: 0;
}
.conflicts {
  margin: 0 0 16px;
  padding-left: 20px;
}
.conflicts li {
  margin: 4px 0;
}
textarea {
  width: 100%;
  max-width: 860px;
  padding: 10px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 13px;
  resize: vertical;
}
.row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  max-width: 860px;
}
.row.nowrap {
  flex-wrap: nowrap;
}
.row input {
  flex: 1;
  min-width: 200px;
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
}
.row select {
  min-height: 44px;
  padding: 8px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
}
.domain-select {
  min-height: 44px;
  min-width: 280px;
  padding: 8px 12px;
  margin: 4px 0 16px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
}
.owl-select {
  min-height: 44px;
  min-width: 260px;
  padding: 8px 12px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
}
.inline-row {
  display: flex;
  flex-wrap: wrap;
  gap: 32px;
  align-items: flex-start;
  margin: 12px 0 16px;
}
.inline-col {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.inline-col h3 {
  margin: 0;
}
.btn.file {
  cursor: pointer;
}
.btn.small {
  min-height: 32px;
  padding: 4px 12px;
  font-size: 13px;
}
.btn.danger {
  border-color: #fecaca;
  color: var(--color-destructive);
}
.btn.danger:hover {
  background: #fef2f2;
}
.col-actions {
  white-space: nowrap;
  text-align: right;
}
.col-actions .btn {
  margin-left: 6px;
}
.edit-form {
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
}
.edit-form h3 {
  margin: 0 0 12px;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.form-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--color-muted-foreground);
}
.form-field input {
  min-height: 34px;
  padding: 6px 8px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
}
.search-row {
  flex-wrap: wrap;
}
.search-input {
  min-height: 34px;
  min-width: 260px;
  padding: 6px 10px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
}
.edit-input {
  min-height: 36px;
  padding: 6px 10px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
}
.doc-actions {
  display: flex;
  gap: 8px;
  white-space: nowrap;
}
.check {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  cursor: pointer;
}
.cal-run {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}
.check.cal-embed {
  gap: 2px;
}
.check.cal-embed input {
  flex: 0 0 auto;
  width: 16px;
  min-width: 16px;
  min-height: 16px;
  padding: 0;
  margin: 0;
}
.result {
  max-width: 860px;
  max-height: 420px;
  overflow: auto;
  background: #0f172a;
  color: #e2e8f0;
  padding: 14px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.6;
}
.ask-badge {
  display: inline-block;
  margin: 8px 0 12px;
  padding: 8px 14px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 600;
}
.ask-true {
  color: #166534;
  background: #dcfce7;
  border: 1px solid #86efac;
}
.ask-false {
  color: #991b1b;
  background: #fee2e2;
  border: 1px solid #fca5a5;
}
.schema-sample {
  max-width: 860px;
  max-height: 460px;
  overflow: auto;
  background: #f8fafc;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre;
}
@media (max-width: 768px) {
  .topbar {
    flex-direction: column;
    align-items: flex-start;
    height: auto;
    padding: 12px 16px;
  }
  .body {
    flex-direction: column;
  }
  .sidebar {
    width: 100%;
    display: flex;
    flex-direction: row;
    overflow-x: auto;
    border-right: 0;
    border-bottom: 1px solid var(--color-border);
  }
  .menu-item {
    width: auto;
    white-space: nowrap;
  }
}
</style>
