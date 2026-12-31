<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const emit = defineEmits(['open', 'open-emr'])
const status = ref('pending')
const rows = ref([])
const loading = ref(false)
const stats = ref(null)
const codeInput = ref('')

const STATUS_META = {
  pending: { label: '待接诊', type: 'warning' },
  accepted: { label: '已接诊', type: 'primary' },
  archived: { label: '已归档', type: 'success' }
}

async function load() {
  loading.value = true
  try {
    const data = await api.preconsults(status.value === 'all' ? '' : status.value)
    rows.value = data.items
  } finally {
    loading.value = false
  }
}

async function loadStats() {
  try {
    stats.value = await api.stats()
  } catch (e) {
    /* 统计加载失败不阻塞主流程 */
  }
}

function onTabChange() {
  load()
}

async function lookupByCode() {
  const code = codeInput.value.trim()
  if (!/^\d{6}$/.test(code)) {
    ElMessage.warning('请输入 6 位数字单号')
    return
  }
  const data = await api.byCode(code)
  emit('open', data.preconsult_id)
}

function pct(v) {
  return `${(v * 100).toFixed(1)}%`
}

onMounted(() => {
  load()
  loadStats()
})
</script>

<template>
  <div>
    <el-row :gutter="16" class="stat-row">
      <el-col :span="6">
        <el-card shadow="never">
          <div class="stat-label">累计审核建议</div>
          <div class="stat-value">{{ stats?.total_suggestions ?? '-' }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never">
          <div class="stat-label">采纳率</div>
          <div class="stat-value">{{ stats ? pct(stats.rates.adopt) : '-' }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never">
          <div class="stat-label">修改率</div>
          <div class="stat-value">{{ stats ? pct(stats.rates.modify) : '-' }}</div>
        </el-card>
      </el-col>
      <el-col :span="6">
        <el-card shadow="never">
          <div class="stat-label">驳回率</div>
          <div class="stat-value">{{ stats ? pct(stats.rates.reject) : '-' }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never">
      <div class="toolbar">
        <el-radio-group v-model="status" @change="onTabChange">
          <el-radio-button value="pending">待接诊</el-radio-button>
          <el-radio-button value="accepted">已接诊</el-radio-button>
          <el-radio-button value="archived">已归档</el-radio-button>
          <el-radio-button value="all">全部</el-radio-button>
        </el-radio-group>
        <div class="lookup">
          <el-input
            v-model="codeInput"
            placeholder="输入患者 6 位单号调取"
            maxlength="6"
            style="width: 200px"
            @keyup.enter="lookupByCode"
          />
          <el-button type="primary" @click="lookupByCode">调取</el-button>
          <el-button @click="load">刷新</el-button>
        </div>
      </div>

      <el-table v-loading="loading" :data="rows" stripe empty-text="暂无预问诊单">
        <el-table-column prop="code" label="单号" width="90" />
        <el-table-column prop="id" label="预问诊 ID" width="130" />
        <el-table-column prop="raw_text" label="症状主诉" min-width="260" show-overflow-tooltip />
        <el-table-column prop="top1_syndrome" label="AI 首选证型" width="130" />
        <el-table-column label="置信度" width="90">
          <template #default="{ row }">{{ (row.top1_score * 100).toFixed(1) }}%</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="STATUS_META[row.status].type" size="small">{{ STATUS_META[row.status].label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="提交时间" width="165" />
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="emit('open', row.id)">
              {{ row.status === 'archived' ? '查看' : '审核' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<style scoped>
.stat-row {
  margin-bottom: 16px;
}
.stat-label {
  font-size: 13px;
  color: #909399;
}
.stat-value {
  margin-top: 6px;
  font-size: 24px;
  font-weight: 600;
  color: #1f2d3d;
}
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.lookup {
  display: flex;
  gap: 8px;
}
</style>
