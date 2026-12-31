<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'

const props = defineProps({ preconsultId: { type: String, required: true } })
const emit = defineEmits(['back', 'archived'])

const loading = ref(true)
const submitting = ref(false)
const saving = ref(false)
const detail = ref(null)
const emr = ref(null)
const rxItems = ref([])
const rxWarnings = ref([])
const rxDirection = ref('')
const herbOptions = ref([])
const addHerb = ref('')

// 圆球弹窗（患者手机端预问诊结果）
const quoteVisible = ref(false)
const quoteIdx = ref(0)
const pick = reactive({ diagnosis: true })
const symptomPick = ref([]) // 已勾选要引用的标准症状
const herbPick = ref([]) // 已勾选要引用的药味

// 圆球位置（可拖动；null 表示默认右下角）
const fabPos = reactive({ x: null, y: null })
const fabDragging = ref(false)
const fabStyle = computed(() => {
  if (fabPos.x == null || fabPos.y == null) return {}
  return { left: fabPos.x + 'px', top: fabPos.y + 'px', right: 'auto', bottom: 'auto' }
})
let fabDrag = null
let fabSuppressClick = false

// 悬浮窗尺寸与位置（可拖动标题栏移动、拖动右下角调整大小；无遮罩，不阻挡病历录入）
const quoteSize = reactive({ w: 1080, h: 0 }) // h=0 表示高度自适应
const quotePos = reactive({ x: null, y: null })
const quoteDragging = ref(false)
const modalEl = ref(null)
const modalStyle = computed(() => {
  const s = { width: quoteSize.w + 'px' }
  if (quotePos.x != null) {
    s.left = quotePos.x + 'px'
    s.top = quotePos.y + 'px'
  }
  if (quoteSize.h) {
    s.height = quoteSize.h + 'px'
  } else {
    // 未手动调过高度时默认 80vh，留出调整余量
    s.maxHeight = '80vh'
  }
  return s
})

// 八向缩放手柄（四边 + 四角，像桌面窗口一样）
const RESIZE_DIRS = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw']

// 电子病历：字段顺序 主诉→现病史→既往史→家族史→生命体征→体格检查→专科检查→中医四诊→辨证依据→治则治法→辅助检查→诊断→处置
// 进入时全部为空，由医生填写或从手机端结果引用
const form = reactive({
  chief_complaint: '',
  present_illness: '',
  past_history: '',
  family_history: '',
  vital_signs: '',
  physical_exam: '',
  specialty_exam: '',
  tcm_four_diagnosis: '',
  syndrome_basis: '',
  treatment: '',
  auxiliary_exam: '',
  diagnosis: '',
  disposal: '',
  // 内部保留：证型与方剂名（用于审核对比 / 开中药医嘱，不在文书单独占一行）
  final_syndrome: '',
  formula: ''
})

// ---------------- 悬浮窗右上：诊断 ----------------
const DX_TYPES = ['中医', '西医']
const dxRows = ref([]) // [{ id, type, name }]
let dxSeq = 0
const dxSummary = computed(() =>
  dxRows.value
    .filter((r) => (r.name || '').trim())
    .map((r) => `${r.type}：${r.name.trim()}`)
    .join('；')
)

function ensureDxRows() {
  if (dxRows.value.length) return
  const t = top1.value
  dxRows.value = [{ id: ++dxSeq, type: '中医', name: t.syndrome ? `咳嗽病 · ${t.syndrome}` : '' }]
}
// 从病历「诊断」字段还原诊断表格（再次进入已保存病历时使用）
// 病历不再单列「证型」行，归档前从诊断表格/诊断字段兜底补齐内部证型
function ensureSyndrome() {
  if (form.final_syndrome.trim()) return
  const tcm = dxRows.value.find((r) => r.type === '中医' && (r.name || '').trim())
  if (tcm) {
    form.final_syndrome = tcm.name.split(/[·・\-—]/).pop().trim()
    return
  }
  const m = (form.diagnosis || '').match(/中医[：:]\s*([^；;\n]+)/)
  if (m) form.final_syndrome = m[1].split(/[·・\-—]/).pop().trim()
}

function restoreDxRows(text) {
  const rows = []
  for (const part of (text || '').split(/[；;\n]/)) {
    const m = part.trim().match(/^(中医|西医)\s*[：:]\s*(.+)$/)
    if (m) rows.push({ id: ++dxSeq, type: m[1], name: m[2].trim() })
  }
  if (rows.length) dxRows.value = rows
}
function addDxRow(type = '西医') {
  if (dxRows.value.length >= 8) {
    ElMessage.info('最多添加 8 条诊断')
    return
  }
  dxRows.value.push({ id: ++dxSeq, type, name: '' })
}
function removeDxRow(id) {
  dxRows.value = dxRows.value.filter((r) => r.id !== id)
}
function syncDxToEmr() {
  const txt = dxSummary.value
  if (!txt) {
    ElMessage.warning('请先填写至少一条诊断')
    return
  }
  form.diagnosis = txt
  // 诊断同步时顺带补全内部证型（取中医诊断行，如「咳嗽病 · 风寒袭肺证」→ 风寒袭肺证）
  if (!form.final_syndrome.trim()) {
    const tcm = dxRows.value.find((r) => r.type === '中医' && (r.name || '').trim())
    if (tcm) form.final_syndrome = tcm.name.split(/[·・\-—]/).pop().trim()
  }
  ElMessage.success('诊断已同步到电子病历「诊断」字段')
}

// ---------------- 悬浮窗右下：开医嘱 ----------------
const ORDER_TABS = ['全部', '中药', '西药', '检查', '检验']
const ORDER_CLASS = { 检查: 'chk', 检验: 'lab', 西药: 'west', 中药: 'tcm' }
const BASE_ORDERS = [
  { id: 'chk-dr', type: '检查', name: '胸部正位片（DR）' },
  { id: 'chk-ct', type: '检查', name: '胸部 CT 平扫' },
  { id: 'chk-pft', type: '检查', name: '肺功能检查' },
  { id: 'chk-ecg', type: '检查', name: '心电图' },
  { id: 'lab-cbc', type: '检验', name: '血常规' },
  { id: 'lab-crp', type: '检验', name: 'C 反应蛋白（CRP）' },
  { id: 'lab-mp', type: '检验', name: '肺炎支原体抗体' },
  { id: 'lab-virus', type: '检验', name: '呼吸道病毒抗原检测' },
  { id: 'lab-sputum', type: '检验', name: '痰培养 + 药敏' },
  { id: 'west-ambroxol', type: '西药', name: '盐酸氨溴索片 30mg', detail: '口服 30mg 每日3次' },
  { id: 'west-methoxyphenamine', type: '西药', name: '复方甲氧那明胶囊', detail: '口服 2粒 每日3次' },
  { id: 'west-amoxicillin', type: '西药', name: '阿莫西林胶囊 0.25g', detail: '口服 0.5g 每日3次' },
  { id: 'west-dextromethorphan', type: '西药', name: '氢溴酸右美沙芬片 15mg', detail: '口服 15mg 每日3次' }
]
const extraOrders = ref([])
const orderTab = ref('全部')
const orderKw = ref('')
const orderPick = ref([])
const customOrder = reactive({ type: '检查', name: '' })

const tcmOrder = computed(() => {
  const name = (form.formula || quotedRx.value.formula || '').trim()
  const n = rxItems.value.length
  return {
    id: 'tcm-rx',
    type: '中药',
    name: name ? `${name}加减` : '中药饮片处方',
    detail: n ? `水煎服，每日一剂，共7剂（${n}味）` : '水煎服，每日一剂，共7剂'
  }
})
const orderList = computed(() => [tcmOrder.value, ...BASE_ORDERS, ...extraOrders.value])
const filteredOrders = computed(() => {
  const kw = orderKw.value.trim()
  return orderList.value.filter((o) => {
    if (orderTab.value !== '全部' && o.type !== orderTab.value) return false
    if (kw && !o.name.includes(kw) && !(o.detail || '').includes(kw) && !o.type.includes(kw)) return false
    return true
  })
})
const pickedOrderCount = computed(() => orderList.value.filter((o) => orderPick.value.includes(o.id)).length)
const filteredAllPicked = computed(
  () => filteredOrders.value.length > 0 && filteredOrders.value.every((o) => orderPick.value.includes(o.id))
)

function toggleOrderPick(id) {
  orderPick.value = orderPick.value.includes(id)
    ? orderPick.value.filter((x) => x !== id)
    : [...orderPick.value, id]
}
function toggleAllOrders() {
  const ids = filteredOrders.value.map((o) => o.id)
  if (filteredAllPicked.value) {
    orderPick.value = orderPick.value.filter((x) => !ids.includes(x))
  } else {
    orderPick.value = [...new Set([...orderPick.value, ...ids])]
  }
}
function addCustomOrder() {
  const name = customOrder.name.trim()
  if (!name) {
    ElMessage.warning('请输入医嘱名称')
    return
  }
  const dup = orderList.value.find((o) => o.type === customOrder.type && o.name === name)
  let id = dup?.id
  if (!dup) {
    id = 'custom-' + Date.now()
    extraOrders.value.push({ id, type: customOrder.type, name, custom: true })
  }
  if (!orderPick.value.includes(id)) orderPick.value = [...orderPick.value, id]
  if (orderTab.value !== '全部' && orderTab.value !== customOrder.type) orderTab.value = customOrder.type
  customOrder.name = ''
  ElMessage.success(`已添加并勾选：${name}`)
}
function removeCustomOrder(id) {
  extraOrders.value = extraOrders.value.filter((o) => o.id !== id)
  orderPick.value = orderPick.value.filter((x) => x !== id)
}
function syncOrdersToEmr() {
  const picked = orderList.value.filter((o) => orderPick.value.includes(o.id))
  if (!picked.length) {
    ElMessage.warning('请先勾选要开立的医嘱')
    return
  }
  const blocks = []
  for (const g of ['检查', '检验', '西药', '中药']) {
    const arr = picked.filter((o) => o.type === g)
    if (!arr.length) continue
    const lines = arr.map((o, i) => `${i + 1}. ${o.name}${o.detail && !o.custom ? '　' + o.detail : ''}`)
    blocks.push(`${g}：\n${lines.join('\n')}`)
  }
  form.disposal = blocks.join('\n')
  ElMessage.success(`已同步 ${picked.length} 条医嘱到电子病历「处置」字段`)
}

