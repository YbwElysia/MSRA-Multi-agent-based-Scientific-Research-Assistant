<!-- ybw [2026-05-23]: 重构说明：
  - 日报论文展示从列表改为 Apple 风格横向轮播卡片（最多 3 篇）
  - 使用 CSS scroll-snap 实现原生流畅轮播，无需新依赖
  - 每张卡片含：彩色渐变封面区、论文标题、摘要、标签、下载按钮（调用 LibrarianAgent）
  - 订阅管理和运行控制保持，布局做了 Marvis 风格精简
-->
<template>
  <div class="tracker-wrap">
    <div class="tracker-header">
      <div>
        <h1 class="page-title">前沿跟踪</h1>
        <p class="page-desc">TrackerAgent 自动拉取 arXiv 最新论文，生成简报与日报</p>
      </div>
    </div>

    <!-- API Key 提示 -->
    <el-alert v-if="!llmConfigured" type="info" show-icon :closable="false" class="cfg-alert">
      <template #title>
        未配置大模型 API Key，请先前往
        <a @click="$router.push('/settings')" style="cursor:pointer;color:#4a6cf7">设置</a>
        配置（支持 DeepSeek、GPT 等）。
      </template>
    </el-alert>
    <el-alert v-if="lastError" type="error" show-icon :title="lastError" :closable="true" @close="lastError=''" class="cfg-alert" />

    <div class="tracker-body">
      <!-- ── 左侧控制面板 ── -->
      <div class="ctrl-panel">
        <!-- 订阅管理 -->
        <div class="ctrl-card">
          <div class="ctrl-card-title">研究方向订阅</div>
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
            <el-button size="small" @click="createSub" style="width:100%">保存订阅</el-button>
          </el-form>
        </div>

        <!-- 运行控制 -->
        <div class="ctrl-card">
          <div class="ctrl-card-title">运行 TrackerAgent</div>
          <el-select
            v-model="selectedSub"
            placeholder="选择订阅"
            size="small"
            style="width:100%;margin-bottom:10px"
            :disabled="!subs.length"
          >
            <el-option v-for="s in subs" :key="s.id" :label="s.name" :value="s.id" />
          </el-select>
          <div class="run-btns">
            <button class="run-btn primary" :disabled="running || !selectedSub" @click="run('daily')">
              <span v-if="running && runMode==='daily'" class="btn-spin" />
              <span v-else>日报</span>
            </button>
            <button class="run-btn" :disabled="running || !selectedSub" @click="run('weekly')">周报</button>
            <button class="run-btn" :disabled="running || !selectedSub" @click="run('trends')">趋势</button>
            <button class="run-btn" :disabled="running || !selectedSub" @click="run('fetch_only')">仅采集</button>
          </div>
          <p v-if="running" class="hint-text">正在拉取 arXiv 并调用 LLM，约 1~3 分钟…</p>
        </div>

        <!-- 工具链说明 -->
        <div class="ctrl-card tool-chain">
          <div class="ctrl-card-title">工具链</div>
          <div v-for="t in tools" :key="t.name" class="tool-item">
            <span class="tool-name">{{ t.name }}</span>
            <span class="tool-desc">{{ t.desc }}</span>
          </div>
        </div>
      </div>

      <!-- ── 右侧内容区 ── -->
      <div class="content-area">
        <el-tabs v-model="tab" class="content-tabs">
          <!-- ybw [2026-05-23]: 今日简报 — 前3篇并排大卡片 + 其余横向列表，点击展开放大（背景虚化）-->
          <el-tab-pane label="今日简报" name="briefs">
            <div class="briefs-scroll">
              <div v-if="!feed.length" class="empty-area">
                <el-empty :description="emptyBriefs" />
              </div>

              <div v-else>
                <div class="briefs-hint">今日精选 · {{ carouselPapers.length }} 篇 · 点击卡片查看详情</div>

                <!-- ybw [2026-05-23]: 前 3 篇 3 列并排展示 -->
                <div class="cards-grid">
                  <div
                    v-for="(paper, idx) in carouselPapers"
                    :key="paper.id"
                    class="paper-card"
                    :style="{ '--accent': cardColors[idx % cardColors.length] }"
                    @click="expandCard(idx)"
                  >
                    <!-- 彩色顶部封面 -->
                    <div class="pc-cover">
                      <div class="pc-cover-glow" />
                      <div class="pc-cover-index">{{ String(idx + 1).padStart(2, '0') }}</div>
                      <div class="pc-cover-tags">
                        <span v-for="t in (paper.topic_tags || paper.categories || []).slice(0, 2)" :key="t" class="pc-tag">{{ t }}</span>
                      </div>
                    </div>
                    <!-- 卡片主体 -->
                    <div class="pc-body">
                      <h3 class="pc-title">{{ paper.title }}</h3>
                      <p class="pc-authors">{{ shortAuthors(paper.authors) }}</p>
                      <p class="pc-abstract">{{ (paper.abstract || paper.brief_markdown || '').replace(/[#*`]/g, '').slice(0, 100) }}…</p>
                      <div v-if="paper.relevance_score" class="pc-score">
                        <div class="pc-score-bar" :style="{ width: (paper.relevance_score * 100) + '%' }" />
                        <span>{{ (paper.relevance_score * 100).toFixed(0) }}%</span>
                      </div>
                    </div>
                  </div>
                </div>

                <!-- ybw [2026-05-23]: 3篇以后的论文用原来的横向列表展示，可点击查看详情 -->
                <div v-if="remainingPapers.length" class="remaining-section">
                  <div class="section-label">更多论文（{{ remainingPapers.length }} 篇）</div>
                  <div
                    v-for="(p, i) in remainingPapers"
                    :key="p.id"
                    class="paper-row"
                    @click="expandCard(carouselPapers.length + i)"
                  >
                    <div class="pr-left">
                      <div class="pr-title">{{ p.title }}</div>
                      <div class="pr-meta">{{ shortAuthors(p.authors) }}{{ p.arxiv_id ? ' · ' + p.arxiv_id : '' }}</div>
                    </div>
                    <div class="pr-actions" @click.stop>
                      <el-button link size="small" @click="importPaper(p)">导入</el-button>
                      <el-button link size="small" @click="open(p.pdf_url)" v-if="p.pdf_url">PDF</el-button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <!-- ybw [2026-05-23]: 展开 Modal — 背景虚化 + 卡片放大 -->
            <teleport to="body">
              <transition name="modal-fade">
                <div v-if="expandedIdx !== null" class="card-overlay" @click.self="closeCard">
                  <div class="card-modal" :style="{ '--accent': cardColors[expandedIdx % cardColors.length] }">
                    <!-- 关闭按钮 -->
                    <button class="modal-close" @click="closeCard">×</button>

                    <!-- 大封面 -->
                    <div class="modal-cover">
                      <div class="modal-cover-glow" />
                      <div class="modal-cover-content">
                        <div class="modal-index">{{ String(expandedIdx + 1).padStart(2, '0') }}</div>
                        <div class="modal-tags">
                          <span v-for="t in (expandedPaper.topic_tags || expandedPaper.categories || [])" :key="t" class="modal-tag">{{ t }}</span>
                        </div>
                        <div v-if="expandedPaper.relevance_score" class="modal-score-badge">
                          相关度 {{ (expandedPaper.relevance_score * 100).toFixed(0) }}%
                        </div>
                      </div>
                    </div>

                    <!-- 内容区 -->
                    <div class="modal-body">
                      <h2 class="modal-title">{{ expandedPaper.title }}</h2>
                      <p class="modal-authors">{{ expandedPaper.authors }}</p>
                      <p class="modal-arxiv" v-if="expandedPaper.arxiv_id">
                        arXiv: {{ expandedPaper.arxiv_id }}
                      </p>

                      <!-- 简报 / 摘要 -->
                      <div class="modal-section-label">精选内容</div>
                      <div v-if="expandedPaper.brief_markdown"
                        class="markdown-body modal-brief"
                        v-html="md(expandedPaper.brief_markdown)"
                      />
                      <p v-else class="modal-abstract">{{ expandedPaper.abstract }}</p>

                      <!-- 操作栏 -->
                      <div class="modal-actions">
                        <button class="modal-btn primary" @click.stop="importPaper(expandedPaper); closeCard()">
                          <el-icon :size="13"><DocumentAdd /></el-icon> 导入文献库
                        </button>
                        <button class="modal-btn"
                          :disabled="downloading[expandedPaper.arxiv_id]"
                          @click.stop="downloadPaper(expandedPaper)">
                          <el-icon :size="13"><Download /></el-icon>
                          {{ downloading[expandedPaper.arxiv_id] ? '下载中…' : '下载 PDF' }}
                        </button>
                        <button v-if="expandedPaper.pdf_url" class="modal-btn ghost"
                          @click.stop="open(expandedPaper.pdf_url)">
                          <el-icon :size="13"><View /></el-icon> arXiv 查看
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </transition>
            </teleport>
          </el-tab-pane>

          <!-- 日报/周报 -->
          <el-tab-pane label="日报 / 周报" name="digests">
            <el-empty v-if="!digests.length" description="生成日报/周报后在此显示" />
            <el-collapse v-else accordion>
              <el-collapse-item v-for="d in digests" :key="d.id" :title="d.title">
                <el-tag size="small" style="margin-bottom:8px">{{ d.digest_type }}</el-tag>
                <div class="markdown-body" v-html="md(d.content_markdown)" />
              </el-collapse-item>
            </el-collapse>
          </el-tab-pane>
        </el-tabs>
      </div>
    </div>
  </div>
</template>

<script setup>
// ybw [2026-05-23]: 重构脚本，新增轮播逻辑和 LibrarianAgent 下载能力
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { DocumentAdd, Download, View } from '@element-plus/icons-vue'
import { marked } from 'marked'
import api from '../api/client'

// ybw [2026-05-23]: 支持侧边栏子项通过 ?tab=subs|briefs|digests 直接跳转到指定 tab
const route = useRoute()

// ybw [2026-05-23]: 轮播卡片渐变色（参考 Marvis 色系）
const cardColors = ['#4a6cf7', '#a855f7', '#06b6d4', '#22c55e', '#f97316']

const subs = ref([])
const digests = ref([])
const feed = ref([])
const form = ref({ name: '', keywords: '', arxiv_category: '' })
const selectedSub = ref(null)
const running = ref(false)
const runMode = ref('')
const tab = ref('briefs')
const lastError = ref('')
const llmConfigured = ref(true)
const downloading = ref({})  // { arxiv_id: true/false }
const carouselEl = ref(null)
const activeDot = ref(0)

const md = (t) => marked.parse(t || '')

// ybw [2026-05-23]: 展开卡片状态
const expandedIdx = ref(null)
const expandedPaper = computed(() => expandedIdx.value !== null ? feed.value[expandedIdx.value] : null)

function expandCard(idx) { expandedIdx.value = idx }
function closeCard()    { expandedIdx.value = null }

// 兼容旧变量名（carouselPapers / remainingPapers 不再使用，保留防止残留报错）
const carouselPapers = computed(() => feed.value.slice(0, 3))
const remainingPapers = computed(() => feed.value.slice(3))

const emptyBriefs = computed(() =>
  subs.value.length ? '运行 TrackerAgent 后在此显示' : '请先保存订阅并运行 TrackerAgent'
)

const tools = [
  { name: 'arxiv_daily_fetch', desc: '从 arXiv 拉取最新论文' },
  { name: 'papers_dedupe', desc: '与历史记录去重' },
  { name: 'papers_rank_cluster', desc: 'LLM 主题归类与相关性排序' },
  { name: 'paper_brief_generate', desc: '生成结构化简报' },
  { name: 'digest_compose', desc: '合成日报/周报' },
]

function shortAuthors(authors) {
  if (!authors) return ''
  const list = authors.split(',').map(a => a.trim())
  if (list.length <= 2) return list.join(', ')
  return list[0] + ' 等'
}

function formatApiError(e) {
  const d = e.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map(x => x.msg || JSON.stringify(x)).join('; ')
  return e.message || '请求失败'
}

// ybw [2026-05-23]: 轮播滚动到指定卡片
function scrollToCard(idx) {
  if (!carouselEl.value) return
  const cards = carouselEl.value.querySelectorAll('.carousel-card')
  if (cards[idx]) {
    cards[idx].scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'start' })
    activeDot.value = idx
  }
}

// 监听轮播滚动，更新 activeDot
function onCarouselScroll() {
  if (!carouselEl.value) return
  const el = carouselEl.value
  const cardWidth = el.clientWidth
  activeDot.value = Math.round(el.scrollLeft / cardWidth)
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

async function pollResults(taskId, mode, attempts = 40) {
  for (let i = 0; i < attempts; i++) {
    await new Promise(r => setTimeout(r, 3000))
    await load()
    if (feed.value.length || digests.value.length) {
      tab.value = mode === 'fetch_only' ? 'briefs' : 'digests'
      ElMessage.success('结果已刷新')
      return
    }
    if (taskId) {
      try {
        const { data: task } = await api.get(`/agents/tasks/${taskId}`)
        if (task.status === 'failed') {
          lastError.value = task.error_message || '任务失败'
          return
        }
        if (task.status === 'completed') {
          await load()
          tab.value = mode === 'fetch_only' ? 'briefs' : 'digests'
          ElMessage.success('已完成')
          return
        }
      } catch { /* ignore */ }
    }
  }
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

async function run(mode) {
  if (!selectedSub.value) { ElMessage.warning('请先选择订阅'); return }
  running.value = true
  runMode.value = mode
  lastError.value = ''
  try {
    const { data } = await api.post(`/subscriptions/${selectedSub.value}/run-digest`, null, {
      params: { mode }, timeout: 600000,
    })
    ElMessage.success(data.message || 'TrackerAgent 已启动')
    await pollResults(data.task_id, mode)
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  } finally {
    running.value = false
    runMode.value = ''
  }
}

// ybw [2026-05-23]: 调用 LibrarianAgent 下载 PDF
async function downloadPaper(paper) {
  if (!paper.arxiv_id) { ElMessage.warning('该论文没有 arXiv ID，无法下载'); return }
  downloading.value[paper.arxiv_id] = true
  try {
    const { data } = await api.post('/librarian/download', {
      arxiv_id: paper.arxiv_id,
      title: paper.title,
      authors: paper.authors,
    })
    if (data.success) {
      ElMessage.success(`下载成功：${data.message}`)
    } else {
      ElMessage.error(data.message || '下载失败')
    }
  } catch (e) {
    ElMessage.error(`下载失败：${formatApiError(e)}`)
  } finally {
    downloading.value[paper.arxiv_id] = false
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

function open(url) { window.open(url, '_blank') }

// ybw [2026-05-23]: 监听 URL query 参数，侧边栏子项可直接切换 tab
watch(() => route.query.tab, (t) => {
  if (t === 'subs') tab.value = 'briefs'         // 订阅管理复用 briefs tab
  else if (t === 'briefs') tab.value = 'briefs'
  else if (t === 'digests') tab.value = 'digests'
}, { immediate: true })

onMounted(() => {
  load()
  setTimeout(() => {
    if (carouselEl.value) {
      carouselEl.value.addEventListener('scroll', onCarouselScroll, { passive: true })
    }
  }, 300)
})
</script>

<style scoped>
/* ── 整体布局 ── */
.tracker-wrap {
  display: flex;
  flex-direction: column;
  height: 100%;
  gap: 0;
}
.tracker-header {
  padding: 0 0 16px;
  flex-shrink: 0;
}
.page-title {
  font-size: 22px;
  font-weight: 700;
  color: #0f0f0f;
  margin: 0 0 4px;
  letter-spacing: -0.02em;
}
.page-desc { font-size: 13px; color: var(--muted); margin: 0; }

.cfg-alert { margin-bottom: 12px; }

.tracker-body {
  flex: 1;
  display: flex;
  gap: 20px;
  min-height: 0;
  overflow: hidden;
}

/* ── 左侧控制面板 ── */
.ctrl-panel {
  width: 240px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}
.ctrl-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 14px;
}
.ctrl-card-title {
  font-size: 12px;
  font-weight: 700;
  color: #0f0f0f;
  margin-bottom: 10px;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.sub-form :deep(.el-form-item) { margin-bottom: 10px; }
.sub-form :deep(.el-form-item__label) { font-size: 12px; color: var(--text-secondary); padding-bottom: 4px; }

.run-btns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-bottom: 6px;
}
.run-btn {
  padding: 7px 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  font-size: 12.5px;
  font-weight: 500;
  color: #2a2a2a;
  cursor: pointer;
  transition: background 0.12s, color 0.12s;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.run-btn:hover:not(:disabled) { background: #f0f0f0; }
.run-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.run-btn.primary { background: #1a1a1a; color: #fff; border-color: #1a1a1a; }
.run-btn.primary:hover:not(:disabled) { background: #333; }
.btn-spin {
  width: 12px; height: 12px;
  border: 2px solid rgba(255,255,255,0.3);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
.hint-text { font-size: 11px; color: var(--muted); margin: 4px 0 0; }

.tool-chain { flex: 1; }
.tool-item { display: flex; flex-direction: column; gap: 2px; margin-bottom: 8px; }
.tool-name { font-size: 11px; font-weight: 600; color: #2a2a2a; font-family: monospace; }
.tool-desc { font-size: 11px; color: var(--muted); }

/* ── 右侧内容区 ── */
/* ybw [2026-05-23]: flex column 链路须每层都设 min-height:0 才能让子容器正确继承高度 */
.content-area {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.content-tabs {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.content-tabs :deep(.el-tabs__header) { flex-shrink: 0; }
.content-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  overflow: hidden; /* 不在此滚动，交给内层 .briefs-scroll */
}
/* ybw [2026-05-23]: el-tab-pane 统一设为 flex column，自身 overflow-y: auto 作为兜底 */
.content-tabs :deep(.el-tab-pane) {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow-y: auto; /* 兜底：.briefs-scroll 等内层容器优先处理；其余 tab 由此滚动 */
  padding: 2px;
}

.empty-area {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 200px;
}

/* ──── Apple 式轮播卡片 ──── */
/* ybw [2026-05-23]: 使用 CSS scroll-snap 实现流畅轮播 */
/* ── 简报标签内容区：支持上下滚动 ── */
/* ybw [2026-05-23]: flex:1 + min-height:0 + overflow-y:auto 三件套保证滚动生效 */
.briefs-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 2px 2px 24px;
}
.briefs-scroll::-webkit-scrollbar { width: 4px; }
.briefs-scroll::-webkit-scrollbar-thumb { background: rgba(0,0,0,0.12); border-radius: 2px; }

/* ── 3 列卡片网格 ── */
/* ybw [2026-05-23]: 用 grid 替代 carousel scroll，3 列自适应宽度 */
.briefs-hint {
  font-size: 11px; font-weight: 600; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 14px;
}
.cards-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 14px;
}
@media (max-width: 900px) { .cards-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 600px) { .cards-grid { grid-template-columns: 1fr; } }

/* 单张卡片 */
.paper-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  overflow: hidden;
  cursor: pointer;
  transition: transform 0.18s, box-shadow 0.18s;
  box-shadow: var(--shadow-card);
}
.paper-card:hover {
  transform: translateY(-3px);
  box-shadow: 0 8px 24px rgba(0,0,0,0.1);
}

/* 卡片彩色封面 */
.pc-cover {
  height: 80px;
  background: linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent), #000 25%) 100%);
  position: relative; overflow: hidden;
}
.pc-cover-glow {
  position: absolute; inset: 0;
  background: radial-gradient(circle at 30% 50%, rgba(255,255,255,0.15), transparent 60%);
}
.pc-cover-index {
  position: absolute; top: 10px; left: 14px;
  font-size: 28px; font-weight: 800;
  color: rgba(255,255,255,0.22); line-height: 1;
  letter-spacing: -0.04em;
}
.pc-cover-tags {
  position: absolute; bottom: 10px; left: 12px;
  display: flex; gap: 5px; flex-wrap: wrap;
}
.pc-tag {
  padding: 2px 8px;
  background: rgba(255,255,255,0.2);
  border-radius: 20px; font-size: 10px;
  font-weight: 500; color: rgba(255,255,255,0.9);
}

/* 卡片内容 */
.pc-body { padding: 12px 14px 14px; }
.pc-title {
  font-size: 13px; font-weight: 700; color: #0f0f0f; line-height: 1.4; margin: 0 0 5px;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.pc-authors { font-size: 11px; color: var(--muted); margin: 0 0 7px; }
.pc-abstract {
  font-size: 12px; color: var(--text-secondary); line-height: 1.55;
  margin: 0 0 8px;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
}
.pc-score { display: flex; align-items: center; gap: 6px; }
.pc-score-bar {
  height: 2px; border-radius: 2px; background: var(--accent);
  max-width: 80px; transition: width 0.5s;
}
.pc-score span { font-size: 10px; color: var(--muted); }

/* ── 展开 Modal ── */
/* ybw [2026-05-23]: Teleport 到 body，z-index 高于所有其他元素 */
.card-overlay {
  position: fixed; inset: 0; z-index: 2000;
  display: flex; align-items: center; justify-content: center;
  background: rgba(0,0,0,0.45);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  padding: 24px;
}
/* ybw [2026-05-23]: Modal 用 flex column，封面固定，body 滚动
   不能用 overflow:hidden 在根节点（会截断内容），用外层 border-radius 裁切 */
.card-modal {
  position: relative;
  width: min(620px, 90vw);
  max-height: 85vh;
  display: flex;
  flex-direction: column;
  background: #fff;
  border-radius: 20px;
  box-shadow: 0 24px 60px rgba(0,0,0,0.25);
  overflow: hidden; /* 保留，用于圆角裁切 */
}
/* modal 内容区单独滚动 */
.card-modal .modal-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.card-modal .modal-body::-webkit-scrollbar { width: 4px; }
.card-modal .modal-body::-webkit-scrollbar-thumb { background: rgba(0,0,0,0.15); border-radius: 2px; }

.modal-close {
  position: absolute; top: 14px; right: 16px; z-index: 10;
  width: 28px; height: 28px; border-radius: 50%;
  border: none; background: rgba(255,255,255,0.3);
  font-size: 18px; line-height: 1; color: rgba(255,255,255,0.9);
  cursor: pointer; display: flex; align-items: center; justify-content: center;
  backdrop-filter: blur(4px);
  transition: background 0.12s;
}
.modal-close:hover { background: rgba(255,255,255,0.5); }

/* 大封面 */
.modal-cover {
  height: 180px;
  background: linear-gradient(135deg, var(--accent) 0%, color-mix(in srgb, var(--accent), #000 30%) 100%);
  position: relative; overflow: hidden;
}
.modal-cover-glow {
  position: absolute; inset: 0;
  background: radial-gradient(circle at 25% 40%, rgba(255,255,255,0.2), transparent 55%);
}
.modal-cover-content {
  position: absolute; inset: 0; padding: 24px 28px;
  display: flex; flex-direction: column; justify-content: flex-end; gap: 10px;
}
.modal-index {
  font-size: 56px; font-weight: 900;
  color: rgba(255,255,255,0.18); line-height: 1;
  letter-spacing: -0.05em;
  position: absolute; top: 16px; left: 24px;
}
.modal-tags { display: flex; gap: 6px; flex-wrap: wrap; }
.modal-tag {
  padding: 3px 10px; background: rgba(255,255,255,0.2);
  border-radius: 20px; font-size: 11px; font-weight: 500;
  color: rgba(255,255,255,0.92); backdrop-filter: blur(4px);
}
.modal-score-badge {
  display: inline-block; padding: 4px 12px;
  background: rgba(255,255,255,0.25);
  border-radius: 20px; font-size: 12px;
  font-weight: 600; color: #fff;
  backdrop-filter: blur(4px); width: fit-content;
}

/* 内容区 */
.modal-body { padding: 22px 28px 28px; }
.modal-title {
  font-size: 18px; font-weight: 700; color: #0f0f0f;
  line-height: 1.4; margin: 0 0 8px;
  letter-spacing: -0.02em;
}
.modal-authors { font-size: 13px; color: var(--text-secondary); margin: 0 0 4px; }
.modal-arxiv { font-size: 12px; color: var(--muted); font-family: monospace; margin: 0 0 16px; }

.modal-section-label {
  font-size: 11px; font-weight: 700; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.06em;
  margin: 16px 0 8px; border-top: 1px solid var(--border-light); padding-top: 14px;
}
.modal-brief { font-size: 13.5px; line-height: 1.7; color: var(--text); }
.modal-abstract { font-size: 13.5px; line-height: 1.7; color: var(--text-secondary); margin: 0; }

.modal-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 20px; }
.modal-btn {
  display: flex; align-items: center; gap: 6px;
  padding: 9px 18px; border: 1px solid var(--border);
  border-radius: 10px; background: var(--surface);
  font-size: 13px; font-weight: 600; color: #1a1a1a;
  cursor: pointer; transition: background 0.12s;
}
.modal-btn:hover:not(:disabled) { background: #f5f5f5; }
.modal-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.modal-btn.primary { background: #1a1a1a; color: #fff; border-color: #1a1a1a; }
.modal-btn.primary:hover:not(:disabled) { background: #333; }
.modal-btn.ghost { color: var(--muted); border-style: dashed; }

/* ── 剩余论文横向列表（3 篇之后）── */
.remaining-section { margin-top: 20px; }
.section-label {
  font-size: 11px; font-weight: 700; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 8px;
}
.paper-row {
  display: flex; align-items: flex-start; justify-content: space-between;
  gap: 12px; padding: 10px 14px;
  border: 1px solid var(--border-light); border-radius: 10px;
  margin-bottom: 6px; background: var(--surface);
  cursor: pointer; transition: background 0.12s;
}
.paper-row:hover { background: var(--bg-secondary); }
.pr-left { flex: 1; min-width: 0; }
.pr-title {
  font-size: 13px; font-weight: 500; color: #1a1a1a;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.pr-meta { font-size: 11px; color: var(--muted); margin-top: 2px; }
.pr-actions { flex-shrink: 0; }

/* Modal 动画 */
.modal-fade-enter-active, .modal-fade-leave-active { transition: opacity 0.2s; }
.modal-fade-enter-active .card-modal, .modal-fade-leave-active .card-modal {
  transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.2s;
}
.modal-fade-enter-from, .modal-fade-leave-to { opacity: 0; }
.modal-fade-enter-from .card-modal { transform: scale(0.92) translateY(10px); }
.modal-fade-leave-to .card-modal { transform: scale(0.95); }

/* Markdown */
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3) {
  margin: 10px 0 4px; font-weight: 600;
}
.markdown-body :deep(p) { margin: 6px 0; line-height: 1.65; }
.markdown-body :deep(code) {
  background: var(--bg-secondary);
  padding: 2px 5px;
  border-radius: 4px;
  font-size: 12.5px;
}
</style>
