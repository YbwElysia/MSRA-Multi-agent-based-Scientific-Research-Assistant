import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'home', component: () => import('../views/HomeView.vue') },
  { path: '/papers', name: 'papers', component: () => import('../views/PapersView.vue') },
  { path: '/papers/:id/source', name: 'paper-source', component: () => import('../views/PaperSourceView.vue') },
  { path: '/papers/:id', name: 'paper-detail', component: () => import('../views/PaperDetailView.vue') },
  { path: '/tracker', name: 'tracker', component: () => import('../views/TrackerView.vue') },
  // Task trace feature hidden from the frontend.
  // { path: '/tasks', name: 'tasks', component: () => import('../views/TasksView.vue') },
  // { path: '/tasks/:id', name: 'task', component: () => import('../views/TaskView.vue') },
  { path: '/architecture', name: 'architecture', component: () => import('../views/ArchitectureView.vue') },
  { path: '/settings', name: 'settings', component: () => import('../views/SettingsView.vue') },
]

export default createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
})
