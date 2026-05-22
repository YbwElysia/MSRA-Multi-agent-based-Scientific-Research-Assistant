<template>
  <div v-loading="loading" class="detail-page">
    <el-page-header @back="$router.push('/papers')" class="mb">
      <template #content>
        <span class="detail-title">文献处理工作台</span>
      </template>
    </el-page-header>

    <section class="paper-hero">
      <h1>{{ paper?.title || '论文详情' }}</h1>
      <div class="paper-meta-line">
        <el-tag size="small" effect="plain">{{ paper?.source || '-' }}</el-tag>
        <el-tag size="small" effect="plain">{{ paper?.category || '未分类' }}</el-tag>
        <el-tag :type="paper?.parse_status === 'completed' ? 'success' : 'info'" size="small">
          {{ paper?.parse_status || '-' }}
        </el-tag>
        <span>上传时间 {{ formatTime(paper?.created_at) }}</span>
      </div>
    </section>

    <el-card class="work-card" shadow="never">
      <template #header>
        <div class="work-header">
          <span>文献处理</span>
          <el-button
            type="primary"
            :loading="isPipelineRunning"
            :disabled="isPipelineRunning"
            @click="run(resolveAllGoals(), 'all')"
          >
            一键处理
          </el-button>
        </div>
      </template>

      <div class="process-grid">
        <div
          v-for="item in processCards"
          :key="item.title"
          class="process-item"
          :class="[processStatusClass(item), { active: selectedProcessKey === item.key }]"
          @click="selectProcess(item.key)"
        >
          <div>
            <div class="process-head">
              <div class="process-title">{{ item.title }}</div>
              <el-tag :type="statusType(getProcessStatus(item))" size="small">
                {{ getProcessStatus(item) }}
              </el-tag>
            </div>
            <p>{{ item.desc }}</p>
          </div>
          <el-button
            size="small"
            :loading="isProcessRunning(item)"
            :disabled="isPipelineRunning && !isProcessRunning(item)"
            @click.stop="run(resolveGoals(item), item.key)"
          >
            {{ item.action }}
          </el-button>
        </div>
      </div>
    </el-card>

    <el-card class="workspace-card" shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="处理结果" name="artifacts">
          <div class="result-panel">
            <div class="result-head">
              <div>
                <h3>{{ selectedProcess.title }}</h3>
                <p>{{ selectedProcess.desc }}</p>
              </div>
              <el-tag :type="statusType(getProcessStatus(selectedProcess))">
                {{ getProcessStatus(selectedProcess) }}
              </el-tag>
            </div>

            <div class="result-body">
              <aside class="result-toc">
                <div class="toc-title">结果目录</div>
                <el-empty v-if="!markdownHeadings.length" description="暂无目录" :image-size="56" />
                <template v-else>
                  <button
                    v-for="heading in markdownHeadings"
                    :key="heading.id"
                    class="toc-item"
                    :class="`level-${heading.level}`"
                    @click="scrollToHeading(heading.id)"
                  >
                    {{ heading.text }}
                  </button>
                </template>
              </aside>

              <div class="result-scroll">
                <el-empty
                  v-if="!selectedArtifact && !isSelectedProcessing"
                  :description="`暂无${selectedProcess.title}结果，请点击上方“${selectedProcess.action}”`"
                />
                <div v-else-if="isSelectedProcessing" class="result-loading danger">
                  <el-icon class="is-loading" :size="22"><Loading /></el-icon>
                  <span>正在生成{{ selectedProcess.title }}结果...</span>
                </div>
                <div v-else class="result-content">
                  <div class="result-title">{{ selectedArtifact.title }}</div>
                  <div class="markdown-body" v-html="renderedSelectedMarkdown" />
                  <el-button
                    v-if="selectedArtifact.artifact_type === 'presentation'"
                    link
                    type="primary"
                    @click="dlPpt"
                  >
                    下载 PPTX
                  </el-button>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="RAG 问答" name="qa">
          <div class="qa-panel">
            <el-input
              v-model="question"
              type="textarea"
              :rows="4"
              placeholder="这篇工作的核心创新是什么？"
            />
            <div class="qa-actions">
              <el-button type="success" :loading="asking" @click="ask">提问</el-button>
            </div>
            <div v-if="answer" class="answer markdown-body" v-html="md(answer)" />
          </div>
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Loading } from '@element-plus/icons-vue'
import { marked } from 'marked'
import api from '../api/client'

