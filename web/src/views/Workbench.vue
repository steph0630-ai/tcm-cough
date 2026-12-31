<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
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

// ---------------- 右侧「开医嘱」：输入名称查库 → 点击结果自动写入病历「处置」 ----------------
const ORDER_TYPES = ['检查', '检验', '西药', '中药']
const ORDER_CLASS = { 检查: 'chk', 检验: 'lab', 西药: 'west', 中药: 'tcm' }
// 医嘱字典库：由后端 /doctor/orders 下发（data/orders.json：检查 / 检验 / 西药 / 中药）
// FALLBACK_ORDERS 仅在接口不可用时兜底，保证离线也能开立最常用的几项
const FALLBACK_ORDERS = [
  { id: 'chk-dr', type: '检查', name: '胸部正位片（DR）', detail: '', kw: '胸片 X线 拍片 胸透' },
  { id: 'chk-ct', type: '检查', name: '胸部 CT 平扫', detail: '', kw: '胸片 CT 影像' },
  { id: 'chk-pft', type: '检查', name: '肺功能检查', detail: '', kw: '肺功能 通气' },
  { id: 'chk-ecg', type: '检查', name: '心电图', detail: '', kw: '心电 ECG' },
  { id: 'lab-cbc', type: '检验', name: '血常规', detail: '', kw: '血象 白细胞 化验' },
  { id: 'lab-crp', type: '检验', name: 'C 反应蛋白（CRP）', detail: '', kw: 'CRP 炎症 化验' },
  { id: 'west-ambroxol', type: '西药', name: '盐酸氨溴索片 30mg', detail: '口服 30mg 每日3次', kw: '氨溴索 化痰 祛痰 黏液' },
  { id: 'west-methoxyphenamine', type: '西药', name: '复方甲氧那明胶囊', detail: '口服 2粒 每日3次', kw: '甲氧那明 止咳 平喘' }
]
const orderDict = ref([]) // 后端医嘱字典全量
const orderLibReady = ref(false)
const orderLib = computed(() => (orderDict.value.length ? orderDict.value : FALLBACK_ORDERS))
const extraOrders = ref([])
const orderKw = ref('')
const orderPick = ref([]) // 当前已开医嘱 id
const orderUsage = ref({}) // id → 医生自己填写的用法用量 / 备注（不由字典库自带）
const openedShow = ref(false) // 点击病历「处置」框时，开医嘱面板显示已开医嘱列表
// 点击搜索结果后弹出的「填用法」小框：给药途径 / 频次 下拉选择，剂量由医生自己填数字（后缀单位默认 mg）
// 三种模式：西药/中成药 = 途径+剂量+频次；中药饮片（tcm-rx）= 煎服法+每日几剂+共几剂；检查/检验 = 备注文本
const orderAsk = ref(null)
const orderAskUsage = ref('') // 文本模式：检查/检验备注
const orderAskInput = ref(null)
const orderAskIsLab = computed(() => orderAsk.value && ['检查', '检验'].includes(orderAsk.value.type))
// 中药：整张饮片处方（tcm-rx）与单味中药饮片（herb: true，来自后端药材库）都走煎服法弹框
const orderAskIsHerb = computed(() => !!orderAsk.value && (orderAsk.value.id === 'tcm-rx' || orderAsk.value.herb === true))
const orderAskIsHerbSingle = computed(() => !!orderAsk.value && orderAsk.value.id !== 'tcm-rx' && orderAsk.value.herb === true)
const orderAskIsText = computed(() => orderAskIsLab.value)
// 单味饮片弹框里的药典用量/煎法提示（仅提示，不自动写入）
const orderAskHerbHint = computed(() => (orderAskIsHerbSingle.value ? orderAsk.value.hint || '' : ''))
// 给药途径
const USAGE_ROUTES = ['口服', '静脉滴注', '静脉推注', '肌内注射', '皮下注射', '雾化吸入', '吸入', '舌下含服', '含服', '嚼服', '外用', '滴眼', '滴耳', '滴鼻', '喷雾', '直肠给药', '鼻饲']
// 剂量单位（默认 mg）
const USAGE_UNITS = ['mg', 'g', 'ml', 'μg', 'IU', '片', '粒', '袋', '支', '揿', '吸', '喷', '滴', '丸', '包']
// 频次
const USAGE_FREQS = ['每日1次', '每日2次', '每日3次', '每日4次', '每4小时1次', '每6小时1次', '每8小时1次', '每12小时1次', '每晚1次', '每晨1次', '隔日1次', '每周1次', '必要时', '即刻', '单次']
// 中药饮片：煎服法（给药途径）与服用频次
const USAGE_ROUTES_HERB = ['水煎服', '浓煎服', '代茶饮', '冲服', '外用熏洗', '鼻饲']
const USAGE_FREQS_HERB = ['每日一剂', '每日一剂分2次服', '每日一剂分3次服', '每日2剂', '隔日一剂']
const orderAskForm = reactive({ route: '口服', dose: '', unit: 'mg', freq: '', amount: '', note: '' })
const orderParts = ref({}) // id → { route, dose, unit, freq, note }，结构化用法（随 orders.usage 落库）

