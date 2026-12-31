<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import Login from './views/Login.vue'
import VisitList from './views/VisitList.vue'
import Workbench from './views/Workbench.vue'

const doctor = ref(JSON.parse(localStorage.getItem('tcm_doctor') || 'null'))
const menu = ref('list') // list | workbench | history
const patientId = ref(null)
const clock = ref('')
let timer = null

const WEEK = ['日', '一', '二', '三', '四', '五', '六']
function tick() {
  const d = new Date()
  const p = (n) => String(n).padStart(2, '0')
  clock.value = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())} 星期${WEEK[d.getDay()]}`
}

function onLogin(d) {
  doctor.value = d
  menu.value = 'list'
  patientId.value = null
}
function logout() {
  localStorage.removeItem('tcm_token')
  localStorage.removeItem('tcm_doctor')
  doctor.value = null
}
function openPatient(id) {
  patientId.value = id
  menu.value = 'workbench'
}
function onBack() {
  patientId.value = null
  menu.value = 'list'
}

onMounted(() => {
  tick()
  timer = setInterval(tick, 1000)
  window.addEventListener('tcm-unauthorized', () => {
    doctor.value = null
  })
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <Login v-if="!doctor" @success="onLogin" />
  <div v-else class="his-app">
    <header class="topbar no-print">
      <div class="top-l">
        <span class="top-logo">
          <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10" /></svg>
        </span>
        <span class="top-title">门诊医生站工作台</span>
        <span class="top-sub">中医咳嗽智能辅助辨证 · 模拟 HIS · 仅供科研演示</span>
      </div>
      <div class="top-r">
        <span class="clock">{{ clock }}</span>
        <span class="doc">{{ doctor.dept }} · {{ doctor.name }}</span>
        <button class="logout" @click="logout">退出</button>
      </div>
    </header>

    <div class="his-body">
      <aside class="sidenav no-print">
        <div class="nav-item" :class="{ active: menu === 'list' }" @click="menu = 'list'">
          <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10" /></svg>
          <span>门诊接诊</span>
        </div>
        <div class="nav-item" :class="{ active: menu === 'workbench' }" @click="menu = 'workbench'">
          <svg viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6zM15 3v4h4M9 12h6M9 16h6" /></svg>
          <span>医生工作台</span>
        </div>
        <div class="nav-item" :class="{ active: menu === 'history' }" @click="menu = 'history'">
          <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8" /><path d="M12 8v4l3 2" /></svg>
          <span>历史病历</span>
        </div>
        <div class="nav-foot">
          <p>图谱约束辨证</p>
          <p>7证型 88症状</p>
          <p>52味药 3互斥</p>
        </div>
      </aside>

      <main class="his-main">
        <VisitList v-if="menu === 'list'" mode="todo" @open="openPatient" />
        <VisitList v-else-if="menu === 'history'" mode="history" @open="openPatient" />
        <Workbench v-else-if="patientId" :preconsult-id="patientId" :key="patientId" @back="onBack" />
        <div v-else class="empty-work">
          <p>尚未选择患者</p>
          <button class="empty-btn" @click="menu = 'list'">前往门诊接诊选择患者</button>
        </div>
      </main>
    </div>
  </div>
</template>

<style>
* {
  box-sizing: border-box;
}
body {
  margin: 0;
  background: #eef2f7;
  color: #303133;
  font-family: -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 13px;
}
.his-app {
  height: 100vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.topbar {
  flex: none;
  height: 42px;
  background: linear-gradient(90deg, #1f6fd0, #3a8ee6);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 14px;
}
.top-l {
  display: flex;
  align-items: center;
  gap: 10px;
}
.top-logo svg {
  width: 18px;
  height: 18px;
  stroke: #fff;
  stroke-width: 2;
  fill: none;
  display: block;
}
.top-title {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 1px;
}
.top-sub {
  font-size: 12px;
  opacity: 0.78;
  margin-left: 6px;
}
.top-r {
  display: flex;
  align-items: center;
  gap: 14px;
  font-size: 12px;
}
.clock {
  opacity: 0.9;
  font-variant-numeric: tabular-nums;
}
.doc {
  font-weight: 600;
}
.logout {
  border: 1px solid rgba(255, 255, 255, 0.55);
  background: transparent;
  color: #fff;
  border-radius: 3px;
  padding: 2px 10px;
  font-size: 12px;
  cursor: pointer;
}
.logout:hover {
  background: rgba(255, 255, 255, 0.15);
}
.his-body {
  flex: 1;
  min-height: 0;
  display: flex;
}
.sidenav {
  flex: none;
  width: 96px;
  background: #f7f9fc;
  border-right: 1px solid #dde3ec;
  padding: 8px 0;
  display: flex;
  flex-direction: column;
  position: relative;
}
.nav-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  padding: 11px 4px;
  font-size: 12px;
  color: #5a6672;
  cursor: pointer;
  border-left: 3px solid transparent;
  user-select: none;
}
.nav-item svg {
  width: 19px;
  height: 19px;
  stroke: currentColor;
  stroke-width: 1.7;
  fill: none;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.nav-item:hover {
  background: #ecf3fd;
  color: #1f6fd0;
}
.nav-item.active {
  background: #e3effd;
  color: #1a5fb8;
  border-left-color: #1f6fd0;
  font-weight: 600;
}
.nav-foot {
  margin-top: auto;
  padding: 10px 6px 4px;
  border-top: 1px solid #e4e9f0;
  font-size: 11px;
  color: #9aa4b0;
  line-height: 1.7;
}
.nav-foot p {
  margin: 0;
}
.his-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 8px;
}
.empty-work {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #8a96a3;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
}
.empty-btn {
  border: 1px solid #1f6fd0;
  background: #1f6fd0;
  color: #fff;
  border-radius: 3px;
  padding: 6px 16px;
  cursor: pointer;
  font-size: 13px;
}

@media print {
  body {
    background: #fff;
  }
  .no-print,
  .sidenav,
  .topbar,
  .advice-pane,
  .p-actions,
  .list-pane {
    display: none !important;
  }
  .his-app,
  .his-body,
  .his-main {
    height: auto !important;
    overflow: visible !important;
    display: block !important;
    padding: 0 !important;
  }
  .doc-pane,
  .doc-scroll,
  .doc-paper {
    overflow: visible !important;
    height: auto !important;
    border: none !important;
    box-shadow: none !important;
    padding: 0 !important;
  }
}
</style>