const route = useRoute()
const paperId = computed(() => Number(route.params.id))
const paper = ref(null)
const artifacts = ref([])
const loading = ref(false)
const running = ref(false)
const question = ref('')
const asking = ref(false)
const answer = ref('')
const lastTaskId = ref(null)
const activeTab = ref('artifacts')
const processingKey = ref('')
const selectedProcessKey = ref('understand')
const runningTask = ref(null)
let pollTimer = null

const processCards = [
  {
    key: 'understand',
    title: '全文理解',
    desc: '提炼研究问题、方法路线与核心贡献',
    action: '开始理解',
    artifactTypes: ['understanding'],
    goals: ['understand'],
  },
  {
    key: 'implement',
    title: '实现提取',
    desc: '整理复现要点、实验设置与关键模块',
    action: '提取实现',
    artifactTypes: ['implementation'],
    goals: ['understand', 'implement'],
  },
  {
    key: 'code',
    title: '代码生成',
    desc: '生成项目骨架、伪代码或核心实现',
    action: '生成代码',
    artifactTypes: ['code'],
    goals: ['understand', 'implement', 'code'],
  },
  {
    key: 'present',
    title: '讲解 / PPT',
    desc: '生成汇报提纲、演讲稿或 PPT 内容',
    action: '生成讲解',
    artifactTypes: ['presentation'],
    goals: ['understand', 'implement', 'present'],
  },
]

const md = (t) => marked.parse(t || '')

const selectedProcess = computed(
  () => processCards.find((item) => item.key === selectedProcessKey.value) || processCards[0]
)

const selectedArtifact = computed(() => latestArtifactFor(selectedProcess.value))
const isSelectedProcessing = computed(() => isProcessRunning(selectedProcess.value))
const isPipelineRunning = computed(() => Boolean(runningTask.value) || running.value)
const markdownHeadings = computed(() => extractMarkdownHeadings(selectedArtifact.value?.content || ''))
const renderedSelectedMarkdown = computed(() => md(withHeadingAnchors(selectedArtifact.value?.content || '')))

