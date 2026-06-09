<!-- ybw [2026-05-23]: 完全重写为"左 PDF / 右 AI 问答"分栏阅读器
  布局：
    顶部工具栏（返回 + 标题 + 处理按钮 + PDF/文本切换）
    ├── 左侧：PDF iframe（全高）或解析文本（可划选）
    └── 右侧：RAG 问答 + Agent 处理结果
  交互：
    - 在"文本视图"选中文字 → 自动填入提问框（Zotero 式划线提问）
    - 右侧 RAG 问答保持原有逻辑
    - 右侧"处理结果"面板保持原有流水线逻辑
-->
<template>
  <div v-loading="loading" class="reader-shell">
    <!-- ── 顶部工具栏 ── -->
    <div class="reader-toolbar">
      <button class="back-btn" @click="$router.push('/papers')" title="返回文献库">
        <el-icon :size="15"><ArrowLeft /></el-icon>
      </button>
      <div class="toolbar-title" :title="paper?.title">{{ paper?.title || '论文阅读' }}</div>
      <div class="toolbar-sep" />
      <!-- 视图切换 -->
      <div class="view-toggle">
        <button :class="['vt-btn', { active: viewMode === 'pdf' }]" @click="viewMode = 'pdf'">PDF</button>
        <button :class="['vt-btn', { active: viewMode === 'text' }]" @click="viewMode = 'text'">文本</button>
        <button :class="['vt-btn', { active: viewMode === 'notes' }]" @click="viewMode = 'notes'">笔记</button>
      </div>
      <!-- 快捷处理 -->
      <el-button size="small" :loading="isProcessRunning(processCards[0])"
        :type="hasArtifact(processCards[0]) ? 'success' : 'default'"
        @click="run(['understand'], 'understand')">理解</el-button>
      <el-button size="small" :loading="isProcessRunning(processCards[2])"
        :type="hasArtifact(processCards[2]) ? 'success' : 'default'"
        @click="run(['understand','implement','code'], 'code')">代码</el-button>
      <el-button size="small" :loading="isProcessRunning(processCards[3])"
        :type="hasArtifact(processCards[3]) ? 'success' : 'default'"
        @click="run(['understand','implement','present'], 'present')">PPT</el-button>
      <el-button size="small" type="primary" :loading="isPipelineRunning"
        @click="run(resolveAllGoals(), 'all')">一键处理</el-button>
    </div>

    <!-- ── 分栏主体 ── -->
    <div class="reader-body" :class="{ resizing: isResizing }" :style="readerBodyStyle">
      <!-- ── 左侧：PDF / 文本 / 笔记（可编辑）── -->
      <div class="reader-left">
        <!-- PDF 视图 -->
        <iframe
          v-if="viewMode === 'pdf'"
          class="pdf-frame"
          :src="pdfSrc"
          title="论文原文"
        />

        <!-- 文本视图，支持划选文字自动填入提问框 -->
        <div
          v-else-if="viewMode === 'text'"
          class="text-view"
          @mouseup="onTextSelect"
        >
          <div v-if="paper?.parsed_markdown"
            class="markdown-body paper-text"
            v-html="md(paper.parsed_markdown)"
          />
          <el-empty v-else description="论文尚未解析完成，请等待或重新上传 PDF" />
        </div>

        <!-- 笔记视图（Zotero 式可编辑批注，Markdown 纯文本）-->
        <div v-else class="notes-panel">
          <div class="notes-toolbar">
            <span class="notes-status">{{ notesSaveLabel }}</span>
            <button
              v-if="selectedText"
              type="button"
              class="notes-action-btn"
              @click="appendSelectionToNotes"
            >
              插入划线到笔记
            </button>
            <button type="button" class="notes-action-btn" :disabled="notesSaving" @click="saveNotesNow">
              保存
            </button>
          </div>
          <textarea
            v-model="notesDraft"
            class="notes-editor"
            placeholder="在此记录阅读批注、摘要、待办…支持 Markdown 语法。内容会自动保存。"
            @input="scheduleNotesSave"
            @blur="saveNotesNow"
          />
        </div>

        <!-- 提示 -->
        <div v-if="viewMode === 'text'" class="view-hint">
          <el-icon :size="12"><Select /></el-icon>
          选中文字可填入右侧提问框，或切换到「笔记」后插入批注
        </div>
        <div v-else-if="viewMode === 'notes'" class="view-hint">
          <el-icon :size="12"><EditPen /></el-icon>
          笔记随输入自动保存，仅保存在本机
        </div>
      </div>

      <!-- ── 右侧：RAG 问答 + 处理结果 ── -->
      <div
        class="reader-resizer"
        title="拖动调整右侧宽度"
        @pointerdown="startResize"
      >
        <span class="resizer-grip" />
      </div>

      <div class="reader-right">

        <!-- RAG 问答区 -->
        <div class="right-section qa-section" :style="qaSectionStyle">
          <div class="section-title">
            <el-icon :size="13"><ChatDotRound /></el-icon> RAG 问答
          </div>

          <!-- ybw [2026-05-23]: 划线引用块（从左侧文本选中自动带入）-->
          <div v-if="selectedText" class="quote-block">
            <span class="quote-badge">划线</span>
            <p class="quote-text">{{ selectedText.slice(0, 120) }}{{ selectedText.length > 120 ? '…' : '' }}</p>
            <button class="quote-clear" @click="selectedText = ''; question = ''">×</button>
          </div>

          <textarea
            class="qa-input"
            v-model="question"
            :placeholder="selectedText ? '已自动填入划线内容，可直接提问…' : '提问，或在左侧选中文字后提问…'"
            rows="3"
          />
          <button class="qa-send-btn" :disabled="!question.trim() || asking" @click="ask">
            <el-icon v-if="asking" class="is-loading" :size="13"><Loading /></el-icon>
            <el-icon v-else :size="13"><Promotion /></el-icon>
            {{ asking ? '思考中…' : '提问' }}
          </button>

          <div v-if="qaHistory.length || asking" class="qa-history">
            <div v-for="item in qaHistory" :key="item.id" class="qa-turn">
              <div class="qa-bubble question">{{ qaQuestion(item) }}</div>
              <div class="qa-bubble answer markdown-body" v-html="md(item.content)" />
            </div>
            <div v-if="asking" class="qa-turn pending">
              <div class="qa-bubble question">{{ question }}</div>
              <div class="qa-bubble answer thinking">
                <el-icon class="is-loading" :size="13"><Loading /></el-icon>
                思考中...
              </div>
            </div>
          </div>
        </div>

        <!-- 处理结果区 -->
        <div
          class="section-resizer"
          title="拖动调整上下高度"
          @pointerdown="startSectionResize"
        >
          <span class="section-resizer-grip" />
        </div>

        <div class="right-section flex-1">
          <div class="section-title">
            <el-icon :size="13"><Document /></el-icon>
            处理结果
            <span class="process-status" :class="{ running: isPipelineRunning }">
              {{ isPipelineRunning ? '处理中…' : '' }}
            </span>
          </div>

          <!-- 结果选择标签 -->
          <div class="process-pills">
            <button
              v-for="item in processCards"
              :key="item.key"
              class="process-pill"
              :class="{
                done: hasArtifact(item),
                running: isProcessRunning(item),
                active: selectedProcessKey === item.key
              }"
              @click="selectedProcessKey = item.key"
            >
              <span class="pill-dot" />
              {{ item.title }}
            </button>
          </div>

          <!-- 结果内容 -->
          <div class="artifact-body">
            <el-empty
              v-if="!selectedArtifact && !isSelectedProcessing"
              :description="emptyProcessDescription"
              :image-size="60"
            />
            <div v-else-if="isSelectedProcessing" class="running-hint">
              <el-icon class="is-loading" :size="18"><Loading /></el-icon>
              正在生成 {{ selectedProcess.title }}…
            </div>
            <div v-else>
              <div class="artifact-title">{{ selectedArtifact.title }}</div>
              <div class="markdown-body" v-html="renderedSelectedMarkdown" />
              <el-button
                v-if="selectedArtifact?.artifact_type === 'presentation'"
                size="small"
                type="primary"
                link
                @click="dlPpt"
                style="margin-top:8px"
              >
                下载 PPTX
              </el-button>
            </div>
          </div>
        </div>

      </div>
    </div>
  </div>
