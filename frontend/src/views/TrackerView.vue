<template>
  <div>
    <h1 class="page-title">前沿论文跟踪</h1>
    <p class="page-desc">
      TrackerAgent 通过工具链工作：arxiv_daily_fetch → 去重 → 文献库推荐 → 归类排序 → 简报生成 → 日报/周报
    </p>

    <el-alert type="info" show-icon :closable="false" class="api-hint">
      <template #title>
        API Key 在左侧菜单 <b>「设置 (API Key)」</b> 中填写（DeepSeek 等 OpenAI 兼容接口）。未配置时无法生成简报与日报。
      </template>
    </el-alert>

    <el-alert v-if="lastError" type="error" show-icon :title="lastError" class="api-hint" />

    <el-row :gutter="16" class="mt">
      <el-col :span="8">
        <el-card>
          <template #header>① 研究方向订阅（必须先保存）</template>
          <el-form label-position="top">
            <el-form-item label="订阅名称">
              <el-input v-model="form.name" placeholder="例如：大模型 Agent" />
            </el-form-item>
            <el-form-item label="关键词（逗号分隔）">
              <el-input v-model="form.keywords" placeholder="LLM, agent, RAG" />
            </el-form-item>
            <el-form-item label="arXiv 分类（可选）">
              <el-input v-model="form.arxiv_category" placeholder="cs.AI" />
            </el-form-item>
            <el-button type="primary" @click="createSub" style="width:100%">保存订阅</el-button>
          </el-form>
          <p v-if="!subs.length" class="hint">保存后，下方「选择订阅」会出现选项</p>
        </el-card>

        <el-card class="mt">
          <template #header>② 运行 TrackerAgent</template>
          <el-select
            v-model="selectedSub"
            placeholder="请先保存订阅"
            style="width:100%; margin-bottom:12px"
            :disabled="!subs.length"
          >
            <el-option v-for="s in subs" :key="s.id" :label="s.name" :value="s.id" />
          </el-select>
          <el-space direction="vertical" fill style="width:100%">
            <el-button
              type="primary"
              :loading="running"
              :disabled="!selectedSub"
              @click="run('daily')"
              style="width:100%"
            >
              生成日报（含简报）
            </el-button>
            <el-button :loading="running" :disabled="!selectedSub" @click="run('weekly')" style="width:100%">
              生成周报
            </el-button>
            <el-button :loading="running" :disabled="!selectedSub" @click="run('trends')" style="width:100%">
              热点趋势
            </el-button>
            <el-button :loading="running" :disabled="!selectedSub" @click="run('recommend')" style="width:100%">
              个性化推荐（基于文献库）
            </el-button>
            <el-button
              :loading="running"
              :disabled="!selectedSub"
              plain
              @click="run('fetch_only')"
              style="width:100%"
            >
              仅采集 arXiv（不生成报告）
            </el-button>
          </el-space>
          <p v-if="running" class="hint">正在拉取 arXiv 并调用大模型，约 1～3 分钟，请稍候…</p>
          <!-- Task trace feature hidden from the frontend.
          <el-button v-if="lastTaskId" link type="primary" class="mt-link" @click="goTask">
            查看任务轨迹 #{{ lastTaskId }}
          </el-button>
          -->
        </el-card>

        <el-card class="mt">
          <template #header>工具说明</template>
          <el-timeline>
            <el-timeline-item v-for="t in tools" :key="t.name" :timestamp="t.name" placement="top">
              {{ t.desc }}
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>

      <el-col :span="16">
        <el-tabs v-model="tab">
          <el-tab-pane label="论文简报" name="briefs">
            <el-empty v-if="!feed.length" :description="emptyBriefs" />
            <div v-for="p in feed" :key="p.id" class="paper-card">
              <div class="paper-head">
                <h4>{{ p.title }}</h4>
                <el-space>
                  <el-tag v-if="p.relevance_score" size="small">
                    相关度 {{ (p.relevance_score * 100).toFixed(0) }}%
                  </el-tag>
                  <el-tag v-for="t in (p.topic_tags || []).slice(0, 3)" :key="t" size="small" type="info">
                    {{ t }}
                  </el-tag>
                </el-space>
              </div>
              <p class="meta">{{ p.authors }} · {{ p.arxiv_id }}</p>
              <div v-if="p.brief_markdown" class="markdown-body brief" v-html="md(p.brief_markdown)" />
              <el-button v-else link type="primary" @click="importPaper(p)">导入文献库</el-button>
              <el-button v-if="p.pdf_url" link @click="open(p.pdf_url)">PDF</el-button>
            </div>
          </el-tab-pane>
          <el-tab-pane label="日报/周报" name="digests">
            <el-empty v-if="!digests.length" :description="emptyDigests" />
            <el-collapse v-else>
              <el-collapse-item v-for="d in digests" :key="d.id" :title="d.title">
                <el-tag size="small" class="mb">{{ d.digest_type }}</el-tag>
                <div class="markdown-body" v-html="md(d.content_markdown)" />
              </el-collapse-item>
            </el-collapse>
          </el-tab-pane>
        </el-tabs>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