// 结构化的用法组成字符串：如「口服 30mg 每日3次，共3天」
function composeUsage(p) {
  const bits = []
  if (p.route) bits.push(p.route)
  const dose = (p.dose || '').trim()
  if (dose) bits.push(`${dose}${p.unit || 'mg'}`)
  if (p.freq) bits.push(p.freq)
  let txt = bits.join(' ')
  const note = (p.note || '').trim()
  if (note) txt += (txt ? '，' : '') + note
  return txt
}

// 中药饮片用法：如「水煎服，每日一剂，共7剂」；dose 字段表示剂数
function composeHerbUsage(p) {
  const bits = []
  if (p.route) bits.push(p.route)
  if (p.freq) bits.push(p.freq)
  let txt = bits.join('，')
  const doses = (p.dose || '').trim()
  if (doses) txt += `${txt ? '，' : ''}共${doses}剂`
  const note = (p.note || '').trim().replace(/^[，,、\s]+/, '')
  if (note) txt += (txt ? '，' : '') + note
  return txt
}

// 中药饮片：从已有用法文本还原结构化字段（兼容旧病历「水煎服，每日一剂，共7剂（9味）」）
function parseHerbUsage(text) {
  const out = { route: '', dose: '', unit: '剂', freq: '', note: '' }
  let rest = (text || '').trim()
  if (!rest) return out
  // 旧版自动附加的药味数提示「（10味）」不属于医生备注，先剔除
  rest = rest.replace(/[（(]\s*\d+\s*味\s*[）)]\s*$/g, '').trim()
  rest = rest.replace(/[，,、\s]+$/, '').trim()
  for (const r of [...USAGE_ROUTES_HERB].sort((a, b) => b.length - a.length)) {
    if (rest.startsWith(r)) {
      out.route = r
      rest = rest.slice(r.length).replace(/^[，,、\s]+/, '').trim()
      break
    }
  }
  for (const f of [...USAGE_FREQS_HERB].sort((a, b) => b.length - a.length)) {
    if (rest.includes(f)) {
      out.freq = f
      rest = rest.replace(f, '').replace(/^[，,、\s]+/, '').trim()
      break
    }
  }
  const dm = rest.match(/共\s*(\d+)\s*剂/)
  if (dm) {
    out.dose = dm[1]
    rest = rest.replace(dm[0], '').replace(/^[，,、\s]+/, '').trim()
  }
  out.note = rest.replace(/^[，,、\s]+/, '').trim()
  return out
}

// 单味中药饮片：如「10g，水煎服，每日一剂，共5剂」；dose 为单剂用量，amount 为剂数
function composeHerbDoseUsage(p) {
  const bits = []
  const dose = (p.dose || '').trim()
  if (dose) bits.push(`${dose}${p.unit || 'g'}`)
  if (p.route) bits.push(p.route)
  if (p.freq) bits.push(p.freq)
  const amount = (p.amount || '').trim()
  if (amount) bits.push(`共${amount}剂`)
  const note = (p.note || '').trim().replace(/^[，,、\s]+/, '')
  if (note) bits.push(note)
  return bits.join('，')
}

// 单味中药饮片：从已有用法文本还原（兼容「10g，水煎服，每日一剂，共5剂」）
function parseHerbDoseUsage(text) {
  const out = { route: '', dose: '', unit: 'g', freq: '', amount: '', note: '' }
  let rest = (text || '').trim()
  if (!rest) return out
  const dm = rest.match(/^(\d+(?:\.\d+)?(?:\s*[-~～]\s*\d+(?:\.\d+)?)?)\s*(g|克|mg)?/)
  if (dm) {
    out.dose = dm[1].replace(/\s+/g, '')
    out.unit = dm[2] === '克' ? 'g' : dm[2] || 'g'
    rest = rest.slice(dm[0].length).replace(/^[，,、\s]+/, '').trim()
  }
  for (const r of [...USAGE_ROUTES_HERB].sort((a, b) => b.length - a.length)) {
    if (rest.includes(r)) {
      out.route = r
      rest = rest.replace(r, '').replace(/^[，,、\s]+/, '').trim()
      break
    }
  }
  for (const f of [...USAGE_FREQS_HERB].sort((a, b) => b.length - a.length)) {
    if (rest.includes(f)) {
      out.freq = f
      rest = rest.replace(f, '').replace(/^[，,、\s]+/, '').trim()
      break
    }
  }
  const am = rest.match(/共\s*(\d+)\s*剂/)
  if (am) {
    out.amount = am[1]
    rest = rest.replace(am[0], '').replace(/^[，,、\s]+/, '').trim()
  }
  out.note = rest.replace(/^[，,、\s]+/, '').trim()
  return out
}