</template>

<script setup>
// ybw [2026-05-23]: 重写脚本，新增分栏阅读器逻辑（视图切换、文字划选）
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, ChatDotRound, Document, EditPen, Loading, Promotion, Select } from '@element-plus/icons-vue'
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
const processingKey = ref('')
const selectedProcessKey = ref('understand')
const runningTask = ref(null)
const viewMode = ref('pdf')   // 'pdf' | 'text' | 'notes'
const selectedText = ref('')  // 划线文字
const notesDraft = ref('')
const notesSaving = ref(false)
const notesDirty = ref(false)
const notesSavedAt = ref(null)
let notesSaveTimer = null
const rightPanelWidth = ref(Number(localStorage.getItem('readerRightWidth')) || 360)
const qaSectionHeight = ref(Number(localStorage.getItem('readerQaHeight')) || 360)
const isResizing = ref(false)
const isSectionResizing = ref(false)
let pollTimer = null
let resizeStartX = 0
let resizeStartWidth = 0
let resizeRaf = 0
let pendingWidth = rightPanelWidth.value
let sectionStartY = 0
let sectionStartHeight = 0
let sectionResizeRaf = 0
let pendingSectionHeight = qaSectionHeight.value

const pdfSrc = computed(() => `${api.defaults.baseURL}/papers/${paperId.value}/source`)
const md = (t) => marked.parse(t || '')
const readerBodyStyle = computed(() => ({ '--reader-right-width': `${rightPanelWidth.value}px` }))
const qaSectionStyle = computed(() => ({ '--qa-section-height': `${qaSectionHeight.value}px` }))

