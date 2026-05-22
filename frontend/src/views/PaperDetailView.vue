<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push('/papers')" class="mb">
      <template #content>
        <span class="detail-title">{{ paper?.title || '论文详情' }}</span>
      </template>
    </el-page-header>

    <el-row :gutter="20">
      <el-col :span="15">
        <el-card>
          <template #header>
            <span>智能体流水线</span>
          </template>
          <el-space wrap>
            <el-button type="primary" :loading="running" :disabled="running" @click="run(['understand','implement','code','present'])">
              全链路
            </el-button>
            <el-button @click="run(['understand'])">理解</el-button>
            <el-button @click="run(['understand','implement'])">实现提取</el-button>
            <el-button @click="run(['understand','implement','code'])">代码</el-button>
            <el-button @click="run(['understand','implement','present'])">讲解/PPT</el-button>
          </el-space>
        </el-card>

        <el-card class="mt">
          <template #header>RAG 问答</template>
          <el-input v-model="question" type="textarea" :rows="2" placeholder="这篇工作的核心创新是什么？" />
          <el-button type="success" class="mt-sm" :loading="asking" @click="ask">提问</el-button>
          <div v-if="answer" class="answer markdown-body" v-html="md(answer)" />
        </el-card>

        <el-card v-if="artifacts.length" class="mt">
          <template #header>生成成果</template>
          <el-collapse>
            <el-collapse-item v-for="a in artifacts" :key="a.id" :title="a.title">
              <div class="markdown-body" v-html="md(a.content)" />
              <el-button v-if="a.artifact_type === 'presentation'" link type="primary" @click="dlPpt">
                下载 PPTX
              </el-button>
            </el-collapse-item>
          </el-collapse>
        </el-card>
      </el-col>

      <el-col :span="9">
        <el-card>
          <template #header>元信息</template>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="解析">{{ paper?.parse_status }}</el-descriptions-item>
            <el-descriptions-item label="来源">{{ paper?.source }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
        <el-card v-if="lastTaskId" class="mt">
          <el-button type="primary" link @click="$router.push(`/tasks/${lastTaskId}`)">
            查看任务 #{{ lastTaskId }} 轨迹
          </el-button>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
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

const md = (t) => marked.parse(t || '')

async function load() {
  loading.value = true
  try {
    const [p, a] = await Promise.all([
      api.get(`/papers/${paperId.value}`),
      api.get(`/artifacts/paper/${paperId.value}`),
    ])
    paper.value = p.data
    artifacts.value = a.data
  } finally {
    loading.value = false
  }
}

async function run(goals) {
  if (running.value) return
  running.value = true
  try {
    const { data } = await api.post('/agents/pipeline', { paper_id: paperId.value, goals })
    lastTaskId.value = data.task_id
    ElMessage.success(data.message)
    setTimeout(load, 2000)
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
    answer.value = t.data.result?.answer || '处理中…'
    load()
  } finally {
    asking.value = false
  }
}

function dlPpt() {
  window.open(`${api.defaults.baseURL}/artifacts/download/pptx/${paperId.value}`, '_blank')
}

onMounted(load)
</script>

<style scoped>
.mb { margin-bottom: 20px; }
.mt { margin-top: 16px; }
.mt-sm { margin-top: 10px; }
.detail-title { font-weight: 600; max-width: 600px; display: inline-block; }
.answer {
  margin-top: 14px;
  padding: 16px;
  background: #f8fafc;
  border-radius: 10px;
  border: 1px solid var(--border);
}
</style>
