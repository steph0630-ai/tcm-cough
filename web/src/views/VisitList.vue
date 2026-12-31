<script setup>
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const props = defineProps({
  mode: { type: String, default: 'todo' } // todo | history
})
const emit = defineEmits(['open'])

const status = ref('pending')
const rows = ref([])
const loading = ref(false)
const codeInput = ref('')

const STATUS_META = {
  pending: { label: '待接诊', type: 'warning' },
  accepted: { label: '已接诊', type: 'primary' },
  archived: { label: '已归档', type: 'success' }
}

const TABS = [
  { value: 'pending', label: '待接诊' },
  { value: 'accepted', label: '已接诊' },
  { value: 'archived', label: '已归档' },
  { value: 'all', label: '全部' }
]

async function load() {
  loading.value = true
  try {
    const s = props.mode === 'history' ? 'archived' : status.value === 'all' ? '' : status.value
    const data = await api.preconsults(s)
    rows.value = data.items || []
  } finally {
    loading.value = false
  }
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

onMounted(load)
watch(
  () => props.mode,
  () => {
    if (props.mode === 'history') status.value = 'archived'
    else status.value = 'pending'
    load()
  }
)
</script>

<template>
  <div class="list-pane" v-loading="loading">
    <div class="pane-head">
      <div class="head-tabs">
        <template v-if="mode === 'todo'">
          <span
            v-for="t in TABS"
            :key="t.value"
            class="tab"
            :class="{ active: status === t.value }"
            @click="status = t.value; load()"
          >{{ t.label }}</span>
        </template>
        <template v-else>
          <span class="tab active">已归档病历</span>
        </template>
      </div>
      <div class="head-tools">
        <input
          v-model="codeInput"
          class="code-input"
          maxlength="6"
          placeholder="输入患者 6 位单号调取"
          @keyup.enter="lookupByCode"
        />
        <button class="btn primary" @click="lookupByCode">调取</button>
        <button class="btn" @click="load">刷新</button>
      </div>
    </div>

    <div class="table-wrap">
      <el-table :data="rows" height="100%" size="small" empty-text="暂无记录" @row-dblclick="(row) => emit('open', row.id)">
        <el-table-column label="状态" width="82" align="center">
          <template #default="{ row }">
            <el-tag :type="STATUS_META[row.status]?.type || 'info'" size="small" effect="light">
              {{ STATUS_META[row.status]?.label || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="code" label="单号" width="86" />
        <el-table-column label="患者" width="130">
          <template #default="{ row }">
            <span>{{ row.patient_name || '匿名患者' }}</span>
            <span v-if="row.patient_sex || row.patient_age" class="p-dim">
              {{ [row.patient_sex, row.patient_age].filter(Boolean).join(' ') }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="id" label="预问诊 ID" width="118" />
        <el-table-column prop="raw_text" label="症状主诉" min-width="260" show-overflow-tooltip />
        <el-table-column prop="top1_syndrome" label="AI 首选证型" width="126" />
        <el-table-column label="置信度" width="84" align="right">
          <template #default="{ row }">{{ (row.top1_score * 100).toFixed(1) }}%</template>
        </el-table-column>
        <el-table-column prop="created_at" label="提交时间" width="168" />
        <el-table-column label="操作" width="92" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="emit('open', row.id)">
              {{ row.status === 'archived' ? '查看病历' : '接诊' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="pane-foot">
      共 {{ rows.length }} 条 · 双击行可打开 · 进入工作台后电子病历默认空白，可点击圆球引用患者手机端预问诊结果
    </div>
  </div>
</template>

<style scoped>
.list-pane {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 4px;
}
.pane-head {
  flex: none;
  height: 42px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 10px;
  border-bottom: 1px solid #e6ebf2;
  background: #f8fafd;
}
.head-tabs {
  display: flex;
  gap: 2px;
}
.tab {
  padding: 4px 14px;
  font-size: 12px;
  color: #5a6672;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 3px;
}
.tab:hover {
  color: #1f6fd0;
}
.tab.active {
  background: #1f6fd0;
  color: #fff;
  border-color: #1f6fd0;
}
.head-tools {
  display: flex;
  align-items: center;
  gap: 6px;
}
.code-input {
  width: 170px;
  height: 26px;
  border: 1px solid #c9d4e2;
  border-radius: 3px;
  padding: 0 8px;
  font-size: 12px;
  outline: none;
}
.code-input:focus {
  border-color: #1f6fd0;
}
.btn {
  height: 26px;
  padding: 0 12px;
  font-size: 12px;
  border-radius: 3px;
  border: 1px solid #c9d4e2;
  background: #fff;
  color: #4a5663;
  cursor: pointer;
}
.btn:hover {
  border-color: #1f6fd0;
  color: #1f6fd0;
}
.btn.primary {
  background: #1f6fd0;
  border-color: #1f6fd0;
  color: #fff;
}
.btn.primary:hover {
  background: #1a60b8;
  color: #fff;
}
.table-wrap {
  flex: 1;
  min-height: 0;
  padding: 0 2px;
}
.table-wrap :deep(.el-table) {
  font-size: 12px;
}
.table-wrap :deep(.el-table th.el-table__cell) {
  background: #f2f6fb;
  color: #53606e;
  font-weight: 600;
}
.pane-foot {
  flex: none;
  height: 28px;
  line-height: 28px;
  padding: 0 10px;
  font-size: 11px;
  color: #97a2ae;
  border-top: 1px solid #e6ebf2;
}
.p-dim {
  margin-left: 5px;
  font-size: 11px;
  color: #8b98a5;
}
</style>
