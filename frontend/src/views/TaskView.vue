<template>
  <div v-loading="loading">
    <el-page-header @back="$router.push('/tasks')" class="mb">
      <template #content>任务 #{{ task?.id }} · {{ task?.task_type }}</template>
    </el-page-header>

    <el-card v-if="task">
      <div class="status-row">
        <el-tag :type="statusType" size="large">{{ task.status }}</el-tag>
      </div>

      <el-timeline v-if="task.traces?.length" class="timeline">
        <el-timeline-item
          v-for="t in task.traces"
          :key="t.id"
          :timestamp="fmt(t.created_at)"
          placement="top"
          type="primary"
        >
          <el-card shadow="never" class="trace-card">
            <div class="trace-agent">{{ t.agent_name }}</div>
            <div class="trace-action">{{ t.action }}</div>
            <p v-if="t.thought" class="muted">思考: {{ t.thought }}</p>
            <p v-if="t.output_summary" class="out">{{ t.output_summary }}</p>
          </el-card>
        </el-timeline-item>
      </el-timeline>
      <el-empty v-else description="轨迹生成中，请刷新" />

      <template v-if="task.result">
        <el-divider>结果</el-divider>
        <div v-if="task.result.answer" class="markdown-body" v-html="md(task.result.answer)" />
        <div v-else-if="task.result.digest" class="markdown-body" v-html="md(task.result.digest)" />
        <el-collapse v-else>
          <el-collapse-item title="JSON">
            <pre>{{ JSON.stringify(task.result, null, 2) }}</pre>
          </el-collapse-item>
        </el-collapse>
      </template>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { marked } from 'marked'
import api from '../api/client'

const route = useRoute()
const task = ref(null)
const loading = ref(false)
let timer = null

const statusType = computed(() => {
  const s = task.value?.status
  if (s === 'completed') return 'success'
  if (s === 'failed') return 'danger'
  return 'warning'
})

const md = (t) => marked.parse(t || '')
const fmt = (t) => new Date(t).toLocaleString('zh-CN')

async function load() {
  loading.value = true
  try {
    const { data } = await api.get(`/agents/tasks/${route.params.id}`)
    task.value = data
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  load()
  timer = setInterval(load, 4000)
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.mb { margin-bottom: 16px; }
.status-row { margin-bottom: 20px; }
.timeline { margin-top: 8px; }
.trace-card { background: #f8fafc; }
.trace-agent { font-weight: 700; color: var(--primary); }
.trace-action { font-size: 13px; color: var(--muted); margin: 4px 0; }
.muted { font-size: 12px; color: var(--muted); }
.out { font-size: 13px; margin: 8px 0 0; }
</style>