// 从已有用法文本里还原结构化字段（兼容历史病历只存了 detail 字符串的情况）
function parseUsage(text) {
  const out = { route: '', dose: '', unit: 'mg', freq: '', note: '' }
  let rest = (text || '').trim()
  if (!rest) return out
  for (const r of [...USAGE_ROUTES].sort((a, b) => b.length - a.length)) {
    if (rest.startsWith(r)) {
      out.route = r
      rest = rest.slice(r.length).trim()
      break
    }
  }
  const m = rest.match(/^(\d+(?:\.\d+)?(?:\s*[-~～]\s*\d+(?:\.\d+)?)?)\s*([a-zA-Zμ]+|片|粒|袋|支|揿|吸|喷|滴|丸|包)?/)
  if (m) {
    out.dose = m[1].replace(/\s+/g, '')
    if (m[2] && USAGE_UNITS.includes(m[2])) out.unit = m[2]
    rest = rest.slice(m[0].length).trim()
  }
  for (const f of [...USAGE_FREQS].sort((a, b) => b.length - a.length)) {
    if (rest.includes(f)) {
      out.freq = f
      rest = rest.replace(f, '').replace(/^[，,、\s]+/, '').trim()
      break
    }
  }
  out.note = rest.replace(/^[，,、\s]+/, '').trim()
  return out
}

