<template>
  <div>
    <h1 class="page-title">系统架构</h1>
    <p class="page-desc">大模型 + LangGraph 多智能体 · Vue 桌面壳 + FastAPI</p>

    <el-row :gutter="20" v-if="arch">
      <el-col :span="12">
        <el-card>
          <template #header>五层架构</template>
          <el-timeline>
            <el-timeline-item v-for="(l, i) in arch.layers" :key="i" :type="i === 2 ? 'primary' : ''">
              {{ l }}
            </el-timeline-item>
          </el-timeline>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card>
          <template #header>智能体</template>
          <el-table :data="arch.agents" size="small" stripe>
            <el-table-column prop="name" label="名称" width="200" />
            <el-table-column prop="role" label="职责" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import api from '../api/client'

const arch = ref(null)
onMounted(async () => {
  const { data } = await api.get('/architecture')
  arch.value = data
})
</script>
