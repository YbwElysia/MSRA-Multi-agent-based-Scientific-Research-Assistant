<template>
  <div class="tracker-page">
    <header class="workspace-head">
      <div>
        <div class="eyebrow">前沿跟踪 / {{ pageTitle }}</div>
        <h1>{{ pageTitle }}</h1>
        <p>{{ pageDesc }}</p>
      </div>
      <div v-if="mode" class="runbar">
        <el-select v-model="selectedSub" placeholder="选择订阅" size="small" :disabled="!subs.length">
          <el-option v-for="s in subs" :key="s.id" :label="s.name" :value="s.id" />
        </el-select>
        <el-button size="small" type="primary" :loading="isRunning(mode)" :disabled="!selectedSub" @click="run(mode)">
          {{ runLabel }}
        </el-button>
      </div>
    </header>

    <el-alert v-if="!llmConfigured && mode !== 'fetch_only'" type="info" show-icon :closable="false" class="cfg-alert">
      <template #title>
        报告生成需要大模型 API Key。请先前往
        <a @click="$router.push('/settings')" style="cursor:pointer;color:#4a6cf7">设置</a>
        配置。
      </template>
    </el-alert>
    <el-alert v-if="lastError" type="error" show-icon :title="lastError" :closable="true" @close="lastError=''" class="cfg-alert" />

    <section v-if="section === 'subscriptions'" class="subscriptions-workspace">
      <div class="sub-editor">
        <div class="section-head">
          <h2>新增订阅</h2>
          <p>用关键词和 arXiv 分类定义一个持续跟踪的研究方向。</p>
        </div>
        <el-form label-position="top" class="sub-form">
          <el-form-item label="名称">
            <el-input v-model="form.name" placeholder="大模型 Agent" size="small" />
          </el-form-item>
          <el-form-item label="关键词（逗号分隔）">
            <el-input v-model="form.keywords" placeholder="LLM, agent, RAG" size="small" />
          </el-form-item>
          <el-form-item label="arXiv 分类（可选）">
            <el-input v-model="form.arxiv_category" placeholder="cs.AI" size="small" />
          </el-form-item>
          <el-button size="small" type="primary" :disabled="!form.name || !form.keywords" @click="createSub">
            保存订阅
          </el-button>
        </el-form>
      </div>

      <div class="sub-directory">
        <div class="section-head">
          <h2>订阅列表</h2>
          <p>选择一个订阅后，可以在日报、周报、趋势分析或仅采集中运行。</p>
        </div>
        <el-empty v-if="!subs.length" description="暂无订阅" />
        <div v-else class="sub-list">
          <button
            v-for="s in subs"
            :key="s.id"
            class="sub-row"
            :class="{ active: selectedSub === s.id }"
            @click="selectedSub = s.id"
          >
            <span>
              <strong>{{ s.name }}</strong>
              <small>{{ s.keywords }}</small>
            </span>
            <em>{{ s.arxiv_category || 'all' }}</em>
          </button>
        </div>
      </div>
    </section>

    <section v-else class="mode-workspace">
      <div class="context-strip">
        <div>
          <span>当前订阅</span>
          <strong>{{ selectedSubscription?.name || '未选择' }}</strong>
        </div>
        <div>
          <span>已采集论文</span>
          <strong>{{ feed.length }}</strong>
        </div>
        <div>
          <span>执行状态</span>
          <strong>{{ isRunning(mode) ? '运行中' : '就绪' }}</strong>
        </div>
      </div>

      <div v-if="mode !== 'fetch_only'" class="view-switch">
        <button :class="{ active: currentView === 'report' }" @click="setModeView(mode, 'report')">报告</button>
        <button :class="{ active: currentView === 'papers' }" @click="setModeView(mode, 'papers')">新论文</button>
      </div>

      <DigestDocument v-if="mode !== 'fetch_only' && currentView === 'report'" :digest="latestDigest(mode)" :empty-text="`点击“${runLabel}”生成报告`" />
      <PaperShowcase
        v-else
        :papers="feed"
        :empty-text="mode === 'fetch_only' ? '开始采集后在这里显示新论文' : '暂无采集论文'"
        @import="importPaper"
        @open="open"
        @expand="expandedPaper = $event"
      />
    </section>

    <teleport to="body">
      <transition name="modal-fade">
        <div v-if="expandedPaper" class="paper-overlay" @click.self="expandedPaper = null">
          <div class="paper-modal">
            <button class="modal-close" @click="expandedPaper = null">×</button>
            <div class="modal-cover" :style="{ '--accent': cardColors[0] }">
              <div class="modal-cover-glow" />
              <div class="modal-cover-content">
                <span v-for="t in (expandedPaper.topic_tags || expandedPaper.categories || []).slice(0, 4)" :key="t">{{ t }}</span>
              </div>
            </div>
            <div class="modal-body">
              <h2>{{ expandedPaper.title }}</h2>
              <p class="modal-authors">{{ expandedPaper.authors }}</p>
              <p v-if="expandedPaper.arxiv_id" class="modal-arxiv">arXiv: {{ expandedPaper.arxiv_id }}</p>
              <div class="modal-section-label">{{ expandedPaper.brief_markdown ? '简报' : '摘要' }}</div>
              <div v-if="expandedPaper.brief_markdown" class="markdown-body" v-html="md(expandedPaper.brief_markdown)" />
              <p v-else class="modal-abstract">{{ expandedPaper.abstract }}</p>
              <div class="modal-actions">
                <button class="modal-btn primary" @click.stop="importPaper(expandedPaper); expandedPaper = null">
                  <el-icon :size="13"><DocumentAdd /></el-icon> 导入文献库
                </button>
                <button v-if="expandedPaper.pdf_url" class="modal-btn" @click.stop="open(expandedPaper.pdf_url)">
                  <el-icon :size="13"><View /></el-icon> arXiv 查看
                </button>
              </div>
            </div>
          </div>
        </div>
      </transition>
    </teleport>
  </div>
