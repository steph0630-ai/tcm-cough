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
const quoteSize = reactive({ w: 760, h: 0 }) // h=0 表示高度自适应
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

// 电子病历：进入时全部为空，由医生填写或从手机端结果引用
const form = reactive({
  chief_complaint: '',
  present_illness: '',
  tongue_pulse: '',
  final_syndrome: '',
  treatment: '',
  formula: ''
})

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

async function load() {
  loading.value = true
  try {
    const d = await api.preconsultDetail(props.preconsultId)
    detail.value = d
    if (d.status === 'archived' && d.emr_id) {
      emr.value = await api.getEmr(d.emr_id)
      applyEmr(emr.value)
    } else {
      emr.value = null
      clearForm()
    }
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

// 舌脉类症状（来自 Top 候选证据链的 type=舌脉），引用时单独填入舌象脉象字段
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
}

function selectTop(idx) {
  if (quoteIdx.value === idx) return
  quoteIdx.value = idx
  herbPick.value = allHerbNames()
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
    if (tp.length) form.tongue_pulse = tp.join('、')
    done.push(`症状 ${useSym.length} 项`)
  }
  if (useDx) {
    form.final_syndrome = t.syndrome || ''
    form.treatment = t.treatment || ''
    form.formula = t.formula || ''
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
    // 主诉 / 现病史 / 舌脉不属于审核字段，归档后再写一次病历，保证文书与页面一致
    await api.saveEmr({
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
    })
    ElMessage.success('已归档并生成门诊病历')
    await load()
    emit('archived', res.emr_id)
  } finally {
    submitting.value = false
  }
}

async function saveEmr() {
  saving.value = true
  try {
    emr.value = await api.saveEmr({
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
    })
    ElMessage.success('病历已保存')
  } finally {
    saving.value = false
  }
}

function doPrint() {
  window.print()
}

onMounted(() => {
  load()
  loadHerbs()
  window.addEventListener('resize', onWinResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWinResize)
  window.removeEventListener('pointermove', onFabMove)
  window.removeEventListener('pointerup', onFabUp)
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', onResizeUp)
  window.removeEventListener('pointermove', onQuoteDragMove)
  window.removeEventListener('pointerup', onQuoteDragUp)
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
        <el-button v-if="!archived" size="small" type="success" :loading="submitting" @click="archive">提交归档</el-button>
        <el-button v-else size="small" type="primary" :loading="saving" @click="saveEmr">保存病历</el-button>
      </div>
    </div>

    <div v-if="detail" class="wb-body">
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
              科室：呼吸内科（中医）　病历号：{{ emr?.id ?? '待生成' }}　状态：{{ archived ? '已归档' : '待归档' }}　仅供科研演示
            </div>

            <div class="doc-row">
              <label>中医诊断</label>
              <div class="body ro">
                咳嗽病 · <b :class="{ empty: !form.final_syndrome }">{{ form.final_syndrome || '（待填写）' }}</b>
              </div>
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
              <label>舌象脉象</label>
              <div class="body">
                <el-input
                  v-model="form.tongue_pulse"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 1 }"
                  resize="none"
                  placeholder="舌象、脉象"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>中医辨证<em v-if="isEdited('syndrome')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.final_syndrome" class="doc-input" placeholder="证型，如：风寒袭肺证" />
              </div>
            </div>

            <div class="doc-row">
              <label>治法<em v-if="isEdited('treatment')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.treatment" class="doc-input" placeholder="治法，如：疏风散寒，宣肺止咳" />
              </div>
            </div>

            <div class="doc-row">
              <label>方剂<em v-if="isEdited('formula')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.formula" class="doc-input" placeholder="代表方，如：三拗汤合止嗽散" />
              </div>
            </div>

            <div class="doc-row">
              <label>饮片处方<em v-if="isEdited('prescription')" class="mod-dot">已改</em></label>
              <div class="body">
                <div class="rx-box">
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
            <div class="q-note">引用后填入病历：主诉、现病史（所选症状）；舌象脉象类症状填入舌象脉象</div>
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
            <div class="q-note">引用后填入病历：中医辨证、治法、方剂</div>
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
  gap: 8px;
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
