<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const props = defineProps({ emrId: { type: Number, required: true } })
const emit = defineEmits(['back'])

const loading = ref(true)
const saving = ref(false)
const record = ref(null)
const rxItems = ref([])
const form = reactive({
  chief_complaint: '',
  present_illness: '',
  tongue_pulse: '',
  final_syndrome: '',
  treatment: '',
  formula: ''
})

const rxSummary = computed(() =>
  rxItems.value.map((i) => `${i.herb}${i.dose}${i.unit || 'g'}`).join('、')
)

async function load() {
  loading.value = true
  try {
    record.value = await api.getEmr(props.emrId)
    for (const k of Object.keys(form)) form[k] = record.value[k] || ''
    let rx = {}
    try {
      rx = JSON.parse(record.value.prescription_json || '{}')
    } catch {
      rx = {}
    }
    rxItems.value = (rx.items || []).map((i) => ({ ...i }))
  } finally {
    loading.value = false
  }
}

function removeRxItem(idx) {
  rxItems.value.splice(idx, 1)
}

async function save() {
  saving.value = true
  try {
    await api.saveEmr({
      preconsult_id: record.value.preconsult_id,
      ...form,
      herbs_text: rxSummary.value,
      prescription_json: { formula: form.formula, items: rxItems.value, warnings: [], summary: rxSummary.value }
    })
    ElMessage.success('病历已保存')
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <div v-loading="loading">
    <div class="head">
      <el-button link type="primary" @click="emit('back')">← 返回列表</el-button>
      <span class="title">电子病历（模拟 HIS）</span>
      <el-tag type="warning" size="small">模拟病历，非真实 HIS 数据</el-tag>
    </div>

    <el-card v-if="record" shadow="never">
      <el-descriptions :column="3" border size="small" class="meta">
        <el-descriptions-item label="病历号">{{ record.id }}</el-descriptions-item>
        <el-descriptions-item label="预问诊 ID">{{ record.preconsult_id }}</el-descriptions-item>
        <el-descriptions-item label="生成时间">{{ record.created_at }}</el-descriptions-item>
      </el-descriptions>

      <el-form label-width="96px" class="form">
        <el-form-item label="主诉">
          <el-input v-model="form.chief_complaint" type="textarea" :rows="2" />
        </el-form-item>
        <el-form-item label="现病史">
          <el-input v-model="form.present_illness" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="舌脉">
          <el-input v-model="form.tongue_pulse" />
        </el-form-item>
        <el-form-item label="最终证型">
          <el-input v-model="form.final_syndrome" />
        </el-form-item>
        <el-form-item label="治法">
          <el-input v-model="form.treatment" />
        </el-form-item>
        <el-form-item label="方剂">
          <el-input v-model="form.formula" />
        </el-form-item>
      </el-form>

      <div class="rx-block">
        <div class="rx-title">
          <span>饮片处方（水煎服，每日一剂）</span>
          <span class="rx-src">{{ rxSummary }}</span>
        </div>
        <el-table :data="rxItems" border size="small">
          <el-table-column label="药味" width="120">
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
                v-model="row.dose"
                :min="0.5"
                :max="120"
                :step="1"
                :precision="1"
                size="small"
                controls-position="right"
              />
            </template>
          </el-table-column>
          <el-table-column label="性味" width="120">
            <template #default="{ row }">{{ row.nature }} · {{ row.flavor }}</template>
          </el-table-column>
          <el-table-column label="来源" width="110">
            <template #default="{ row }">{{ row.origin }}</template>
          </el-table-column>
          <el-table-column label="操作" width="80" align="center">
            <template #default="{ $index }">
              <el-button link type="danger" size="small" @click="removeRxItem($index)">移除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <p class="disclaimer">方药建议仅供执业医师参考，具体剂量与加减由医师核定；本系统不生成处方。</p>
      </div>

      <div class="actions">
        <el-button type="primary" :loading="saving" @click="save">保存病历</el-button>
        <el-button @click="emit('back')">返回列表</el-button>
      </div>
    </el-card>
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
.meta {
  margin-bottom: 20px;
}
.form {
  max-width: 820px;
}
.rx-block {
  max-width: 820px;
  margin-bottom: 16px;
}
.rx-title {
  display: flex;
  align-items: baseline;
  gap: 12px;
  margin-bottom: 8px;
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.rx-src {
  font-size: 12px;
  font-weight: 400;
  color: #909399;
}
.sub {
  font-size: 12px;
  color: #909399;
}
.disclaimer {
  margin: 8px 0 0;
  font-size: 12px;
  color: #a8abb2;
}
.actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