const processCards = [
  { key: 'understand', title: '全文理解', desc: '提炼研究问题、方法路线与核心贡献', action: '开始理解', artifactTypes: ['understanding'], goals: ['understand'] },
  { key: 'implement', title: '实现提取', desc: '整理复现要点、实验设置与关键模块', action: '提取实现', artifactTypes: ['implementation'], goals: ['understand', 'implement'] },
  { key: 'code',      title: '代码生成', desc: '生成项目骨架、伪代码或核心实现',   action: '生成代码', artifactTypes: ['code'],           goals: ['understand', 'implement', 'code'] },
  { key: 'present',   title: '讲解 / PPT', desc: '生成汇报提纲、演讲稿或 PPT 内容', action: '生成讲解', artifactTypes: ['presentation'],   goals: ['understand', 'implement', 'present'] },
]

const selectedProcess    = computed(() => processCards.find(i => i.key === selectedProcessKey.value) || processCards[0])
const selectedArtifact   = computed(() => latestArtifactFor(selectedProcess.value))
const isSelectedProcessing = computed(() => isProcessRunning(selectedProcess.value))
const isPipelineRunning  = computed(() => Boolean(runningTask.value) || running.value)
const renderedSelectedMarkdown = computed(() => md(withHeadingAnchors(selectedArtifact.value?.content || '')))
const emptyProcessDescription = computed(() => {
  if (selectedProcess.value.key === 'implement') return '点击上方「代码」或「PPT」开始处理'
  return `点击上方「${selectedProcess.value.action}」开始处理`
})
const qaHistory = computed(() => artifacts.value
  .filter(a => a.artifact_type === 'qa')
  .sort((a, b) => new Date(a.created_at || 0) - new Date(b.created_at || 0)))

const notesSaveLabel = computed(() => {
  if (notesSaving.value) return '保存中…'
  if (notesDirty.value) return '未保存'
  if (notesSavedAt.value) return '已保存'
  return '笔记'
})

