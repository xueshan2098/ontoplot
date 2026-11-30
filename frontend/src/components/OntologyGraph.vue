<script setup lang="ts">
import cytoscape from 'cytoscape'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

type Core = cytoscape.Core
type ElementDefinition = cytoscape.ElementDefinition
type EventObject = cytoscape.EventObject

interface GraphClass {
  iri: string
  zh: string
  source_iris?: string[]
  definition?: string
  phase?: string
  layer?: string
}

interface GraphField {
  code: string
  name: string
  class_iri: string
  datatype?: string
}

interface GraphRelation {
  name: string
  source: string
  target: string
}

interface GraphRule {
  rid: string
  name: string
  output?: string
  target_class?: string
  inputs?: string[]
}

interface GraphAction {
  aid: string
  name: string
  action_type?: string
  target_class?: string
  trigger_rule?: string
}

interface GraphObjectProperty {
  code: string
  label: string
  domain: string
  range: string
}

interface Props {
  domainId: string
  readonly?: boolean
  data: {
    classes: GraphClass[]
    attributes: GraphField[]
    relations?: GraphRelation[]
    rules: GraphRule[]
    actions?: GraphAction[]
    object_properties?: GraphObjectProperty[]
  }
}

const props = defineProps<Props>()
const emit = defineEmits<{ saved: [] }>()
const API = 'http://127.0.0.1:8000'

const COLORS = {
  class: { stroke: '#1e40af', fill: '#dbeafe' },
  rule: { stroke: '#b45309', fill: '#fef3c7' },
  action: { stroke: '#7c3aed', fill: '#ede9fe' },
  relation: '#dc2626'
} as const

const container = ref<HTMLDivElement | null>(null)
const fieldPopup = ref<{ x: number; y: number; iri: string } | null>(null)
const detail = ref<{ iri: string; zh: string; definition: string } | null>(null)
const detailDraft = ref<{ zh: string; definition: string }>({ zh: '', definition: '' })
const detailSaving = ref(false)
const detailError = ref('')
let cy: Core | null = null

function classId(iri: string) {
  return 'c:' + iri
}
function ruleId(rid: string) {
  return 'r:' + rid
}
function actionId(aid: string) {
  return 'a:' + aid
}

function iriLocal(iri: string): string {
  const hash = iri.lastIndexOf('#')
  if (hash >= 0) return iri.slice(hash + 1)
  const slash = iri.lastIndexOf('/')
  if (slash >= 0) return iri.slice(slash + 1)
  const colon = iri.lastIndexOf(':')
  if (colon >= 0) return iri.slice(colon + 1)
  return iri
}

function matchClass(text: string, idx: Map<string, GraphClass>): string | null {
  for (const c of idx.values()) {
    if (c.zh && text.includes(c.zh)) return c.iri
  }
  return null
}

function fieldsOf(iri: string) {
  return props.data.attributes.filter((f) => f.class_iri === iri)
}

function classLabel(iri: string) {
  return props.data.classes.find((c) => c.iri === iri)?.zh || iri
}

