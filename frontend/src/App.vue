<!-- ybw [2026-05-23]: 重构说明：
  1. 新增 Marvis 风格自定义标题栏（拖拽区 + 最小化/最大化/关闭按钮）
  2. 侧边栏改为树形导航，每个 Agent 一个可展开/折叠的分组
  3. 文献库分组动态加载最近论文列表
  4. 新增 BuilderAgent「内容生成」分组
-->
<template>
  <div class="shell">
    <!-- ── 自定义标题栏（无边框模式 Marvis 风格）── -->
    <div class="titlebar">
      <div class="titlebar-drag" />
      <div class="titlebar-controls">
        <button class="tc-btn tc-close" @click="winClose" title="关闭" />
        <button class="tc-btn tc-min" @click="winMinimize" title="最小化" />
        <button class="tc-btn tc-max" @click="winMaximize" title="最大化" />
      </div>
    </div>

    <!-- ── 主体（标题栏以下）── -->
    <div class="body-wrap">
      <!-- ── Sidebar ── -->
      <motion.aside
        class="aside"
        :initial="{ opacity: 0, x: -16 }"
        :animate="{ opacity: 1, x: 0 }"
        :transition="{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }"
      >
        <!-- Brand -->
        <div class="brand" @click="$router.push('/')">
          <div class="brand-avatar">
            <el-icon :size="18" color="#fff"><Cpu /></el-icon>
          </div>
          <span class="brand-name">科研文献智能</span>
        </div>

        <!-- ybw [2026-05-27]: 明确「首页」入口，避免启动后不知回到主界面 -->
        <a
          class="nav-home"
          :class="{ active: isActive('/') }"
          @click="$router.push('/')"
        >
          <el-icon :size="14"><House /></el-icon>
          <span>首页</span>
        </a>

        <!-- ── 新建对话（MainAgent 入口）── -->
        <button class="new-chat-btn" @click="startNewChat">
          <el-icon :size="14"><EditPen /></el-icon>
          <span>新建对话</span>
        </button>

        <!-- ── 树形导航 ── -->
        <div class="tree-nav">

          <!-- 📡 前沿跟踪 (TrackerAgent) -->
          <div class="tree-group">
            <div
              class="tree-head"
              :class="{ active: isActive('/tracker') }"
              @click="toggle('tracker'); $router.push('/tracker')"
            >
              <span class="tree-head-left">
                <span class="tree-icon">📡</span>
                <span class="tree-label">前沿跟踪</span>
              </span>
              <el-icon class="chevron" :class="{ open: open.tracker }" :size="12"><ArrowRight /></el-icon>
            </div>
            <transition name="tree-expand">
              <div v-show="open.tracker" class="tree-children">
                <a class="tree-child" :class="{ active: (route.query.tab === 'subscriptions' || route.query.tab === 'subs') && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=subscriptions')">
                  <span class="tree-line" />订阅管理
                </a>
                <a class="tree-child" :class="{ active: (route.query.tab === 'daily' || route.query.tab === 'briefs' || !route.query.tab) && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=daily')">
                  <span class="tree-line" />日报
                </a>
                <a class="tree-child" :class="{ active: route.query.tab === 'weekly' && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=weekly')">
                  <span class="tree-line" />周报
                </a>
                <a class="tree-child" :class="{ active: route.query.tab === 'trends' && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=trends')">
                  <span class="tree-line" />趋势分析
                </a>
                <a class="tree-child" :class="{ active: (route.query.tab === 'fetch' || route.query.tab === 'fetch_only') && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=fetch')">
                  <span class="tree-line" />仅采集
                </a>
                <a class="tree-child" :class="{ active: route.query.tab === 'records' && isActive('/tracker') }"
                   @click="$router.push('/tracker?tab=records')">
                  <span class="tree-line" />生成记录
                </a>
              </div>
            </transition>
          </div>

          <!-- 📄 我的文献库 (ReaderAgent + LibrarianAgent) -->
          <div class="tree-group">
            <div
              class="tree-head"
              :class="{ active: isActive('/papers') }"
              @click="toggle('papers'); $router.push('/papers')"
            >
              <span class="tree-head-left">
                <span class="tree-icon">📄</span>
                <span class="tree-label">我的文献库</span>
              </span>
              <el-icon class="chevron" :class="{ open: open.papers }" :size="12"><ArrowRight /></el-icon>
            </div>
            <transition name="tree-expand">
              <div v-show="open.papers" class="tree-children">
                <!-- 最近论文列表（动态加载）-->
                <a
                  v-for="p in recentPapers"
                  :key="p.id"
                  class="tree-child paper-item"
                  :class="{ active: route.path === `/papers/${p.id}` }"
                  @click="$router.push(`/papers/${p.id}`)"
                  :title="p.title"
                >
                  <span class="tree-line" />
                  <span class="paper-dot" />
                  <span class="paper-name">{{ shortTitle(p.title || p.arxiv_id || `#${p.id}`) }}</span>
                </a>
                <div v-if="!recentPapers.length" class="tree-child-empty">暂无文献</div>
                <!-- 上传入口 -->
                <a class="tree-child add-item" @click="$router.push('/papers')">
                  <span class="tree-line" />
                  <el-icon :size="11"><Plus /></el-icon>
                  <span>上传 / 导入</span>
                </a>
              </div>
            </transition>
          </div>

          <!-- 🔨 内容生成 (BuilderAgent) -->
          <div class="tree-group">
            <div
              class="tree-head"
              :class="{ active: isActive('/builder') }"
              @click="toggle('builder'); $router.push('/builder')"
            >
              <span class="tree-head-left">
                <span class="tree-icon">🔨</span>
                <span class="tree-label">内容生成</span>
              </span>
              <el-icon class="chevron" :class="{ open: open.builder }" :size="12"><ArrowRight /></el-icon>
            </div>
            <transition name="tree-expand">
              <div v-show="open.builder" class="tree-children">
                <a class="tree-child" :class="{ active: isActive('/builder') && route.query.type === 'code' }"
                   @click="$router.push('/builder?type=code')">
                  <span class="tree-line" />代码骨架
                </a>
                <a class="tree-child" :class="{ active: isActive('/builder') && route.query.type === 'slides' }"
                   @click="$router.push('/builder?type=slides')">
                  <span class="tree-line" />PPT / 演讲稿
                </a>
              </div>
            </transition>
          </div>

        </div><!-- /tree-nav -->

        <div class="aside-spacer" />

        <!-- Footer：设置 + API 状态 -->
        <div class="aside-footer">
          <a
            class="tree-head footer-item"
            :class="{ active: isActive('/settings') }"
            @click="$router.push('/settings')"
          >
            <span class="tree-head-left">
              <span class="tree-icon">⚙️</span>
              <span class="tree-label">设置</span>
            </span>
          </a>

          <div class="api-status" :class="{ configured: llmOk }" @click="!llmOk && $router.push('/settings')">
            <span class="api-dot" />
            <span class="api-text">{{ llmOk ? modelName : '配置大模型' }}</span>
            <el-icon v-if="!llmOk" :size="11" class="api-arrow"><ArrowRight /></el-icon>
          </div>
        </div>
      </motion.aside>

      <!-- Main content -->
      <div class="main-wrap">
        <!-- Topbar（对话/主页不显示，其余页面显示）-->
        <header v-if="showTopbar" class="topbar">
          <span class="topbar-title">{{ currentTitle }}</span>
          <el-button
            v-if="!llmOk"
            size="small"
            round
            style="background:#1a1a1a;color:#fff;border:none"
            @click="$router.push('/settings')"
          >
            配置大模型
          </el-button>
        </header>

        <main class="main" :class="{ 'main-full': !showTopbar }">
          <router-view v-slot="{ Component }">
            <transition name="fade" mode="out-in">
              <component :is="Component" />
            </transition>
          </router-view>
        </main>
      </div>
    </div>
  </div>