// 划线文字处理 — mouseup 时读取 window.getSelection()，自动填入问题
function onTextSelect() {
  const sel = window.getSelection()
  const text = sel?.toString().trim()
  if (text && text.length > 5) {
    selectedText.value = text
    question.value = `请解释以下内容：${text.slice(0, 100)}${text.length > 100 ? '…' : ''}`
  }
}

function syncNotesFromPaper() {
  notesDraft.value = paper.value?.user_notes || ''
  notesDirty.value = false
}

function scheduleNotesSave() {
  notesDirty.value = true
  if (notesSaveTimer) clearTimeout(notesSaveTimer)
  notesSaveTimer = setTimeout(saveNotesNow, 800)
}

async function saveNotesNow() {
  if (notesSaveTimer) {
    clearTimeout(notesSaveTimer)
    notesSaveTimer = null
  }
  if (!paperId.value || notesSaving.value) return
  const content = notesDraft.value
  if (!notesDirty.value && content === (paper.value?.user_notes || '')) return

  notesSaving.value = true
  try {
    const { data } = await api.patch(`/papers/${paperId.value}/notes`, { user_notes: content })
    paper.value = { ...paper.value, ...data }
    notesDirty.value = false
    notesSavedAt.value = Date.now()
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '笔记保存失败')
  } finally {
    notesSaving.value = false
  }
}

function appendSelectionToNotes() {
  const text = selectedText.value?.trim()
  if (!text) return
  const block = `> ${text.split('\n').join('\n> ')}\n\n`
  notesDraft.value = notesDraft.value ? `${notesDraft.value.trimEnd()}\n\n${block}` : block
  notesDirty.value = true
  scheduleNotesSave()
  ElMessage.success('已插入到笔记')
}

function hasArtifact(item) { return Boolean(latestArtifactFor(item)) }
function matchesArtifact(item, artifact) { return item.artifactTypes.includes(artifact.artifact_type) }
function latestArtifactFor(item) {
  return artifacts.value.filter(a => matchesArtifact(item, a))
    .sort((a, b) => new Date(b.created_at||0) - new Date(a.created_at||0))[0]
}

function runningGoals() {
  if (runningTask.value?.goals?.length) return runningTask.value.goals
  if (processingKey.value === 'all') return ['understand','implement','code','present']
  return processingKey.value ? [processingKey.value] : []
}
function isProcessRunning(item) { return !hasArtifact(item) && runningGoals().includes(item.key) }
function resolveGoals(item)    { return item.goals }
function resolveAllGoals()     { return ['understand','implement','code','present'] }
function qaQuestion(item) {
  return item.meta?.question || (item.title || '').replace(/^问答:\s*/, '').replace(/^闂瓟:\s*/, '')
}

function startResize(e) {
  e.preventDefault()
  e.currentTarget.setPointerCapture?.(e.pointerId)
  resizeStartX = e.clientX
  resizeStartWidth = rightPanelWidth.value
  pendingWidth = resizeStartWidth
  isResizing.value = true
  document.body.classList.add('reader-resizing')
  window.addEventListener('pointermove', onResizeMove, { passive: false })
  window.addEventListener('pointerup', stopResize, { once: true })
  window.addEventListener('pointercancel', stopResize, { once: true })
}
function onResizeMove(e) {
  e.preventDefault()
  pendingWidth = Math.max(180, resizeStartWidth + resizeStartX - e.clientX)
  if (resizeRaf) return
  resizeRaf = window.requestAnimationFrame(() => {
    rightPanelWidth.value = pendingWidth
    resizeRaf = 0
  })
}
function stopResize() {
  if (resizeRaf) {
    window.cancelAnimationFrame(resizeRaf)
    resizeRaf = 0
  }
  rightPanelWidth.value = pendingWidth
  isResizing.value = false
  document.body.classList.remove('reader-resizing')
  localStorage.setItem('readerRightWidth', String(rightPanelWidth.value))
  window.removeEventListener('pointermove', onResizeMove)
  window.removeEventListener('pointerup', stopResize)
  window.removeEventListener('pointercancel', stopResize)
}