</template>

<script setup>
import { computed, defineComponent, h, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { DocumentAdd, View } from '@element-plus/icons-vue'
import { marked } from 'marked'
import api from '../api/client'

const route = useRoute()
const router = useRouter()

const subs = ref([])
const digests = ref([])
const feed = ref([])
const form = ref({ name: '', keywords: '', arxiv_category: '' })
const selectedSub = ref(null)
const runningTasks = ref({})
const modeViews = ref({ daily: 'report', weekly: 'report', trends: 'report' })
const lastError = ref('')
const llmConfigured = ref(true)
const expandedPaper = ref(null)
const cardColors = ['#4a6cf7', '#06b6d4', '#22c55e', '#f97316', '#a855f7']

const md = (t) => marked.parse(t || '')
const selectedSubscription = computed(() => subs.value.find(s => s.id === selectedSub.value))
const section = computed(() => normalizeSection(route.query.tab))
const mode = computed(() => {
  if (section.value === 'daily') return 'daily'
  if (section.value === 'weekly') return 'weekly'
  if (section.value === 'trends') return 'trends'
  if (section.value === 'fetch') return 'fetch_only'
  return null
})
const currentView = computed(() => (mode.value === 'fetch_only' ? 'papers' : modeViews.value[mode.value] || 'report'))
const pageTitle = computed(() => ({
  subscriptions: '订阅管理',
  daily: '日报',
  weekly: '周报',
  trends: '趋势分析',
  fetch: '仅采集',
}[section.value]))
const pageDesc = computed(() => ({
  subscriptions: '维护研究方向、关键词和 arXiv 分类。',
  daily: '同一订阅一天只生成一份日报，前 5 篇论文生成简报。',
  weekly: '围绕当前订阅汇总近期论文动态。',
  trends: '观察热点方向、主题分布和重点论文。',
  fetch: '只拉取 arXiv、去重并保存论文，不调用 LLM。',
}[section.value]))
const runLabel = computed(() => ({
  daily: '生成今日日报',
  weekly: '生成本周周报',
  trends: '生成趋势分析',
  fetch_only: '开始采集',
}[mode.value] || '运行'))

function normalizeSection(value) {
  const key = String(value || 'daily')
  if (key === 'subs') return 'subscriptions'
  if (key === 'briefs' || key === 'digests') return 'daily'
  if (key === 'fetch_only') return 'fetch'
  return ['subscriptions', 'daily', 'weekly', 'trends', 'fetch'].includes(key) ? key : 'daily'
}

function runKey(runMode, subId = selectedSub.value) {
  return `${subId}:${runMode}`
}

function isRunning(runMode, subId = selectedSub.value) {
  const status = runningTasks.value[runKey(runMode, subId)]?.status
  return status === 'pending' || status === 'running'
}

function setRunningTask(subId, runMode, task) {
  runningTasks.value = { ...runningTasks.value, [runKey(runMode, subId)]: task }
}

function clearRunningTask(subId, runMode) {
  const next = { ...runningTasks.value }
  delete next[runKey(runMode, subId)]
  runningTasks.value = next
}

function modeLabel(runMode) {
  return {
    daily: '日报',
    weekly: '周报',
    trends: '趋势分析',
    fetch_only: '仅采集',
  }[runMode] || runMode
}

function setModeView(runMode, view) {
  modeViews.value = { ...modeViews.value, [runMode]: view }
}

function digestTypeForMode(runMode) {
  return runMode === 'trends' ? 'trends' : runMode === 'weekly' ? 'weekly' : 'daily'
}

function latestDigest(runMode) {
  const digestType = digestTypeForMode(runMode)
  return digests.value.find(d => d.digest_type === digestType && (!selectedSub.value || d.subscription_id === selectedSub.value))
}

function paperPreview(paper) {
  return (paper.brief_markdown || paper.abstract || '').replace(/[#*`]/g, '')
}

function shortAuthors(authors) {
  if (!authors) return ''
  const list = authors.split(',').map(a => a.trim())
  if (list.length <= 2) return list.join(', ')
  return `${list[0]} 等`
}

function formatTime(value) {
  if (!value) return ''
  return new Date(value).toLocaleString()
}

function formatApiError(e) {
  const d = e.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map(x => x.msg || JSON.stringify(x)).join('; ')
  return e.message || '请求失败'
}

async function load() {
  try {
    const [h, s, d, f] = await Promise.all([
      api.get('/health').catch(() => ({ data: { llm_configured: false } })),
      api.get('/subscriptions'),
      api.get('/digests'),
      api.get('/tracker/feed', { params: selectedSub.value ? { subscription_id: selectedSub.value } : {} }),
    ])
    llmConfigured.value = h.data.llm_configured
    subs.value = s.data
    digests.value = d.data
    feed.value = f.data
    if (subs.value.length && !selectedSub.value) selectedSub.value = subs.value[0].id
  } catch (e) {
    lastError.value = `加载数据失败：${formatApiError(e)}`
  }
}

async function pollResults(taskId, runMode, subId, attempts = 40) {
  for (let i = 0; i < attempts; i++) {
    await new Promise(r => setTimeout(r, 3000))
    try {
      const { data: task } = await api.get(`/agents/tasks/${taskId}`)
      if (task.status === 'failed') {
        lastError.value = task.error_message || '任务失败'
        clearRunningTask(subId, runMode)
        return
      }
      if (task.status === 'completed') {
        clearRunningTask(subId, runMode)
        if (selectedSub.value === subId) await load()
        if (runMode !== 'fetch_only') setModeView(runMode, 'report')
        ElMessage.success(`${modeLabel(runMode)}已完成`)
        return
      }
      if (task.status === 'pending' || task.status === 'running') {
        setRunningTask(subId, runMode, { taskId, status: task.status })
      }
    } catch { /* ignore transient polling failures */ }
  }
  clearRunningTask(subId, runMode)
  ElMessage.warning('处理时间较长，请稍后刷新')
}

async function createSub() {
  if (!form.value.name || !form.value.keywords) {
    ElMessage.warning('请填写名称和关键词')
    return
  }
  lastError.value = ''
  try {
    const { data } = await api.post('/subscriptions', form.value)
    ElMessage.success('订阅已保存')
    form.value = { name: '', keywords: '', arxiv_category: '' }
    await load()
    selectedSub.value = data.id
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  }
}

async function run(runMode) {
  if (!selectedSub.value) {
    ElMessage.warning('请先选择订阅')
    return
  }
  const subId = selectedSub.value
  if (isRunning(runMode, subId)) return

  setRunningTask(subId, runMode, { taskId: null, status: 'pending' })
  lastError.value = ''
  try {
    const { data } = await api.post(`/subscriptions/${subId}/run-digest`, null, {
      params: { mode: runMode },
      timeout: 600000,
    })
    const status = data.data?.status
    const reused = data.data?.reused
    setRunningTask(subId, runMode, {
      taskId: data.task_id,
      status: status === 'completed' ? 'completed' : 'running',
      reused,
    })

    if (status === 'completed') {
      clearRunningTask(subId, runMode)
      if (selectedSub.value === subId) await load()
      if (runMode !== 'fetch_only') setModeView(runMode, 'report')
      ElMessage.success(reused ? '已有结果，已加载现有内容' : `${modeLabel(runMode)}已完成`)
      return
    }

    ElMessage.info(reused ? '已有任务正在执行，继续等待结果' : `${modeLabel(runMode)}任务已启动`)
    pollResults(data.task_id, runMode, subId)
  } catch (e) {
    clearRunningTask(subId, runMode)
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  }
}

async function importPaper(p) {
  try {
    await api.post('/papers/from-arxiv', null, { params: { arxiv_id: p.arxiv_id } })
    ElMessage.success('已导入文献库')
  } catch (e) {
    ElMessage.error(`导入失败：${formatApiError(e)}`)
  }
}

function open(url) {
  window.open(url, '_blank')
}

watch(selectedSub, () => {
  load()
})

watch(section, (value) => {
  if (String(route.query.tab || '') !== value && !route.query.tab) {
    router.replace({ path: '/tracker', query: { tab: value } })
  }
})

onMounted(load)

const DigestDocument = defineComponent({
  name: 'DigestDocument',
  props: {
    digest: { type: Object, default: null },
    emptyText: { type: String, default: '暂无报告' },
  },
  setup(props) {
    return () => props.digest
      ? h('article', { class: 'digest-document' }, [
        h('div', { class: 'digest-head' }, [
          h('div', [
            h('h2', props.digest.title),
            h('p', `生成时间：${formatTime(props.digest.created_at)}`),
          ]),
          h('span', { class: 'digest-pill' }, props.digest.digest_type),
        ]),
        h('div', { class: 'markdown-body', innerHTML: md(props.digest.content_markdown) }),
      ])
      : h('div', { class: 'empty-state' }, props.emptyText)
  },
})

const PaperShowcase = defineComponent({
  name: 'PaperShowcase',
  props: {
    papers: { type: Array, required: true },
    emptyText: { type: String, default: '暂无论文' },
  },
  emits: ['import', 'open', 'expand'],
  setup(props, { emit }) {
    return () => props.papers.length
      ? h('div', { class: 'paper-showcase' }, [
        h('div', { class: 'paper-showcase-head' }, [
          h('div', [
            h('span', '最新采集'),
            h('strong', `${props.papers.length} 篇论文 · ${props.papers.filter(p => p.brief_markdown).length} 篇已生成简报`),
          ]),
        ]),
        h('div', { class: 'cards-grid' }, props.papers.slice(0, 3).map((p, idx) => h('button', {
          class: 'paper-card',
          key: p.id,
          style: { '--accent': cardColors[idx % cardColors.length] },
          onClick: () => emit('expand', p),
        }, [
          h('div', { class: 'pc-cover' }, [
            h('div', { class: 'pc-cover-glow' }),
            h('div', { class: 'pc-cover-index' }, String(idx + 1).padStart(2, '0')),
            h('div', { class: 'pc-cover-tags' }, (p.topic_tags || p.categories || []).slice(0, 2).map(t => h('span', { class: 'pc-tag', key: t }, t))),
          ]),
          h('div', { class: 'pc-body' }, [
            h('h3', { class: 'pc-title' }, p.title),
            h('p', { class: 'pc-authors' }, shortAuthors(p.authors)),
            h('span', { class: 'pc-mode-tag' }, p.brief_markdown ? '已生成简报' : '摘要'),
            h('p', { class: 'pc-abstract' }, `${paperPreview(p).slice(0, 120)}${paperPreview(p).length > 120 ? '...' : ''}`),
            p.relevance_score ? h('div', { class: 'pc-score' }, [
              h('div', { class: 'pc-score-track' }, h('div', { class: 'pc-score-bar', style: { width: `${p.relevance_score * 100}%` } })),
              h('span', `${(p.relevance_score * 100).toFixed(0)}%`),
            ]) : null,
          ]),
        ]))),
        props.papers.length > 3 ? h('div', { class: 'paper-more' }, [
          h('div', { class: 'paper-more-title' }, `更多论文（${props.papers.length - 3} 篇）`),
          ...props.papers.slice(3).map(p => h('div', { class: 'paper-row', key: p.id, onClick: () => emit('expand', p) }, [
            h('div', { class: 'paper-row-main' }, [
              h('strong', p.title),
              h('span', `${shortAuthors(p.authors)}${p.arxiv_id ? ` · ${p.arxiv_id}` : ''} · ${p.brief_markdown ? '已生成简报' : '摘要'}`),
            ]),
            h('div', { class: 'paper-row-actions', onClick: e => e.stopPropagation() }, [
              h('button', { onClick: () => emit('import', p) }, '导入'),
              p.pdf_url ? h('button', { onClick: () => emit('open', p.pdf_url) }, 'PDF') : null,
            ]),
          ])),
        ]) : null,
      ])
      : h('div', { class: 'empty-state' }, props.emptyText)
  },
})
</script>

<style scoped>
.tracker-page {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  gap: 16px;
}
.workspace-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 4px;
}
.eyebrow {
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  margin-bottom: 6px;
}
.workspace-head h1 {
  margin: 0;
  color: #111;
  font-size: 24px;
  font-weight: 750;
}
.workspace-head p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
}
.runbar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 360px;
}
.runbar :deep(.el-select) {
  flex: 1;
}
.cfg-alert {
  margin-bottom: 2px;
}
.subscriptions-workspace {
  display: grid;
  grid-template-columns: minmax(260px, 340px) 1fr;
  gap: 16px;
}
.sub-editor,
.sub-directory {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 16px;
}
.section-head h2 {
  margin: 0;
  color: #111;
  font-size: 15px;
}
.section-head p {
  margin: 5px 0 14px;
  color: var(--muted);
  font-size: 12px;
}
.sub-form :deep(.el-form-item) {
  margin-bottom: 12px;
}
.sub-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sub-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  padding: 11px 12px;
  text-align: left;
  cursor: pointer;
}
.sub-row:hover,
.sub-row.active {
  background: var(--bg-secondary);
  border-color: var(--border);
}
.sub-row span {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 3px;
}
.sub-row strong {
  color: #111;
  font-size: 13px;
}
.sub-row small,
.sub-row em {
  color: var(--muted);
  font-size: 12px;
  font-style: normal;
}
.mode-workspace {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.context-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.context-strip > div {
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.context-strip span {
  color: var(--muted);
  font-size: 11px;
}
.context-strip strong {
  color: #111;
  font-size: 14px;
}
.view-switch {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  align-self: flex-start;
  background: #eef0f3;
  border-radius: 8px;
  padding: 3px;
}
.view-switch button {
  min-width: 82px;
  height: 30px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
}
.view-switch button.active {
  background: #fff;
  color: #111;
  box-shadow: 0 1px 4px rgba(0,0,0,0.08);
}
.digest-document {
  max-width: 920px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 24px 28px;
}
.digest-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--border-light);
  padding-bottom: 16px;
  margin-bottom: 18px;
}
.digest-head h2 {
  margin: 0 0 5px;
  color: #111;
  font-size: 19px;
}
.digest-head p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}
.digest-pill {
  align-self: flex-start;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 700;
  padding: 3px 9px;
}
.markdown-body :deep(h1) {
  font-size: 20px;
  margin: 14px 0 8px;
}
.markdown-body :deep(h2) {
  font-size: 16px;
  margin: 16px 0 7px;
}
.markdown-body :deep(h3) {
  font-size: 14px;
  margin: 14px 0 6px;
}
.markdown-body :deep(p),
.markdown-body :deep(li) {
  font-size: 14px;
  line-height: 1.75;
}
.paper-showcase {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.paper-showcase-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.paper-showcase-head div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.paper-showcase-head span {
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.paper-showcase-head strong {
  color: #111;
  font-size: 15px;
}
.cards-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}
.paper-card {
  height: 284px;
  display: grid;
  grid-template-rows: 86px 1fr;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow-card);
  cursor: pointer;
  overflow: hidden;
  padding: 0;
  text-align: left;
  transition: transform 0.18s, box-shadow 0.18s;
}
.paper-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 8px 24px rgba(0,0,0,0.1);
}
.pc-cover {
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent), #000 28%));
  position: relative;
  overflow: hidden;
}
.pc-cover-glow {
  position: absolute;
  inset: 0;
  background: radial-gradient(circle at 28% 45%, rgba(255,255,255,0.18), transparent 62%);
}
.pc-cover-index {
  position: absolute;
  top: 10px;
  left: 14px;
  color: rgba(255,255,255,0.24);
  font-size: 30px;
  font-weight: 850;
  line-height: 1;
}
.pc-cover-tags {
  position: absolute;
  bottom: 10px;
  left: 12px;
  right: 12px;
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}
.pc-tag {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 2px 8px;
  background: rgba(255,255,255,0.2);
  border-radius: 999px;
  color: rgba(255,255,255,0.92);
  font-size: 10px;
  font-weight: 650;
}
.pc-body {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 12px 14px 14px;
}
.pc-title {
  min-height: 38px;
  margin: 0 0 5px;
  color: #111;
  display: -webkit-box;
  font-size: 13px;
  font-weight: 750;
  line-height: 1.42;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.pc-authors {
  height: 16px;
  margin: 0 0 7px;
  color: var(--muted);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pc-mode-tag {
  display: inline-flex;
  width: fit-content;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--muted);
  font-size: 10px;
  font-weight: 650;
  margin-bottom: 7px;
}
.pc-abstract {
  flex: 1;
  margin: 0 0 8px;
  color: var(--text-secondary);
  display: -webkit-box;
  font-size: 12px;
  line-height: 1.55;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
}
.pc-score {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: auto;
}
.pc-score-track {
  flex: 1;
  max-width: 92px;
  height: 3px;
  background: var(--bg-secondary);
  border-radius: 999px;
  overflow: hidden;
}
.pc-score-bar {
  height: 100%;
  background: var(--accent);
}
.pc-score span {
  color: var(--muted);
  font-size: 10px;
}
.paper-more {
  margin-top: 4px;
}
.paper-more-title {
  color: var(--muted);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 8px;
}
.paper-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  margin-bottom: 7px;
}
.paper-row:hover {
  background: var(--bg-secondary);
}
.paper-row-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.paper-row-main strong {
  color: #111;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.paper-row-main span {
  color: var(--muted);
  font-size: 11px;
}
.paper-row-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}
.paper-row-actions button {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 9px;
}
.empty-state {
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: #fff;
  color: var(--muted);
  font-size: 13px;
  padding: 42px 16px;
  text-align: center;
}
.paper-overlay {
  position: fixed;
  inset: 0;
  z-index: 2000;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0,0,0,0.45);
  backdrop-filter: blur(8px);
  padding: 24px;
}
.paper-modal {
  position: relative;
  width: min(660px, 92vw);
  max-height: 86vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fff;
  border-radius: 10px;
  box-shadow: 0 24px 60px rgba(0,0,0,0.25);
}
.modal-close {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 3;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: none;
  background: rgba(255,255,255,0.34);
  color: #fff;
  cursor: pointer;
}
.modal-cover {
  height: 132px;
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent), #000 32%));
  position: relative;
  overflow: hidden;
  flex-shrink: 0;
}
.modal-cover-glow {
  position: absolute;
  inset: 0;
  background: radial-gradient(circle at 24% 40%, rgba(255,255,255,0.22), transparent 58%);
}
.modal-cover-content {
  position: absolute;
  left: 22px;
  right: 54px;
  bottom: 18px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.modal-cover-content span {
  background: rgba(255,255,255,0.2);
  border-radius: 999px;
  color: #fff;
  font-size: 11px;
  padding: 3px 10px;
}
.modal-body {
  overflow-y: auto;
  padding: 22px 28px 28px;
}
.modal-body h2 {
  margin: 0 0 8px;
  color: #111;
  font-size: 18px;
  line-height: 1.42;
}
.modal-authors,
.modal-arxiv {
  color: var(--muted);
  font-size: 12px;
  margin: 4px 0;
}
.modal-section-label {
  border-top: 1px solid var(--border-light);
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  margin-top: 16px;
  padding-top: 14px;
}
.modal-abstract {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}
.modal-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 18px;
}
.modal-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  color: #111;
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
  padding: 8px 14px;
}
.modal-btn.primary {
  background: #1a1a1a;
  color: #fff;
  border-color: #1a1a1a;
}
.modal-fade-enter-active,
.modal-fade-leave-active {
  transition: opacity 0.18s;
}
.modal-fade-enter-from,
.modal-fade-leave-to {
  opacity: 0;
}
@media (max-width: 980px) {
  .workspace-head,
  .runbar {
    flex-direction: column;
    width: 100%;
    min-width: 0;
  }
  .subscriptions-workspace,
  .context-strip {
    grid-template-columns: 1fr;
  }
  .cards-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .cards-grid {
    grid-template-columns: 1fr;
  }
}