function formatTime(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function hasArtifact(item) {
  return Boolean(latestArtifactFor(item))
}

function matchesArtifact(item, artifact) {
  return item.artifactTypes.includes(artifact.artifact_type)
}

function extractMarkdownHeadings(content) {
  const headings = []
  let inCodeBlock = false

  content.split('\n').forEach((line, index) => {
    const trimmed = line.trim()
    if (trimmed.startsWith('```')) {
      inCodeBlock = !inCodeBlock
      return
    }
    if (inCodeBlock) return

    const match = /^(#{2,3})\s+(.+)$/.exec(trimmed)
    if (!match) return

    const text = match[2].replace(/[#*_`]/g, '').trim()
    if (!isTocHeading(text)) return

    headings.push({
      id: `result-heading-${index}`,
      level: match[1].length,
      text,
    })
  })

  return headings
}

function isTocHeading(text) {
  if (!text) return false
  if (text.length > 48) return false
  const textWithoutNumbering = text.replace(/^\d+(?:\.\d+)*\s+/, '')
  const textWithoutPaths = textWithoutNumbering.replace(/\([^)]*\.[^)]*\)/g, '')
  if (/[。！？；;!?]/.test(textWithoutPaths) && text.length > 24) return false
  if (/^(因此|所以|例如|其中|此外|然后|同时|如果|为了|通过|由于)/.test(text)) return false
  return true
}

function headingLineMap(content) {
  return new Map(extractMarkdownHeadings(content).map((heading) => {
    const line = Number(heading.id.replace('result-heading-', ''))
    return [line, heading]
  }))
}

function withHeadingAnchors(content) {
  const headingByLine = headingLineMap(content)
  return content
    .split('\n')
    .map((line, index) => {
      const heading = headingByLine.get(index)
      if (!heading) return line
      return `<span id="${heading.id}" class="heading-anchor"></span>\n${line}`
    })
    .join('\n')
}

function scrollToHeading(id) {
  const target = document.getElementById(id)
  if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function latestArtifactFor(item) {
  return artifacts.value
    .filter((artifact) => matchesArtifact(item, artifact))
    .sort((a, b) => {
      const bTime = new Date(b.created_at || 0).getTime()
      const aTime = new Date(a.created_at || 0).getTime()
      return bTime - aTime
    })[0]
}

function selectProcess(key) {
  selectedProcessKey.value = key
  activeTab.value = 'artifacts'
}

function runningGoals() {
  if (runningTask.value?.goals?.length) return runningTask.value.goals
  if (processingKey.value === 'all') return ['understand', 'implement', 'code', 'present']
  return processingKey.value ? [processingKey.value] : []
}

function resolveGoals(item) {
  return item.goals
}

function resolveAllGoals() {
  return ['understand', 'implement', 'code', 'present']
}

function isProcessRunning(item) {
  return runningGoals().includes(item.key)
}

function getProcessStatus(item) {
  if (isProcessRunning(item)) return '处理中'
  if (hasArtifact(item)) return '已处理'
  return '未处理'
}

function statusType(status) {
  if (status === '已处理') return 'success'
  if (status === '处理中') return 'danger'
  return 'info'
}

function processStatusClass(item) {
  const status = getProcessStatus(item)
  if (status === '已处理') return 'is-complete'
  if (status === '处理中') return 'is-running'
  return ''
}

async function load() {
  loading.value = true
  try {
    const [p, a, task] = await Promise.all([
      api.get(`/papers/${paperId.value}`),
      api.get(`/artifacts/paper/${paperId.value}`),
      api.get(`/agents/papers/${paperId.value}/running`),
    ])
    paper.value = p.data
    artifacts.value = a.data
    runningTask.value = task.data.task_id ? task.data : null
    if (runningTask.value) startPolling()
  } finally {
    loading.value = false
  }
}

async function loadRunningTask() {
  const { data } = await api.get(`/agents/papers/${paperId.value}/running`)
  runningTask.value = data.task_id ? data : null
  if (runningTask.value) startPolling()
}

function startPolling() {
  if (pollTimer) return
  pollTimer = window.setInterval(pollRunningTask, 3000)
}

function stopPolling() {
  if (!pollTimer) return
  window.clearInterval(pollTimer)
  pollTimer = null
}

async function pollRunningTask() {
  if (!runningTask.value?.task_id) {
    stopPolling()
    return
  }
  try {
    const { data: task } = await api.get(`/agents/tasks/${runningTask.value.task_id}`)
    if (task.status === 'pending' || task.status === 'running') return

    stopPolling()
    runningTask.value = null
    processingKey.value = ''
    await load()
    if (task.status === 'failed') {
      ElMessage.error(task.error_message || '处理失败')
    }
  } catch {
    stopPolling()
  }
}

async function run(goals, key = '') {
  if (running.value || runningTask.value) return
  const effectiveGoals = goals
  if (!effectiveGoals.length) {
    ElMessage.info('对应结果已生成，无需重复处理')
    return
  }
  running.value = true
  processingKey.value = key
  if (key && key !== 'all') selectedProcessKey.value = key
  try {
    const { data } = await api.post('/agents/pipeline', { paper_id: paperId.value, goals: effectiveGoals })
    lastTaskId.value = data.task_id
    ElMessage.success(data.message)
    activeTab.value = 'artifacts'

    if (data.data?.already_completed) {
      await load()
      processingKey.value = ''
      return
    }

    await loadRunningTask()
    if (!runningTask.value && data.task_id) {
      runningTask.value = { task_id: data.task_id, status: 'pending', goals: effectiveGoals }
      startPolling()
    }
  } catch (e) {
    ElMessage.error(e?.message || '任务执行失败')
    throw e
  } finally {
    running.value = false
  }
}

async function ask() {
  if (!question.value.trim()) return
  asking.value = true
  try {
    const { data } = await api.post('/agents/qa', { paper_id: paperId.value, question: question.value })
    lastTaskId.value = data.task_id
    const t = await api.get(`/agents/tasks/${data.task_id}`)
    answer.value = t.data.result?.answer || '处理中...'
    activeTab.value = 'qa'
    load()
  } finally {
    asking.value = false
  }
}

function dlPpt() {
  window.open(`${api.defaults.baseURL}/artifacts/download/pptx/${paperId.value}`, '_blank')
}

onMounted(load)
onUnmounted(stopPolling)
</script>

<style scoped>
.detail-page {
  min-height: calc(100vh - 104px);
  display: flex;
  flex-direction: column;
}
.mb { margin-bottom: 20px; }
.mt { margin-top: 16px; }
.mt-sm { margin-top: 10px; }
.detail-title { font-weight: 600; max-width: 600px; display: inline-block; }
.paper-hero {
  margin-bottom: 20px;
}
.paper-hero h1 {
  margin: 0 0 10px;
  font-size: 22px;
  line-height: 1.35;
}
.paper-meta-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}
.work-card,
.workspace-card {
  border-radius: var(--radius);
}
.work-card {
  margin-bottom: 16px;
}
.workspace-card {
  flex: 1;
  min-height: 620px;
}
.workspace-card :deep(.el-card__body) {
  height: 100%;
  box-sizing: border-box;
}
.workspace-card :deep(.el-tabs) {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.workspace-card :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
}
.workspace-card :deep(.el-tab-pane) {
  height: 100%;
}
.work-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.process-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.process-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}
.process-item.active {
  border-color: var(--primary);
  background: #eef2ff;
}
.process-item.is-running {
  border-color: #f56c6c;
  background: #fef0f0;
}
.process-item.is-complete {
  border-color: #67c23a;
  background: #f0f9eb;
}
.process-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 4px;
}
.process-title {
  font-weight: 600;
}
.process-item p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
}
.qa-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.qa-actions {
  display: flex;
  justify-content: flex-end;
}
.result-panel {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.result-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 16px;
  flex-shrink: 0;
}
.result-head h3 {
  margin: 0 0 6px;
  font-size: 16px;
}
.result-head p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}
.result-loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 100%;
  color: var(--muted);
}
.result-loading.danger {
  color: #f56c6c;
}
.result-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 14px;
}
.result-toc {
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  padding: 12px;
  overflow: auto;
}
.toc-title {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 10px;
}
.toc-item {
  display: block;
  width: 100%;
  border: 0;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  padding: 6px 6px;
  border-radius: 6px;
}
.toc-item:hover {
  color: var(--primary);
  background: #f1f5f9;
}
.toc-item.level-2 {
  padding-left: 16px;
}
.toc-item.level-3 {
  padding-left: 28px;
  font-size: 12px;
}
.result-scroll {
  min-height: 0;
  overflow: auto;
  padding-right: 6px;
}
.result-content {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 16px;
  background: #fff;
}
.result-title {
  font-weight: 600;
  margin-bottom: 12px;
}
.result-content :deep(.heading-anchor) {
  display: block;
  scroll-margin-top: 12px;
}
.answer {
  padding: 16px;
  background: #f8fafc;
  border-radius: 10px;
  border: 1px solid var(--border);
}
</style>
