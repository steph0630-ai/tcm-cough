<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const props = defineProps({ preconsultId: { type: String, required: true } })
const emit = defineEmits(['back', 'open-emr'])

const loading = ref(true)
const submitting = ref(false)
const detail = ref(null)

const FIELDS = [
  { key: 'syndrome', label: '证型' },
  { key: 'treatment', label: '治法' },
  { key: 'formula', label: '方剂' },
  { key: 'prescription', label: '方药组成' }
]

// 每条建议的审核动作：adopt / modify / reject + 修改后的值
const decisions = reactive({
  syndrome: { action: 'adopt', after: '' },
  treatment: { action: 'adopt', after: '' },
  formula: { action: 'adopt', after: '' },
  prescription: { action: 'adopt', after: '' }
})

const ai = computed(() => detail.value?.ai_result || {})
const top1 = computed(() => (ai.value.top || [])[0] || {})
const aiRx = computed(() => top1.value.prescription || {})
const rxItems = ref([])

function rxSummary() {
  return rxItems.value.map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`).join('、')
}

function beforeValue(key) {
  const t = top1.value
  if (key === 'prescription') {
    return aiRx.value.summary || (aiRx.value.items || []).map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`).join('、')
  }
  return t[key] || ''
}

function resetDecisions() {
  for (const f of FIELDS) {
    decisions[f.key] = { action: 'adopt', after: beforeValue(f.key) }
  }
  rxItems.value = (aiRx.value.items || []).map((i) => ({ ...i }))
}

async function load() {
  loading.value = true
  try {
    detail.value = await api.preconsultDetail(props.preconsultId)
    resetDecisions()
  } finally {
    loading.value = false
  }
}

function onActionChange(key, action) {
  if (key === 'prescription') {
    if (action === 'adopt') rxItems.value = (aiRx.value.items || []).map((i) => ({ ...i }))
    decisions.prescription.after = action === 'reject' ? '' : rxSummary()
    return
  }
  if (action === 'adopt') decisions[key].after = beforeValue(key)
  if (action === 'reject') decisions[key].after = ''
}

function onRxEdit() {
  if (decisions.prescription.action !== 'reject') {
    decisions.prescription.action = 'modify'
    decisions.prescription.after = rxSummary()
  }
}

function removeRxItem(idx) {
  rxItems.value.splice(idx, 1)
  onRxEdit()
  if (!rxItems.value.length) {
    decisions.prescription.action = 'reject'
    decisions.prescription.after = ''
  }
}

function doseAlert(item) {
  if (item.dose > item.dose_max) return 'danger'
  if (item.dose < item.dose_min) return 'warning'
  return ''
}

