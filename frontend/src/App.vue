<template>
  <el-container class="shell">
    <el-aside width="240px" class="aside">
      <div class="brand">
        <div class="brand-icon">
          <el-icon :size="22"><Cpu /></el-icon>
        </div>
        <div>
          <div class="brand-title">科研文献智能</div>
          <div class="brand-sub">Multi-Agent · LLM</div>
        </div>
      </div>

      <el-menu
        :default-active="route.path"
        router
        class="nav-menu"
        background-color="transparent"
        text-color="#94a3b8"
        active-text-color="#fff"
      >
        <el-menu-item v-for="item in nav" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </el-menu-item>
      </el-menu>

      <div class="aside-footer">
        <el-tag :type="llmOk ? 'success' : 'warning'" effect="dark" round size="small">
          {{ llmOk ? modelName : '未配置 API' }}
        </el-tag>
      </div>
    </el-aside>

    <el-container class="main-wrap">
      <el-header class="topbar" height="56px">
        <span class="topbar-title">{{ currentTitle }}</span>
        <el-button v-if="!llmOk" type="primary" round @click="$router.push('/settings')">
          配置大模型
        </el-button>
      </el-header>
      <el-main class="main">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import api from './api/client'

const route = useRoute()
const llmOk = ref(false)
const modelName = ref('')

const nav = [
  { path: '/', label: '工作台', icon: 'HomeFilled' },
  { path: '/papers', label: '文献库', icon: 'Document' },
  { path: '/tracker', label: '前沿跟踪', icon: 'TrendCharts' },
  // Task trace feature hidden from the frontend.
  // { path: '/tasks', label: '任务轨迹', icon: 'List' },
  { path: '/architecture', label: '架构说明', icon: 'Connection' },
  { path: '/settings', label: '设置 (API Key)', icon: 'Setting' },
]

const titles = Object.fromEntries(nav.map((n) => [n.path, n.label]))

const currentTitle = computed(() => {
  if (route.path.startsWith('/papers/') && route.path.endsWith('/source')) return '查看原文'
  if (route.path.startsWith('/papers/')) return '论文详情'
  // if (route.path.startsWith('/tasks/')) return '智能体任务'
  return titles[route.path] || '科研文献智能系统'
})

async function loadHealth() {
  try {
    const [h, s] = await Promise.all([api.get('/health'), api.get('/settings/llm')])
    llmOk.value = h.data.llm_configured
    modelName.value = s.data.model
  } catch {
    llmOk.value = false
  }
}

onMounted(loadHealth)
defineExpose({ refreshHealth: loadHealth })
</script>

<style scoped>
.shell {
  height: 100vh;
}
.aside {
  background: linear-gradient(180deg, #0f172a 0%, #1e293b 100%);
  display: flex;
  flex-direction: column;
  border-right: none;
}
.brand {
  display: flex;
  gap: 12px;
  padding: 24px 20px;
  align-items: center;
}
.brand-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, #4f46e5, #06b6d4);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
}
.brand-title {
  font-weight: 700;
  color: #f8fafc;
  font-size: 15px;
}
.brand-sub {
  font-size: 11px;
  color: #64748b;
  margin-top: 2px;
}
.nav-menu {
  border: none;
  flex: 1;
  padding: 0 8px;
}
.nav-menu :deep(.el-menu-item.is-active) {
  background: rgba(79, 70, 229, 0.35) !important;
  border-radius: 10px;
}
.nav-menu :deep(.el-menu-item) {
  border-radius: 10px;
  margin: 4px 0;
}
.aside-footer {
  padding: 16px 20px;
}
.main-wrap {
  background: var(--bg);
}
.topbar {
  background: var(--card);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 28px;
}
.topbar-title {
  font-weight: 600;
  font-size: 16px;
}
.main {
  padding: 24px 28px;
  overflow: auto;
}
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