const STATUS_META = {
  pending: { label: '待接诊', type: 'warning' },
  accepted: { label: '已接诊', type: 'primary' },
  archived: { label: '已归档', type: 'success' }
}

const ai = computed(() => detail.value?.ai_result || {})
const topList = computed(() => ai.value.top || [])
const top1 = computed(() => topList.value[0] || {})
const quoteTop = computed(() => topList.value[quoteIdx.value] || top1.value || {})
const quotedRx = computed(() => quoteTop.value.prescription || {})
const archived = computed(() => detail.value?.status === 'archived')
const statusMeta = computed(() => STATUS_META[detail.value?.status] || { label: detail.value?.status, type: 'info' })
const pregnant = computed(() => (ai.value.flags || []).includes('pregnant'))
const pickedCount = computed(() => (symptomPick.value.length ? 1 : 0) + (pick.diagnosis ? 1 : 0) + (herbPick.value.length ? 1 : 0))

const patientName = computed(() => detail.value?.patient_name || '匿名患者')
const patientSex = computed(() => detail.value?.patient_sex || '—')
const patientAge = computed(() => {
  const a = (detail.value?.patient_age || '').trim()
  if (!a) return '—'
  return /[岁年]$/.test(a) ? a : `${a}岁`
})

// AI 首选建议（用于归档时判断 采纳/修改/驳回，写入 adoption_log 供论文统计）
const beforeMap = computed(() => ({
  syndrome: top1.value.syndrome || '',
  treatment: top1.value.treatment || '',
  formula: top1.value.formula || '',
  prescription: (top1.value.prescription || {}).summary || ''
}))

const EDIT_KEY = { syndrome: 'final_syndrome', treatment: 'treatment', formula: 'formula' }

function rxSummary() {
  return rxItems.value.map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`).join('、')
}

function isEdited(key) {
  const current = key === 'prescription' ? rxSummary() : (form[EDIT_KEY[key]] || '').trim()
  if (!current) return false
  return current !== (beforeMap.value[key] || '')
}

function briefFromText(raw) {
  const seg = (raw || '').split(/[，,。；;]/).filter(Boolean).slice(0, 2).join('，')
  return seg.length > 26 ? seg.slice(0, 26) + '…' : seg
}

function clearForm() {
  for (const k of Object.keys(form)) form[k] = ''
  rxItems.value = []
  rxWarnings.value = []
  rxDirection.value = ''
}

function applyEmr(rec) {
  for (const k of Object.keys(form)) form[k] = rec[k] || ''
  let rx = {}
  try {
    rx = JSON.parse(rec.prescription_json || '{}')
  } catch {
    rx = {}
  }
  rxItems.value = (rx.items || []).map((i) => ({ ...i }))
  rxWarnings.value = rx.warnings || []
  rxDirection.value = rx.direction || ''
}

// 未保存修改检测（退出时自动保存用）
const savedSnap = ref('')
function snapshot() {
  return JSON.stringify({
    ...form,
    rx: rxItems.value.map((i) => ({ h: i.herb, d: i.dose, u: i.unit || 'g' }))
  })
}
function markSaved() {
  savedSnap.value = snapshot()
}
function isDirty() {
  return !!detail.value && snapshot() !== savedSnap.value
}

function emrPayload() {
  return {
    preconsult_id: props.preconsultId,
    ...form,
    herbs_text: rxSummary(),
    prescription_json: {
      formula: form.formula,
      direction: rxDirection.value,
      items: rxItems.value,
      warnings: rxWarnings.value,
      summary: rxSummary()
    }
  }
}

async function load() {
  loading.value = true
  try {
    const d = await api.preconsultDetail(props.preconsultId)
    detail.value = d
    // 已有病历（含未归档的草稿）则回填，保证「保存 / 退出自动保存」后再次进入可继续编辑
    if (d.emr_id) {
      emr.value = await api.getEmr(d.emr_id)
      applyEmr(emr.value)
      restoreDxRows(form.diagnosis)
    } else {
      emr.value = null
      clearForm()
    }
    ensureDxRows()
    markSaved()
  } finally {
    loading.value = false
  }
}

async function loadHerbs() {
  try {
    const d = await api.herbs()
    herbOptions.value = d.items || []
  } catch {
    herbOptions.value = []
  }
}

// ---------------- 圆球：手机端结果 ----------------
const matchedAll = computed(() => ai.value.matched || [])

function allHerbNames() {
  return (quotedRx.value.items || []).map((i) => i.herb)
}

const symptomAll = computed(() => matchedAll.value.length > 0 && symptomPick.value.length === matchedAll.value.length)
const symptomIndet = computed(() => symptomPick.value.length > 0 && symptomPick.value.length < matchedAll.value.length)
const herbAll = computed(() => {
  const all = allHerbNames()
  return all.length > 0 && herbPick.value.length === all.length
})
const herbIndet = computed(() => herbPick.value.length > 0 && herbPick.value.length < allHerbNames().length)
const selectedRxSummary = computed(() =>
  (quotedRx.value.items || [])
    .filter((i) => herbPick.value.includes(i.herb))
    .map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`)
    .join('、')
)

// 舌脉类症状（来自 Top 候选证据链的 type=舌脉），引用时单独填入「中医四诊」字段
function tongueSet() {
  const s = new Set()
  for (const t of topList.value) {
    for (const e of t.evidence || []) {
      if (e.type === '舌脉') s.add(e.symptom)
    }
  }
  return s
}

function openQuote() {
  ensureQuotePos()
  ensureDxRows()
  if (!orderPick.value.length) orderPick.value = ['tcm-rx']
  quoteVisible.value = true
  quoteIdx.value = 0
  pick.diagnosis = true
  symptomPick.value = [...matchedAll.value]
  herbPick.value = allHerbNames()
}

// ---------------- 悬浮窗位置与拖动 ----------------
function clampQuotePos(x, y, w, h) {
  const el = modalEl.value
  const mw = w ?? (el ? el.offsetWidth : quoteSize.w)
  const mh = h ?? (el ? el.offsetHeight : quoteSize.h || window.innerHeight * 0.8)
  const maxX = Math.max(0, window.innerWidth - mw)
  const maxY = Math.max(0, window.innerHeight - mh)
  return {
    x: Math.round(Math.min(Math.max(0, x), maxX)),
    y: Math.round(Math.min(Math.max(0, y), maxY))
  }
}

function ensureQuotePos() {
  if (quotePos.x != null && quotePos.y != null) return
  const w = Math.min(quoteSize.w, Math.floor(window.innerWidth * 0.96))
  const h = quoteSize.h || Math.floor(window.innerHeight * 0.8)
  quotePos.x = Math.max(0, window.innerWidth - w - 16)
  quotePos.y = Math.max(12, Math.round((window.innerHeight - h) / 2))
}

let quoteDrag = null
function onQuoteDragDown(e) {
  if (e.button !== 0) return
  if (e.target.closest('.q-close')) return
  if (quotePos.x == null || quotePos.y == null) ensureQuotePos()
  e.preventDefault()
  quoteDrag = { sx: e.clientX, sy: e.clientY, ox: quotePos.x, oy: quotePos.y }
  quoteDragging.value = true
  window.addEventListener('pointermove', onQuoteDragMove)
  window.addEventListener('pointerup', onQuoteDragUp)
}

function onQuoteDragMove(e) {
  if (!quoteDrag) return
  const p = clampQuotePos(quoteDrag.ox + (e.clientX - quoteDrag.sx), quoteDrag.oy + (e.clientY - quoteDrag.sy))
  quotePos.x = p.x
  quotePos.y = p.y
}

function onQuoteDragUp() {
  window.removeEventListener('pointermove', onQuoteDragMove)
  window.removeEventListener('pointerup', onQuoteDragUp)
  quoteDrag = null
  quoteDragging.value = false
}

// ---------------- 圆球拖动 / 弹窗缩放 ----------------
function clampFab(x, y) {
  const w = 66
  const maxX = window.innerWidth - w - 4
  const maxY = window.innerHeight - w - 4
  return {
    x: Math.round(Math.min(Math.max(4, x), Math.max(4, maxX))),
    y: Math.round(Math.min(Math.max(4, y), Math.max(4, maxY)))
  }
}

function onFabDown(e) {
  if (e.button !== 0) return
  const rect = e.currentTarget.getBoundingClientRect()
  fabSuppressClick = false
  fabDrag = { sx: e.clientX, sy: e.clientY, ox: rect.left, oy: rect.top, moved: false }
  window.addEventListener('pointermove', onFabMove)
  window.addEventListener('pointerup', onFabUp)
}

function onFabMove(e) {
  if (!fabDrag) return
  const dx = e.clientX - fabDrag.sx
  const dy = e.clientY - fabDrag.sy
  if (!fabDrag.moved && Math.hypot(dx, dy) < 5) return
  fabDrag.moved = true
  fabDragging.value = true
  const p = clampFab(fabDrag.ox + dx, fabDrag.oy + dy)
  fabPos.x = p.x
  fabPos.y = p.y
}

function onFabUp() {
  window.removeEventListener('pointermove', onFabMove)
  window.removeEventListener('pointerup', onFabUp)
  if (fabDrag?.moved) fabSuppressClick = true
  fabDrag = null
  fabDragging.value = false
}

function onFabClick() {
  if (fabSuppressClick) {
    fabSuppressClick = false
    return
  }
  openQuote()
}

let rzDrag = null
function onResizeDown(dir, e) {
  if (e.button !== 0) return
  e.preventDefault()
  e.stopPropagation()
  const el = modalEl.value
  if (!el) return
  if (quotePos.x == null || quotePos.y == null) ensureQuotePos()
  const rect = el.getBoundingClientRect()
  rzDrag = {
    dir,
    sx: e.clientX,
    sy: e.clientY,
    x: quotePos.x ?? rect.left,
    y: quotePos.y ?? rect.top,
    w: rect.width,
    h: rect.height
  }
  window.addEventListener('pointermove', onResizeMove)
  window.addEventListener('pointerup', onResizeUp)
}

