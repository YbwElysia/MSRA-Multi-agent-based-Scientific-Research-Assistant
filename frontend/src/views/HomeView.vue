<template>
  <motion.div
    class="home"
    :initial="{ opacity: 0 }"
    :animate="{ opacity: 1 }"
    :transition="{ duration: 0.3 }"
  >
    <!-- Hero ─────────────────────────────── -->
    <section class="hero">
      <motion.div
        class="hero-inner"
        :initial="{ opacity: 0, y: 18 }"
        :animate="{ opacity: 1, y: 0 }"
        :transition="{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }"
      >
        <!-- Logo / 品牌区 -->
        <div class="hero-brand">
          <div class="hero-logo">
            <el-icon :size="28" color="#fff"><Reading /></el-icon>
          </div>
          <div>
            <h1 class="hero-name">科研文献智能</h1>
            <p class="hero-sub">
              <span class="online-dot" />
              为你 24 小时随时在线
            </p>
          </div>
        </div>

        <!-- 大输入框风格占位区（快捷入口） -->
        <motion.div
          class="hero-input-area"
          :initial="{ opacity: 0, y: 10 }"
          :animate="{ opacity: 1, y: 0 }"
          :transition="{ delay: 0.1, duration: 0.35 }"
          @click="startConversationShortcut"
        >
          <span class="placeholder-text">请输入任务，交给我来帮你完成…</span>
          <el-upload
            :show-file-list="false"
            :http-request="uploadPdf"
            accept=".pdf"
            @click.stop
          >
            <el-button
              round
              size="small"
              class="attach-btn"
              @click.stop
            >
              <el-icon><Paperclip /></el-icon>
              上传 PDF
            </el-button>
          </el-upload>
          <motion.button
            class="send-btn"
            :whileHover="{ scale: 1.05 }"
            :whileTap="{ scale: 0.96 }"
            @click.stop="startConversationShortcut"
          >
            <el-icon color="#fff" :size="16"><ArrowRight /></el-icon>
          </motion.button>
        </motion.div>

        <!-- 分类 Tab -->
        <motion.div
          class="tabs"
          :initial="{ opacity: 0 }"
          :animate="{ opacity: 1 }"
          :transition="{ delay: 0.18 }"
        >
          <span
            v-for="t in tabs"
            :key="t.key"
            class="tab"
            :class="{ active: activeTab === t.key }"
            @click="activeTab = t.key"
          >
            {{ t.label }}
          </span>
        </motion.div>
      </motion.div>
    </section>

    <!-- 任务卡片 ───────────────────────────── -->
    <section class="cards-section">
      <motion.div
        class="cards-grid"
        :initial="'hidden'"
        :animate="'show'"
        :variants="{
          hidden: {},
          show: { transition: { staggerChildren: 0.06, delayChildren: 0.22 } },
        }"
      >
        <motion.div
          v-for="card in currentCards"
          :key="card.title"
          class="task-card"
          :variants="{ hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0 } }"
          :whileHover="{ y: -3, boxShadow: '0 8px 24px rgba(0,0,0,0.08)' }"
          :transition="{ type: 'spring', stiffness: 360, damping: 26 }"
          @click="$router.push(card.path)"
        >
          <div class="card-icon" :style="{ background: card.iconBg }">
            <el-icon :size="18" color="#fff"><component :is="card.icon" /></el-icon>
          </div>
          <div class="card-body">
            <h3 class="card-title">{{ card.title }}</h3>
            <p class="card-desc">{{ card.desc }}</p>
          </div>
          <el-icon class="card-arrow" :size="14"><ArrowRight /></el-icon>
        </motion.div>
      </motion.div>
    </section>

    <!-- 最近报告 ────────────────────────────── -->
    <section v-if="recentDigests.length" class="recent-section">
      <div class="section-header">
        <span class="section-label">最近报告</span>
        <span class="section-more" @click="$router.push('/tracker')">查看全部</span>
      </div>
      <motion.div
        class="recent-list"
        :initial="'hidden'"
        :animate="'show'"
        :variants="{
          hidden: {},
          show: { transition: { staggerChildren: 0.05, delayChildren: 0.3 } },
        }"
      >
        <motion.div
          v-for="d in recentDigests"
          :key="d.id"
          class="recent-item"
          :variants="{ hidden: { opacity: 0, x: -8 }, show: { opacity: 1, x: 0 } }"
          :whileHover="{ backgroundColor: '#f7f7f7' }"
          @click="$router.push('/tracker')"
        >
          <span class="digest-badge">{{ digestLabel(d.digest_type) }}</span>
          <span class="digest-title">{{ d.title }}</span>
          <el-icon :size="13" class="digest-arrow"><ArrowRight /></el-icon>
        </motion.div>
      </motion.div>
    </section>

    <!-- 数据概览 ────────────────────────────── -->
    <motion.section
      v-if="!loading"
      class="stats-section"
      :initial="{ opacity: 0 }"
      :animate="{ opacity: 1 }"
      :transition="{ delay: 0.4 }"
    >
      <div
        v-for="(s, i) in statItems"
        :key="s.label"
        class="stat-item"
      >
        <motion.span
          class="stat-num"
          :initial="{ opacity: 0, scale: 0.8 }"
          :animate="{ opacity: 1, scale: 1 }"
          :transition="{ delay: 0.42 + i * 0.07, type: 'spring', stiffness: 280 }"
        >
          {{ s.value }}
        </motion.span>
        <span class="stat-label">{{ s.label }}</span>
      </div>
    </motion.section>
  </motion.div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, Paperclip } from '@element-plus/icons-vue'
