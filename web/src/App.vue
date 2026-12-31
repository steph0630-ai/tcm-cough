<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import Login from './views/Login.vue'
import PreconsultList from './views/PreconsultList.vue'
import Review from './views/Review.vue'
import Emr from './views/Emr.vue'

const doctor = ref(JSON.parse(localStorage.getItem('tcm_doctor') || 'null'))
const view = ref('list') // list | review | emr
const currentId = ref(null)

function onLogin(d) {
  doctor.value = d
  view.value = 'list'
}
function logout() {
  localStorage.removeItem('tcm_token')
  localStorage.removeItem('tcm_doctor')
  doctor.value = null
}
function openReview(id) {
  currentId.value = id
  view.value = 'review'
}
function openEmr(id) {
  currentId.value = id
  view.value = 'emr'
}
function backToList() {
  view.value = 'list'
  currentId.value = null
}

onMounted(() => {
  window.addEventListener('tcm-unauthorized', () => {
    doctor.value = null
  })
})
</script>

<template>
  <Login v-if="!doctor" @success="onLogin" />
  <el-container v-else class="layout">
    <el-header class="header">
      <div class="brand">
        <span class="logo">中医咳嗽智能诊疗 · 医生站</span>
        <el-tag type="info" effect="plain" size="small">模拟 HIS · 仅供科研演示</el-tag>
      </div>
      <div class="user">
        <span>{{ doctor.dept }} · {{ doctor.name }}</span>
        <el-button link type="primary" @click="logout">退出</el-button>
      </div>
    </el-header>
    <el-main class="main">
      <PreconsultList v-if="view === 'list'" @open="openReview" @open-emr="openEmr" />
      <Review
        v-else-if="view === 'review'"
        :preconsult-id="currentId"
        @back="backToList"
        @open-emr="openEmr"
      />
      <Emr v-else :emr-id="currentId" @back="backToList" />
    </el-main>
  </el-container>
</template>

<style>
body {
  margin: 0;
  background: #f5f7fa;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}
.layout {
  min-height: 100vh;
}
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.logo {
  font-size: 16px;
  font-weight: 600;
  color: #1f2d3d;
}
.main {
  max-width: 1200px;
  width: 100%;
  margin: 0 auto;
}
</style>
