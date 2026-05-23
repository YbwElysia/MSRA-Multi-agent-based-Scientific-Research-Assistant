<!-- ybw [2026-05-23]: 新建 BuilderView — BuilderAgent 专属页
  功能：
    - 选择已上传的论文
    - 选择生成模式：代码骨架 / PPT 演讲稿
    - 调用后端 /api/agents/pipeline 触发 BuilderAgent
    - 展示生成结果（Markdown + 幻灯片大纲）
-->
<template>
  <div class="builder-wrap">
    <div class="builder-header">
      <h1 class="page-title">内容生成</h1>
      <p class="page-desc">BuilderAgent · 根据论文生成代码框架或 PPT 演讲材料</p>
    </div>

    <!-- 步骤卡片 -->
    <div class="steps">
      <!-- Step 1：选论文 -->
      <div class="step-card" :class="{ done: selectedPaper }">
        <div class="step-num">1</div>
        <div class="step-body">
          <div class="step-title">选择论文</div>
          <p class="step-desc">从文献库中选择已上传/已解析的论文</p>
          <el-select
            v-model="selectedPaper"
            placeholder="选择论文…"
            filterable
            style="width:100%"
            size="default"
          >
            <el-option
              v-for="p in papers"
              :key="p.id"
              :label="p.title || p.arxiv_id || `Paper #${p.id}`"
              :value="p.id"
            />
          </el-select>
          <p v-if="!papers.length" class="hint-text">文献库为空，请先在「我的文献库」上传论文</p>
        </div>
      </div>

      <!-- Step 2：选模式 -->
      <div class="step-card" :class="{ done: mode }">
        <div class="step-num">2</div>
        <div class="step-body">
          <div class="step-title">选择生成模式</div>
          <div class="mode-grid">
            <div
              class="mode-card"
              :class="{ active: mode === 'code' }"
              @click="mode = 'code'"
            >
              <div class="mode-icon">🔨</div>
              <div class="mode-name">代码骨架</div>
              <div class="mode-desc">项目结构 + 核心模块伪代码 + 依赖说明</div>
            </div>
            <div
              class="mode-card"
              :class="{ active: mode === 'slides' }"
              @click="mode = 'slides'"
            >
              <div class="mode-icon">📊</div>
              <div class="mode-name">PPT / 演讲稿</div>
              <div class="mode-desc">汇报大纲 + 幻灯片要点 + 演讲脚本</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Step 3：生成 -->
      <div class="step-card">
        <div class="step-num">3</div>
        <div class="step-body">
          <div class="step-title">开始生成</div>
          <el-button
            type="primary"
            :loading="running"
            :disabled="!selectedPaper || !mode"
            @click="generate"
            style="min-width:120px"
          >
            {{ running ? '生成中…' : '生成' }}
          </el-button>
          <p v-if="running" class="hint-text">BuilderAgent 正在处理，约 1~2 分钟…</p>
          <el-alert v-if="lastError" type="error" :title="lastError" show-icon :closable="true" @close="lastError=''" style="margin-top:8px" />
        </div>
      </div>
    </div>

    <!-- 生成结果 -->
    <div v-if="result" class="result-section">
      <!-- 代码骨架结果 -->
      <template v-if="resultMode === 'code'">
        <div class="result-header">
          <span class="result-badge code">代码骨架</span>
          <span class="result-paper">{{ resultPaperTitle }}</span>
          <button class="copy-btn" @click="copy(result)">复制</button>
        </div>
        <div class="markdown-body result-md" v-html="md(result)" />
      </template>

      <!-- PPT 结果 -->
      <template v-else-if="resultMode === 'slides'">
        <div class="result-header">
          <span class="result-badge slides">PPT / 演讲稿</span>
          <span class="result-paper">{{ resultPaperTitle }}</span>
          <button class="copy-btn" @click="copy(slidesText)">复制全部</button>
        </div>
        <div class="slides-layout">
          <!-- 大纲 -->
          <div class="slides-panel">
            <div class="panel-label">汇报大纲</div>
            <div class="markdown-body" v-html="md(slidesData.outline || '')" />
          </div>
          <!-- 幻灯片列表 -->
          <div class="slides-panel">
            <div class="panel-label">幻灯片（{{ (slidesData.slides || []).length }} 张）</div>
            <div v-for="(slide, i) in (slidesData.slides || [])" :key="i" class="slide-item">
              <div class="slide-title">{{ i + 1 }}. {{ slide.title }}</div>
              <ul class="slide-bullets">
                <li v-for="b in (slide.bullets || [])" :key="b">{{ b }}</li>
              </ul>
            </div>
          </div>
          <!-- 演讲稿 -->
          <div class="slides-panel full">
            <div class="panel-label">演讲稿</div>
            <pre class="speech-text">{{ slidesData.speech_script }}</pre>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup>