</template>

<script setup>
// ybw [2026-05-23]: 重构导入，新增树形导航相关逻辑
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, Cpu, EditPen, House, Plus } from '@element-plus/icons-vue'
import { motion } from 'motion-v'
import api from './api/client'

const route = useRoute()
const router = useRouter()
const llmOk = ref(false)
const modelName = ref('')

// ybw [2026-05-23]: 各 Agent 分组展开状态（初始前两组展开）
const open = ref({ tracker: true, papers: true, builder: false })

// ybw [2026-05-23]: 侧边栏文献库子项：最近 5 篇论文
const recentPapers = ref([])

function toggle(key) {
  open.value[key] = !open.value[key]
}

function shortTitle(title) {
  return title && title.length > 18 ? title.slice(0, 18) + '…' : (title || '')
}

const isActive = (path) => {
  if (path === '/') return route.path === '/'
  return route.path.startsWith(path)
}

// ybw [2026-05-23]: 对话页和主页不显示 topbar
const showTopbar = computed(() => {
  return route.path !== '/' && !route.path.startsWith('/conversations')
})

const titleMap = {
  '/papers': '文献库',
  '/tracker': '前沿跟踪',
  '/builder': '内容生成',
  '/settings': '设置',
}
const currentTitle = computed(() => {
  if (route.path.startsWith('/papers/') && route.path.endsWith('/source')) return '查看原文'
  if (route.path.startsWith('/papers/')) return '论文详情'
  return titleMap[route.path] || '科研文献智能'
})