function startSectionResize(e) {
  e.preventDefault()
  e.currentTarget.setPointerCapture?.(e.pointerId)
  sectionStartY = e.clientY
  sectionStartHeight = qaSectionHeight.value
  pendingSectionHeight = sectionStartHeight
  isSectionResizing.value = true
  document.body.classList.add('section-resizing')
  window.addEventListener('pointermove', onSectionResizeMove, { passive: false })
  window.addEventListener('pointerup', stopSectionResize, { once: true })
  window.addEventListener('pointercancel', stopSectionResize, { once: true })
}
function onSectionResizeMove(e) {
  e.preventDefault()
  pendingSectionHeight = Math.max(160, sectionStartHeight + e.clientY - sectionStartY)
  if (sectionResizeRaf) return
  sectionResizeRaf = window.requestAnimationFrame(() => {
    qaSectionHeight.value = pendingSectionHeight
    sectionResizeRaf = 0
  })
}
function stopSectionResize() {
  if (sectionResizeRaf) {
    window.cancelAnimationFrame(sectionResizeRaf)
    sectionResizeRaf = 0
  }
  qaSectionHeight.value = pendingSectionHeight
  isSectionResizing.value = false
  document.body.classList.remove('section-resizing')
  localStorage.setItem('readerQaHeight', String(qaSectionHeight.value))
  window.removeEventListener('pointermove', onSectionResizeMove)
  window.removeEventListener('pointerup', stopSectionResize)
  window.removeEventListener('pointercancel', stopSectionResize)
}