function baseElements(): ElementDefinition[] {
  const els: ElementDefinition[] = []
  const idx = new Map(props.data.classes.map((c) => [c.iri, c]))
  const byLocal = new Map(props.data.classes.map((c) => [iriLocal(c.iri), c]))

  function resolve(ref: string): GraphClass | null {
    const s = (ref || '').trim()
    if (!s) return null
    return idx.get(s) || byLocal.get(iriLocal(s)) || null
  }

  for (const c of props.data.classes) {
    els.push({ data: { id: classId(c.iri), label: c.zh, iri: c.iri, kind: 'class' } })
  }

  const relationPairs = new Set<string>()
  let edgeIndex = 0

  const ops = props.data.object_properties || []
  for (const op of ops) {
    const d = resolve(op.domain)
    const r = resolve(op.range)
    if (!d || !r) continue
    const pairKey = [d.iri, r.iri].sort().join('->')
    if (relationPairs.has(pairKey)) continue
    relationPairs.add(pairKey)
    els.push({
      data: { id: 'op:' + edgeIndex + ':' + op.code, source: classId(d.iri), target: classId(r.iri), label: op.label, kind: 'relation' }
    })
    edgeIndex += 1
  }
  if (!relationPairs.size) {
    for (const r of props.data.relations || []) {
      const src = matchClass(r.source, idx)
      const tgt = matchClass(r.target, idx)
      if (!src || !tgt || src === tgt) continue
      const pairKey = [src, tgt].sort().join('->')
      if (relationPairs.has(pairKey)) continue
      relationPairs.add(pairKey)
      els.push({ data: { id: 'rel:' + edgeIndex + ':' + r.name, source: classId(src), target: classId(tgt), label: r.name, kind: 'relation' } })
      edgeIndex += 1
    }
  }

  const ruleByRid = new Map<string, GraphRule>()
  let ruleIndex = 0
  for (const r of props.data.rules) {
    ruleByRid.set(r.rid, r)
    const tc = resolve(r.target_class || '')
    if (!tc) continue
    const rn = ruleId(r.rid)
    els.push({ data: { id: rn, label: r.name, kind: 'rule' } })
    els.push({ data: { id: 'rule-link:' + ruleIndex, source: rn, target: classId(tc.iri), kind: 'rule-link' } })
    let inputIndex = 0
    for (const input of r.inputs || []) {
      const ic = resolve(input)
      if (!ic || ic.iri === tc.iri) continue
      els.push({ data: { id: 'rule-input:' + ruleIndex + ':' + inputIndex, source: classId(ic.iri), target: rn, kind: 'rule-input' } })
      inputIndex += 1
    }
    ruleIndex += 1
  }

  let actionIndex = 0
  for (const a of props.data.actions || []) {
    const tc = resolve(a.target_class || '')
    if (!tc) continue
    const an = actionId(a.aid)
    els.push({ data: { id: an, label: a.name, kind: 'action' } })
    els.push({ data: { id: 'action-link:' + actionIndex, source: an, target: classId(tc.iri), kind: 'action-link' } })
    if (a.trigger_rule && ruleByRid.has(a.trigger_rule)) {
      els.push({ data: { id: 'action-trigger:' + actionIndex, source: an, target: ruleId(a.trigger_rule), kind: 'action-trigger' } })
    }
    actionIndex += 1
  }

  let depIndex = 0
  for (const c of props.data.classes) {
    for (const srcRef of c.source_iris || []) {
      const src = resolve(srcRef)
      if (!src || src.iri === c.iri) continue
      const pairKey = [src.iri, c.iri].sort().join('->')
      if (relationPairs.has(pairKey)) continue
      els.push({ data: { id: 'dep:' + depIndex, source: classId(src.iri), target: classId(c.iri), label: '依赖', kind: 'dependency' } })
      depIndex += 1
    }
  }

  return els
}

function runLayout() {
  if (!cy) return
  cy.layout({
    name: 'cose',
    animate: true,
    animationDuration: 350,
    fit: true,
    padding: 40,
    nodeRepulsion: () => 6000,
    idealEdgeLength: () => 110,
    edgeElasticity: () => 80,
    gravity: 1.8
  }).run()
}

function rebuild() {
  if (!cy) return
  fieldPopup.value = null
  cy.elements().remove()
  cy.add(baseElements())
  runLayout()
}

function showFieldPopup(evt: EventObject) {
  const node = evt.target
  const iri = node.data('iri') as string | undefined
  if (!iri) return
  const pos = evt.renderedPosition || node.renderedPosition()
  fieldPopup.value = { x: pos.x + 14, y: pos.y + 14, iri }
}

function hideFieldPopup() {
  fieldPopup.value = null
}

function openDetail(evt: EventObject) {
  if (props.readonly) return
  const node = evt.target
  const iri = node.data('iri') as string | undefined
  if (!iri) return
  const cls = props.data.classes.find((c) => c.iri === iri)
  if (!cls) return
  detail.value = { iri, zh: cls.zh, definition: cls.definition || '' }
  detailDraft.value = { zh: cls.zh, definition: cls.definition || '' }
  detailError.value = ''
}

function closeDetail() {
  detail.value = null
}