.mode-workspace :deep(.digest-document) {
  max-width: 920px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 24px 28px;
}
.mode-workspace :deep(.digest-head) {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--border-light);
  padding-bottom: 16px;
  margin-bottom: 18px;
}
.mode-workspace :deep(.digest-head h2) {
  margin: 0 0 5px;
  color: #111;
  font-size: 19px;
}
.mode-workspace :deep(.digest-head p) {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}
.mode-workspace :deep(.digest-pill) {
  align-self: flex-start;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 700;
  padding: 3px 9px;
}
.mode-workspace :deep(.paper-showcase) {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.mode-workspace :deep(.paper-showcase-head) {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.mode-workspace :deep(.paper-showcase-head div) {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.mode-workspace :deep(.paper-showcase-head span) {
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.mode-workspace :deep(.paper-showcase-head strong) {
  color: #111;
  font-size: 15px;
}
.mode-workspace :deep(.cards-grid) {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}
.mode-workspace :deep(.paper-card) {
  height: 284px;
  display: grid;
  grid-template-rows: 86px 1fr;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow-card);
  cursor: pointer;
  overflow: hidden;
  padding: 0;
  text-align: left;
  transition: transform 0.18s, box-shadow 0.18s;
}
.mode-workspace :deep(.paper-card:hover) {
  transform: translateY(-3px);
  box-shadow: 0 8px 24px rgba(0,0,0,0.1);
}
.mode-workspace :deep(.pc-cover) {
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent), #000 28%));
  position: relative;
  overflow: hidden;
}
.mode-workspace :deep(.pc-cover-glow) {
  position: absolute;
  inset: 0;
  background: radial-gradient(circle at 28% 45%, rgba(255,255,255,0.18), transparent 62%);
}
.mode-workspace :deep(.pc-cover-index) {
  position: absolute;
  top: 10px;
  left: 14px;
  color: rgba(255,255,255,0.24);
  font-size: 30px;
  font-weight: 850;
  line-height: 1;
}
.mode-workspace :deep(.pc-cover-tags) {
  position: absolute;
  bottom: 10px;
  left: 12px;
  right: 12px;
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}
.mode-workspace :deep(.pc-tag) {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 2px 8px;
  background: rgba(255,255,255,0.2);
  border-radius: 999px;
  color: rgba(255,255,255,0.92);
  font-size: 10px;
  font-weight: 650;
}
.mode-workspace :deep(.pc-body) {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 12px 14px 14px;
}
.mode-workspace :deep(.pc-title) {
  min-height: 38px;
  margin: 0 0 5px;
  color: #111;
  display: -webkit-box;
  font-size: 13px;
  font-weight: 750;
  line-height: 1.42;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.mode-workspace :deep(.pc-authors) {
  height: 16px;
  margin: 0 0 7px;
  color: var(--muted);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mode-workspace :deep(.pc-mode-tag) {
  display: inline-flex;
  width: fit-content;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--muted);
  font-size: 10px;
  font-weight: 650;
  margin-bottom: 7px;
}
.mode-workspace :deep(.pc-abstract) {
  flex: 1;
  margin: 0 0 8px;
  color: var(--text-secondary);
  display: -webkit-box;
  font-size: 12px;
  line-height: 1.55;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
}
.mode-workspace :deep(.pc-score) {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-top: auto;
}
.mode-workspace :deep(.pc-score-track) {
  flex: 1;
  max-width: 92px;
  height: 3px;
  background: var(--bg-secondary);
  border-radius: 999px;
  overflow: hidden;
}
.mode-workspace :deep(.pc-score-bar) {
  height: 100%;
  background: var(--accent);
}
.mode-workspace :deep(.pc-score span) {
  color: var(--muted);
  font-size: 10px;
}
.mode-workspace :deep(.paper-more) {
  margin-top: 4px;
}
.mode-workspace :deep(.paper-more-title) {
  color: var(--muted);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 8px;
}
.mode-workspace :deep(.paper-row) {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  margin-bottom: 7px;
}
.mode-workspace :deep(.paper-row:hover) {
  background: var(--bg-secondary);
}
.mode-workspace :deep(.paper-row-main) {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.mode-workspace :deep(.paper-row-main strong) {
  color: #111;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mode-workspace :deep(.paper-row-main span) {
  color: var(--muted);
  font-size: 11px;
}
.mode-workspace :deep(.paper-row-actions) {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}
.mode-workspace :deep(.paper-row-actions button) {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 9px;
}
.mode-workspace :deep(.empty-state) {
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: #fff;
  color: var(--muted);
  font-size: 13px;
  padding: 42px 16px;
  text-align: center;
}
@media (max-width: 980px) {
  .mode-workspace :deep(.cards-grid) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 640px) {
  .mode-workspace :deep(.cards-grid) {
    grid-template-columns: 1fr;
  }
}
</style>
