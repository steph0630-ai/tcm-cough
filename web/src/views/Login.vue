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
  <div class="login-bg">
    <div class="login-card">
      <div class="login-head">
        <h2>门诊医生站工作台</h2>
        <p class="sub">中医咳嗽智能辅助辨证系统 · 模拟 HIS</p>
      </div>
      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="医生账号">
          <el-input v-model="form.name" placeholder="医生账号" @keyup.enter="submit" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password placeholder="密码" @keyup.enter="submit" />
        </el-form-item>
        <el-button type="primary" :loading="loading" class="login-btn" @click="submit">登 录</el-button>
      </el-form>
      <p class="tips">演示账号：zhang / tcm123456（首次启动自动创建）</p>
    </div>
  </div>
</template>

<style scoped>
.login-bg {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #dfeaf7 0%, #f2f6fb 55%, #e6f0fa 100%);
}
.login-card {
  width: 360px;
  background: #fff;
  border-radius: 6px;
  box-shadow: 0 8px 28px rgba(31, 111, 208, 0.14);
  overflow: hidden;
  padding: 0 26px 22px;
}
.login-head {
  margin: 0 -26px 20px;
  padding: 20px 26px 16px;
  background: linear-gradient(90deg, #1f6fd0, #3a8ee6);
  color: #fff;
}
h2 {
  margin: 0 0 4px;
  font-size: 19px;
  font-weight: 600;
  letter-spacing: 1px;
}
.sub {
  margin: 0;
  font-size: 12px;
  opacity: 0.85;
}
.login-btn {
  width: 100%;
  margin-top: 4px;
}
.tips {
  margin: 16px 0 0;
  font-size: 12px;
  color: #a8b2bd;
}
</style>