// 路由变化时自动展开对应分组
watch(() => route.path, (p) => {
  if (p.startsWith('/tracker')) open.value.tracker = true
  if (p.startsWith('/papers'))  open.value.papers  = true
  if (p.startsWith('/builder')) open.value.builder = true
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

// ybw [2026-05-23]: 加载最近 5 篇论文（侧边栏动态子项）
async function loadRecentPapers() {
  try {
    const res = await api.get('/papers')
    recentPapers.value = (res.data || []).slice(0, 5)
  } catch {
    recentPapers.value = []
  }
}

// ybw [2026-05-23]: 新建对话：先调 API 创建，再跳转到该对话
async function startNewChat() {
  try {
    const res = await api.post('/conversations', { title: '新对话' })
    router.push(`/conversations/${res.data.id}`)
  } catch {
    router.push('/conversations')
  }
}

function winMinimize() { window.dianzianli?.winMinimize?.() }
function winMaximize() { window.dianzianli?.winMaximize?.() }
function winClose()    { window.dianzianli?.winClose?.()    }

onMounted(async () => {
  loadHealth()
  loadRecentPapers()
  await router.isReady()
  // ybw [2026-05-27]: 无法识别的路径（常见于 Electron file:// + history）回到首页
  const p = route.path
  const known =
    p === '/' ||
    p.startsWith('/conversations') ||
    p.startsWith('/papers') ||
    p.startsWith('/tracker') ||
    p.startsWith('/builder') ||
    p.startsWith('/settings')
  if (!known) {
    router.replace('/')
  }
})

watch(() => route.path, (p) => {
  if (p === '/papers') loadRecentPapers()
})

defineExpose({ refreshHealth: loadHealth })
</script>

<style scoped>
/* ── 整体布局 ── */
.shell {
  height: 100vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--bg);
}

/* ── 自定义标题栏 ── */
/* ybw [2026-05-23]: Marvis 风格极简标题栏，macOS traffic lights 布局 */
.titlebar {
  height: 38px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  background: var(--sidebar-bg);
  border-bottom: 1px solid var(--sidebar-border);
  position: relative;
  /* 在 Electron 无边框模式下，标题栏可拖动 */
  -webkit-app-region: drag;
  user-select: none;
}
.titlebar-drag {
  flex: 1;
}
/* ybw [2026-05-23]: 交通灯按钮（macOS 风格，放在右侧适配 Windows 习惯）*/
.titlebar-controls {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-right: 14px;
  /* 按钮不参与拖拽 */
  -webkit-app-region: no-drag;
}
.tc-btn {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: none;
  cursor: pointer;
  outline: none;
  transition: opacity 0.15s, transform 0.1s;
  padding: 0;
}
.tc-btn:hover {
  opacity: 0.85;
  transform: scale(1.15);
}
.tc-close  { background: #ff5f57; }
.tc-min    { background: #febc2e; }
.tc-max    { background: #28c840; }

/* ── 主体（标题栏以下）── */
.body-wrap {
  flex: 1;
  display: flex;
  overflow: hidden;
}

/* ── Sidebar ── */
/* ybw [2026-05-23]: 树形导航侧边栏样式 */
.aside {
  width: 220px;
  flex-shrink: 0;
  background: var(--sidebar-bg);
  border-right: 1px solid var(--sidebar-border);
  display: flex;
  flex-direction: column;
  padding: 12px 8px 10px;
  overflow-y: auto;
  overflow-x: hidden;
}
.aside::-webkit-scrollbar { width: 3px; }
.aside::-webkit-scrollbar-thumb { background: rgba(0,0,0,0.1); border-radius: 2px; }

/* 品牌区 */
.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 8px 10px;
  cursor: pointer;
  border-radius: var(--radius);
  transition: background 0.15s;
  flex-shrink: 0;
}
.brand:hover { background: rgba(0,0,0,0.04); }
.brand-avatar {
  width: 30px; height: 30px;
  border-radius: 8px;
  background: #1a1a1a;
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
}
.brand-name {
  font-size: 13px; font-weight: 700; color: #0f0f0f; letter-spacing: -0.02em;
}

/* ybw [2026-05-27]: 侧栏首页入口 */
.nav-home {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  margin-bottom: 4px;
  border-radius: var(--radius);
  font-size: 13px;
  font-weight: 600;
  color: #2a2a2a;
  cursor: pointer;
  text-decoration: none;
  transition: background 0.12s;
  flex-shrink: 0;
}
.nav-home:hover { background: rgba(0,0,0,0.05); }
.nav-home.active {
  background: var(--surface);
  box-shadow: var(--shadow-nav);
  color: #0f0f0f;
}

/* 新建对话按钮 */
.new-chat-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 9px 10px;
  margin: 4px 0 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface);
  font-size: 13px;
  font-weight: 600;
  color: #0f0f0f;
  cursor: pointer;
  text-align: left;
  transition: background 0.12s, box-shadow 0.12s;
  box-shadow: var(--shadow-nav);
  flex-shrink: 0;
}
.new-chat-btn:hover { background: #f5f5f5; box-shadow: 0 2px 8px rgba(0,0,0,0.08); }

/* 树形导航容器 */
.tree-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
}

/* 树形分组 */
.tree-group { display: flex; flex-direction: column; }

/* 分组头部（可点击）*/
.tree-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 8px;
  border-radius: var(--radius);
  cursor: pointer;
  transition: background 0.12s;
  user-select: none;
  text-decoration: none;
}
.tree-head:hover { background: rgba(0,0,0,0.05); }
.tree-head.active { background: var(--surface); box-shadow: var(--shadow-nav); }
.tree-head-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 0;
}
.tree-icon { font-size: 14px; flex-shrink: 0; }
.tree-label {
  font-size: 13px; font-weight: 600; color: #0f0f0f;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}

/* chevron 箭头：默认朝右，展开时朝下 */
.chevron {
  color: var(--muted);
  transition: transform 0.2s;
  flex-shrink: 0;
}
.chevron.open { transform: rotate(90deg); }

/* 子项列表 */
.tree-children {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 2px 0 4px 0;
  overflow: hidden;
}

/* 单个子项 */
.tree-child {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px 6px 22px;
  border-radius: var(--radius);
  font-size: 12.5px;
  font-weight: 500;
  color: #444;
  cursor: pointer;
  text-decoration: none;
  transition: background 0.1s, color 0.1s;
  user-select: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tree-child:hover { background: rgba(0,0,0,0.05); color: #0f0f0f; }
.tree-child.active { background: rgba(0,0,0,0.07); color: #0f0f0f; font-weight: 600; }

/* 树形连接线 */
.tree-line {
  width: 1px; height: 14px;
  background: var(--border);
  flex-shrink: 0;
  margin-right: 2px;
}

/* 论文 item */
.paper-item { gap: 5px; }
.paper-dot {
  width: 5px; height: 5px;
  border-radius: 50%;
  background: var(--muted);
  flex-shrink: 0;
}
.paper-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; }

.tree-child-empty { padding: 4px 8px 4px 24px; font-size: 11.5px; color: var(--muted); }

/* 上传/导入入口（绿色调）*/
.add-item { color: #22c55e; }
.add-item:hover { color: #16a34a; }

/* Footer 设置项 */
.footer-item { margin-top: 2px; }

/* 展开/折叠动画 */
.tree-expand-enter-active,
.tree-expand-leave-active {
  transition: max-height 0.2s ease, opacity 0.15s;
  max-height: 200px;
  overflow: hidden;
}
.tree-expand-enter-from,
.tree-expand-leave-to {
  max-height: 0;
  opacity: 0;
}

.aside-spacer { flex: 1; min-height: 8px; }

.aside-footer {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding-top: 6px;
  border-top: 1px solid var(--border-light);
  flex-shrink: 0;
}

.api-status {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: var(--radius);
  cursor: default;
  background: rgba(0,0,0,0.03);
  margin-top: 2px;
}
.api-status:not(.configured) { cursor: pointer; }
.api-status:not(.configured):hover { background: rgba(0,0,0,0.06); }
.api-dot {
  width: 7px; height: 7px;
  border-radius: 50%;
  background: #f97316;
  flex-shrink: 0;
}
.api-status.configured .api-dot { background: #22c55e; }
.api-text {
  flex: 1; font-size: 11.5px; color: var(--text-secondary);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.api-arrow { color: var(--muted); }

/* ── Main ── */
.main-wrap {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--bg);
}
.topbar {
  height: 50px;
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 28px;
  flex-shrink: 0;
  background: var(--bg);
}
.topbar-title {
  font-size: 14px;
  font-weight: 600;
  color: #0f0f0f;
}
.main {
  flex: 1;
  /* ybw [2026-05-23]: min-height:0 防止 flex 子项溢出父容器高度 */
  min-height: 0;
  overflow: auto;
  padding: 24px 28px;
}
/* ybw [2026-05-23]: 对话/主页全高模式：
   改为 overflow:hidden（不再是滚动容器），
   这样子组件 height:100% 能正确继承到 flex 计算高度。
   overflow:auto 会导致百分比高度基准不确定，子组件高度塌缩。 */
.main-full {
  padding: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
/* 让 router-view 的直接子节点（各 View 组件）也撑满 */
.main-full :deep(> *) {
  flex: 1;
  min-height: 0;
}

/* ── 路由切换动画 ── */
.fade-enter-active, .fade-leave-active { transition: opacity 0.15s; }
.fade-enter-from, .fade-leave-to { opacity: 0; }
</style>
