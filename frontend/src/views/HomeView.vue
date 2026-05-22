<template>
  <div>
    <h1 class="page-title gradient-text">科研工作台</h1>
    <p class="page-desc">感知 → 分析 → 生成 → 反馈 · LangGraph 多智能体驱动</p>

    <el-row :gutter="16" class="stats">
      <el-col :span="6" v-for="s in stats" :key="s.label">
        <el-card shadow="never" class="stat-card">
          <div class="stat-icon" :style="{ background: s.bg }">
            <el-icon :size="22"><component :is="s.icon" /></el-icon>
          </div>
          <div class="stat-label">{{ s.label }}</div>
          <div class="stat-val">{{ s.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-top: 8px">
      <el-col :span="8" v-for="m in modules" :key="m.title">
        <el-card class="mod-card" shadow="hover" @click="$router.push(m.path)">
          <div class="mod-head">
            <el-icon :size="28" :color="m.color"><component :is="m.icon" /></el-icon>
            <el-tag size="small" effect="plain">{{ m.agent }}</el-tag>
          </div>
          <h3>{{ m.title }}</h3>
          <p>{{ m.desc }}</p>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top: 20px">
      <template #header><span>科研闭环</span></template>
      <el-steps :active="5" align-center finish-status="success">
        <el-step title="发现" description="TrackerAgent" />
        <el-step title="理解" description="Analyst + RAG" />
        <el-step title="提炼" description="Extractor" />
        <el-step title="实现" description="CodeGen" />
        <el-step title="表达" description="Presenter" />
      </el-steps>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api/client'

const paperCount = ref(0)

const stats = ref([
  { label: '文献数量', value: '-', icon: 'Document', bg: 'linear-gradient(135deg,#4f46e5,#818cf8)' },
  { label: '智能体', value: '7', icon: 'Cpu', bg: 'linear-gradient(135deg,#06b6d4,#22d3ee)' },
  { label: '编排引擎', value: 'LangGraph', icon: 'Connection', bg: 'linear-gradient(135deg,#8b5cf6,#a78bfa)' },
  { label: '向量检索', value: 'Local RAG', icon: 'Search', bg: 'linear-gradient(135deg,#f59e0b,#fbbf24)' },
])

const modules = [
  { title: '前沿跟踪', agent: 'TrackerAgent', icon: 'TrendCharts', color: '#4f46e5', path: '/tracker', desc: 'arXiv 订阅、日报周报' },
  { title: '文献理解', agent: 'Analyst + RAG', icon: 'Reading', color: '#06b6d4', path: '/papers', desc: 'PDF 解析、科研问答' },
  { title: '实现提取', agent: 'Extractor', icon: 'List', color: '#8b5cf6', path: '/papers', desc: '复现要点、实现卡片' },
  { title: '代码生成', agent: 'CodeGen', icon: 'Monitor', color: '#10b981', path: '/papers', desc: '项目骨架、伪代码' },
  { title: '讲解生成', agent: 'Presenter', icon: 'VideoCamera', color: '#f59e0b', path: '/papers', desc: 'PPT、演讲稿、脚本' },
  // Task trace feature hidden from the frontend.
  // { title: '任务轨迹', agent: 'Trace', icon: 'List', color: '#64748b', path: '/tasks', desc: '智能体执行可观测' },
]

onMounted(async () => {
  try {
    const { data } = await api.get('/papers')
    paperCount.value = data.length
    stats.value[0].value = String(data.length)
  } catch {
    stats.value[0].value = '0'
  }
})
</script>

<style scoped>
.stat-card :deep(.el-card__body) {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.stat-icon {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
}
.stat-label {
  font-size: 13px;
  color: var(--muted);
}
.stat-val {
  font-size: 20px;
  font-weight: 700;
}
.mod-card {
  cursor: pointer;
  margin-bottom: 16px;
  transition: transform 0.2s;
}
.mod-card:hover {
  transform: translateY(-2px);
}
.mod-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.mod-card h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.mod-card p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.5;
}
</style>
