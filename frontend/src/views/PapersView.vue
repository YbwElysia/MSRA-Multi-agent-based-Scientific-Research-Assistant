<template>
  <div>
    <div class="toolbar">
      <div>
        <h1 class="page-title">文献库</h1>
        <p class="page-desc">上传 PDF 或从 arXiv 导入，自动解析并建立索引</p>
      </div>
      <el-space>
        <el-upload :show-file-list="false" :http-request="upload">
          <el-button type="primary" :icon="Upload">上传 PDF</el-button>
        </el-upload>
        <el-button :icon="Link" @click="arxivVisible = true">arXiv 导入</el-button>
        <el-button :icon="Refresh" circle @click="load" />
      </el-space>
    </div>

    <el-table :data="papers" v-loading="loading" stripe class="paper-table">
      <el-table-column prop="id" label="ID" width="72" />
      <el-table-column prop="title" label="标题" show-overflow-tooltip min-width="280" />
      <el-table-column prop="source" label="来源" width="90">
        <template #default="{ row }">
          <el-tag size="small" effect="plain">{{ row.source }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="parse_status" label="解析" width="110">
        <template #default="{ row }">
          <el-tag :type="row.parse_status === 'completed' ? 'success' : 'info'" size="small">
            {{ row.parse_status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="100" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link @click="$router.push(`/papers/${row.id}`)">分析</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-dialog v-model="arxivVisible" title="从 arXiv 导入" width="420px">
      <el-input v-model="arxivId" placeholder="例如 2301.00001" />
      <template #footer>
        <el-button @click="arxivVisible = false">取消</el-button>
        <el-button type="primary" @click="importArxiv">导入</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Link, Refresh, Upload } from '@element-plus/icons-vue'
import api from '../api/client'

const papers = ref([])
const loading = ref(false)
const arxivVisible = ref(false)
const arxivId = ref('')

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/papers')
    papers.value = data
  } finally {
    loading.value = false
  }
}

async function upload({ file }) {
  const fd = new FormData()
  fd.append('file', file)
  await api.post('/papers/upload', fd)
  ElMessage.success('上传成功，正在解析')
  load()
}

async function importArxiv() {
  await api.post('/papers/from-arxiv', null, { params: { arxiv_id: arxivId.value } })
  ElMessage.success('导入成功')
  arxivVisible.value = false
  load()
}

onMounted(load)
</script>

<style scoped>
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 20px;
}
.paper-table {
  border-radius: var(--radius);
}
</style>
