<template>
  <div class="source-page">
    <el-page-header @back="$router.push('/papers')" class="mb">
      <template #content>
        <span class="detail-title">查看原文</span>
      </template>
    </el-page-header>

    <el-card class="source-card" shadow="never">
      <template #header>
        <div class="source-header">
          <span>{{ paper?.title || '原文 PDF' }}</span>
          <el-tag v-if="paper?.source" size="small" effect="plain">{{ paper.source }}</el-tag>
        </div>
      </template>

      <el-alert
        v-if="error"
        type="warning"
        show-icon
        :closable="false"
        :title="error"
      />
      <iframe v-else class="pdf-frame" :src="sourceUrl" title="论文原文 PDF" />
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import api from '../api/client'

const route = useRoute()
const paper = ref(null)
const error = ref('')

const paperId = computed(() => Number(route.params.id))
const sourceUrl = computed(() => `${api.defaults.baseURL}/papers/${paperId.value}/source`)

async function load() {
  try {
    const { data } = await api.get(`/papers/${paperId.value}`)
    paper.value = data
    if (data.source !== 'upload') {
      error.value = '当前仅支持查看上传 PDF 的原文'
    }
  } catch {
    error.value = '原文加载失败'
  }
}

onMounted(load)
</script>

<style scoped>
.source-page {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.mb {
  margin-bottom: 16px;
}
.detail-title {
  font-weight: 600;
}
.source-card {
  flex: 1;
  min-height: 0;
}
.source-card :deep(.el-card__body) {
  height: calc(100vh - 190px);
  padding: 0;
}
.source-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.pdf-frame {
  width: 100%;
  height: 100%;
  border: 0;
  background: #f8fafc;
}
</style>