function onResizeMove(e) {
  if (!rzDrag) return
  const { dir, sx, sy, x: rx, y: ry, w: rw, h: rh } = rzDrag
  const dx = e.clientX - sx
  const dy = e.clientY - sy
  const vw = window.innerWidth
  const vh = window.innerHeight
  const minW = Math.min(480, vw)
  const minH = Math.min(320, vh)
  let x = rx
  let y = ry
  let w = rw
  let h = rh
  // 东/西边：只改宽度；西边同时改 x
  if (dir.includes('e')) {
    w = Math.min(Math.max(minW, rw + dx), vw - rx)
  } else if (dir.includes('w')) {
    w = Math.min(Math.max(minW, rw - dx), rx + rw)
    x = rx + rw - w
  }
  // 南/北边：只改高度；北边同时改 y
  if (dir.includes('s')) {
    h = Math.min(Math.max(minH, rh + dy), vh - ry)
  } else if (dir.includes('n')) {
    h = Math.min(Math.max(minH, rh - dy), ry + rh)
    y = ry + rh - h
  }
  quoteSize.w = Math.round(w)
  quoteSize.h = Math.round(h)
  quotePos.x = Math.round(x)
  quotePos.y = Math.round(y)
}

function onResizeUp() {
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', onResizeUp)
  rzDrag = null
  // 缩放后把悬浮窗收回视口内
  if (quotePos.x != null && quotePos.y != null) {
    const p = clampQuotePos(quotePos.x, quotePos.y)
    quotePos.x = p.x
    quotePos.y = p.y
  }
}

function onWinResize() {
  if (fabPos.x != null && fabPos.y != null) {
    const p = clampFab(fabPos.x, fabPos.y)
    fabPos.x = p.x
    fabPos.y = p.y
  }
  if (quotePos.x != null && quotePos.y != null) {
    const p = clampQuotePos(quotePos.x, quotePos.y)
    quotePos.x = p.x
    quotePos.y = p.y
  }
  sideW.value = clampSideW(sideW.value)
}

function selectTop(idx) {
  if (quoteIdx.value === idx) return
  quoteIdx.value = idx
  herbPick.value = allHerbNames()
  // 切换证型时同步更新诊断区第一条中医诊断（若医生未改过）
  const t = topList.value[idx]
  const first = dxRows.value.find((r) => r.type === '中医')
  if (t && first && (!first.name || first.name.startsWith('咳嗽病 ·'))) {
    first.name = `咳嗽病 · ${t.syndrome}`
  }
}

function toggleAllSymptoms(val) {
  symptomPick.value = val ? [...matchedAll.value] : []
}

function toggleAllHerbs(val) {
  herbPick.value = val ? allHerbNames() : []
}

function applyQuote(all) {
  const t = quoteTop.value
  if (!t || !t.syndrome) {
    ElMessage.warning('手机端尚无诊断结果')
    return
  }
  const allHerbs = quotedRx.value.items || []
  const useSym = all
    ? [...matchedAll.value]
    : matchedAll.value.filter((w) => symptomPick.value.includes(w))
  const useDx = all ? true : pick.diagnosis
  const useRx = all
    ? allHerbs.map((i) => i.herb)
    : allHerbs.filter((i) => herbPick.value.includes(i.herb)).map((i) => i.herb)
  if (!useSym.length && !useDx && !useRx.length) {
    ElMessage.warning('请至少勾选一项要引用的内容')
    return
  }
  const tongue = tongueSet()
  const done = []
  if (useSym.length) {
    const general = useSym.filter((w) => !tongue.has(w))
    const tp = useSym.filter((w) => tongue.has(w))
    if (general.length) {
      form.chief_complaint = briefFromText(general.join('，'))
      form.present_illness = general.join('，')
    }
    if (tp.length) form.tcm_four_diagnosis = tp.join('、')
    done.push(`症状 ${useSym.length} 项`)
  }
  if (useDx) {
    form.final_syndrome = t.syndrome || ''
    form.treatment = t.treatment || ''
    form.formula = t.formula || ''
    if (dxSummary.value) form.diagnosis = dxSummary.value
    // 辨证依据：用手机端辨证证据链自动生成，医生可继续修改
    const ev = (t.evidence || []).map((e) => `${e.symptom}（${e.type}）`).join('、')
    if (ev) form.syndrome_basis = `${t.syndrome || ''}${t.syndrome ? '：' : ''}${ev}`
    done.push('诊断')
  }
  if (useRx.length) {
    const chosen = allHerbs.filter((i) => useRx.includes(i.herb))
    rxItems.value = chosen.map((i) => ({ ...i }))
    rxWarnings.value = quotedRx.value.warnings || []
    rxDirection.value = quotedRx.value.direction || ''
    if (!form.formula) form.formula = quotedRx.value.formula || t.formula || ''
    done.push(`方药 ${chosen.length} 味`)
  }
  ElMessage.success(`已引用：${done.join('、')}（悬浮窗可继续引用或点 × 关闭）`)
}

// ---------------- 医生手工编辑处方 ----------------
function removeRxItem(idx) {
  rxItems.value.splice(idx, 1)
}

function onAddHerb(name) {
  if (!name) return
  const h = herbOptions.value.find((x) => x.name === name)
  if (!h) return
  if (rxItems.value.some((i) => i.herb === name)) {
    ElMessage.info(`「${name}」已在处方中`)
    addHerb.value = ''
    return
  }
  const lo = Number(h.dose_min) || 3
  const hi = Number(h.dose_max) || 10
  const dose = Math.min(hi, Math.max(lo, Math.round((lo + hi) / 2)))
  rxItems.value.push({
    herb: h.name,
    pharm: h.pharm,
    dose,
    unit: h.unit || 'g',
    role: '—',
    nature: h.nature,
    dose_min: lo,
    dose_max: hi,
    effect: h.effect,
    origin: '手动添加'
  })
  addHerb.value = ''
}

function roleKey(role) {
  return { 君: 'jun', 臣: 'chen', 佐: 'zuo', 使: 'shi' }[role] || 'jia'
}

function doseAlert(item) {
  if (item.dose > item.dose_max) return 'over'
  if (item.dose < item.dose_min) return 'under'
  return ''
}

// ---------------- 归档 / 保存 ----------------
function buildItems() {
  const b = beforeMap.value
  const afterMap = {
    syndrome: (form.final_syndrome || '').trim(),
    treatment: (form.treatment || '').trim(),
    formula: (form.formula || '').trim(),
    prescription: rxSummary()
  }
  const items = []
  for (const key of ['syndrome', 'treatment', 'formula', 'prescription']) {
    const before = b[key] || ''
    const after = afterMap[key] || ''
    if (!after) {
      items.push({ field: key, action: 'reject', before, after: '' })
      continue
    }
    const action = after === before ? 'adopt' : 'modify'
    const row = { field: key, action, before, after }
    if (key === 'prescription') {
      row.payload = {
        formula: form.formula || quotedRx.value.formula || '',
        direction: rxDirection.value || (top1.value.prescription || {}).direction || '',
        items: rxItems.value.map((i) => ({
          herb: i.herb,
          pharm: i.pharm,
          dose: i.dose,
          unit: i.unit || 'g',
          role: i.role
        }))
      }
    }
    items.push(row)
  }
  return items
}

async function archive() {
  if (archived.value) return
  ensureSyndrome()
  const missing = []
  if (!form.final_syndrome.trim()) missing.push('中医诊断（证型）')
  if (!rxItems.value.length) missing.push('饮片处方')
  if (missing.length) {
    try {
      await ElMessageBox.confirm(`${missing.join('、')}为空，确认仍要提交归档？`, '提示', {
        type: 'warning',
        confirmButtonText: '继续归档',
        cancelButtonText: '取消'
      })
    } catch {
      return
    }
  }
  submitting.value = true
  try {
    const res = await api.adopt(props.preconsultId, buildItems())
    // 主诉 / 现病史 / 舌脉 / 诊断 / 处置不属于审核字段，归档后再写一次病历，保证文书与页面一致
    await api.saveEmr(emrPayload())
    ElMessage.success('已归档并生成门诊病历')
    await load()
    emit('archived', res.emr_id)
  } finally {
    submitting.value = false
  }
}

async function saveEmr() {
  if (saving.value) return
  if (!archived.value) ensureSyndrome()
  saving.value = true
  try {
    emr.value = await api.saveEmr(emrPayload())
    markSaved()
    ElMessage.success('病历已保存')
  } finally {
    saving.value = false
  }
}

// 退出（自动保存未保存的病历修改）
async function exitWithSave() {
  if (saving.value) return
  if (isDirty()) {
    saving.value = true
    try {
      emr.value = await api.saveEmr(emrPayload())
      markSaved()
      ElMessage.success('已自动保存并退出')
    } catch {
      // 保存失败时错误已由拦截器提示；是否退出由医生决定
      return
    } finally {
      saving.value = false
    }
  }
  emit('back')
}

// 关闭/刷新浏览器标签页时静默保存（keepalive 保证请求发出）
function flushOnUnload() {
  if (!detail.value || !isDirty() || saving.value || submitting.value) return
  const token = localStorage.getItem('tcm_token')
  try {
    fetch('/api/v1/doctor/emr', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {})
      },
      body: JSON.stringify(emrPayload()),
      keepalive: true
    })
  } catch {
    /* 忽略 */
  }
}

// ---------------- 左右分栏拖动（调节病历页 / 右侧栏宽度） ----------------
const sideW = ref(390)
const splitDragging = ref(false)
let splitDrag = null

function clampSideW(w) {
  const total = window.innerWidth
  const max = Math.max(300, Math.min(760, total - 520)) // 给左侧病历至少留 520px
  return Math.round(Math.min(Math.max(280, w), max))
}

function onSplitDown(e) {
  if (e.button !== 0) return
  e.preventDefault()
  splitDrag = { sx: e.clientX, sw: sideW.value }
  splitDragging.value = true
  document.body.style.cursor = 'col-resize'
  document.body.style.userSelect = 'none'
  window.addEventListener('pointermove', onSplitMove)
  window.addEventListener('pointerup', onSplitUp)
}
function onSplitMove(e) {
  if (!splitDrag) return
  // 往左拖 → 右侧栏变宽；往右拖 → 左侧病历变宽
  sideW.value = clampSideW(splitDrag.sw - (e.clientX - splitDrag.sx))
}
function onSplitUp() {
  splitDrag = null
  splitDragging.value = false
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  window.removeEventListener('pointermove', onSplitMove)
  window.removeEventListener('pointerup', onSplitUp)
}