// ybw [2026-05-23]: BuilderView 脚本
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import api from '../api/client'

const route = useRoute()

const papers = ref([])
const selectedPaper = ref(null)
const mode = ref('') // 'code' | 'slides'
const running = ref(false)
const lastError = ref('')
const result = ref('')       // code: markdown string
const slidesData = ref({})   // slides: parsed JSON
const resultMode = ref('')
const resultPaperTitle = ref('')

const md = (t) => marked.parse(t || '')

// 侧边栏子项通过 ?type=code|slides 直接切换模式
watch(() => route.query.type, (t) => {
  if (t === 'code' || t === 'slides') mode.value = t
}, { immediate: true })

const slidesText = computed(() => {
  const d = slidesData.value
  if (!d) return ''
  let text = `# 汇报大纲\n${d.outline || ''}\n\n`
  text += `# 幻灯片\n`
  for (const s of (d.slides || [])) {
    text += `## ${s.title}\n`
    for (const b of (s.bullets || [])) text += `- ${b}\n`
    text += '\n'
  }
  text += `# 演讲稿\n${d.speech_script || ''}`
  return text
})

async function loadPapers() {
  try {
    const res = await api.get('/papers')
    papers.value = (res.data || []).filter(p => p.parse_status === 'done' || p.parsed_markdown)
  } catch {
    papers.value = []
  }
}

async function generate() {
  if (!selectedPaper.value || !mode.value) return
  running.value = true
  lastError.value = ''
  result.value = ''
  slidesData.value = {}

  const goals = mode.value === 'code' ? ['understand', 'implement', 'code'] : ['understand', 'present']

  try {
    const { data } = await api.post('/agents/pipeline', {
      paper_id: selectedPaper.value,
      goals,
      user_query: mode.value === 'code'
        ? '请提取实现要点并生成代码框架'
        : '请生成汇报材料，包含 PPT 大纲和演讲稿',
    }, { timeout: 300000 })

    const taskId = data.task_id
    // 轮询任务结果
    await pollTask(taskId)
  } catch (e) {
    lastError.value = e.response?.data?.detail || e.message || '生成失败'
  } finally {
    running.value = false
  }
}

async function pollTask(taskId, attempts = 60) {
  for (let i = 0; i < attempts; i++) {
    await new Promise(r => setTimeout(r, 3000))
    try {
      const { data: task } = await api.get(`/agents/tasks/${taskId}`)
      if (task.status === 'completed') {
        const res = task.result || {}
        const paperTitle = papers.value.find(p => p.id === selectedPaper.value)?.title || `Paper #${selectedPaper.value}`
        resultPaperTitle.value = paperTitle
        resultMode.value = mode.value

        if (mode.value === 'code') {
          result.value = res.code_skeleton || res.understanding || '（无结果）'
        } else {
          slidesData.value = res.presentation || {}
          result.value = 'slides'
        }
        ElMessage.success('生成完成！')
        return
      }
      if (task.status === 'failed') {
        lastError.value = task.error_message || '任务失败'
        return
      }
    } catch { /* ignore poll errors */ }
  }
  lastError.value = '生成超时，请稍后重试'
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.error('复制失败')
  }
}

onMounted(loadPapers)
</script>

