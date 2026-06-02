// ybw [2026-05-23]: 新增对话路由 /conversations，对应 MainAgent 对话界面
// ybw [2026-05-27]: Electron file:// 下使用 hash 路由，保证启动落在首页 /
import { createRouter, createWebHashHistory, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'home', component: () => import('../views/HomeView.vue') },
  // ybw [2026-05-23]: MainAgent 对话入口
  { path: '/conversations', name: 'conversations', component: () => import('../views/ConversationView.vue') },
  { path: '/conversations/:id', name: 'conversation', component: () => import('../views/ConversationView.vue') },
  { path: '/papers', name: 'papers', component: () => import('../views/PapersView.vue') },
  { path: '/papers/:id/source', name: 'paper-source', component: () => import('../views/PaperSourceView.vue') },
  { path: '/papers/:id', name: 'paper-detail', component: () => import('../views/PaperDetailView.vue') },
  { path: '/tracker', name: 'tracker', component: () => import('../views/TrackerView.vue') },
  // ybw [2026-05-23]: BuilderAgent 内容生成页（代码骨架 / PPT 演讲稿）
  { path: '/builder', name: 'builder', component: () => import('../views/BuilderView.vue') },
  { path: '/settings', name: 'settings', component: () => import('../views/SettingsView.vue') },
]

function createAppHistory() {
  // 桌面壳 loadFile 时为 file://，HTML5 history 无法解析为 /
  if (typeof window !== 'undefined' && window.location.protocol === 'file:') {
    return createWebHashHistory()
  }
  return createWebHistory(import.meta.env.BASE_URL)
}

export default createRouter({
  history: createAppHistory(),
  routes,
})