function doPrint() {
  window.print()
}

// Ctrl+S 保存病历
function onKeydown(e) {
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 's') {
    if (!detail.value || submitting.value) return
    e.preventDefault()
    saveEmr()
  }
}

onMounted(() => {
  load()
  loadHerbs()
  window.addEventListener('resize', onWinResize)
  window.addEventListener('pagehide', flushOnUnload)
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWinResize)
  window.removeEventListener('pointermove', onFabMove)
  window.removeEventListener('pointerup', onFabUp)
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', onResizeUp)
  window.removeEventListener('pointermove', onQuoteDragMove)
  window.removeEventListener('pointerup', onQuoteDragUp)
  window.removeEventListener('pagehide', flushOnUnload)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('pointermove', onSplitMove)
  window.removeEventListener('pointerup', onSplitUp)
  document.body.style.cursor = ''
  document.body.style.userSelect = ''
  // 退出自动保存：切换菜单 / 退出登录等导致工作台卸载时，静默保存未保存的修改
  if (detail.value && isDirty() && !saving.value && !submitting.value) {
    api.saveEmr(emrPayload()).catch(() => {})
  }
})
</script>

<template>
  <div class="wb" v-loading="loading">
    <div v-if="detail" class="patient-bar">
      <div class="avatar">患</div>
      <div class="p-info">
        <div class="p-line1">
          <span class="p-name">{{ patientName }}</span>
          <span class="p-basic">性别：{{ patientSex }}</span>
          <span class="p-basic">年龄：{{ patientAge }}</span>
          <span class="p-tag">单号 {{ detail.code }}</span>
          <el-tag size="small" :type="statusMeta.type" effect="light">{{ statusMeta.label }}</el-tag>
          <el-tag v-if="pregnant" size="small" type="danger" effect="light">妊娠期</el-tag>
        </div>
        <div class="p-line2">
          <span class="p-meta">预问诊 ID：{{ detail.id }}</span>
          <span class="p-meta">提交时间：{{ detail.created_at }}</span>
          <span class="p-meta">科室：呼吸内科（中医）</span>
          <span class="p-meta hint">电子病历默认空白，由医生填写；点击右下角圆球可查看患者手机端预问诊结果并引用</span>
        </div>
      </div>
      <div class="p-actions">
        <el-button size="small" @click="load">刷新</el-button>
        <el-button size="small" @click="doPrint">打印</el-button>
        <el-button size="small" type="primary" :loading="saving" title="保存病历（Ctrl+S 或点击）" @click="saveEmr">保存</el-button>
        <el-button v-if="!archived" size="small" type="success" :loading="submitting" @click="archive">提交归档</el-button>
        <el-button size="small" title="退出工作台时自动保存未保存的病历修改" @click="exitWithSave">退出</el-button>
      </div>
    </div>

    <div v-if="detail" class="wb-body" :style="{ '--side-w': sideW + 'px' }">
      <!-- 门诊电子病历文书（单栏） -->
      <section class="doc-pane">
        <div class="doc-tabs">
          <span class="doc-tab">门诊电子病历</span>
          <span v-if="!archived" class="doc-tip">全部字段由医生填写，可直接编辑；与手机端建议不同记为「修改」，留空记为「驳回」</span>
          <span v-else class="doc-tip ok">已归档 · 仍可修订并保存</span>
        </div>
        <div class="doc-scroll">
          <div class="doc-paper">
            <h2 class="doc-title">中医门诊病历</h2>
            <div class="doc-sub">
              中医门诊病历 · 呼吸内科（中医）　仅供科研演示
            </div>

            <!-- 患者基本信息（随手机端预问诊带入病历） -->
            <div class="emr-patient">
              <div class="ep-cell"><label>姓名</label><span>{{ patientName }}</span></div>
              <div class="ep-cell"><label>性别</label><span>{{ patientSex }}</span></div>
              <div class="ep-cell"><label>年龄</label><span>{{ patientAge }}</span></div>
              <div class="ep-cell"><label>就诊单号</label><span>{{ detail.code }}</span></div>
              <div class="ep-cell"><label>科室</label><span>呼吸内科（中医）</span></div>
              <div class="ep-cell"><label>就诊时间</label><span>{{ detail.created_at }}</span></div>
              <div class="ep-cell"><label>病历号</label><span>{{ emr?.id ?? '待生成' }}</span></div>
              <div class="ep-cell"><label>状态</label><span>{{ archived ? '已归档' : '待归档' }}</span></div>
            </div>

            <div class="doc-row">
              <label>主诉</label>
              <div class="body">
                <el-input
                  v-model="form.chief_complaint"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 1 }"
                  resize="none"
                  placeholder="患者主要症状及持续时间"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>现病史</label>
              <div class="body">
                <el-input
                  v-model="form.present_illness"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="起病、症状演变、伴随症状、诊治经过等"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>既往史</label>
              <div class="body">
                <el-input
                  v-model="form.past_history"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 1 }"
                  resize="none"
                  placeholder="既往疾病、手术外伤、输血、过敏史、预防接种等"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>家族史</label>
              <div class="body">
                <el-input
                  v-model="form.family_history"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 1 }"
                  resize="none"
                  placeholder="家族中类似疾病、遗传病、传染病史等"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>生命体征</label>
              <div class="body">
                <el-input
                  v-model="form.vital_signs"
                  class="doc-input"
                  placeholder="T 36.8℃　P 78次/分　R 18次/分　BP 120/80mmHg"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>体格检查</label>
              <div class="body">
                <el-input
                  v-model="form.physical_exam"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="一般情况、皮肤黏膜、心肺腹查体等"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>专科检查</label>
              <div class="body">
                <el-input
                  v-model="form.specialty_exam"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="咽部、扁桃体、肺部听诊等专科体征"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>中医四诊</label>
              <div class="body">
                <el-input
                  v-model="form.tcm_four_diagnosis"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="望、闻、问、切：舌象、脉象等（引用手机端舌脉结果自动填入）"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>辨证依据<em v-if="isEdited('syndrome')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input
                  v-model="form.syndrome_basis"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="主症、舌脉等辨证依据（引用手机端辨证结果自动填入）"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>治则治法<em v-if="isEdited('treatment')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.treatment" class="doc-input" placeholder="如：疏风散寒，宣肺止咳" />
              </div>
            </div>

            <div class="doc-row">
              <label>辅助检查</label>
              <div class="body">
                <el-input
                  v-model="form.auxiliary_exam"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 2 }"
                  resize="none"
                  placeholder="检查、检验结果（开立的检查/检验医嘱见「处置」）"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>诊断</label>
              <div class="body">
                <el-input
                  v-model="form.diagnosis"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 1 }"
                  resize="none"
                  placeholder="如：中医：咳嗽病 · 风寒袭肺证；西医：急性支气管炎（可由右侧「诊断」面板同步）"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>处置</label>
              <div class="body">
                <el-input
                  v-model="form.disposal"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 3 }"
                  resize="none"
                  placeholder="开立的检查、检验、西药、中药医嘱（可由右侧「开医嘱」填入，按检查/检验/西药/中药抬头分段）"
                />
                <div class="rx-box rx-sub">
                  <div class="rx-sub-head">
                    <span class="rx-sub-title">中药饮片处方</span>
                    <el-input v-model="form.formula" class="doc-input formula-in" placeholder="方剂名，如：三拗汤合止嗽散" />
                    <em v-if="isEdited('formula')" class="mod-dot">已改</em>
                    <em v-if="isEdited('prescription')" class="mod-dot">已改</em>
                  </div>
                  <table v-if="rxItems.length" class="rx-edit">
                    <thead>
                      <tr>
                        <th class="c-num">#</th>
                        <th>药味</th>
                        <th class="c-dose">剂量</th>
                        <th class="c-range">常用量</th>
                        <th class="c-rm"></th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(it, idx) in rxItems" :key="it.herb + idx">
                        <td class="c-num">{{ idx + 1 }}</td>
                        <td>
                          <span class="herb">{{ it.herb }}</span>
                          <span v-if="['君', '臣', '佐', '使'].includes(it.role)" class="role" :class="'r-' + roleKey(it.role)">{{ it.role }}</span>
                          <span v-if="it.origin && it.origin !== '模板' && it.origin !== '手动添加'" class="origin">加减</span>
                          <span v-if="it.pharm && it.pharm !== it.herb" class="alias">{{ it.pharm }}</span>
                        </td>
                        <td class="c-dose">
                          <el-input-number
                            v-model="it.dose"
                            class="dose-input"
                            :class="doseAlert(it)"
                            :min="0.5"
                            :max="120"
                            :step="1"
                            :precision="1"
                            size="small"
                            controls-position="right"
                          />
                        </td>
                        <td class="c-range" :class="doseAlert(it)">
                          {{ it.dose_min }}~{{ it.dose_max }}{{ it.unit || 'g' }}
                        </td>
                        <td class="c-rm">
                          <button class="rm" title="移除该药味" @click="removeRxItem(idx)">×</button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                  <div v-else class="rx-empty">
                    尚未填写饮片处方。点击右下角圆球可引用患者手机端结果，也可在下方选择药味手动添加。
                  </div>

                  <div class="rx-tools">
                    <el-select
                      v-model="addHerb"
                      filterable
                      size="small"
                      class="add-sel"
                      placeholder="搜索并选择药味添加（含性味与常用量）"
                      @change="onAddHerb"
                    >
                      <el-option
                        v-for="h in herbOptions"
                        :key="h.name"
                        :label="`${h.name}（${h.nature}·${h.flavor}）常用 ${h.dose_min}~${h.dose_max}${h.unit} · ${h.effect}`"
                        :value="h.name"
                      />
                    </el-select>
                    <span class="rx-foot">共 {{ rxItems.length }} 味 · 水煎服，每日一剂</span>
                  </div>

                  <div v-if="rxWarnings.length" class="rx-warns">
                    <div v-for="(w, i) in rxWarnings" :key="i" class="warn-item" :class="w.level">{{ w.message }}</div>
                  </div>
                </div>
              </div>
            </div>

            <div class="doc-sign">
              <span>医师签名：{{ form.final_syndrome ? '（待签名）' : '' }}</span>
              <span>日期：{{ (detail.created_at || '').slice(0, 10) || '—' }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- 左右分栏拖动条：按住左右拖动调整病历页与右侧栏宽度 -->
      <div
        class="wb-split no-print"
        :class="{ dragging: splitDragging }"
        title="按住左右拖动，调整病历页与右侧诊断/医嘱栏的宽度"
        @pointerdown="onSplitDown"
      >
        <span class="wb-split-grip"></span>
      </div>

      <!-- 右侧：上=诊断，下=开医嘱（仿 HIS 医生站，同步写入左侧病历的「诊断」「处置」字段） -->
      <aside class="side-pane no-print">
        <!-- 诊断 -->
        <section class="q-pane side-dx">
          <div class="q-pane-head">
            <b>诊断</b>
            <span class="q-pane-sub">填写后点「同步诊断」写入左侧病历「诊断」字段</span>
            <button class="q-btn primary mini" @click="syncDxToEmr">同步诊断</button>
          </div>
          <div v-if="topList.length" class="q-dx-ref">
            <span class="q-dx-ref-lbl">手机端辨证参考：</span>
            <span
              v-for="(t, idx) in topList"
              :key="idx"
              class="q-dx-chip"
              :class="{ on: quoteIdx === idx }"
              :title="`${t.syndrome} ${((t.score || 0) * 100).toFixed(1)}% · 治法 ${t.treatment || '—'} · 方剂 ${t.formula || '—'}`"
              @click="selectTop(idx)"
            >{{ t.syndrome }} <em>{{ ((t.score || 0) * 100).toFixed(1) }}%</em></span>
          </div>
          <table class="q-dx-table">
            <thead>
              <tr>
                <th class="c-no">#</th>
                <th class="c-type">类型</th>
                <th>诊断名称</th>
                <th class="c-rm"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, idx) in dxRows" :key="r.id">
                <td class="c-no">{{ idx + 1 }}</td>
                <td class="c-type">
                  <select v-model="r.type" class="q-mini-sel">
                    <option v-for="t in DX_TYPES" :key="t" :value="t">{{ t }}</option>
                  </select>
                </td>
                <td>
                  <input v-model="r.name" class="q-mini-inp" placeholder="如：咳嗽病 · 风寒袭肺证 / 急性支气管炎" />
                </td>
                <td class="c-rm"><button class="q-rm" title="删除该诊断" @click="removeDxRow(r.id)">×</button></td>
              </tr>
            </tbody>
          </table>
          <div class="q-dx-foot">
            <button class="q-add-btn" @click="addDxRow('中医')">＋ 中医诊断</button>
            <button class="q-add-btn" @click="addDxRow('西医')">＋ 西医诊断</button>
            <span class="q-note-inline">写入病历：{{ dxSummary || '（未填写诊断）' }}</span>
          </div>
        </section>

        <!-- 开医嘱 -->
        <section class="q-pane q-order-pane side-orders">
          <div class="q-pane-head">
            <b>开医嘱</b>
            <span class="q-pane-sub">勾选后按 检查 / 检验 / 西药 / 中药 抬头写入病历「处置」</span>
            <button class="q-btn primary mini" :disabled="!pickedOrderCount" @click="syncOrdersToEmr">
              填入处置（{{ pickedOrderCount }}）
            </button>
          </div>
          <div class="q-order-tabs">
            <span
              v-for="t in ORDER_TABS"
              :key="t"
              class="q-otab"
              :class="{ on: orderTab === t }"
              @click="orderTab = t"
            >{{ t }}</span>
            <span class="q-otab-all" @click="toggleAllOrders">{{ filteredAllPicked ? '取消全选' : '全选' }}</span>
            <input v-model="orderKw" class="q-search" placeholder="搜索医嘱" />
          </div>
          <div class="q-order-add">
            <select v-model="customOrder.type" class="q-mini-sel">
              <option v-for="t in ['检查', '检验', '西药', '中药']" :key="t" :value="t">{{ t }}</option>
            </select>
            <input v-model="customOrder.name" class="q-mini-inp" placeholder="自定义医嘱名称，回车添加" @keyup.enter="addCustomOrder" />
            <button class="q-add-btn" @click="addCustomOrder">＋ 添加</button>
          </div>
          <div class="q-order-list">
            <div v-if="!filteredOrders.length" class="q-order-empty">未找到匹配的医嘱</div>
            <label
              v-for="o in filteredOrders"
              :key="o.id"
              class="q-order-item"
              :class="[{ on: orderPick.includes(o.id) }, 'o-' + ORDER_CLASS[o.type]]"
            >
              <input type="checkbox" :checked="orderPick.includes(o.id)" @change="toggleOrderPick(o.id)" />
              <span class="q-otype">{{ o.type }}</span>
              <span class="q-oname">{{ o.name }}<em v-if="o.detail && !o.custom"> · {{ o.detail }}</em></span>
              <button v-if="o.custom" class="q-rm" title="删除自定义医嘱" @click.prevent="removeCustomOrder(o.id)">×</button>
            </label>
          </div>
          <div class="q-order-foot">
            已选 {{ pickedOrderCount }} 条 · 点「填入处置」后可在病历「处置」字段继续修改
          </div>
        </section>
      </aside>
    </div>

    <!-- 悬浮圆球：可拖动，点击打开患者手机端预问诊结果 -->
    <button
      v-if="detail"
      class="fab no-print"
      :class="{ dragging: fabDragging }"
      :style="fabStyle"
      :title="'查看患者手机端预问诊结果（可拖动移动位置）'"
      @pointerdown="onFabDown"
      @click="onFabClick"
    >
      <svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2" /><path d="M11 18.3h2" /></svg>
      <span>手机端结果</span>
      <i class="fab-dot" v-if="topList.length"></i>
    </button>

    <!-- 悬浮窗：患者手机端（安卓端）结果（无遮罩，可拖动；不阻挡在病历中录入） -->
    <div
      v-if="quoteVisible"
      ref="modalEl"
      class="q-modal no-print"
      :class="{ dragging: quoteDragging }"
      :style="modalStyle"
    >
      <div class="q-head" title="按住标题栏拖动窗口" @pointerdown="onQuoteDragDown">
        <div>
          <div class="q-title">患者手机端预问诊结果</div>
          <div class="q-sub">
            患者：{{ patientName }}（{{ patientSex }} · {{ patientAge }}）　单号：{{ detail.code }}　提交：{{ detail.created_at }}
          </div>
        </div>
        <button class="q-close" title="关闭悬浮窗" @pointerdown.stop @click="quoteVisible = false">×</button>
      </div>

        <div class="q-body">
          <!-- 1. 患者提供的症状 -->
          <div class="q-block" :class="{ off: !symptomPick.length }">
            <div class="q-bhead">
              <el-checkbox
                :model-value="symptomAll"
                :indeterminate="symptomIndet"
                @change="toggleAllSymptoms"
              >
                <b>患者提供的症状</b>
              </el-checkbox>
              <span class="q-src">已选 {{ symptomPick.length }}/{{ matchedAll.length }} 项 · 逐项勾选要引用的症状</span>
            </div>
            <div class="q-raw">{{ detail.raw_text }}</div>
            <div v-if="matchedAll.length" class="q-chips">
              <span class="q-chips-lbl">图谱标准化命中（勾选要引用的）：</span>
              <label
                v-for="w in matchedAll"
                :key="w"
                class="q-pick"
                :class="{ on: symptomPick.includes(w) }"
              >
                <input v-model="symptomPick" type="checkbox" :value="w" />
                <span>{{ w }}</span>
              </label>
            </div>
            <div class="q-note">引用后填入病历：主诉、现病史（所选症状）；舌脉类症状填入「中医四诊」</div>
          </div>

          <!-- 2. 诊断结果 -->
          <div class="q-block" :class="{ off: !pick.diagnosis }">
            <div class="q-bhead">
              <el-checkbox v-model="pick.diagnosis"><b>安卓端诊断结果（知识图谱辨证）</b></el-checkbox>
              <span class="q-src">点击卡片切换要引用的证型</span>
            </div>
            <div
              v-for="(t, idx) in topList"
              :key="t.syndrome_id || idx"
              class="q-top"
              :class="{ on: quoteIdx === idx }"
              @click="selectTop(idx)"
            >
              <div class="q-top-line">
                <span class="q-radio"></span>
                <span class="q-rank">{{ idx + 1 }}</span>
                <b>{{ t.syndrome }}</b>
                <span class="q-cat">{{ t.category }}</span>
                <span class="q-score">{{ ((t.score || 0) * 100).toFixed(1) }}%</span>
              </div>
              <div class="q-top-sub">治法：{{ t.treatment }}　方剂：{{ t.formula }}</div>
              <div class="q-ev">
                <span
                  v-for="e in t.evidence"
                  :key="e.symptom"
                  class="q-chip"
                  :class="{ t: e.type === '舌脉' }"
                  :title="e.type + ' ×' + e.weight"
                >{{ e.symptom }}×{{ e.weight }}</span>
              </div>
              <div v-if="t.conflict" class="q-conflict">
                互斥证据：{{ (t.conflict_pairs || []).map((p) => p.join(' × ')).join('；') }}
              </div>
            </div>
            <div class="q-note">引用后填入病历：辨证依据、治则治法、诊断（证型与方剂同步用于审核对比和开中药医嘱）</div>
          </div>

          <!-- 3. 建议药方 -->
          <div class="q-block" :class="{ off: !herbPick.length }">
            <div class="q-bhead">
              <el-checkbox
                :model-value="herbAll"
                :indeterminate="herbIndet"
                @change="toggleAllHerbs"
              >
                <b>安卓端建议药方</b>
              </el-checkbox>
              <span class="q-src">
                {{ quoteTop.syndrome }} · {{ quotedRx.formula || '—' }} · 已选 {{ herbPick.length }}/{{ (quotedRx.items || []).length }} 味
              </span>
            </div>
            <div class="q-rx-sum">
              <template v-if="herbPick.length">{{ selectedRxSummary }}</template>
              <span v-else class="q-rx-empty">未勾选任何药味，本次不会引用方药</span>
            </div>
            <table v-if="quotedRx.items && quotedRx.items.length" class="q-rx-table">
              <thead>
                <tr>
                  <th class="c-pick"></th>
                  <th>药味</th>
                  <th class="w-48">君臣</th>
                  <th class="w-56">剂量</th>
                  <th class="w-56">性味</th>
                  <th>功效</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="it in quotedRx.items"
                  :key="it.herb"
                  :class="{ picked: herbPick.includes(it.herb) }"
                >
                  <td class="c-pick">
                    <input v-model="herbPick" type="checkbox" :value="it.herb" :aria-label="'引用 ' + it.herb" />
                  </td>
                  <td>
                    <b>{{ it.herb }}</b>
                    <span v-if="it.origin && it.origin !== '模板'" class="q-tag">加减</span>
                    <span v-if="it.alert === 'error'" class="q-tag red">超量</span>
                    <span v-else-if="it.alert === 'warn'" class="q-tag warn">注意</span>
                  </td>
                  <td>{{ it.role }}</td>
                  <td>{{ it.dose }}{{ it.unit || 'g' }}</td>
                  <td>{{ it.nature }}</td>
                  <td class="q-eff">{{ it.effect }}</td>
                </tr>
              </tbody>
            </table>
            <div v-if="quotedRx.modifications_applied && quotedRx.modifications_applied.length" class="q-mods">
              <span class="q-chips-lbl">随证加减：</span>
              <span v-for="m in quotedRx.modifications_applied" :key="m.add" class="q-chip g">
                {{ m.when.join(' + ') }} → {{ m.add }}
              </span>
            </div>
            <div v-if="quotedRx.warnings && quotedRx.warnings.length" class="q-warns">
              <div v-for="(w, i) in quotedRx.warnings" :key="i" class="warn-item" :class="w.level">{{ w.message }}</div>
            </div>
            <div class="q-note">
              引用后填入病历：饮片处方（仅引用勾选的 {{ herbPick.length }} 味，可在病历中继续改剂量、删药或加药）
            </div>
            <div v-if="quotedRx.disclaimer" class="q-disclaimer">{{ quotedRx.disclaimer }}</div>
          </div>
        </div>

        <div class="q-foot">
          <span class="q-foot-tip">按住标题栏拖动窗口；拖动四边或四角可任意缩放窗口；打开时可继续在病历中录入</span>
          <button class="q-btn" @click="quoteVisible = false">收起</button>
          <button class="q-btn primary" :disabled="!pickedCount" @click="applyQuote(false)">引用所选（{{ pickedCount }}/3）</button>
          <button class="q-btn all" @click="applyQuote(true)">全部引用</button>
        </div>
        <div
          v-for="d in RESIZE_DIRS"
          :key="d"
          class="q-rz"
          :class="'rz-' + d"
          @pointerdown="onResizeDown(d, $event)"
        ></div>
      </div>
  </div>
