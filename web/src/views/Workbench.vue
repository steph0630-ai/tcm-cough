<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from '../api'

const props = defineProps({ preconsultId: { type: String, required: true } })
const emit = defineEmits(['back', 'archived'])

const loading = ref(true)
const submitting = ref(false)
const saving = ref(false)
const detail = ref(null)
const emr = ref(null)
const selIndex = ref(0)
const rxItems = ref([])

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
const aiRx = computed(() => top1.value.prescription || {})
const currentTop = computed(() => topList.value[selIndex.value] || top1.value)
const currentRx = computed(() => currentTop.value.prescription || {})
const archived = computed(() => detail.value?.status === 'archived')
const statusMeta = computed(() => STATUS_META[detail.value?.status] || { label: detail.value?.status, type: 'info' })
const pregnant = computed(() => (ai.value.flags || []).includes('pregnant'))

// AI 原始建议（用于比较医生改动，决定 adopt / modify / reject）
const beforeMap = computed(() => ({
  syndrome: top1.value.syndrome || '',
  treatment: top1.value.treatment || '',
  formula: top1.value.formula || '',
  prescription: aiRx.value.summary || ''
}))

const EDIT_KEY = { syndrome: 'final_syndrome', treatment: 'treatment', formula: 'formula' }

function rxSummary() {
  return rxItems.value.map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`).join('、')
}

function isEdited(key) {
  if (key === 'prescription') return rxSummary() !== (beforeMap.value.prescription || '')
  const field = EDIT_KEY[key]
  return (form[field] || '').trim() !== (beforeMap.value[key] || '')
}

function tongueFromEvidence(top) {
  return (top.evidence || [])
    .filter((e) => e.type === '舌脉')
    .map((e) => e.symptom)
    .join('、')
}

function defaultForm() {
  const t = top1.value
  const raw = detail.value.raw_text || ''
  // 主诉取描述前两段，现病史保留全文，医生均可再改
  const seg = raw.split(/[，,。；;]/).filter(Boolean).slice(0, 2).join('，')
  const brief = seg.length > 26 ? seg.slice(0, 26) + '…' : seg
  form.chief_complaint = brief || raw
  form.present_illness = raw
  form.tongue_pulse = tongueFromEvidence(t)
  form.final_syndrome = t.syndrome || ''
  form.treatment = t.treatment || ''
  form.formula = t.formula || ''
  rxItems.value = ((t.prescription || {}).items || []).map((i) => ({ ...i }))
  selIndex.value = 0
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
  selIndex.value = 0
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
      defaultForm()
    }
  } finally {
    loading.value = false
  }
}

// 切换采纳的证型（连带治法、方剂与该证型的方药模板）
function selectTop(idx) {
  if (archived.value) return
  if (idx === selIndex.value) return
  selIndex.value = idx
  const t = topList.value[idx]
  form.final_syndrome = t.syndrome || ''
  form.treatment = t.treatment || ''
  form.formula = t.formula || ''
  rxItems.value = ((t.prescription || {}).items || []).map((i) => ({ ...i }))
}

function removeRxItem(idx) {
  rxItems.value.splice(idx, 1)
}

function roleKey(role) {
  return { 君: 'jun', 臣: 'chen', 佐: 'zuo', 使: 'shi' }[role] || 'jia'
}

function doseAlert(item) {
  if (item.dose > item.dose_max) return 'over'
  if (item.dose < item.dose_min) return 'under'
  return ''
}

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
    let action = 'adopt'
    if (!after) action = 'reject'
    else if (after !== before) action = 'modify'
    const row = {
      field: key,
      action,
      before,
      after: action === 'modify' ? after : action === 'reject' ? '' : before
    }
    if (key === 'prescription' && action !== 'reject') {
      row.payload = {
        formula: form.formula || currentRx.value.formula || '',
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
  if (!rxItems.value.length) {
    try {
      await ElMessageBox.confirm('方药建议已全部移除，处方字段将按「驳回」归档，是否继续？', '提示', {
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
        items: rxItems.value,
        warnings: currentRx.value.warnings || [],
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
        items: rxItems.value,
        warnings: currentRx.value.warnings || [],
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

onMounted(load)
</script>

<template>
  <div class="wb" v-loading="loading">
    <div v-if="detail" class="patient-bar">
      <div class="avatar">患</div>
      <div class="p-info">
        <div class="p-line1">
          <span class="p-name">匿名患者</span>
          <span class="p-tag">单号 {{ detail.code }}</span>
          <el-tag size="small" :type="statusMeta.type" effect="light">{{ statusMeta.label }}</el-tag>
          <el-tag v-if="pregnant" size="small" type="danger" effect="light">妊娠期</el-tag>
          <span class="p-meta">预问诊 ID：{{ detail.id }}</span>
          <span class="p-meta">提交：{{ detail.created_at }}</span>
          <span class="p-meta">首选证型：<b>{{ top1.syndrome }}</b> {{ ((top1.score || 0) * 100).toFixed(1) }}%</span>
        </div>
        <div class="p-line2" :title="detail.raw_text">
          <span class="lbl">主诉：</span>{{ detail.raw_text }}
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
      <!-- 中间：门诊病历文书 -->
      <section class="doc-pane">
        <div class="doc-tabs">
          <span class="doc-tab">门诊病历</span>
          <span v-if="!archived" class="doc-tip">可直接修改文书；与 AI 建议不同记为「修改」，清空记为「驳回」</span>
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
                咳嗽病 · <b>{{ form.final_syndrome || '—' }}</b>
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
                  placeholder="舌象、脉象（图谱识别的舌脉词）"
                />
              </div>
            </div>

            <div class="doc-row">
              <label>中医辨证<em v-if="isEdited('syndrome')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.final_syndrome" class="doc-input" placeholder="证型" />
              </div>
            </div>

            <div class="doc-row">
              <label>治法<em v-if="isEdited('treatment')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.treatment" class="doc-input" placeholder="治法" />
              </div>
            </div>

            <div class="doc-row">
              <label>方剂<em v-if="isEdited('formula')" class="mod-dot">已改</em></label>
              <div class="body">
                <el-input v-model="form.formula" class="doc-input" placeholder="代表方" />
              </div>
            </div>

            <div class="doc-row">
              <label>饮片处方<em v-if="isEdited('prescription')" class="mod-dot">已改</em></label>
              <div class="body">
                <div class="rx-text" v-if="rxItems.length">{{ rxSummary() }}</div>
                <div class="rx-text none" v-else>未开具（处方被驳回）</div>
                <div class="rx-hint">共 {{ rxItems.length }} 味，水煎服，每日一剂；药味与剂量在右侧面板调整</div>
              </div>
            </div>

            <div class="doc-sign">
              <span>医师签名：{{ form.final_syndrome ? '（待签名）' : '' }}</span>
              <span>日期：{{ (detail.created_at || '').slice(0, 10) || '—' }}</span>
            </div>
          </div>
        </div>
      </section>

      <!-- 右侧：AI 辨证与方药建议 -->
      <aside class="advice-pane">
        <div class="adv-head">
          <span>辨证与方药建议</span>
          <el-tag size="small" type="info" effect="plain">知识图谱推理</el-tag>
        </div>
        <div class="adv-scroll">
          <div class="blk-title">辨证结论 TOP-3<span class="blk-hint">{{ archived ? '已归档，不可改判' : '点击卡片可改判证型' }}</span></div>
          <div
            v-for="(t, idx) in topList"
            :key="t.syndrome_id || idx"
            class="top-card"
            :class="{ sel: idx === selIndex }"
            @click="selectTop(idx)"
          >
            <div class="tc-head">
              <span class="tc-rank">{{ idx + 1 }}</span>
              <b class="tc-name">{{ t.syndrome }}</b>
              <span class="tc-cat">{{ t.category }}</span>
              <span class="tc-score">{{ ((t.score || 0) * 100).toFixed(1) }}%</span>
            </div>
            <div class="tc-bar"><i :style="{ width: Math.max(2, (t.score || 0) * 100) + '%' }"></i></div>
            <div class="tc-ev">
              <span
                v-for="e in t.evidence"
                :key="e.symptom"
                class="ev-chip"
                :class="{ tongue: e.type === '舌脉', main: e.type === '主症' }"
                :title="e.type + ' ×' + e.weight"
              >{{ e.symptom }}<i>×{{ e.weight }}</i></span>
            </div>
            <div v-if="t.conflict" class="tc-conflict">
              互斥证据：{{ (t.conflict_pairs || []).map((p) => p.join(' × ')).join('；') }}
            </div>
            <div v-if="t.differentiate" class="tc-diff">鉴别：{{ t.differentiate }}</div>
          </div>

          <div class="adv-sep"></div>

          <div class="blk-title">
            <span class="blk-t">治法方药</span>
            <span class="blk-formula" v-if="currentRx.formula">{{ currentRx.formula }}</span>
            <em class="blk-src" v-if="currentRx.sources?.length" :title="currentRx.sources.join('；')">{{ currentRx.sources.join('；') }}</em>
          </div>

          <div v-if="currentRx.warnings?.length" class="warns">
            <div v-for="(w, i) in currentRx.warnings" :key="i" class="warn-item" :class="w.level">
              {{ w.message }}
            </div>
          </div>

          <div v-if="!archived && currentRx.modifications_applied?.length" class="mods">
            <span class="mods-lbl">随证加减</span>
            <span v-for="m in currentRx.modifications_applied" :key="m.add" class="mod-chip">{{ m.when.join('+') }} → {{ m.add }}</span>
          </div>

          <table class="rx-table">
            <thead>
              <tr>
                <th class="c-num">#</th>
                <th>药味</th>
                <th class="c-dose">剂量</th>
                <th class="c-rm"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(it, idx) in rxItems" :key="it.herb + idx">
                <td class="c-num">{{ idx + 1 }}</td>
                <td>
                  <span class="herb">{{ it.herb }}</span>
                  <span v-if="['君', '臣', '佐', '使'].includes(it.role)" class="role" :class="'r-' + roleKey(it.role)">{{ it.role }}</span>
                  <span v-if="it.origin && it.origin !== '模板'" class="origin">加减</span>
                  <div v-if="it.pharm && it.pharm !== it.herb" class="alias">{{ it.pharm }}</div>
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
                  <div class="range" :class="doseAlert(it)">常用 {{ it.dose_min }}~{{ it.dose_max }}g</div>
                </td>
                <td class="c-rm">
                  <button class="rm" title="移除该药味" @click="removeRxItem(idx)">×</button>
                </td>
              </tr>
              <tr v-if="!rxItems.length">
                <td colspan="4" class="rx-empty">处方已清空（将按驳回处理）</td>
              </tr>
            </tbody>
          </table>

          <div class="rx-foot">共 {{ rxItems.length }} 味 · 水煎服，每日一剂</div>
          <p v-if="currentRx.cautions?.length" class="caution">用药提示：{{ currentRx.cautions.join('；') }}</p>
          <p class="disclaimer">{{ currentRx.disclaimer }}</p>
        </div>
      </aside>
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
  gap: 8px;
}
.p-name {
  font-size: 14px;
  font-weight: 700;
  color: #1c2b3a;
}
.p-tag {
  background: #1f6fd0;
  color: #fff;
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 2px;
}
.p-meta {
  font-size: 12px;
  color: #7a8794;
}
.p-meta b {
  color: #2c3e50;
}
.p-line2 {
  margin-top: 4px;
  font-size: 12px;
  color: #4a5663;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.p-line2 .lbl {
  color: #8b98a5;
}
.p-actions {
  flex: none;
  display: flex;
  gap: 6px;
}

/* 主体两栏 */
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
  max-width: 820px;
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
  width: 72px;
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
.rx-text {
  padding: 5px 7px;
  font-size: 14px;
  line-height: 1.9;
  color: #2c3e50;
}
.rx-text.none {
  color: #b0b8c2;
  font-size: 13px;
}
.rx-hint {
  padding: 0 7px;
  font-size: 11px;
  color: #97a2ae;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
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

/* 右侧 AI 面板 */
.advice-pane {
  flex: none;
  width: 396px;
  display: flex;
  flex-direction: column;
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 4px;
  overflow: hidden;
}
.adv-head {
  flex: none;
  height: 34px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  background: #f8fafd;
  border-bottom: 1px solid #e6ebf2;
  font-size: 13px;
  font-weight: 600;
  color: #1c2b3a;
}
.adv-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 8px 10px 14px;
}
.blk-title {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  color: #1c2b3a;
  margin: 2px 0 6px;
  flex-wrap: nowrap;
  white-space: nowrap;
}
.blk-hint {
  margin-left: auto;
  font-weight: 400;
  font-size: 11px;
  color: #98a3ae;
}
.blk-t {
  flex: none;
}
.blk-formula {
  flex: none;
  color: #1f6fd0;
}
.blk-src {
  flex: 1;
  min-width: 0;
  font-style: normal;
  font-weight: 400;
  font-size: 11px;
  color: #98a3ae;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.top-card {
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  padding: 6px 8px;
  margin-bottom: 6px;
  background: #fff;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.top-card:hover {
  border-color: #a9c9ee;
}
.top-card.sel {
  border-color: #5fa2e6;
  background: #f5f9ff;
}
.top-card:not(.sel) {
  opacity: 0.86;
}
.tc-head {
  display: flex;
  align-items: center;
  gap: 6px;
}
.tc-rank {
  flex: none;
  width: 15px;
  height: 15px;
  border-radius: 50%;
  background: #e8eef6;
  color: #5a6b7d;
  font-size: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.top-card.sel .tc-rank {
  background: #1f6fd0;
  color: #fff;
}
.tc-name {
  font-size: 13px;
  color: #1c2b3a;
}
.tc-cat {
  font-size: 11px;
  color: #98a3ae;
}
.tc-score {
  margin-left: auto;
  font-size: 12px;
  font-weight: 700;
  color: #1f6fd0;
}
.tc-bar {
  height: 3px;
  background: #e8eef6;
  border-radius: 2px;
  margin: 4px 0 5px;
  overflow: hidden;
}
.tc-bar i {
  display: block;
  height: 100%;
  background: #4c94e0;
}
.tc-ev {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
}
.ev-chip {
  font-size: 10.5px;
  line-height: 1.6;
  padding: 0 4px;
  border-radius: 2px;
  background: #f2f6fb;
  border: 1px solid #e2eaf3;
  color: #4a627a;
  white-space: nowrap;
}
.ev-chip.main {
  background: #e9f2fd;
  border-color: #c9ddf5;
  color: #23598f;
}
.ev-chip.tongue {
  background: #f4f1fb;
  border-color: #e6def6;
  color: #6a5a95;
}
.ev-chip i {
  font-style: normal;
  color: #98a9bb;
  margin-left: 1px;
}
.tc-conflict {
  margin-top: 4px;
  font-size: 11px;
  color: #c45656;
}
.tc-diff {
  margin-top: 3px;
  font-size: 11px;
  line-height: 1.5;
  color: #8b98a5;
}
.adv-sep {
  border-top: 1px dashed #e2e8f0;
  margin: 8px 0;
}
.warns {
  margin-bottom: 6px;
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
.mods {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-bottom: 6px;
}
.mods-lbl {
  font-size: 11px;
  color: #8b98a5;
}
.mod-chip {
  font-size: 10.5px;
  line-height: 1.6;
  padding: 0 5px;
  border-radius: 2px;
  background: #eaf7ee;
  border: 1px solid #cfe8d7;
  color: #35794a;
}
.rx-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
}
.rx-table th {
  font-size: 11px;
  font-weight: 600;
  color: #6b7a89;
  text-align: left;
  padding: 4px 4px;
  background: #f4f7fb;
  border-top: 1px solid #e2e8f0;
  border-bottom: 1px solid #e2e8f0;
}
.rx-table td {
  font-size: 12px;
  color: #2c3e50;
  padding: 5px 4px;
  border-bottom: 1px solid #eef2f6;
  vertical-align: middle;
}
.rx-table .c-num {
  width: 22px;
  color: #a3aebb;
  font-size: 11px;
  text-align: center;
}
.rx-table .c-dose {
  width: 108px;
}
.rx-table .c-rm {
  width: 22px;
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
.range {
  font-size: 10px;
  color: #a3aebb;
  line-height: 1.6;
  margin-top: 1px;
}
.range.over {
  color: #d03b3b;
}
.range.under {
  color: #c98a1c;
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
  text-align: center;
  color: #b0b8c2;
  font-size: 12px;
  padding: 12px 0 !important;
}
.rx-foot {
  margin-top: 6px;
  font-size: 11px;
  color: #8b98a5;
}
.caution {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: #b88230;
}
.disclaimer {
  margin: 6px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: #a8b2bd;
}
</style>
