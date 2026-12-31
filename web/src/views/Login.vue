<script setup>
import { reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const emit = defineEmits(['success'])
const form = reactive({ name: 'zhang', password: 'tcm123456' })
const loading = ref(false)

async function submit() {
  if (!form.name || !form.password) {
    ElMessage.warning('请输入账号和密码')
    return
  }
  loading.value = true
  try {
    const data = await api.login(form.name.trim(), form.password)
    localStorage.setItem('tcm_token', data.token)
    localStorage.setItem('tcm_doctor', JSON.stringify(data.doctor))
    ElMessage.success('登录成功')
    emit('success', data.doctor)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <el-card class="login-card" shadow="always">
      <h2>中医咳嗽智能诊疗系统</h2>
      <p class="sub">医生工作站 · 辅助辨证审核</p>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="账号">
          <el-input v-model="form.name" placeholder="医生账号" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password placeholder="密码" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" :loading="loading" style="width: 100%" @click="submit">登录</el-button>
      </el-form>
      <p class="tips">演示账号：zhang / tcm123456（首次启动自动创建，可通过环境变量覆盖）</p>
    </el-card>
  </div>
</template>

<style scoped>
.login-wrap {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #e8f1ef, #f5f7fa);
}
.login-card {
  width: 380px;
  padding: 8px 12px;
}
h2 {
  margin: 0 0 4px;
  font-size: 20px;
  color: #1f2d3d;
}
.sub {
  margin: 0 0 20px;
  color: #909399;
  font-size: 13px;
}
.tips {
  margin: 16px 0 0;
  font-size: 12px;
  color: #a8abb2;
}
</style>