</template>

<style scoped>
.wb {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  position: relative;
}

/* 患者信息条 */
.patient-bar {
  flex: none;
  display: flex;
  align-items: center;
  gap: 10px;
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 4px;
  padding: 7px 10px;
}
.avatar {
  flex: none;
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: #e8f0fb;
  color: #1f6fd0;
  font-weight: 700;
  font-size: 15px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.p-info {
  flex: 1;
  min-width: 0;
}
.p-line1 {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.p-name {
  font-size: 14px;
  font-weight: 700;
  color: #1c2b3a;
}
.p-basic {
  font-size: 12.5px;
  color: #34495e;
}
.p-tag {
  background: #1f6fd0;
  color: #fff;
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 2px;
}
.p-line2 {
  margin-top: 4px;
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  font-size: 12px;
  color: #7a8794;
}
.p-line2 .hint {
  color: #98a3ae;
}
.p-actions {
  flex: none;
  display: flex;
  gap: 6px;
}

/* 主体 */
.wb-body {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 0;
}
/* 左右分栏拖动条 */
.wb-split {
  flex: none;
  width: 10px;
  margin: 0 2px;
  cursor: col-resize;
  touch-action: none;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  z-index: 5;
}
.wb-split::before {
  content: '';
  width: 2px;
  height: 100%;
  border-radius: 1px;
  background: transparent;
  transition: background 0.15s;
}
.wb-split:hover::before,
.wb-split.dragging::before {
  background: #9cc0ea;
}
.wb-split-grip {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 4px;
  height: 44px;
  transform: translate(-50%, -50%);
  border-radius: 2px;
  background: repeating-linear-gradient(
    to bottom,
    #c3cfdd 0 3px,
    transparent 3px 7px
  );
  transition: background 0.15s;
}
.wb-split:hover .wb-split-grip,
.wb-split.dragging .wb-split-grip {
  background: repeating-linear-gradient(
    to bottom,
    #1f6fd0 0 3px,
    transparent 3px 7px
  );
}
.doc-pane {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 4px;
  overflow: hidden;
}
.doc-tabs {
  flex: none;
  height: 34px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 12px;
  background: #f8fafd;
  border-bottom: 1px solid #e6ebf2;
}
.doc-tab {
  font-size: 13px;
  font-weight: 600;
  color: #1f6fd0;
  border-bottom: 2px solid #1f6fd0;
  line-height: 33px;
}
.doc-tip {
  margin-left: auto;
  font-size: 11px;
  color: #98a3ae;
}
.doc-tip.ok {
  color: #3e9b57;
}
.doc-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: #eef2f7;
  padding: 14px;
}
.doc-paper {
  background: #fff;
  max-width: 860px;
  margin: 0 auto;
  padding: 24px 40px 30px;
  box-shadow: 0 1px 4px rgba(31, 111, 208, 0.08);
  font-family: 'Songti SC', 'SimSun', 'Noto Serif SC', serif;
  min-height: 100%;
}
.doc-title {
  text-align: center;
  font-size: 20px;
  letter-spacing: 3px;
  margin: 0 0 6px;
  color: #1c2b3a;
}
.doc-sub {
  text-align: center;
  font-size: 11px;
  color: #8b98a5;
  padding-bottom: 10px;
  margin-bottom: 18px;
  border-bottom: 1px dashed #d8e0ea;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
.doc-row {
  display: flex;
  gap: 10px;
  margin-bottom: 10px;
  align-items: flex-start;
}
/* 病历抬头：患者基本信息（来自手机端预问诊） */
.emr-patient {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border: 1px solid #d8e0ea;
  border-radius: 3px;
  margin-bottom: 16px;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 12px;
  color: #2c3e50;
  background: #fafcff;
}
.ep-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-right: 1px solid #e6ebf2;
  border-bottom: 1px solid #e6ebf2;
  min-width: 0;
}
.ep-cell:nth-child(4n) {
  border-right: none;
}
.ep-cell:nth-last-child(-n + 4) {
  border-bottom: none;
}
.ep-cell label {
  flex: none;
  color: #7c8a99;
  font-size: 11px;
}
.ep-cell span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
}
.doc-row > label {
  flex: none;
  width: 82px;
  text-align: right;
  font-size: 13px;
  font-weight: 600;
  color: #2c3e50;
  padding-top: 5px;
  line-height: 1.5;
}
.mod-dot {
  display: inline-block;
  margin-left: 2px;
  padding: 0 3px;
  font-style: normal;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-weight: 400;
  font-size: 10px;
  color: #c47f17;
  background: #fdf3e2;
  border: 1px solid #f3dcae;
  border-radius: 2px;
  vertical-align: 2px;
}
.doc-row .body {
  flex: 1;
  min-width: 0;
}
.ro {
  padding: 5px 7px;
  font-size: 14px;
  color: #2c3e50;
}
.ro b.empty {
  color: #b0b8c2;
  font-weight: 400;
}
.doc-input :deep(.el-textarea__inner),
.doc-input :deep(.el-input__wrapper) {
  border: 1px solid transparent;
  border-bottom: 1px dashed #dde5ee;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  font-family: inherit;
  font-size: 14px;
  line-height: 1.85;
  color: #2c3e50;
  padding: 4px 6px;
}
.doc-input :deep(.el-textarea__inner:hover),
.doc-input :deep(.el-input__wrapper:hover) {
  background: #f6f9fd;
}
.doc-input :deep(.el-textarea__inner:focus),
.doc-input :deep(.el-input__wrapper.is-focus) {
  border: 1px solid #c5d9f1;
  background: #f5f9ff;
  box-shadow: none;
}

