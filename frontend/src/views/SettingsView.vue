<template>
  <div class="settings-page">
    <h1 class="page-title">系统设置</h1>
    <p class="page-desc">
      在此填写大模型 API。TrackerAgent、AnalystAgent 等智能体均通过此处调用 LLM。
    </p>

    <el-card style="max-width: 640px">
      <el-form label-width="110px" @submit.prevent="save">
        <el-form-item label="接口类型">
          <el-radio-group v-model="provider" @change="applyPreset">
            <el-radio value="deepseek">DeepSeek</el-radio>
            <el-radio value="openai">OpenAI 兼容</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="API Key" required>
          <el-input v-model="form.api_key" type="password" show-password placeholder="在 platform.deepseek.com 申请" />
        </el-form-item>
        <el-form-item label="Base URL">
          <el-input v-model="form.base_url" />
          <p class="field-hint" v-if="provider === 'deepseek'">
            官方为 <code>https://api.deepseek.com</code>（不要加 <code>/v1</code>），见
            <a href="https://api-docs.deepseek.com/zh-cn/" target="_blank">DeepSeek 文档</a>
          </p>
        </el-form-item>
        <el-form-item label="模型">
          <el-select v-if="provider === 'deepseek'" v-model="form.model" style="width:100%">
            <el-option label="deepseek-v4-flash（推荐，快）" value="deepseek-v4-flash" />
            <el-option label="deepseek-v4-pro（更强）" value="deepseek-v4-pro" />
            <el-option label="deepseek-chat（旧名，兼容）" value="deepseek-chat" />
            <el-option label="deepseek-reasoner（旧名，思考）" value="deepseek-reasoner" />
          </el-select>
          <el-input v-else v-model="form.model" placeholder="gpt-4o-mini" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="save">保存配置</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="form.api_key_set && !form.api_key" type="info" show-icon :closable="false">
        已保存过 Key，留空则不修改；要更换请输入新 Key
      </el-alert>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import api from '../api/client'

const saving = ref(false)
const provider = ref('deepseek')
const form = reactive({
  api_key: '',
  api_key_set: false,
  base_url: 'https://api.deepseek.com',
  model: 'deepseek-v4-flash',
})

function applyPreset() {
  if (provider.value === 'deepseek') {
    form.base_url = 'https://api.deepseek.com'
    if (!form.model.startsWith('deepseek')) form.model = 'deepseek-v4-flash'
  } else {
    form.base_url = 'https://api.openai.com/v1'
    if (form.model.startsWith('deepseek')) form.model = 'gpt-4o-mini'
  }
}

onMounted(async () => {
  const { data } = await api.get('/settings/llm')
  form.api_key_set = data.api_key_set
  form.base_url = data.base_url
  form.model = data.model
  provider.value = data.base_url?.includes('deepseek') ? 'deepseek' : 'openai'
})

async function save() {
  if (!form.api_key && !form.api_key_set) {
    ElMessage.warning('请填写 API Key')
    return
  }
  saving.value = true
  try {
    await api.post('/settings/llm', {
      api_key: form.api_key || 'KEEP',
      base_url: form.base_url,
      model: form.model,
    })
    ElMessage.success('保存成功，请重启应用或重新运行 TrackerAgent')
    form.api_key_set = true
    form.api_key = ''
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.field-hint {
  font-size: 12px;
  color: var(--muted);
  margin: 6px 0 0;
  line-height: 1.5;
}
.field-hint code {
  background: #f1f5f9;
  padding: 1px 4px;
  border-radius: 4px;
}
</style>