async function saveDetail() {
  if (!detail.value || !props.domainId) return
  detailSaving.value = true
  detailError.value = ''
  try {
    const res = await fetch(
      `${API}/api/v1/domains/${encodeURIComponent(props.domainId)}/entities/classes/${encodeURIComponent(detail.value.iri)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(detailDraft.value)
      }
    )
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      throw new Error(data.detail || res.statusText)
    }
    detail.value = null
    emit('saved')
  } catch (e) {
    detailError.value = String(e)
  } finally {
    detailSaving.value = false
  }
}

onMounted(() => {
  if (!container.value) return
  container.value.addEventListener('contextmenu', (e) => e.preventDefault())
  cy = cytoscape({
    container: container.value,
    elements: baseElements(),
    style: [
      {
        selector: 'node',
        style: {
          label: 'data(label)',
          'text-valign': 'center',
          'text-halign': 'center',
          'font-size': 11,
          color: '#0f172a',
          'text-wrap': 'wrap',
          'text-max-width': '70px'
        }
      },
      {
        selector: 'node[kind = "class"]',
        style: {
          'background-color': '#dbeafe',
          'border-color': '#1e40af',
          'border-width': 2,
          width: 74,
          height: 74,
          shape: 'ellipse'
        }
      },
      {
        selector: 'node[kind = "rule"]',
        style: {
          'background-color': '#fef3c7',
          'border-color': '#b45309',
          'border-width': 1.5,
          shape: 'round-rectangle',
          width: 96,
          height: 30
        }
      },
      {
        selector: 'node[kind = "action"]',
        style: {
          'background-color': '#ede9fe',
          'border-color': '#7c3aed',
          'border-width': 1.5,
          shape: 'round-rectangle',
          width: 96,
          height: 30
        }
      },
      {
        selector: 'edge[kind = "relation"]',
        style: {
          width: '2px',
          'line-color': '#dc2626',
          'target-arrow-color': '#dc2626',
          'target-arrow-shape': 'triangle',
          'curve-style': 'bezier',
          label: 'data(label)',
          'font-size': 10,
          color: '#dc2626',
          'text-background-color': '#ffffff',
          'text-background-opacity': 0.8
        }
      },
      {
        selector: 'edge[kind = "rule-link"]',
        style: {
          width: '1.5px',
          'line-color': '#b45309',
          'target-arrow-color': '#b45309',
          'target-arrow-shape': 'triangle',
          'curve-style': 'bezier'
        }
      },
      {
        selector: 'edge[kind = "rule-input"]',
        style: {
          width: '1px',
          'line-color': '#b45309',
          'curve-style': 'bezier',
          'line-style': 'dashed'
        }
      },
      {
        selector: 'edge[kind = "action-link"]',
        style: {
          width: '1.5px',
          'line-color': '#7c3aed',
          'target-arrow-color': '#7c3aed',
          'target-arrow-shape': 'triangle',
          'curve-style': 'bezier'
        }
      },
      {
        selector: 'edge[kind = "action-trigger"]',
        style: {
          width: '1px',
          'line-color': '#7c3aed',
          'curve-style': 'bezier',
          'line-style': 'dashed',
          label: '触发',
          'font-size': 9,
          color: '#7c3aed'
        }
      },
      {
        selector: 'edge[kind = "dependency"]',
        style: {
          width: '1.5px',
          'line-color': '#64748b',
          'target-arrow-color': '#64748b',
          'target-arrow-shape': 'triangle',
          'curve-style': 'bezier',
          'line-style': 'dashed',
          label: 'data(label)',
          'font-size': 9,
          color: '#64748b',
          'text-background-color': '#ffffff',
          'text-background-opacity': 0.8
        }
      }
    ],
    wheelSensitivity: 0.2,
    minZoom: 0.15,
    maxZoom: 3
  })

  cy.on('cxttap', 'node[kind = "class"]', showFieldPopup)
  cy.on('tap', 'node[kind = "class"]', openDetail)
  cy.on('tap', (evt) => {
    if (evt.target === cy) {
      hideFieldPopup()
      closeDetail()
    }
  })
  cy.on('cxttap', (evt) => {
    if (evt.target === cy) hideFieldPopup()
  })
  runLayout()
})

watch(() => props.data, rebuild)

onBeforeUnmount(() => {
  cy?.destroy()
  cy = null
})
</script>

<template>
  <div class="graph-wrap">
    <div class="legend">
      <span class="legend-item"><i class="dot class"></i>类</span>
      <span class="legend-item"><i class="line relation"></i>关系</span>
      <span class="legend-item"><i class="dot rule"></i>规则</span>
      <span class="legend-item"><i class="dot action"></i>动作</span>
      <span class="legend-item"><i class="line dep"></i>依赖</span>
      <span class="legend-hint">右键类节点查看属性，点击空白处关闭，拖拽调整布局</span>
    </div>
    <div ref="container" class="cy-container">
      <div
        v-if="fieldPopup"
        class="field-popup"
        :style="{ left: fieldPopup.x + 'px', top: fieldPopup.y + 'px' }"
        @mouseup.stop
      >
        <div class="field-popup-head">
          <strong>{{ classLabel(fieldPopup.iri) }} · 属性</strong>
          <button class="field-popup-close" @click="hideFieldPopup" aria-label="关闭">×</button>
        </div>
        <table v-if="fieldsOf(fieldPopup.iri).length" class="field-popup-table">
          <tbody>
            <tr v-for="f in fieldsOf(fieldPopup.iri)" :key="f.code">
              <td><code>{{ f.code }}</code></td>
              <td>{{ f.name }}</td>
              <td>{{ f.datatype || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <p v-else class="hint">该类别无属性</p>
      </div>
      <div
        v-if="detail"
        class="detail-panel"
        @mousedown.stop
        @mouseup.stop
      >
        <div class="field-popup-head">
          <strong>{{ detail.zh }} · 编辑</strong>
          <button class="field-popup-close" @click="closeDetail" aria-label="关闭">×</button>
        </div>
        <p class="detail-iri"><code>{{ detail.iri }}</code></p>
        <label class="detail-field">
          <span>中文名</span>
          <input v-model="detailDraft.zh" />
        </label>
        <label class="detail-field">
          <span>定义</span>
          <textarea v-model="detailDraft.definition" rows="3"></textarea>
        </label>
        <div class="detail-actions">
          <button class="detail-save" :disabled="detailSaving" @click="saveDetail">保存</button>
          <button class="detail-cancel" @click="closeDetail">取消</button>
        </div>
        <p v-if="detailError" class="detail-error">{{ detailError }}</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.graph-wrap {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: var(--color-card);
  padding: 14px;
}
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  margin-bottom: 12px;
  color: var(--color-muted-foreground);
  font-size: 13px;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.dot {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  display: inline-block;
  border: 2px solid;
}
.dot.class {
  background: #dbeafe;
  border-color: #1e40af;
}
.dot.rule {
  background: #fef3c7;
  border-color: #b45309;
}
.dot.action {
  background: #ede9fe;
  border-color: #7c3aed;
}
.line.relation {
  width: 20px;
  height: 0;
  border-top: 3px solid #dc2626;
  display: inline-block;
}
.line.dep {
  width: 20px;
  height: 0;
  border-top: 3px dashed #64748b;
  display: inline-block;
}
.legend-hint {
  margin-left: auto;
  color: var(--color-muted-foreground);
}
.cy-container {
  position: relative;
  width: 100%;
  height: 640px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #ffffff;
}
.field-popup {
  position: absolute;
  z-index: 10;
  min-width: 220px;
  max-width: 340px;
  max-height: 320px;
  overflow: auto;
  background: var(--color-card);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18);
  padding: 8px 10px;
}
.field-popup-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 6px;
}
.field-popup-close {
  border: 0;
  background: transparent;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  color: var(--color-muted-foreground);
}
.field-popup-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.field-popup-table td {
  padding: 4px 6px;
  border-bottom: 1px solid var(--color-border);
}
.field-popup-table tr:last-child td {
  border-bottom: 0;
}
.detail-panel {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 11;
  width: 280px;
  max-height: calc(100% - 32px);
  overflow: auto;
  background: var(--color-card);
  border: 1px solid var(--color-border);
  border-radius: 8px;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18);
  padding: 10px 12px;
}
.detail-iri {
  margin: 4px 0 10px;
  font-size: 12px;
  color: var(--color-muted-foreground);
  overflow-wrap: anywhere;
}
.detail-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--color-muted-foreground);
}
.detail-field input,
.detail-field textarea {
  min-height: 32px;
  padding: 6px 8px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  font: inherit;
  font-size: 13px;
}
.detail-actions {
  display: flex;
  gap: 8px;
  margin-top: 4px;
}
.detail-save,
.detail-cancel {
  min-height: 30px;
  padding: 4px 12px;
  border: 1px solid var(--color-border);
  border-radius: 6px;
  cursor: pointer;
  background: var(--color-card);
}
.detail-save {
  border-color: #1e40af;
  color: #1e40af;
}
.detail-error {
  margin-top: 8px;
  font-size: 12px;
  color: var(--color-destructive);
}
</style>