/* 饮片处方编辑区 */
.rx-box {
  border: 1px solid #e6ebf2;
  border-radius: 4px;
  padding: 6px 8px 7px;
  background: #fcfdff;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
/* 处置字段下的中药饮片处方 */
.rx-sub {
  margin-top: 8px;
}
.rx-sub-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
  padding-bottom: 4px;
  border-bottom: 1px dashed #e2e8f0;
}
.rx-sub-title {
  flex: none;
  font-size: 12px;
  font-weight: 600;
  color: #33475b;
}
.formula-in {
  flex: 1;
  max-width: 320px;
}
.formula-in :deep(.el-input__wrapper) {
  padding: 0 4px;
}
.rx-edit {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
}
.rx-edit th {
  font-size: 11px;
  font-weight: 600;
  color: #6b7a89;
  text-align: left;
  padding: 3px 4px;
  border-bottom: 1px solid #e6ebf2;
}
.rx-edit td {
  font-size: 12px;
  color: #2c3e50;
  padding: 4px 4px;
  border-bottom: 1px solid #f0f3f7;
  vertical-align: middle;
}
.rx-edit .c-num {
  width: 24px;
  color: #a3aebb;
  font-size: 11px;
  text-align: center;
}
.rx-edit .c-dose {
  width: 112px;
}
.rx-edit .c-range {
  width: 86px;
  font-size: 11px;
  color: #a3aebb;
}
.rx-edit .c-range.over {
  color: #d03b3b;
  font-weight: 600;
}
.rx-edit .c-range.under {
  color: #c98a1c;
  font-weight: 600;
}
.rx-edit .c-rm {
  width: 24px;
  text-align: center;
}
.herb {
  font-size: 13px;
  font-weight: 600;
  color: #1c2b3a;
}
.role {
  display: inline-block;
  margin-left: 4px;
  padding: 0 3px;
  font-size: 10px;
  border-radius: 2px;
  vertical-align: 1px;
}
.r-jun {
  background: #fdeaea;
  color: #c2453c;
}
.r-chen {
  background: #fdf1e2;
  color: #b8761c;
}
.r-zuo {
  background: #e8f1fd;
  color: #2f6fbe;
}
.r-shi {
  background: #eef2f6;
  color: #66788a;
}
.r-jia {
  background: #eaf7ee;
  color: #3a8a54;
}
.origin {
  display: inline-block;
  margin-left: 3px;
  font-size: 10px;
  color: #3a8a54;
}
.alias {
  display: block;
  font-size: 10.5px;
  color: #98a3ae;
  line-height: 1.4;
}
.dose-input {
  width: 92px;
}
.dose-input :deep(.el-input-number__decrease),
.dose-input :deep(.el-input-number__increase) {
  width: 16px;
  font-size: 10px;
}
.dose-input :deep(.el-input__wrapper) {
  padding: 0 18px 0 4px;
  height: 24px;
}
.dose-input :deep(.el-input__inner) {
  font-size: 12px;
  text-align: left;
}
.dose-input.over :deep(.el-input__inner) {
  color: #d03b3b;
  font-weight: 700;
}
.dose-input.under :deep(.el-input__inner) {
  color: #c98a1c;
  font-weight: 700;
}
.rm {
  border: none;
  background: transparent;
  color: #c0c8d2;
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
}
.rm:hover {
  color: #e05b5b;
}
.rx-empty {
  color: #a8b2be;
  font-size: 12.5px;
  padding: 8px 4px;
  line-height: 1.6;
}
.rx-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
}
.add-sel {
  width: 330px;
}
.rx-foot {
  font-size: 11px;
  color: #8b98a5;
}
.rx-warns {
  margin-top: 5px;
}
.warn-item {
  font-size: 11.5px;
  line-height: 1.6;
  padding: 4px 7px;
  border-radius: 3px;
  margin-bottom: 4px;
}
.warn-item.error {
  background: #fef0f0;
  color: #c0392b;
  border: 1px solid #fbd5d5;
}
.warn-item.warn {
  background: #fdf6ec;
  color: #b8741a;
  border: 1px solid #f6e3c5;
}
.doc-sign {
  display: flex;
  justify-content: space-between;
  margin-top: 30px;
  padding-top: 10px;
  border-top: 1px dashed #d8e0ea;
  font-size: 12px;
  color: #6b7a89;
}