// import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import api from '../api/client'

// const router = useRouter()
const subs = ref([])
const digests = ref([])
const feed = ref([])
const form = ref({ name: '', keywords: '', arxiv_category: '' })
const selectedSub = ref(null)
const running = ref(false)
const tab = ref('briefs')
const lastError = ref('')
const lastTaskId = ref(null)
const md = (t) => marked.parse(t || '')

const emptyBriefs = computed(() =>
  subs.length ? '运行 TrackerAgent 后在此显示；若全是重复论文可能为空' : '请先保存订阅并运行 TrackerAgent'
)
const emptyDigests = computed(() =>
  subs.length ? '生成日报/周报后在此显示' : '请先保存订阅并运行 TrackerAgent'
)

const tools = [
  { name: 'arxiv_daily_fetch', desc: '从 arXiv 拉取最新论文（类似 Daily Papers / DailyArXiv 数据源）' },
  { name: 'papers_dedupe', desc: '与订阅历史、文献库去重' },
  { name: 'library_recommend', desc: '根据你已上传的文献库做个性化推荐' },
  { name: 'papers_rank_cluster', desc: 'LLM 主题归类与相关性排序' },
  { name: 'paper_brief_generate', desc: '生成「题目+核心问题+方法+贡献」简报' },
  { name: 'digest_compose', desc: '合成日报 / 周报 / 热点趋势' },
]

function formatApiError(e) {
  const d = e.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => x.msg || JSON.stringify(x)).join('; ')
  return e.message || '请求失败'
}

async function load() {
  try {
    const [s, d, f] = await Promise.all([
      api.get('/subscriptions'),
      api.get('/digests'),
      api.get('/tracker/feed', { params: selectedSub.value ? { subscription_id: selectedSub.value } : {} }),
    ])
    subs.value = s.data
    digests.value = d.data
    feed.value = f.data
    if (subs.value.length && !selectedSub.value) selectedSub.value = subs.value[0].id
  } catch (e) {
    lastError.value = `加载数据失败：${formatApiError(e)}。请确认后端已启动（重启 start_app.bat）`
  }
}

async function pollResults(taskId, mode, attempts = 40) {
  for (let i = 0; i < attempts; i++) {
    await new Promise((r) => setTimeout(r, 3000))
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
          lastError.value = task.error_message || '任务失败，请稍后刷新页面查看结果'
          ElMessage.error(lastError.value)
          return
        }
        if (task.status === 'completed') {
          await load()
          tab.value = mode === 'fetch_only' ? 'briefs' : 'digests'
          if (!feed.value.length && !digests.value.length) {
            ElMessage.warning('任务已完成，但无新论文（可能全部被去重）。可换关键词或点「仅采集」')
          } else {
            ElMessage.success('结果已刷新')
          }
          return
        }
      } catch {
        /* ignore poll errors */
      }
    }
  }
  ElMessage.warning('处理时间较长，请稍后刷新页面查看结果')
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
  if (!selectedSub.value) {
    ElMessage.warning('请先保存订阅，并在下拉框中选择')
    return
  }
  running.value = true
  lastError.value = ''
  try {
    const { data } = await api.post(`/subscriptions/${selectedSub.value}/run-digest`, null, {
      params: { mode },
      timeout: 600000,
    })
    lastTaskId.value = data.task_id
    ElMessage.success(data.message || 'TrackerAgent 已启动')
    await pollResults(data.task_id, mode)
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  } finally {
    running.value = false
  }
}

// function goTask() {
//   if (lastTaskId.value) router.push(`/tasks/${lastTaskId.value}`)
// }

async function importPaper(p) {
  await api.post('/papers/from-arxiv', null, { params: { arxiv_id: p.arxiv_id } })
  ElMessage.success('已导入文献库')
}

function open(url) {
  window.open(url, '_blank')
}

onMounted(load)
</script>

<style scoped>
.mt { margin-top: 16px; }
.mb { margin-bottom: 8px; }
.api-hint { margin-bottom: 8px; }
.hint { font-size: 12px; color: var(--muted); margin-top: 8px; }
.mt-link { margin-top: 8px; }
.paper-card {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
  margin-bottom: 12px;
  background: #fff;
}
.paper-head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}
.paper-head h4 { margin: 0; font-size: 15px; flex: 1; }
.meta { font-size: 12px; color: var(--muted); margin: 8px 0; }
.brief { margin-top: 10px; padding: 12px; background: #f8fafc; border-radius: 8px; }
</style>