async function submit() {
  const items = FIELDS.map((f) => {
    const action = decisions[f.key].action
    const row = {
      field: f.key,
      action,
      before: beforeValue(f.key),
      after: action === 'modify' ? String(decisions[f.key].after || '').trim() : decisions[f.key].after
    }
    if (f.key === 'prescription' && action !== 'reject') {
      row.payload = {
        formula: aiRx.value.formula,
        items: rxItems.value.map((i) => ({ herb: i.herb, dose: i.dose, unit: i.unit, role: i.role }))
      }
    }
    return row
  })
  const modified = items.find((i) => i.action === 'modify' && !i.after)
  if (modified) {
    ElMessage.warning(`「${FIELDS.find((f) => f.key === modified.field).label}」选择修改后需填写新值`)
    return
  }
  submitting.value = true
  try {
    const res = await api.adopt(props.preconsultId, items)
    ElMessage.success('已归档并生成结构化病历')
    emit('open-emr', res.emr_id)
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <div class="head">
      <el-button link type="primary" @click="emit('back')">← 返回列表</el-button>
      <span class="title">预问诊审核 · {{ detail?.id }}（单号 {{ detail?.code }}）</span>
      <el-tag v-if="detail" :type="detail.status === 'archived' ? 'success' : 'primary'" size="small">
        {{ detail.status === 'archived' ? '已归档' : '已接诊' }}
      </el-tag>
    </div>

    <template v-if="detail">
      <el-row :gutter="16">
        <el-col :span="12">
          <el-card shadow="never" header="患者主诉">
            <p class="raw">{{ detail.raw_text }}</p>
            <div class="tags">
              <span class="tag-label">已识别症状：</span>
              <el-tag v-for="m in detail.matched" :key="m" size="small" class="tag">{{ m }}</el-tag>
              <el-tag v-if="!detail.matched.length" type="info" size="small">无</el-tag>
            </div>
            <div v-if="ai.unmatched?.length" class="tags">
              <span class="tag-label">未匹配片段：</span>
              <el-tag v-for="u in ai.unmatched" :key="u" type="warning" size="small" class="tag">{{ u }}</el-tag>
            </div>
            <div v-if="ai.flags?.length" class="tags">
              <span class="tag-label">患者标记：</span>
              <el-tag v-for="f in ai.flags" :key="f" type="danger" size="small" class="tag">
                {{ f === 'pregnant' ? '妊娠期' : f }}
              </el-tag>
            </div>
            <p class="disclaimer">{{ ai.disclaimer }}</p>
          </el-card>
        </el-col>
        <el-col :span="12">
          <el-card shadow="never" header="AI 辨证结论（Top-3）">
            <div v-for="(item, idx) in ai.top" :key="item.syndrome" class="top-card" :class="{ first: idx === 0 }">
              <div class="top-line">
                <strong>{{ item.syndrome }}</strong>
                <el-tag v-if="idx === 0" type="success" size="small">首选</el-tag>
                <el-tag v-if="item.conflict" type="danger" size="small">存在互斥证据</el-tag>
                <span class="score">{{ (item.score * 100).toFixed(1) }}%</span>
              </div>
              <div class="ev">
                <el-tag v-for="e in item.evidence" :key="e.symptom" size="small" effect="plain" class="tag">
                  {{ e.symptom }}·{{ e.type }}×{{ e.weight }}
                </el-tag>
              </div>
              <div class="line">治法：{{ item.treatment }}</div>
              <div class="line">方剂：{{ item.formula }}</div>
              <div class="line">中药：{{ (item.herbs || []).join('、') }}</div>
              <div class="line diff">鉴别：{{ item.differentiate }}</div>
            </div>
            <el-empty v-if="!ai.top?.length" description="无辨证结论" :image-size="60" />
          </el-card>
        </el-col>
      </el-row>

      <el-card v-if="aiRx.items?.length" shadow="never" class="review-card">
        <template #header>
          <div class="rx-head">
            <span>治法方药建议（证—法—方—药）</span>
            <el-tag size="small" type="info">{{ aiRx.direction === '温' ? '辛温/温化' : aiRx.direction === '寒' ? '清热/清润' : aiRx.direction }}</el-tag>
            <span class="rx-formula">{{ aiRx.formula }}</span>
            <span class="rx-src">{{ (aiRx.sources || []).join('；') }}</span>
          </div>
        </template>

        <el-alert
          v-for="(w, i) in aiRx.warnings || []"
          :key="i"
          :title="w.message"
          :type="w.level === 'error' ? 'error' : 'warning'"
          :closable="false"
          show-icon
          class="rx-warn"
        />

        <div v-if="aiRx.modifications_applied?.length" class="mods">
          <span class="tag-label">随证加减：</span>
          <el-tag v-for="m in aiRx.modifications_applied" :key="m.add" size="small" type="success" effect="plain" class="tag">
            {{ m.when.join('+') }} → {{ m.add }}
          </el-tag>
        </div>

        <el-table :data="rxItems" border size="small">
          <el-table-column label="药味" width="110">
            <template #default="{ row }">
              <span>{{ row.herb }}</span>
              <div v-if="row.pharm && row.pharm !== row.herb" class="sub">{{ row.pharm }}</div>
            </template>
          </el-table-column>
          <el-table-column label="君臣佐使" width="84" align="center">
            <template #default="{ row }">{{ row.role }}</template>
          </el-table-column>
          <el-table-column label="剂量(g)" width="130">
            <template #default="{ row }">
              <el-input-number
                v-if="detail.status !== 'archived'"
                v-model="row.dose"
                :min="0.5"
                :max="120"
                :step="1"
                :precision="1"
                size="small"
                controls-position="right"
                @change="onRxEdit"
              />
              <span v-else>{{ row.dose }}</span>
            </template>
          </el-table-column>
          <el-table-column label="常用量(g)" width="110" align="center">
            <template #default="{ row }">
              <el-tag v-if="doseAlert(row)" :type="doseAlert(row)" size="small">{{ row.dose_min }}~{{ row.dose_max }}</el-tag>
              <span v-else class="sub">{{ row.dose_min }}~{{ row.dose_max }}</span>
            </template>
          </el-table-column>
          <el-table-column label="性味" width="110">
            <template #default="{ row }">{{ row.nature }} · {{ row.flavor }}</template>
          </el-table-column>
          <el-table-column label="来源" width="104">
            <template #default="{ row }">
              <el-tag size="small" :type="row.origin === '模板' ? 'info' : 'success'" effect="plain">{{ row.origin }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column v-if="detail.status !== 'archived'" label="操作" width="76" align="center">
            <template #default="{ $index }">
              <el-button link type="danger" size="small" @click="removeRxItem($index)">移除</el-button>
            </template>
          </el-table-column>
        </el-table>

        <p v-if="aiRx.cautions?.length" class="rx-caution">用药提示：{{ aiRx.cautions.join('；') }}</p>
        <p class="disclaimer">{{ aiRx.disclaimer }}</p>
      </el-card>

      <el-card v-if="detail.status !== 'archived'" shadow="never" class="review-card" header="逐项审核">
        <el-table :data="FIELDS" border>
          <el-table-column label="项目" width="110">
            <template #default="{ row }">{{ row.label }}</template>
          </el-table-column>
          <el-table-column label="AI 建议" min-width="240">
            <template #default="{ row }">
              <span class="before">{{ beforeValue(row.key) || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="审核动作" width="220">
            <template #default="{ row }">
              <el-radio-group v-model="decisions[row.key].action" size="small" @change="(v) => onActionChange(row.key, v)">
                <el-radio-button value="adopt">采纳</el-radio-button>
                <el-radio-button value="modify">修改</el-radio-button>
                <el-radio-button value="reject">驳回</el-radio-button>
              </el-radio-group>
            </template>
          </el-table-column>
          <el-table-column label="修改为" min-width="220">
            <template #default="{ row }">
              <template v-if="row.key === 'prescription'">
                <span v-if="decisions.prescription.action === 'reject'" class="reject">已驳回</span>
                <span v-else-if="decisions.prescription.action === 'adopt'" class="muted">同 AI 建议</span>
                <span v-else class="before">按上方方药表修改：{{ rxSummary() }}</span>
              </template>
              <template v-else>
                <el-input
                  v-if="decisions[row.key].action === 'modify'"
                  v-model="decisions[row.key].after"
                  size="small"
                  :placeholder="`请输入新的${row.label}`"
                />
                <span v-else-if="decisions[row.key].action === 'reject'" class="reject">已驳回</span>
                <span v-else class="muted">同 AI 建议</span>
              </template>
            </template>
          </el-table-column>
        </el-table>
        <div class="actions">
          <el-button type="primary" :loading="submitting" @click="submit">确认提交并生成病历</el-button>
        </div>
      </el-card>

      <el-card v-else shadow="never" class="review-card" header="审核记录（已归档）">
        <el-table :data="detail.adoption_logs" border size="small">
          <el-table-column prop="field" label="字段" width="120" />
          <el-table-column prop="action" label="动作" width="100" />
          <el-table-column prop="before" label="修改前" min-width="200" />
          <el-table-column prop="after" label="修改后" min-width="200" />
          <el-table-column prop="created_at" label="时间" width="170" />
        </el-table>
        <div class="actions">
          <el-button v-if="detail.emr_id" type="primary" @click="emit('open-emr', detail.emr_id)">查看病历</el-button>
          <el-button @click="emit('back')">返回列表</el-button>
        </div>
      </el-card>
    </template>
  </div>
</template>

<style scoped>
.head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.title {
  font-size: 16px;
  font-weight: 600;
  flex: 1;
}
.raw {
  margin: 0 0 12px;
  line-height: 1.7;
  color: #303133;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 8px;
}
.tag-label {
  font-size: 13px;
  color: #909399;
}
.tag {
  margin: 0;
}
.disclaimer {
  margin: 12px 0 0;
  font-size: 12px;
  color: #a8abb2;
}
.top-card {
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 10px 12px;
  margin-bottom: 10px;
}
.top-card.first {
  border-color: #b3e19d;
  background: #f0f9eb;
}
.top-line {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.score {
  margin-left: auto;
  font-weight: 600;
  color: #303133;
}
.ev {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 6px;
}
.line {
  font-size: 13px;
  color: #606266;
  line-height: 1.7;
}
.diff {
  color: #909399;
}
.review-card {
  margin-top: 16px;
}
.rx-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.rx-formula {
  font-weight: 600;
  color: #303133;
}
.rx-src {
  font-size: 12px;
  color: #909399;
}
.rx-warn {
  margin-bottom: 10px;
}
.mods {
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.rx-caution {
  margin: 12px 0 0;
  font-size: 12px;
  color: #b88230;
}
.sub {
  font-size: 12px;
  color: #909399;
}
.before {
  color: #303133;
}
.muted {
  color: #a8abb2;
  font-size: 12px;
}
.reject {
  color: #f56c6c;
  font-size: 12px;
}
.actions {
  margin-top: 16px;
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