function extractMarkdownHeadings(content) {
  const headings = []; let inCode = false
  content.split('\n').forEach((line, i) => {
    const t = line.trim()
    if (t.startsWith('```')) { inCode = !inCode; return }
    if (inCode) return
    const m = /^(#{2,3})\s+(.+)$/.exec(t)
    if (!m) return
    const text = m[2].replace(/[#*_`]/g, '').trim()
    if (text && text.length <= 48) headings.push({ id: `rh-${i}`, level: m[1].length, text })
  })
  return headings
}
function withHeadingAnchors(content) {
  const map = new Map(extractMarkdownHeadings(content).map(h => [Number(h.id.replace('rh-', '')), h]))
  return content.split('\n').map((line, i) => {
    const h = map.get(i)
    return h ? `<span id="${h.id}" class="heading-anchor"></span>\n${line}` : line
  }).join('\n')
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
    syncNotesFromPaper()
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
  window.clearInterval(pollTimer); pollTimer = null
}

async function pollRunningTask() {
  if (!runningTask.value?.task_id) { stopPolling(); return }
  try {
    const { data: task } = await api.get(`/agents/tasks/${runningTask.value.task_id}`)
    if (task.status === 'pending' || task.status === 'running') return
    stopPolling(); runningTask.value = null; processingKey.value = ''
    await load()
    if (task.status === 'failed') ElMessage.error(task.error_message || '处理失败')
  } catch { stopPolling() }
}

async function run(goals, key = '') {
  if (running.value || runningTask.value) return
  if (!goals.length) { ElMessage.info('对应结果已生成，无需重复处理'); return }
  running.value = true; processingKey.value = key
  if (key && key !== 'all') selectedProcessKey.value = key
  try {
    const { data } = await api.post('/agents/pipeline', { paper_id: paperId.value, goals })
    lastTaskId.value = data.task_id
    ElMessage.success(data.message)
    if (data.data?.already_completed) { await load(); processingKey.value = ''; return }
    await loadRunningTask()
    if (!runningTask.value && data.task_id) {
      runningTask.value = { task_id: data.task_id, status: 'pending', goals }
      startPolling()
    }
  } catch (e) {
    ElMessage.error(e?.message || '任务执行失败')
  } finally {
    running.value = false
  }
}

async function ask() {
  if (!question.value.trim()) return
  const asked = question.value.trim()
  asking.value = true
  try {
    const { data } = await api.post('/agents/qa', { paper_id: paperId.value, question: asked })
    const t = await api.get(`/agents/tasks/${data.task_id}`)
    answer.value = t.data.result?.answer || '处理中…'
    question.value = ''
    selectedText.value = ''
    await load()
  } finally { asking.value = false }
}

async function dlPpt() {
  try {
    const res = await api.get(`/artifacts/download/pptx/${paperId.value}`, { responseType: 'blob' })
    const blob = new Blob([res.data], {
      type: res.headers['content-type'] || 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    const safeTitle = (paper.value?.title || `paper_${paperId.value}`)
      .replace(/[\\/:*?"<>|]/g, '_')
      .slice(0, 80)
    a.href = url
    a.download = `${safeTitle}_presentation.pptx`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    ElMessage.error(e?.response?.data?.detail || e?.message || 'PPT 下载失败，请先生成 PPT')
  }
}

watch(paperId, async () => {
  if (notesDirty.value) await saveNotesNow()
  load()
})

onMounted(load)
onUnmounted(() => {
  stopPolling()
  stopResize()
  stopSectionResize()
  if (notesSaveTimer) clearTimeout(notesSaveTimer)
  if (notesDirty.value) saveNotesNow()
})
</script>

<style scoped>
/* ── 整体布局：全高分栏 ── */
/* ybw [2026-05-23]: 使用 flex column 撑满父容器高度（.main-wrap 提供 flex 上下文） */
.reader-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: var(--bg);
  margin: -24px -28px; /* 抵消 .main 的 padding，实现全宽 */
}

/* ── 顶部工具栏 ── */
.reader-toolbar {
  height: 48px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 16px;
  border-bottom: 1px solid var(--border);
  background: var(--bg);
}
.back-btn {
  width: 30px; height: 30px;
  display: flex; align-items: center; justify-content: center;
  border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface); cursor: pointer;
  color: var(--text-secondary);
  transition: background 0.12s;
  flex-shrink: 0;
}
.back-btn:hover { background: #f0f0f0; }
.toolbar-title {
  flex: 1; min-width: 0;
  font-size: 13.5px; font-weight: 600; color: #0f0f0f;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.toolbar-sep { width: 1px; height: 20px; background: var(--border); flex-shrink: 0; }
.view-toggle {
  display: flex;
  background: var(--bg-secondary);
  border: 1px solid var(--border);
  border-radius: 7px;
  overflow: hidden;
  flex-shrink: 0;
}
.vt-btn {
  padding: 4px 12px; border: none; background: transparent;
  font-size: 12px; font-weight: 500; color: var(--text-secondary);
  cursor: pointer; transition: background 0.12s, color 0.12s;
}
.vt-btn.active { background: var(--surface); color: #0f0f0f; font-weight: 600; }

/* ── 分栏主体 ── */
.reader-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 6px var(--reader-right-width, 360px);
  overflow: hidden;
}

/* ── 左侧：PDF / 文本 ── */
.reader-left {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-right: 1px solid var(--border);
}
.pdf-frame {
  flex: 1;
  border: 0;
  width: 100%;
  background: #f5f5f5;
}
.text-view {
  flex: 1;
  overflow-y: auto;
  padding: 24px 32px;
}
.paper-text { font-size: 14px; line-height: 1.8; color: var(--text); }
/* 划线选中高亮 */
.paper-text ::selection {
  background: #fef08a;
  color: #0f0f0f;
}
.view-hint {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 6px 16px;
  font-size: 11px;
  color: var(--muted);
  background: var(--bg-secondary);
  border-top: 1px solid var(--border-light);
}

.notes-panel {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.notes-toolbar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-secondary);
}
.notes-status {
  flex: 1;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
}
.notes-action-btn {
  padding: 4px 10px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--surface);
  font-size: 11.5px;
  font-weight: 500;
  color: #333;
  cursor: pointer;
  transition: background 0.12s;
}
.notes-action-btn:hover:not(:disabled) { background: #f0f0f0; }
.notes-action-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.notes-editor {
  flex: 1;
  min-height: 0;
  width: 100%;
  border: 0;
  resize: none;
  padding: 16px 20px;
  font-size: 14px;
  line-height: 1.75;
  font-family: ui-monospace, 'Cascadia Code', 'Segoe UI', sans-serif;
  color: var(--text);
  background: var(--surface);
  outline: none;
}
.notes-editor::placeholder { color: var(--muted); }

/* ── 右侧：问答 + 结果 ── */
.reader-resizer {
  position: relative;
  width: 6px;
  cursor: col-resize;
  background: var(--bg);
  z-index: 5;
  touch-action: none;
}
.reader-resizer::before {
  content: "";
  position: absolute;
  inset: 0 -7px;
}
.reader-resizer::after {
  content: "";
  position: absolute;
  top: 0;
  bottom: 0;
  left: 2px;
  width: 1px;
  background: var(--border);
  transition: background 0.12s, box-shadow 0.12s;
}
.resizer-grip {
  position: absolute;
  top: 50%;
  left: 1px;
  width: 4px;
  height: 42px;
  transform: translateY(-50%);
  border-radius: 999px;
  background: transparent;
  transition: background 0.12s;
}
.reader-resizer:hover::after,
.reader-body.resizing .reader-resizer::after {
  background: #2563eb;
  box-shadow: 0 0 0 1px rgba(37, 99, 235, 0.18);
}
.reader-resizer:hover .resizer-grip,
.reader-body.resizing .resizer-grip {
  background: rgba(37, 99, 235, 0.16);
}
.reader-body.resizing .pdf-frame {
  pointer-events: none;
}
:global(.reader-resizing) {
  cursor: col-resize;
  user-select: none;
}
:global(.reader-resizing *) {
  cursor: col-resize !important;
}

.reader-right {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  gap: 0;
}

.qa-section {
  height: var(--qa-section-height, 360px);
  min-height: 160px;
  overflow-y: auto;
}
.section-resizer {
  position: relative;
  height: 6px;
  flex-shrink: 0;
  cursor: row-resize;
  background: var(--bg);
  z-index: 5;
  touch-action: none;
}
.section-resizer::before {
  content: "";
  position: absolute;
  inset: -7px 0;
}
.section-resizer::after {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  top: 2px;
  height: 1px;
  background: var(--border);
  transition: background 0.12s, box-shadow 0.12s;
}
.section-resizer-grip {
  position: absolute;
  left: 50%;
  top: 1px;
  width: 42px;
  height: 4px;
  transform: translateX(-50%);
  border-radius: 999px;
  background: transparent;
  transition: background 0.12s;
}
.section-resizer:hover::after,
.section-resizer:hover .section-resizer-grip {
  background: rgba(37, 99, 235, 0.22);
}
:global(.section-resizing) {
  cursor: row-resize;
  user-select: none;
}
:global(.section-resizing *) {
  cursor: row-resize !important;
}

.right-section {
  border-bottom: 1px solid var(--border-light);
  padding: 14px 16px;
  flex-shrink: 0;
}
.right-section.flex-1 {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  flex-shrink: 1;
  display: flex;
  flex-direction: column;
}

.section-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 700;
  color: #0f0f0f;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin-bottom: 10px;
}
.process-status {
  font-size: 11px;
  font-weight: 400;
  color: var(--muted);
}
.process-status.running { color: #f97316; }

/* 划线引用块 */
.quote-block {
  position: relative;
  background: #fefce8;
  border-left: 3px solid #fbbf24;
  border-radius: 0 8px 8px 0;
  padding: 8px 32px 8px 12px;
  margin-bottom: 8px;
}
.quote-badge {
  font-size: 10px; font-weight: 700; color: #92400e;
  background: #fde68a; padding: 1px 6px; border-radius: 4px;
  margin-bottom: 4px; display: inline-block;
}
.quote-text { font-size: 12.5px; color: #78350f; margin: 4px 0 0; line-height: 1.5; }
.quote-clear {
  position: absolute; top: 6px; right: 8px;
  border: none; background: transparent; cursor: pointer;
  color: #92400e; font-size: 14px; line-height: 1;
}

/* Q&A 输入 */
.qa-input {
  width: 100%; resize: none; border: 1px solid var(--border);
  border-radius: 10px; padding: 10px 12px; font-size: 13px;
  font-family: inherit; color: var(--text); background: var(--surface);
  line-height: 1.55; box-sizing: border-box; margin-bottom: 8px;
  transition: box-shadow 0.12s;
}
.qa-input:focus { outline: none; box-shadow: 0 0 0 2px rgba(26,26,26,0.1); }
.qa-send-btn {
  display: flex; align-items: center; gap: 5px;
  padding: 7px 16px; border: none; border-radius: 9px;
  background: #1a1a1a; color: #fff; font-size: 13px; font-weight: 600;
  cursor: pointer; transition: background 0.12s;
}
.qa-send-btn:hover:not(:disabled) { background: #333; }
.qa-send-btn:disabled { background: #ccc; cursor: not-allowed; }

.qa-history {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: 260px;
  margin-top: 12px;
  padding-right: 3px;
  overflow-y: auto;
}
.qa-turn {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.qa-bubble {
  max-width: 92%;
  padding: 9px 11px;
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.6;
}
.qa-bubble.question {
  align-self: flex-end;
  background: #eef6ff;
  border: 1px solid #bfdbfe;
  color: #1e3a8a;
}
.qa-bubble.answer {
  align-self: flex-start;
  background: var(--bg-secondary);
  border: 1px solid var(--border-light);
  color: var(--text);
}
.qa-bubble.thinking {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--muted);
}

/* 处理结果胶囊 */
.process-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.process-pill {
  display: flex; align-items: center; gap: 5px;
  padding: 5px 11px; border: 1px solid var(--border); border-radius: 20px;
  background: var(--surface); font-size: 12px; font-weight: 500; color: #3a3a3a;
  cursor: pointer; transition: all 0.12s;
}
.process-pill:hover { border-color: #aaa; }
.process-pill.active { border-color: #1a1a1a; background: #f5f5f5; font-weight: 600; color: #0f0f0f; }
.process-pill.done { border-color: #22c55e; color: #16a34a; }
.process-pill.running { border-color: #f97316; color: #f97316; }
.pill-dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--border); flex-shrink: 0;
}
.process-pill.done .pill-dot { background: #22c55e; }
.process-pill.running .pill-dot { background: #f97316; animation: pulse 1s infinite; }
@keyframes pulse { 0%,100% { opacity:1; } 50% { opacity:0.4; } }

.artifact-body {
  flex: 1; min-height: 0; overflow-y: auto;
}
.artifact-title {
  font-size: 13px; font-weight: 600; color: #0f0f0f; margin-bottom: 10px;
}
.running-hint {
  display: flex; align-items: center; gap: 8px;
  color: var(--muted); font-size: 13px; padding: 20px 0;
}
.heading-anchor { display: block; scroll-margin-top: 8px; }

/* Markdown */
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3) {
  margin: 12px 0 5px; font-weight: 600; color: #0f0f0f;
}
.markdown-body :deep(p) { margin: 6px 0; line-height: 1.65; }
.markdown-body :deep(code) {
  background: var(--bg-secondary); padding: 2px 5px; border-radius: 4px;
  font-size: 12.5px; font-family: monospace;
}
.markdown-body :deep(pre) {
  background: #f5f5f5; border-radius: 8px; padding: 12px; overflow-x: auto; margin: 8px 0;
}
.markdown-body :deep(pre code) { background: transparent; padding: 0; }
.markdown-body :deep(ul), .markdown-body :deep(ol) { padding-left: 20px; margin: 6px 0; }
.markdown-body :deep(li) { margin: 3px 0; line-height: 1.6; }
</style>