async function loadOrders() {
  try {
    const d = await api.orders({ limit: 200 })
    orderDict.value = d.items || []
    orderLibReady.value = orderDict.value.length > 0
  } catch {
    orderDict.value = []
    orderLibReady.value = false
  }
}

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
// 医嘱名称全局去重（同名检查/药品只保留一条，搜索时自动带出所属类型）
// 用法用量一律取医生自己填写的（orderUsage），字典库自带的 detail 只作检索资料，不写入病历
const orderList = computed(() => {
  const seen = new Set()
  return [tcmOrder.value, ...orderLib.value, ...extraOrders.value]
    .map((o) => ({ ...o, detail: o.id === 'tcm-rx' ? orderUsage.value[o.id] || o.detail : orderUsage.value[o.id] || '' }))
    .filter((o) => {
      const key = o.name.trim()
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
})
// 搜索建议：输入关键字查库（与后端 _score 一致的匹配规则），名称精确 > 前缀 > 包含 > 别名 > 用法 > 类型
const suggestOrders = computed(() => {
  const raw = orderKw.value.trim().toLowerCase()
  if (!raw) return []
  const tokens = raw.split(/\s+/).filter(Boolean)
  const hits = []
  for (const o of orderList.value) {
    const name = (o.name || '').toLowerCase()
    const kw = (o.kw || '').toLowerCase()
    const detail = (o.detail || '').toLowerCase()
    let score = 0
    let ok = true
    for (const t of tokens) {
      if (name === t) score += 100
      else if (name.startsWith(t)) score += 50
      else if (name.includes(t)) score += 30
      else if (kw.includes(t)) score += 15
      else if (detail.includes(t)) score += 8
      else if (o.type.includes(t)) score += 5
      else {
        ok = false
        break
      }
    }
    if (ok) hits.push([score, o])
  }
  return hits
    .sort((a, b) => b[0] - a[0])
    .slice(0, 20)
    .map((x) => x[1])
})

// 已开医嘱（按 检查 / 检验 / 西药 / 中药 顺序）
const pickedOrders = computed(() =>
  ORDER_TYPES.flatMap((t) => orderList.value.filter((o) => o.type === t && orderPick.value.includes(o.id)))
)

// 由已开医嘱生成病历「处置」文本：按 检查 / 检验 / 西药 / 中药 抬头分段
function rebuildDisposal() {
  const picked = pickedOrders.value
  if (!picked.length) {
    form.disposal = ''
    return
  }
  const blocks = []
  for (const g of ORDER_TYPES) {
    const arr = picked.filter((o) => o.type === g)
    if (!arr.length) continue
    const lines = arr.map((o, i) => `${i + 1}. ${o.name}${o.detail ? '　' + o.detail : ''}`)
    blocks.push(`${g}：\n${lines.join('\n')}`)
  }
  form.disposal = blocks.join('\n')
}

// 预览：将写入病历「处置」的用法文本
const orderAskPreview = computed(() => {
  if (!orderAsk.value) return ''
  if (orderAskIsText.value) return orderAskUsage.value.trim()
  if (orderAskIsHerbSingle.value) return composeHerbDoseUsage(orderAskForm)
  if (orderAskIsHerb.value) return composeHerbUsage(orderAskForm)
  return composeUsage(orderAskForm)
})

// 点击搜索结果：先弹框让医生选用法（途径/剂量/频次），确认后才开立并写入病历「处置」
function askOrder(o) {
  if (!o) return
  orderAsk.value = o
  const cur = o.id === 'tcm-rx' ? orderUsage.value[o.id] || o.detail || '' : orderUsage.value[o.id] || ''
  orderAskUsage.value = cur
  if (orderAskIsHerbSingle.value) {
    // 单味中药饮片：单剂用量(g) + 煎服法 + 剂数 + 频次（默认水煎服/每日一剂，用量与剂数留空由医生填）
    Object.assign(orderAskForm, { route: '水煎服', dose: '', unit: 'g', freq: '每日一剂', amount: '', note: '' })
    if (cur) {
      const p = orderParts.value[o.id] || parseHerbDoseUsage(cur)
      Object.assign(orderAskForm, {
        route: p.route || '水煎服',
        dose: p.dose || '',
        unit: 'g',
        freq: p.freq || '每日一剂',
        amount: p.amount || '',
        note: p.note || ''
      })
    }
  } else if (orderAskIsHerb.value) {
    // 中药饮片处方：煎服法 + 频次 + 剂数（默认水煎服/每日一剂，剂数留空由医生填）
    Object.assign(orderAskForm, { route: '水煎服', dose: '', unit: '剂', freq: '每日一剂', amount: '', note: '' })
    if (cur) {
      const p = orderParts.value[o.id] || parseHerbUsage(cur)
      Object.assign(orderAskForm, {
        route: p.route || '水煎服',
        dose: p.dose || '',
        unit: '剂',
        freq: p.freq || '每日一剂',
        amount: '',
        note: p.note || ''
      })
    }
  } else {
    Object.assign(orderAskForm, { route: '口服', dose: '', unit: 'mg', freq: '', amount: '', note: '' })
    if (cur && !orderAskIsText.value) {
      // 再次点击已开项目：回填之前选的用法，便于修改；首次开立时剂量/频次留空，不自带
      const p = orderParts.value[o.id] || parseUsage(cur)
      Object.assign(orderAskForm, {
        route: p.route || '口服',
        dose: p.dose || '',
        unit: p.unit || 'mg',
        freq: p.freq || '',
        note: p.note || ''
      })
    }
  }
  nextTick(() => {
    if (orderAskInput.value) {
      orderAskInput.value.focus()
      orderAskInput.value.select()
    }
  })
}

function cancelAsk() {
  orderAsk.value = null
  orderAskUsage.value = ''
}

function confirmAsk() {
  const o = orderAsk.value
  if (!o) return
  let usage = ''
  if (orderAskIsText.value) {
    // 检查/检验：备注选填
    usage = orderAskUsage.value.trim()
  } else if (orderAskIsHerbSingle.value) {
    // 单味中药饮片：单剂用量必填（数字，g），煎服法/频次必选，剂数选填（整数）
    const dose = orderAskForm.dose.trim()
    if (!dose) {
      ElMessage.warning('请填写单剂用量（数字，如 10）')
      return
    }
    if (!/^\d+(\.\d+)?(\s*[-~～]\s*\d+(\.\d+)?)?$/.test(dose)) {
      ElMessage.warning('用量请填写数字，如 10 或 3~10')
      return
    }
    const amount = orderAskForm.amount.trim()
    if (amount && !/^\d+$/.test(amount)) {
      ElMessage.warning('剂数请填写整数，如 5')
      return
    }
    if (!orderAskForm.route) {
      ElMessage.warning('请选择煎服法')
      return
    }
    if (!orderAskForm.freq) {
      ElMessage.warning('请选择服用频次')
      return
    }
    orderParts.value = { ...orderParts.value, [o.id]: { ...orderAskForm } }
    usage = composeHerbDoseUsage(orderAskForm)
  } else if (orderAskIsHerb.value) {
    // 中药饮片处方：煎服法 + 频次必选，剂数选填（整数）
    const doses = orderAskForm.dose.trim()
    if (doses && !/^\d+$/.test(doses)) {
      ElMessage.warning('剂数请填写整数，如 7')
      return
    }
    if (!orderAskForm.route) {
      ElMessage.warning('请选择煎服法')
      return
    }
    if (!orderAskForm.freq) {
      ElMessage.warning('请选择服用频次')
      return
    }
    orderParts.value = { ...orderParts.value, [o.id]: { ...orderAskForm } }
    usage = composeHerbUsage(orderAskForm)
  } else {
    const dose = orderAskForm.dose.trim()
    if (!dose) {
      ElMessage.warning('请填写剂量（数字，如 30 或 0.5~1）')
      return
    }
    if (!/^\d+(\.\d+)?(\s*[-~～]\s*\d+(\.\d+)?)?$/.test(dose)) {
      ElMessage.warning('剂量请填写数字，如 30 或 0.5~1')
      return
    }
    if (!orderAskForm.route) {
      ElMessage.warning('请选择给药途径')
      return
    }
    if (!orderAskForm.freq) {
      ElMessage.warning('请选择频次')
      return
    }
    orderParts.value = { ...orderParts.value, [o.id]: { ...orderAskForm } }
    usage = composeUsage(orderAskForm)
  }
  orderUsage.value = { ...orderUsage.value, [o.id]: usage }
  if (!orderPick.value.includes(o.id)) orderPick.value = [...orderPick.value, o.id]
  rebuildDisposal()
  orderAsk.value = null
  orderAskUsage.value = ''
  orderKw.value = ''
  ElMessage.success(`已开立：${o.name}（${o.type}），已写入病历「处置」`)
}

// 取消勾选：从已开医嘱与病历「处置」中移除
function removeOrder(id) {
  orderPick.value = orderPick.value.filter((x) => x !== id)
  rebuildDisposal()
}

function toggleOrderPick(id) {
  if (orderPick.value.includes(id)) {
    removeOrder(id)
  } else {
    orderPick.value = [...orderPick.value, id]
    rebuildDisposal()
  }
}

// 点击病历「处置」框：开医嘱面板切换为已开医嘱列表
function onDisposalFocus() {
  openedShow.value = true
  orderKw.value = ''
}

// 点击「处置」「开医嘱」及「改用法」弹框以外的区域时，收起已开列表
function onDocDown(e) {
  if (!openedShow.value) return
  const t = e.target
  if (t && t.closest && (t.closest('.q-order-pane') || t.closest('.disposal-row') || t.closest('.ord-dlg'))) return
  openedShow.value = false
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
  // 回填已开医嘱（点击「处置」框时可看到并取消勾选）
  orderPick.value = []
  extraOrders.value = []
  orderUsage.value = {}
  orderParts.value = {}
  const ords = rx.orders || []
  for (const o of ords) {
    if (!o || !o.id) continue
    orderPick.value.push(o.id)
    if (o.id !== 'tcm-rx') {
      orderUsage.value[o.id] = o.detail || ''
      if (o.usage && typeof o.usage === 'object') orderParts.value[o.id] = { ...o.usage }
    }
    if (o.id !== 'tcm-rx' && !orderList.value.some((x) => x.id === o.id)) {
      extraOrders.value.push({
        id: o.id,
        type: o.type || '西药',
        name: o.name || '',
        detail: o.detail || '',
        custom: true
      })
    }
  }
  // 兼容旧病历：未记录 orders 时按「处置」文本里的名称还原已开项目
  if (!ords.length && form.disposal) {
    for (const o of orderList.value) {
      const hit =
        o.id === 'tcm-rx'
          ? !!(form.formula && form.disposal.includes(form.formula))
          : form.disposal.includes(o.name)
      if (hit && !orderPick.value.includes(o.id)) orderPick.value.push(o.id)
    }
  }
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
      summary: rxSummary(),
      orders: pickedOrders.value.map((o) => ({
        id: o.id,
        type: o.type,
        name: o.name,
        detail: o.detail || '',
        ...(orderParts.value[o.id] ? { usage: orderParts.value[o.id] } : {})
      }))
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
const symptomList = computed(() => matchedAll.value)
const rxList = computed(() => quotedRx.value.items || [])

function allHerbNames() {
  return rxList.value.map((i) => i.herb)
}

const symptomAll = computed(() => symptomList.value.length > 0 && symptomPick.value.length === symptomList.value.length)
const symptomIndet = computed(() => symptomPick.value.length > 0 && symptomPick.value.length < symptomList.value.length)
const herbAll = computed(() => {
  const all = allHerbNames()
  return all.length > 0 && herbPick.value.length === all.length
})
const herbIndet = computed(() => herbPick.value.length > 0 && herbPick.value.length < allHerbNames().length)
const selectedRxSummary = computed(() =>
  rxList.value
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
  symptomPick.value = val ? [...symptomList.value] : []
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
  const allHerbs = rxList.value
  const useSym = all
    ? [...symptomList.value]
    : symptomList.value.filter((w) => symptomPick.value.includes(w))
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
    // 引用药方后自动开立中药医嘱，并同步写入病历「处置」
    if (!orderPick.value.includes('tcm-rx')) orderPick.value = [...orderPick.value, 'tcm-rx']
    rebuildDisposal()
    done.push(`方药 ${chosen.length} 味`)
  }
  // 已开医嘱与病历「处置」保持同步（如中药医嘱名称随方剂变化）
  if (orderPick.value.length) rebuildDisposal()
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
  loadOrders()
  window.addEventListener('resize', onWinResize)
  window.addEventListener('pagehide', flushOnUnload)
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('mousedown', onDocDown)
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
  window.removeEventListener('mousedown', onDocDown)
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

            <div class="doc-row disposal-row">
              <label>处置</label>
              <div class="body">
                <el-input
                  v-model="form.disposal"
                  class="doc-input"
                  type="textarea"
                  :autosize="{ minRows: 3 }"
                  resize="none"
                  placeholder="在右侧「开医嘱」输入名称检索并点击结果，会自动写入此处；点击此框可在右侧查看并取消已开医嘱"
                  @focus="onDisposalFocus"
                />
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

        <!-- 开医嘱：输入名称查库 → 点击结果弹出「填用法」小框 → 确认后写入病历「处置」 -->
        <section class="q-pane q-order-pane side-orders">
          <div class="q-pane-head">
            <b>开医嘱</b>
            <span class="q-pane-sub">输入药名 / 检查 / 检验检索，点击结果填写用法后带入病历「处置」</span>
            <span v-if="orderLibReady" class="q-lib-badge" :title="`后端医嘱字典库：检查 / 检验 / 西药 / 中成药 / 单味中药饮片 共 ${orderDict.length} 项`">字典库 {{ orderDict.length }} 项</span>
          </div>
          <div class="q-order-search">
            <input
              v-model="orderKw"
              class="q-search"
              placeholder="输入名称，如：胸片、血常规、氨溴索、麻黄"
              @focus="openedShow = false"
            />
            <span v-if="orderKw" class="q-otab-all" @click="orderKw = ''">清空</span>
          </div>

          <!-- 搜索结果：只显示项目名，点击弹框由医生自己填用法 -->
          <div v-if="orderKw.trim()" class="q-order-list">
            <div v-if="!suggestOrders.length" class="q-order-empty">
              未找到「{{ orderKw.trim() }}」相关项目（可试：胸片、血常规、氨溴索、麻黄）
            </div>
            <div
              v-for="o in suggestOrders"
              :key="o.id"
              class="q-order-item sug"
              :class="['o-' + ORDER_CLASS[o.type], { on: orderPick.includes(o.id) }]"
              :title="orderPick.includes(o.id) ? '已开立，点击可修改用法用量' : '点击后填写用法用量，确认即写入病历「处置」'"
              @mousedown.prevent="askOrder(o)"
            >
              <span class="q-otype">{{ o.type }}</span>
              <span class="q-oname">{{ o.name }}<i v-if="o.herb" class="q-herb-tag">饮片</i></span>
              <span class="q-sug-act">{{ orderPick.includes(o.id) ? '已开 · 改用法' : '＋ 开立' }}</span>
            </div>
          </div>

          <!-- 点击病历「处置」框时显示：已开医嘱，勾选取消才移除；双击或点「改用法」修改剂量用法 -->
          <template v-else-if="openedShow">
            <div class="q-order-opened-h">
              已开 {{ pickedOrders.length }} 项 · 勾选取消即移除，双击药品可改用法
            </div>
            <div class="q-order-list">
              <div v-if="!pickedOrders.length" class="q-order-empty">病历「处置」中暂无医嘱</div>
              <div
                v-for="o in pickedOrders"
                :key="o.id"
                class="q-order-item picked"
                :class="['o-' + ORDER_CLASS[o.type]]"
                title="双击修改用法用量；取消勾选即从病历「处置」移除"
                @dblclick.prevent="askOrder(o)"
              >
                <input type="checkbox" :checked="true" title="取消勾选即从「处置」移除" @change="removeOrder(o.id)" />
                <span class="q-otype">{{ o.type }}</span>
                <span class="q-oname">{{ o.name }}<i v-if="o.herb" class="q-herb-tag">饮片</i><em v-if="o.detail"> · {{ o.detail }}</em></span>
                <span class="q-sug-act q-edit" title="修改用法用量" @click.stop="askOrder(o)">改用法</span>
              </div>
            </div>
            <div class="q-order-foot">已开 {{ pickedOrders.length }} 项 · 修改后记得保存病历</div>
          </template>

          <!-- 默认提示 -->
          <div v-else class="q-order-hint">
            在搜索框输入药名、检查或检验名称，点击查库结果后弹出小框填写用法用量，确定即带入电子病历「处置」；点击病历「处置」框可查看已开项目并取消勾选，再次点击已开项目可修改用法。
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
              <span class="q-src">已选 {{ symptomPick.length }}/{{ symptomList.length }} 项 · 逐项勾选要引用的症状</span>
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
                {{ quoteTop.syndrome }} · {{ quotedRx.formula || '—' }} · 已选 {{ herbPick.length }}/{{ rxList.length }} 味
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
              引用后自动开立中药医嘱并写入病历「处置」（仅引用勾选的 {{ herbPick.length }} 味）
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

  <!-- 开医嘱「填用法」小框：点击搜索结果后弹出，给药途径/频次下拉选择，剂量自己填数字 -->
  <div v-if="orderAsk" class="ord-dlg-mask no-print" @mousedown.self="cancelAsk">
    <div class="ord-dlg" role="dialog" aria-modal="true">
      <div class="ord-dlg-h" :class="'o-' + ORDER_CLASS[orderAsk.type]">
        <span class="q-otype">{{ orderAsk.type }}</span>
        <b class="ord-dlg-title">{{ orderAsk.name }}</b>
      </div>

      <!-- 单味中药饮片：用量手填(g) + 煎服法/频次下拉 + 剂数手填 -->
      <template v-if="orderAskIsHerbSingle">
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">用量<i>*</i></span>
          <input
            ref="orderAskInput"
            v-model="orderAskForm.dose"
            class="ord-dlg-dose"
            inputmode="decimal"
            placeholder="填写单剂用量，如 10"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
          <span class="ord-dlg-unit">g</span>
        </div>
        <div v-if="orderAskHerbHint" class="ord-dlg-hint">{{ orderAskHerbHint }}</div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">煎服法<i>*</i></span>
          <select v-model="orderAskForm.route" class="ord-dlg-sel" aria-label="煎服法">
            <option v-for="r in USAGE_ROUTES_HERB" :key="r" :value="r">{{ r }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">剂数</span>
          <input
            v-model="orderAskForm.amount"
            class="ord-dlg-dose"
            inputmode="numeric"
            placeholder="选填，如 5"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
          <span class="ord-dlg-unit">剂</span>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">频次<i>*</i></span>
          <select v-model="orderAskForm.freq" class="ord-dlg-sel" aria-label="服用频次">
            <option value="" disabled>请选择频次</option>
            <option v-for="f in USAGE_FREQS_HERB" :key="f" :value="f">{{ f }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">备注</span>
          <input
            v-model="orderAskForm.note"
            class="ord-dlg-dose"
            placeholder="选填，如：饭后温服 / 忌辛辣"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
        </div>
      </template>

      <!-- 中药饮片处方：煎服法、频次下拉选择，剂数自己填 -->
      <template v-else-if="orderAskIsHerb">
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">煎服法<i>*</i></span>
          <select v-model="orderAskForm.route" class="ord-dlg-sel" aria-label="煎服法">
            <option v-for="r in USAGE_ROUTES_HERB" :key="r" :value="r">{{ r }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">剂数</span>
          <input
            ref="orderAskInput"
            v-model="orderAskForm.dose"
            class="ord-dlg-dose"
            inputmode="numeric"
            placeholder="选填，如 7"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
          <span class="ord-dlg-unit">剂</span>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">频次<i>*</i></span>
          <select v-model="orderAskForm.freq" class="ord-dlg-sel" aria-label="服用频次">
            <option value="" disabled>请选择频次</option>
            <option v-for="f in USAGE_FREQS_HERB" :key="f" :value="f">{{ f }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">备注</span>
          <input
            v-model="orderAskForm.note"
            class="ord-dlg-dose"
            placeholder="选填，如：饭后温服 / 忌辛辣"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
        </div>
      </template>

      <!-- 西药 / 中成药：给药途径、频次下拉选择，剂量自己填（后跟单位，默认 mg） -->
      <template v-else-if="!orderAskIsText">
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">给药途径<i>*</i></span>
          <select v-model="orderAskForm.route" class="ord-dlg-sel" aria-label="给药途径">
            <option v-for="r in USAGE_ROUTES" :key="r" :value="r">{{ r }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">剂量<i>*</i></span>
          <input
            ref="orderAskInput"
            v-model="orderAskForm.dose"
            class="ord-dlg-dose"
            inputmode="decimal"
            placeholder="填写数字，如 30"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
          <select v-model="orderAskForm.unit" class="ord-dlg-sel unit" aria-label="剂量单位">
            <option v-for="u in USAGE_UNITS" :key="u" :value="u">{{ u }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">频次<i>*</i></span>
          <select v-model="orderAskForm.freq" class="ord-dlg-sel" aria-label="频次">
            <option value="" disabled>请选择频次</option>
            <option v-for="f in USAGE_FREQS" :key="f" :value="f">{{ f }}</option>
          </select>
        </div>
        <div class="ord-dlg-row">
          <span class="ord-dlg-key">疗程/备注</span>
          <input
            v-model="orderAskForm.note"
            class="ord-dlg-dose"
            placeholder="选填，如：共3天 / 饭后服"
            @keydown.enter="confirmAsk"
            @keydown.esc="cancelAsk"
          />
        </div>
      </template>

      <!-- 检查 / 检验：备注选填 -->
      <template v-else>
        <div class="ord-dlg-l">{{ orderAskIsLab ? '备注 / 部位 / 注意事项（选填）' : '用法' }}</div>
        <input
          ref="orderAskInput"
          v-model="orderAskUsage"
          class="ord-dlg-inp"
          :placeholder="orderAskIsLab ? '如：左肺下叶 / 需空腹，选填' : ''"
          @keydown.enter="confirmAsk"
          @keydown.esc="cancelAsk"
        />
      </template>

      <div class="ord-dlg-note">
        将写入病历「处置」：<span>{{ orderAsk.name }}<template v-if="orderAskPreview">　{{ orderAskPreview }}</template></span>
      </div>
      <div class="ord-dlg-f">
        <button class="q-btn" @click="cancelAsk">取消</button>
        <button class="q-btn primary" @click="confirmAsk">确定开立</button>
      </div>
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
.q-lib-badge {
  flex-shrink: 0;
  padding: 1px 7px;
  font-size: 10.5px;
  line-height: 16px;
  color: #1d6fd6;
  background: #eaf3ff;
  border: 1px solid #c6defb;
  border-radius: 9px;
  white-space: nowrap;
  cursor: default;
}

/* 开医嘱「填用法」小框 */
.ord-dlg-mask {
  position: fixed;
  inset: 0;
  z-index: 4500;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(16, 34, 56, 0.32);
}
.ord-dlg {
  width: 420px;
  max-width: 92vw;
  padding: 16px 18px 14px;
  background: #fff;
  border-radius: 10px;
  box-shadow: 0 16px 40px rgba(12, 34, 60, 0.28);
}
.ord-dlg-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.ord-dlg-key {
  flex: none;
  width: 62px;
  font-size: 12.5px;
  color: #5a6b7d;
}
.ord-dlg-key i {
  margin-left: 2px;
  font-style: normal;
  color: #e15555;
}
.ord-dlg-sel {
  flex: 1;
  min-width: 0;
  height: 34px;
  padding: 0 8px;
  font-size: 13px;
  color: #14283f;
  background: #fff;
  border: 1px solid #cdd9e6;
  border-radius: 7px;
  outline: none;
}
.ord-dlg-sel:focus {
  border-color: #2f7be0;
  box-shadow: 0 0 0 2px rgba(47, 123, 224, 0.15);
}
.ord-dlg-sel.unit {
  flex: none;
  width: 76px;
}
.ord-dlg-unit {
  flex: none;
  width: 30px;
  font-size: 13px;
  color: #5a6b7d;
  text-align: center;
}
.ord-dlg-dose {
  box-sizing: border-box;
  flex: 1;
  min-width: 0;
  height: 34px;
  padding: 0 10px;
  font-size: 13px;
  color: #14283f;
  background: #fbfdff;
  border: 1px solid #cdd9e6;
  border-radius: 7px;
  outline: none;
}
.ord-dlg-dose:focus {
  background: #fff;
  border-color: #2f7be0;
  box-shadow: 0 0 0 2px rgba(47, 123, 224, 0.15);
}
.ord-dlg-h {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.ord-dlg-title {
  font-size: 15px;
  line-height: 1.4;
  color: #14283f;
}
.ord-dlg-l {
  margin-bottom: 6px;
  font-size: 12px;
  color: #5a6b7d;
}
.ord-dlg-l i {
  margin-left: 2px;
  font-style: normal;
  color: #e15555;
}
.ord-dlg-inp {
  box-sizing: border-box;
  width: 100%;
  height: 36px;
  padding: 0 10px;
  font-size: 13.5px;
  color: #14283f;
  background: #fbfdff;
  border: 1px solid #cdd9e6;
  border-radius: 7px;
  outline: none;
}
.ord-dlg-inp:focus {
  background: #fff;
  border-color: #2f7be0;
  box-shadow: 0 0 0 2px rgba(47, 123, 224, 0.15);
}
.ord-dlg-hint {
  margin: -6px 0 10px 70px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #9a6a12;
}
.ord-dlg-note {
  margin-top: 10px;
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.55;
  color: #55677a;
  background: #f5f8fc;
  border: 1px dashed #d6e2ef;
  border-radius: 6px;
  word-break: break-all;
}
.ord-dlg-note span {
  color: #1c2b3a;
}
.ord-dlg-f {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 14px;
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
/* 开医嘱：只保留一个搜索框 */
.q-order-search {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.q-otab-all {
  font-size: 11px;
  color: #1f6fd0;
  cursor: pointer;
  margin-left: 2px;
  white-space: nowrap;
  flex: none;
}
.q-otab-all:hover {
  text-decoration: underline;
}
.q-search {
  flex: 1;
  min-width: 0;
  height: 28px;
  border: 1px solid #d5dde8;
  border-radius: 3px;
  padding: 0 8px;
  font-size: 12px;
  outline: none;
  box-sizing: border-box;
}
.q-search:focus {
  border-color: #5fa2e6;
  background: #f6faff;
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
.q-herb-tag {
  margin-left: 5px;
  padding: 0 4px;
  font-style: normal;
  font-size: 10px;
  line-height: 14px;
  color: #2c7a4b;
  background: #e8f6ed;
  border: 1px solid #bfe3cc;
  border-radius: 3px;
  vertical-align: 1px;
}
.q-order-foot {
  flex: none;
  margin-top: 5px;
  font-size: 11px;
  color: #98a3ae;
}
/* 开医嘱：检索结果可点击开立 / 已开列表头 / 默认提示 */
.q-order-item.sug {
  cursor: pointer;
}
.q-order-item.picked {
  cursor: default;
  user-select: none;
}
.q-edit {
  padding: 0 4px;
  border-radius: 3px;
}
.q-edit:hover {
  background: #e3efff;
}
.q-order-item.sug.on {
  background: #eef7ee;
}
.q-sug-act {
  flex: none;
  font-size: 11px;
  color: #1f6fd0;
  font-weight: 600;
  white-space: nowrap;
}
.q-order-item.sug.on .q-sug-act {
  color: #35794a;
}
.q-order-opened-h {
  flex: none;
  font-size: 11.5px;
  color: #4a5d70;
  background: #f2f8ff;
  border: 1px solid #d6e6f8;
  border-radius: 3px;
  padding: 4px 8px;
  margin-bottom: 6px;
}
.q-order-hint {
  flex: 1;
  min-height: 80px;
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 14px 16px;
  font-size: 12px;
  line-height: 1.7;
  color: #9aa6b3;
  background: #fbfcfe;
  border: 1px dashed #e2e9f2;
  border-radius: 4px;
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