import { motion } from 'motion-v'
import api from '../api/client'

const router = useRouter()
const loading = ref(true)
const overview = ref({ papers: 0, subs: 0, digests: 0 })
const recentDigests = ref([])
const activeTab = ref('all')

const tabs = [
  { key: 'all', label: '推荐' },
  { key: 'track', label: '前沿跟踪' },
  { key: 'understand', label: '论文理解' },
  { key: 'generate', label: '内容生成' },
]

const allCards = [
  {
    title: '跟踪前沿动态',
    desc: '按方向订阅 arXiv，自动生成日报与论文简报',
    icon: 'TrendCharts',
    iconBg: '#4a6cf7',
    path: '/tracker',
    tab: 'track',
  },
  {
    title: '上传 PDF 解析',
    desc: '深度理解论文全文，建立本地向量索引',
    icon: 'Document',
    iconBg: '#22c55e',
    path: '/papers',
    tab: 'understand',
  },
  {
    title: '科研问答',
    desc: '基于论文内容的精准 RAG 问答',
    icon: 'ChatDotRound',
    iconBg: '#06b6d4',
    path: '/papers',
    tab: 'understand',
  },
  {
    title: '提取实现要点',
    desc: '抽取复现所需模型结构、超参、实验设置',
    icon: 'List',
    iconBg: '#a855f7',
    path: '/papers',
    tab: 'understand',
  },
  {
    title: '代码骨架生成',
    desc: '根据论文方法生成可扩展项目骨架',
    icon: 'Monitor',
    iconBg: '#f97316',
    path: '/papers',
    tab: 'generate',
  },
  {
    title: '生成汇报材料',
    desc: 'PPT 大纲、演讲稿、视频脚本一键生成',
    icon: 'VideoCamera',
    iconBg: '#ec4899',
    path: '/papers',
    tab: 'generate',
  },
]

const currentCards = computed(() => {
  if (activeTab.value === 'all') return allCards
  return allCards.filter((c) => c.tab === activeTab.value)
})

const statItems = computed(() => [
  { label: '文献', value: overview.value.papers },
  { label: '跟踪订阅', value: overview.value.subs },
  { label: '日报/周报', value: overview.value.digests },
])

function digestLabel(type) {
  const map = { daily: '日报', weekly: '周报', trends: '热点', recommend: '推荐' }
  return map[type] || type
}

async function uploadPdf({ file }) {
  const fd = new FormData()
  fd.append('file', file)
  try {
    const { data } = await api.post('/papers/upload', fd)
    ElMessage.success('上传成功，正在解析')
    if (data?.data?.paper_id) {
      router.push(`/papers/${data.data.paper_id}`)
    } else {
      router.push('/papers')
    }
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || '上传失败')
  }
}

async function startConversationShortcut() {
  try {
    const res = await api.post('/conversations', { title: '新对话' })
    router.push(`/conversations/${res.data.id}`)
  } catch {
    router.push('/conversations')
  }
}