<style scoped>
.builder-wrap {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.builder-header { flex-shrink: 0; }
.page-title {
  font-size: 22px;
  font-weight: 700;
  color: #0f0f0f;
  margin: 0 0 4px;
  letter-spacing: -0.02em;
}
.page-desc { font-size: 13px; color: var(--muted); margin: 0; }

/* 步骤卡片 */
.steps { display: flex; flex-direction: column; gap: 12px; }
.step-card {
  display: flex;
  gap: 16px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 18px 20px;
  transition: border-color 0.15s;
}
.step-card.done { border-color: #22c55e33; }
.step-num {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: #f0f0f0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  font-weight: 700;
  color: #666;
  flex-shrink: 0;
  margin-top: 2px;
}
.step-card.done .step-num { background: #22c55e; color: #fff; }
.step-body { flex: 1; }
.step-title { font-size: 14px; font-weight: 600; color: #0f0f0f; margin-bottom: 6px; }
.step-desc { font-size: 12px; color: var(--muted); margin: 0 0 10px; }
.hint-text { font-size: 12px; color: var(--muted); margin: 8px 0 0; }

/* 模式选择卡片 */
.mode-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 4px; }
.mode-card {
  border: 1.5px solid var(--border);
  border-radius: var(--radius);
  padding: 14px;
  cursor: pointer;
  transition: border-color 0.12s, background 0.12s;
}
.mode-card:hover { border-color: #aaa; background: var(--bg-secondary); }
.mode-card.active { border-color: #1a1a1a; background: #f8f8f8; }
.mode-icon { font-size: 22px; margin-bottom: 6px; }
.mode-name { font-size: 13.5px; font-weight: 600; color: #0f0f0f; margin-bottom: 3px; }
.mode-desc { font-size: 12px; color: var(--muted); line-height: 1.5; }

/* 结果区 */
.result-section {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.result-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 20px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-secondary);
}
.result-badge {
  padding: 3px 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
}
.result-badge.code { background: #dbeafe; color: #1d4ed8; }
.result-badge.slides { background: #ede9fe; color: #6d28d9; }
.result-paper { flex: 1; font-size: 13px; color: var(--text-secondary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.copy-btn {
  padding: 5px 12px;
  border: 1px solid var(--border);
  border-radius: 7px;
  background: var(--surface);
  font-size: 12px;
  cursor: pointer;
  color: #2a2a2a;
  flex-shrink: 0;
}
.copy-btn:hover { background: #f0f0f0; }

.result-md { padding: 20px; }
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3) {
  margin: 12px 0 5px; font-weight: 600; color: #0f0f0f;
}
.markdown-body :deep(p) { margin: 6px 0; line-height: 1.65; }
.markdown-body :deep(pre) {
  background: #f5f5f5; border-radius: 8px; padding: 12px 16px; overflow-x: auto; margin: 8px 0;
}
.markdown-body :deep(code) {
  background: #f0f0f0; padding: 2px 5px; border-radius: 4px; font-size: 13px; font-family: monospace;
}
.markdown-body :deep(pre code) { background: transparent; padding: 0; }
.markdown-body :deep(ul), .markdown-body :deep(ol) { padding-left: 20px; margin: 6px 0; }
.markdown-body :deep(li) { margin: 3px 0; }

/* PPT 布局 */
.slides-layout { padding: 16px 20px; display: flex; flex-direction: column; gap: 16px; }
.slides-panel { display: flex; flex-direction: column; gap: 8px; }
.slides-panel.full { }
.panel-label {
  font-size: 11px; font-weight: 700; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.06em;
}
.slide-item {
  background: var(--bg-secondary); border-radius: 8px; padding: 10px 14px; margin-bottom: 6px;
}
.slide-title { font-size: 13px; font-weight: 600; color: #0f0f0f; margin-bottom: 4px; }
.slide-bullets { padding-left: 18px; margin: 0; }
.slide-bullets li { font-size: 12.5px; color: var(--text-secondary); margin: 2px 0; }
.speech-text {
  font-size: 13px; color: var(--text-secondary); line-height: 1.7;
  white-space: pre-wrap; font-family: inherit;
  background: var(--bg-secondary); border-radius: 8px; padding: 14px;
}
</style>