/* 悬浮圆球 */
.fab {
  position: fixed;
  right: 26px;
  bottom: 26px;
  z-index: 40;
  width: 66px;
  height: 66px;
  border-radius: 50%;
  border: none;
  cursor: pointer;
  background: radial-gradient(circle at 32% 28%, #63a9f5, #1f6fd0 68%, #17539e);
  color: #fff;
  box-shadow: 0 6px 18px rgba(31, 111, 208, 0.45), 0 0 0 4px rgba(31, 111, 208, 0.12);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  font-size: 10px;
  letter-spacing: 0.5px;
  transition: transform 0.15s, box-shadow 0.15s;
  animation: fab-pulse 2.4s ease-in-out infinite;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}
.fab:hover {
  transform: scale(1.06);
  box-shadow: 0 8px 22px rgba(31, 111, 208, 0.55), 0 0 0 6px rgba(31, 111, 208, 0.18);
}
.fab.dragging {
  cursor: grabbing;
  transform: none;
  transition: none;
}
.fab svg {
  width: 20px;
  height: 20px;
  stroke: #fff;
  stroke-width: 1.8;
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.fab-dot {
  position: absolute;
  top: 4px;
  right: 8px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #ff5b5b;
  border: 2px solid #fff;
  box-sizing: border-box;
}
@keyframes fab-pulse {
  0%,
  100% {
    box-shadow: 0 6px 18px rgba(31, 111, 208, 0.45), 0 0 0 4px rgba(31, 111, 208, 0.12);
  }
  50% {
    box-shadow: 0 6px 18px rgba(31, 111, 208, 0.45), 0 0 0 11px rgba(31, 111, 208, 0.05);
  }
}

/* 悬浮窗（无遮罩、可拖动、可缩放，不阻挡底层病历录入） */
.q-modal {
  position: fixed;
  z-index: 60;
  width: 760px;
  max-width: 100vw;
  max-height: 100vh;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid #cfdcec;
  box-shadow: 0 18px 48px rgba(15, 35, 60, 0.28);
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
/* 八向缩放手柄：四边 + 四角，像桌面窗口一样拖动缩放 */
.q-rz {
  position: absolute;
  z-index: 6;
  touch-action: none;
}
.q-rz:hover {
  background: rgba(31, 111, 208, 0.18);
}
.rz-n {
  top: 0;
  left: 14px;
  right: 14px;
  height: 8px;
  cursor: ns-resize;
}
.rz-s {
  bottom: 0;
  left: 14px;
  right: 14px;
  height: 8px;
  cursor: ns-resize;
}
.rz-e {
  right: 0;
  top: 14px;
  bottom: 14px;
  width: 8px;
  cursor: ew-resize;
}
.rz-w {
  left: 0;
  top: 14px;
  bottom: 14px;
  width: 8px;
  cursor: ew-resize;
}
.rz-ne {
  top: 0;
  right: 0;
  width: 14px;
  height: 14px;
  cursor: nesw-resize;
}
.rz-nw {
  top: 0;
  left: 0;
  width: 14px;
  height: 14px;
  cursor: nwse-resize;
}
.rz-sw {
  bottom: 0;
  left: 0;
  width: 16px;
  height: 16px;
  cursor: nesw-resize;
}
.rz-se {
  bottom: 0;
  right: 0;
  width: 16px;
  height: 16px;
  cursor: nwse-resize;
  background: linear-gradient(135deg, transparent 0 46%, #b9c7d8 46% 53%, transparent 53% 62%, #b9c7d8 62% 69%, transparent 69%);
}
.rz-se:hover {
  background: linear-gradient(135deg, transparent 0 46%, #1f6fd0 46% 53%, transparent 53% 62%, #1f6fd0 62% 69%, transparent 69%);
}
.q-head {
  flex: none;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  padding: 12px 16px 10px;
  background: linear-gradient(90deg, #1f6fd0, #3a8ee6);
  color: #fff;
  cursor: move;
  user-select: none;
  -webkit-user-select: none;
  touch-action: none;
}
.q-modal.dragging .q-head {
  cursor: grabbing;
}
.q-title {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.5px;
}
.q-sub {
  margin-top: 3px;
  font-size: 11.5px;
  opacity: 0.88;
}
.q-close {
  border: none;
  background: transparent;
  color: #fff;
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
  padding: 0 2px;
  opacity: 0.85;
}
.q-close:hover {
  opacity: 1;
}
.q-body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 12px 16px 6px;
  background: #f5f7fb;
}
/* 页面右侧栏：上=诊断，下=开医嘱（仿 HIS 医生站） */
.side-pane {
  flex: 0 0 var(--side-w, 390px);
  width: var(--side-w, 390px);
  min-width: 260px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
}
.side-pane .q-pane {
  flex: none;
  padding: 10px 12px;
  box-shadow: 0 1px 3px rgba(31, 111, 208, 0.06);
}
.side-pane .q-order-pane {
  flex: 1;
  min-height: 0;
}
.side-pane .q-dx-table td {
  padding: 4px;
}
.side-pane .q-order-list {
  min-height: 0;
}
.side-pane .q-order-item {
  padding: 5px 6px;
  font-size: 12.5px;
}
.q-pane {
  flex: none;
  background: #fff;
  border: 1px solid #e1e8f1;
  border-radius: 6px;
  padding: 8px 10px;
}
.q-order-pane {
  flex: 1;
  min-height: 220px;
  display: flex;
  flex-direction: column;
}
.q-pane-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
}
.q-pane-head b {
  font-size: 13px;
  color: #1c2b3a;
}
.q-pane-sub {
  flex: 1;
  min-width: 110px;
  font-size: 11px;
  color: #8b98a5;
}
.q-btn.mini {
  height: 24px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: 3px;
}
/* 诊断 */
.q-dx-ref {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-bottom: 5px;
}
.q-dx-ref-lbl {
  font-size: 11px;
  color: #8b98a5;
}
.q-dx-chip {
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 3px;
  border: 1px solid #e2e8f0;
  background: #f4f7fb;
  color: #4a627a;
  cursor: pointer;
  white-space: nowrap;
}
.q-dx-chip em {
  font-style: normal;
  color: #1f6fd0;
  font-weight: 600;
}
.q-dx-chip.on {
  background: #e3eefc;
  border-color: #9cc1ec;
  color: #1c5fae;
  font-weight: 600;
}
.q-dx-cur {
  font-size: 11px;
  color: #5a6b7d;
  background: #f7f9fc;
  border-radius: 4px;
  padding: 4px 8px;
  margin-bottom: 6px;
}
.q-dx-table {
  width: 100%;
  border-collapse: collapse;
}
.q-dx-table th {
  font-size: 11px;
  font-weight: 600;
  color: #6b7a89;
  text-align: left;
  padding: 4px 4px;
  background: #f4f7fb;
  border-bottom: 1px solid #e2e8f0;
}
.q-dx-table td {
  padding: 3px 4px;
  border-bottom: 1px solid #f0f3f7;
  vertical-align: middle;
}
.q-dx-table .c-no {
  width: 24px;
  text-align: center;
  color: #8b98a5;
  font-size: 11px;
}
.q-dx-table .c-type {
  width: 68px;
}
.q-dx-table .c-rm {
  width: 24px;
  text-align: center;
}
.q-mini-sel {
  height: 26px;
  border: 1px solid #d5dde8;
  border-radius: 3px;
  background: #fff;
  font-size: 12px;
  color: #34495e;
  padding: 0 4px;
  outline: none;
  font-family: inherit;
}
.q-mini-sel:focus {
  border-color: #5fa2e6;
}
.q-mini-inp {
  height: 26px;
  width: 100%;
  min-width: 0;
  border: 1px solid #d5dde8;
  border-radius: 3px;
  padding: 0 6px;
  font-size: 12px;
  color: #2c3e50;
  outline: none;
  background: #fff;
  font-family: inherit;
  box-sizing: border-box;
}
.q-mini-inp:focus {
  border-color: #5fa2e6;
}
.q-dx-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
}
.q-add-btn {
  height: 24px;
  padding: 0 8px;
  font-size: 11.5px;
  border: 1px dashed #a9c9ee;
  border-radius: 3px;
  background: #f5f9ff;
  color: #1f6fd0;
  cursor: pointer;
  white-space: nowrap;
}
.q-add-btn:hover {
  background: #e9f3ff;
}
.q-rm {
  border: none;
  background: transparent;
  color: #b0bac6;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  padding: 0 3px;
}
.q-rm:hover {
  color: #d64545;
}
.q-note-inline {
  flex: 1;
  min-width: 100px;
  font-size: 11px;
  color: #98a3ae;
  word-break: break-all;
}
.q-dx-ck {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  color: #5a6b7d;
  cursor: pointer;
  user-select: none;
}
.q-dx-ck input {
  width: 13px;
  height: 13px;
  margin: 0;
  accent-color: #1f6fd0;
}
/* 开医嘱 */
.q-order-tabs {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
  margin-bottom: 5px;
}
.q-otab {
  font-size: 11.5px;
  padding: 2px 8px;
  border-radius: 3px;
  border: 1px solid #d9e1eb;
  background: #f7f9fc;
  color: #5a6b7d;
  cursor: pointer;
  user-select: none;
}
.q-otab.on {
  background: #1f6fd0;
  border-color: #1f6fd0;
  color: #fff;
  font-weight: 600;
}
.q-otab-all {
  font-size: 11px;
  color: #1f6fd0;
  cursor: pointer;
  margin-left: 2px;
  white-space: nowrap;
}
.q-otab-all:hover {
  text-decoration: underline;
}
.q-search {
  margin-left: auto;
  height: 24px;
  width: 110px;
  border: 1px solid #d5dde8;
  border-radius: 3px;
  padding: 0 6px;
  font-size: 11.5px;
  outline: none;
  box-sizing: border-box;
}
.q-search:focus {
  border-color: #5fa2e6;
}
.q-order-add {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 6px;
}
.q-order-add .q-mini-sel {
  flex: none;
  width: 62px;
}
.q-order-add .q-mini-inp {
  flex: 1;
}
.q-order-list {
  flex: 1;
  min-height: 120px;
  overflow: auto;
  border: 1px solid #eef2f7;
  border-radius: 4px;
  padding: 2px 4px;
  background: #fbfcfe;
}
.q-order-empty {
  font-size: 12px;
  color: #a8b2be;
  text-align: center;
  padding: 18px 0;
}
.q-order-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 5px;
  border-radius: 3px;
  cursor: pointer;
  font-size: 12px;
  color: #34495e;
}
.q-order-item:hover {
  background: #f2f7fd;
}
.q-order-item.on {
  background: #eef6ff;
}
.q-order-item input[type='checkbox'] {
  flex: none;
  width: 13px;
  height: 13px;
  margin: 0;
  accent-color: #1f6fd0;
  cursor: pointer;
}
.q-otype {
  flex: none;
  font-size: 10.5px;
  line-height: 1.5;
  padding: 0 4px;
  border-radius: 2px;
  border: 1px solid;
}
.o-chk .q-otype {
  background: #eef4fc;
  border-color: #cfe0f6;
  color: #2f6cb8;
}
.o-lab .q-otype {
  background: #f4f1fb;
  border-color: #e0d7f3;
  color: #6a5a95;
}
.o-west .q-otype {
  background: #fdf1e4;
  border-color: #f3ddc0;
  color: #b8761c;
}
.o-tcm .q-otype {
  background: #eaf7ee;
  border-color: #cfe8d7;
  color: #35794a;
}
.q-oname {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.q-oname em {
  font-style: normal;
  font-size: 11px;
  color: #8b98a5;
}
.q-order-foot {
  flex: none;
  margin-top: 5px;
  font-size: 11px;
  color: #98a3ae;
}
.q-block {
  background: #fff;
  border: 1px solid #e1e8f1;
  border-radius: 6px;
  padding: 10px 12px 9px;
  margin-bottom: 10px;
  transition: border-color 0.15s, opacity 0.15s;
}
.q-block.off {
  opacity: 0.55;
  background: #fafbfd;
}
.q-bhead {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 6px;
}
.q-bhead :deep(.el-checkbox__label) {
  font-size: 13px;
  color: #1c2b3a;
}
.q-src {
  font-size: 11px;
  color: #8b98a5;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.q-raw {
  font-size: 13px;
  line-height: 1.75;
  color: #2c3e50;
  background: #f7f9fc;
  border-radius: 4px;
  padding: 7px 9px;
}
.q-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-top: 6px;
}
.q-chips-lbl {
  font-size: 11px;
  color: #8b98a5;
  margin-right: 2px;
}
.q-chip {
  font-size: 11px;
  line-height: 1.7;
  padding: 0 5px;
  border-radius: 3px;
  background: #eef4fc;
  border: 1px solid #d9e6f7;
  color: #35608e;
  white-space: nowrap;
}
.q-chip.t {
  background: #f4f1fb;
  border-color: #e4dcf5;
  color: #6a5a95;
}
.q-chip.g {
  background: #eaf7ee;
  border-color: #cfe8d7;
  color: #35794a;
}
/* 逐项勾选（症状 / 药味） */
.q-pick {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  line-height: 1.7;
  padding: 0 6px 0 4px;
  border-radius: 3px;
  background: #f4f7fb;
  border: 1px solid #e2e8f0;
  color: #7a8794;
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
  transition: background 0.12s, border-color 0.12s, color 0.12s;
}
.q-pick:hover {
  border-color: #b9cde6;
}
.q-pick input,
.q-rx-table .c-pick input {
  width: 13px;
  height: 13px;
  margin: 0;
  accent-color: #1f6fd0;
  cursor: pointer;
}
.q-pick.on {
  background: #e3eefc;
  border-color: #9cc1ec;
  color: #1c5fae;
  font-weight: 600;
}
.q-top {
  border: 1px solid #e4e9f0;
  border-radius: 5px;
  padding: 6px 9px;
  margin-bottom: 6px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.q-top:hover {
  border-color: #a9c9ee;
}
.q-top.on {
  border-color: #5fa2e6;
  background: #f3f8ff;
}
.q-top-line {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #1c2b3a;
}
.q-radio {
  flex: none;
  width: 11px;
  height: 11px;
  border-radius: 50%;
  border: 1.5px solid #b7c4d3;
  background: #fff;
  box-sizing: border-box;
}
.q-top.on .q-radio {
  border-color: #1f6fd0;
  border-width: 3px;
}
.q-rank {
  flex: none;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #e8eef6;
  color: #5a6b7d;
  font-size: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.q-top.on .q-rank {
  background: #1f6fd0;
  color: #fff;
}
.q-cat {
  font-size: 11px;
  color: #98a3ae;
}
.q-score {
  margin-left: auto;
  font-size: 12px;
  font-weight: 700;
  color: #1f6fd0;
}
.q-top-sub {
  margin: 3px 0 4px 23px;
  font-size: 11.5px;
  color: #5a6b7d;
}
.q-ev {
  margin-left: 23px;
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}
.q-ev .q-chip {
  font-size: 10.5px;
  padding: 0 4px;
  background: #f2f6fb;
  border-color: #e2eaf3;
  color: #4a627a;
}
.q-conflict {
  margin: 4px 0 0 23px;
  font-size: 11px;
  color: #c45656;
}
.q-rx-sum {
  font-size: 12.5px;
  line-height: 1.75;
  color: #2c3e50;
  background: #f7f9fc;
  border-radius: 4px;
  padding: 6px 9px;
  margin-bottom: 6px;
  word-break: break-all;
}
.q-rx-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 2px;
}
.q-rx-table th {
  font-size: 11px;
  font-weight: 600;
  color: #6b7a89;
  text-align: left;
  padding: 4px 5px;
  background: #f4f7fb;
  border-bottom: 1px solid #e2e8f0;
}
.q-rx-table td {
  font-size: 12px;
  color: #2c3e50;
  padding: 4px 5px;
  border-bottom: 1px solid #f0f3f7;
  vertical-align: top;
}
.q-rx-table .w-48 {
  width: 52px;
}
.q-rx-table .w-56 {
  width: 56px;
}
.q-rx-table .c-pick {
  width: 26px;
  padding-right: 0;
  text-align: center;
}
.q-rx-table tbody tr {
  cursor: default;
  transition: background 0.12s;
}
.q-rx-table tbody tr:hover td {
  background: #f6f9fd;
}
.q-rx-table tbody tr.picked td {
  background: #f2f8ff;
}
.q-rx-table tbody tr.picked td:first-child {
  box-shadow: inset 2px 0 0 #5fa2e6;
}
.q-rx-empty {
  color: #a8b2be;
}
.q-rx-table .q-eff {
  color: #7a8794;
  font-size: 11px;
}
.q-tag {
  display: inline-block;
  margin-left: 3px;
  padding: 0 3px;
  font-size: 10px;
  border-radius: 2px;
  background: #eaf7ee;
  color: #35794a;
  vertical-align: 1px;
}
.q-tag.red {
  background: #fdeaea;
  color: #c2453c;
}
.q-tag.warn {
  background: #fdf1e2;
  color: #b8761c;
}
.q-mods {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-top: 6px;
}
.q-warns {
  margin-top: 6px;
}
.q-note {
  margin-top: 7px;
  font-size: 11px;
  color: #98a3ae;
}
.q-disclaimer {
  margin-top: 4px;
  font-size: 10.5px;
  line-height: 1.6;
  color: #aab4bf;
}
.q-foot {
  flex: none;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 30px 10px 16px;
  border-top: 1px solid #e6ebf2;
  background: #fff;
}
.q-foot-tip {
  flex: 1;
  font-size: 11px;
  color: #98a3ae;
}
.q-btn {
  height: 30px;
  padding: 0 14px;
  font-size: 12.5px;
  border-radius: 4px;
  border: 1px solid #c9d4e2;
  background: #fff;
  color: #4a5663;
  cursor: pointer;
}
.q-btn:hover {
  border-color: #1f6fd0;
  color: #1f6fd0;
}
.q-btn.primary {
  background: #1f6fd0;
  border-color: #1f6fd0;
  color: #fff;
}
.q-btn.primary:hover {
  background: #1a60b8;
  color: #fff;
}
.q-btn.primary:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.q-btn.all {
  border-color: #3e9b57;
  color: #2f7c46;
  background: #f1faf4;
}
.q-btn.all:hover {
  background: #e2f5e9;
  color: #2f7c46;
}
</style>