onMounted(async () => {
  try {
    const [papers, subs, digests] = await Promise.all([
      api.get('/papers'),
      api.get('/subscriptions'),
      api.get('/digests'),
    ])
    overview.value = {
      papers: papers.data.length,
      subs: subs.data.length,
      digests: digests.data.length,
    }
    recentDigests.value = digests.data.slice(0, 3)
  } catch {
    /* ignore */
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.home {
  min-height: 100%;
  background: var(--bg);
}

/* ── Hero ── */
.hero {
  padding: 40px 40px 0;
  max-width: 860px;
  margin: 0 auto;
}
.hero-inner {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.hero-brand {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 28px;
}
.hero-logo {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: #1a1a1a;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.hero-name {
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.025em;
  margin: 0 0 4px;
  color: var(--text);
}
.hero-sub {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 13px;
  color: var(--muted);
  margin: 0;
}
.online-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #22c55e;
  box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.4);
  animation: onlinePulse 2.4s infinite;
  flex-shrink: 0;
}
@keyframes onlinePulse {
  0%   { box-shadow: 0 0 0 0   rgba(34,197,94,0.45); }
  70%  { box-shadow: 0 0 0 7px rgba(34,197,94,0);    }
  100% { box-shadow: 0 0 0 0   rgba(34,197,94,0);    }
}

/* 大输入框 */
.hero-input-area {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 20px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-input);
  cursor: text;
  margin-bottom: 20px;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.hero-input-area:hover {
  border-color: #d0d0d0;
  box-shadow: 0 0 0 1px rgba(0,0,0,0.1), 0 6px 20px rgba(0,0,0,0.07);
}
.placeholder-text {
  flex: 1;
  font-size: 15px;
  color: #b0b0b0;
  user-select: none;
}
.attach-btn {
  background: var(--bg-secondary) !important;
  border: 1px solid var(--border) !important;
  color: var(--text-secondary) !important;
  font-size: 12px !important;
  height: 32px !important;
  gap: 4px;
}
.send-btn {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: #1a1a1a;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: background 0.15s;
}
.send-btn:hover {
  background: #333;
}

/* Tabs */
.tabs {
  display: flex;
  gap: 4px;
  margin-bottom: 0;
  padding-bottom: 2px;
}
.tab {
  padding: 6px 14px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
  user-select: none;
}
.tab:hover {
  background: var(--bg-secondary);
  color: var(--text);
}
.tab.active {
  background: #1a1a1a;
  color: #fff;
}

/* ── Cards ── */
.cards-section {
  padding: 20px 40px 8px;
  max-width: 860px;
  margin: 0 auto;
}
.cards-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}
.task-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  cursor: pointer;
  transition: border-color 0.2s;
  box-shadow: var(--shadow-card);
}
.task-card:hover {
  border-color: #d4d4d4;
}
.card-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.card-body {
  flex: 1;
  min-width: 0;
}
.card-title {
  font-size: 13.5px;
  font-weight: 600;
  margin: 0 0 4px;
  color: var(--text);
  letter-spacing: -0.01em;
}
.card-desc {
  font-size: 12px;
  color: var(--muted);
  margin: 0;
  line-height: 1.5;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.card-arrow {
  color: var(--muted);
  margin-top: 2px;
  flex-shrink: 0;
}

/* ── Recent ── */
.recent-section {
  padding: 8px 40px 12px;
  max-width: 860px;
  margin: 0 auto;
}
.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.section-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.section-more {
  font-size: 12px;
  color: var(--muted);
  cursor: pointer;
  transition: color 0.15s;
}
.section-more:hover {
  color: var(--text);
}
.recent-list {
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: var(--surface);
}
.recent-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 16px;
  border-bottom: 1px solid var(--border-light);
  cursor: pointer;
  transition: background 0.12s;
}
.recent-item:last-child {
  border-bottom: none;
}
.digest-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  border: 1px solid var(--border);
  flex-shrink: 0;
}
.digest-title {
  flex: 1;
  font-size: 13.5px;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.digest-arrow {
  color: var(--muted);
  flex-shrink: 0;
}

/* ── Stats ── */
.stats-section {
  display: flex;
  gap: 0;
  padding: 12px 40px 40px;
  max-width: 860px;
  margin: 0 auto;
  border-top: 1px solid var(--border-light);
  margin-top: 8px;
}
.stat-item {
  display: flex;
  align-items: baseline;
  gap: 6px;
  padding-right: 28px;
  margin-right: 28px;
  border-right: 1px solid var(--border-light);
}
.stat-item:last-child {
  border-right: none;
}
.stat-num {
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--text);
  font-variant-numeric: tabular-nums;
}
.stat-label {
  font-size: 13px;
  color: var(--muted);
}
</style>
