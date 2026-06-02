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

    <div class="library-controls">
      <div class="search-group">
        <el-input
          v-model="searchInput"
          :prefix-icon="Search"
          clearable
          placeholder="搜索标题、作者、arXiv ID"
          class="paper-search"
          @keyup.enter="handleSearch"
        />
        <el-select v-model="categoryFilter" class="category-filter" placeholder="全部分类">
          <el-option label="全部分类" value="" />
          <el-option v-for="category in categories" :key="category" :label="category" :value="category" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="handleSearch">搜索</el-button>
        <el-button @click="resetSearch">重置</el-button>
      </div>
      <span class="result-count">
        共 {{ papers.length }} 篇，匹配 {{ filteredPapers.length }} 篇
      </span>
    </div>

    <el-table :data="pagedPapers" v-loading="loading" stripe class="paper-table">
      <el-table-column prop="id" label="ID" width="72" />
      <el-table-column prop="title" label="标题" min-width="280">
        <template #default="{ row }">
          <el-input
            v-model="row.title"
            size="small"
            class="title-editor"
            :title="row.title"
            @focus="rememberTitle(row)"
            @blur="updateTitle(row)"
            @keyup.enter="$event.target.blur()"
          />
        </template>
      </el-table-column>
      <el-table-column prop="category" label="分类" width="170">
        <template #default="{ row }">
          <el-select
            :model-value="row.category || '未分类'"
            filterable
            allow-create
            default-first-option
            size="small"
            @change="updateCategory(row, $event)"
          >
            <el-option v-for="category in categories" :key="category" :label="category" :value="category" />
          </el-select>
        </template>
      </el-table-column>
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
      <el-table-column label="上传时间" width="170">
        <template #default="{ row }">
          {{ formatTime(row.created_at) }}
        </template>
      </el-table-column>
      <el-table-column label="操作" width="220" fixed="right">
        <template #default="{ row }">
          <el-button type="primary" link @click="openSource(row)">查看原文</el-button>
          <el-button type="primary" link @click="$router.push(`/papers/${row.id}`)">处理</el-button>
          <el-button type="danger" link :icon="Delete" @click="deletePaper(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="filteredPapers.length" class="pagination-wrap">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        :page-sizes="[10, 20, 50]"
        :total="filteredPapers.length"
        layout="total, sizes, prev, pager, next, jumper"
      />
    </div>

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
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Link, Refresh, Search, Upload } from '@element-plus/icons-vue'
import api from '../api/client'

const router = useRouter()
const papers = ref([])
const loading = ref(false)
const arxivVisible = ref(false)
const arxivId = ref('')
const searchInput = ref('')
const searchKeyword = ref('')
const categoryFilter = ref('')
const currentPage = ref(1)
const pageSize = ref(10)
const titleSnapshots = new Map()

const categories = computed(() => {
  const values = papers.value.map((paper) => paper.category || '未分类')
  return Array.from(new Set(['未分类', ...values])).sort((a, b) => a.localeCompare(b, 'zh-CN'))
})

const filteredPapers = computed(() => {
  const keyword = searchKeyword.value.trim().toLowerCase()
  return papers.value.filter((paper) => {
    const category = paper.category || '未分类'
    if (categoryFilter.value && category !== categoryFilter.value) return false
    if (!keyword) return true
    return [paper.title, paper.authors, paper.arxiv_id, paper.source, paper.parse_status, category]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(keyword))
  })
})

const pagedPapers = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return filteredPapers.value.slice(start, start + pageSize.value)
})

watch([pageSize, categoryFilter], () => {
  currentPage.value = 1
})

function handleSearch() {
  searchKeyword.value = searchInput.value.trim()
  currentPage.value = 1
}

function resetSearch() {
  searchInput.value = ''
  searchKeyword.value = ''
  categoryFilter.value = ''
  currentPage.value = 1
}

function formatTime(value) {
  if (!value) return '-'
  return new Date(value).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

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
  arxivId.value = ''
  load()
}

async function updateCategory(row, category) {
  const nextCategory = String(category || '').trim() || '未分类'
  const previous = row.category || '未分类'
  if (nextCategory === previous) return
  row.category = nextCategory
  try {
    await api.patch(`/papers/${row.id}/category`, { category: nextCategory })
    ElMessage.success('分类已更新')
  } catch (e) {
    row.category = previous
    ElMessage.error(e?.message || '分类更新失败')
  }
}

function rememberTitle(row) {
  titleSnapshots.set(row.id, row.title || '')
}

async function updateTitle(row) {
  const previous = titleSnapshots.get(row.id) ?? row.title ?? ''
  const nextTitle = String(row.title || '').trim()
  titleSnapshots.delete(row.id)
  if (!nextTitle) {
    row.title = previous
    ElMessage.warning('标题不能为空')
    return
  }
  if (nextTitle === previous) {
    row.title = nextTitle
    return
  }

  row.title = nextTitle
  try {
    await api.patch(`/papers/${row.id}/title`, { title: nextTitle })
    ElMessage.success('标题已更新')
  } catch (e) {
    row.title = previous
    ElMessage.error(e?.message || '标题更新失败')
  }
}

function openSource(row) {
  if (row.source !== 'upload') {
    ElMessage.warning('当前仅支持查看上传 PDF 的源文件')
    return
  }
  router.push(`/papers/${row.id}/source`)
}

async function deletePaper(row) {
  try {
    await ElMessageBox.confirm(
      `确认删除《${row.title}》吗？相关任务、成果和本地文件也会一起删除。`,
      '删除文献',
      {
        confirmButtonText: '删除',
        cancelButtonText: '取消',
        type: 'warning',
        confirmButtonClass: 'el-button--danger',
      }
    )
  } catch {
    return
  }

  await api.delete(`/papers/${row.id}`)
  ElMessage.success('删除成功')
  await load()

  const maxPage = Math.max(1, Math.ceil(filteredPapers.value.length / pageSize.value))
  if (currentPage.value > maxPage) currentPage.value = maxPage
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
.library-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
}
.search-group {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.paper-search {
  width: 320px;
}
.category-filter {
  width: 150px;
}
.title-editor {
  max-width: 100%;
}
.title-editor :deep(.el-input__inner) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.result-count {
  color: var(--muted);
  font-size: 13px;
  white-space: nowrap;
}
.pagination-wrap {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
