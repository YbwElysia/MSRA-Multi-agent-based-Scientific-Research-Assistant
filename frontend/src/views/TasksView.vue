<template>
  <div>
    <h1 class="page-title">任务列表</h1>
    <p class="page-desc">查看智能体任务 ID，进入详情页看完整轨迹</p>
    <el-card>
      <el-input v-model="taskId" placeholder="输入任务 ID" style="max-width: 240px; margin-right: 12px" />
      <el-button type="primary" @click="go">查看轨迹</el-button>
    </el-card>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'

const router = useRouter()
const taskId = ref('')

function go() {
  if (taskId.value) router.push(`/tasks/${taskId.value}`)
}
</script>
