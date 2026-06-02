<!-- ybw [2026-05-23]: 新建文件 — MainAgent 对话界面
  参考 Marvis 聊天 UI 风格：
  - 左侧对话历史列表
  - 右侧主聊天区（消息气泡 + 底部输入栏）
  - Agent 角色标签（MainAgent / ReaderAgent / BuilderAgent 等）
  - 新建对话按钮
-->
<template>
  <div class="chat-shell">
    <!-- ── 左侧历史面板 ── -->
    <aside class="history-panel">
      <div class="history-header">
        <span class="history-title">对话</span>
        <button class="new-btn" @click="newConversation" title="新建对话">
          <el-icon :size="14"><Plus /></el-icon>
        </button>
      </div>

      <div class="history-list">
        <div
          v-for="conv in conversations"
          :key="conv.id"
          class="history-item"
          :class="{ active: currentId === conv.id }"
          @click="openConversation(conv.id)"
        >
          <el-icon :size="13" class="hi-icon"><ChatDotRound /></el-icon>
          <span class="hi-title">{{ conv.title }}</span>
          <button class="hi-del" @click.stop="deleteConversation(conv.id)" title="删除">
            <el-icon :size="11"><Close /></el-icon>
          </button>
        </div>
        <div v-if="!conversations.length" class="history-empty">暂无对话</div>
      </div>
    </aside>

    <!-- ── 右侧聊天区 ── -->
    <div class="chat-main">
      <!-- 空态：未选择对话 -->
      <div v-if="!currentId" class="empty-state">
        <motion.div
          class="empty-inner"
          :initial="{ opacity: 0, y: 20 }"
          :animate="{ opacity: 1, y: 0 }"
          :transition="{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }"
        >
          <div class="empty-logo">
            <el-icon :size="32" color="#fff"><Cpu /></el-icon>
          </div>
          <h2 class="empty-title">科研文献智能</h2>
          <p class="empty-sub">你的 AI 科研助手，随时随地</p>
          <div class="empty-prompts">
            <button v-for="p in quickPrompts" :key="p" class="prompt-chip" @click="startWithPrompt(p)">
              {{ p }}
            </button>
          </div>
        </motion.div>
      </div>

      <!-- 消息列表 -->
      <div v-else class="messages-wrap" ref="messagesWrap">
        <div class="messages">
          <div
            v-for="msg in currentMessages"
            :key="msg.id"
            class="msg-row"
            :class="msg.role"
          >
            <!-- 助手消息 -->
            <template v-if="msg.role === 'assistant'">
              <div class="msg-avatar agent-avatar">
                <el-icon :size="14" color="#fff"><Cpu /></el-icon>
              </div>
              <div class="msg-content-wrap">
                <div class="msg-agent-badge" v-if="msg.agent_name">{{ agentLabel(msg.agent_name) }}</div>
                <!-- ybw [2026-05-27]: Handoff 交接语单独样式 -->
                <div
                  class="msg-bubble assistant-bubble"
                  :class="{ 'handoff-bubble': msg.meta?.type === 'handoff' }"
                  v-html="renderMd(msg.content)"
                />
                <div v-if="msg.meta?.download_url || msg.meta?.pptx_path" class="msg-actions">
                  <button class="open-file-btn" @click="openGeneratedPpt(msg)">
                    打开 PPTX
                  </button>
                </div>
                <span class="msg-time">{{ formatTime(msg.created_at) }}</span>
              </div>
            </template>

            <!-- 用户消息 -->
            <template v-else>
              <div class="msg-content-wrap user-wrap">
                <div class="msg-bubble user-bubble">{{ msg.content }}</div>
                <span class="msg-time">{{ formatTime(msg.created_at) }}</span>
              </div>
              <div class="msg-avatar user-avatar">
                <el-icon :size="14" color="#fff"><User /></el-icon>
              </div>
            </template>
          </div>

          <!-- 思考中 loading -->
          <div v-if="loading" class="msg-row assistant">
            <div class="msg-avatar agent-avatar">
              <el-icon :size="14" color="#fff"><Cpu /></el-icon>
            </div>
            <div class="msg-bubble assistant-bubble thinking">
              <span class="dot" />
              <span class="dot" />
              <span class="dot" />
            </div>
          </div>
        </div>
      </div>

      <!-- 输入栏 -->
      <div class="input-bar">
        <div class="input-wrap">
          <textarea
            ref="inputEl"
            v-model="inputText"
            class="input-area"
            :placeholder="currentId ? '输入消息，Enter 发送，Shift+Enter 换行…' : '请先点击左侧 + 新建对话'"
            :disabled="loading || !currentId"
            rows="1"
            @keydown.enter.exact.prevent="sendMessage"
            @input="autoResize"
          />
          <button class="send-btn" :disabled="!currentId || !inputText.trim() || loading" @click="sendMessage">
            <el-icon :size="16" color="#fff"><Promotion /></el-icon>
          </button>
        </div>
        <!-- ybw [2026-05-23]: 底部提示文案，引导用户感知无需手动新建对话 -->
        <p class="input-hint">
          <template v-if="currentId">
            <span v-if="activeAgent && activeAgent !== 'MainAgent'" class="active-agent-tag">
              当前：{{ agentLabel(activeAgent) }}
            </span>
            <span v-else>MainAgent 协调各专家</span>
            · 说「返回主助手」可交回 Main
          </template>
          <template v-else>点击左侧 + 或侧栏「新建对话」开始</template>
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
// ybw [2026-05-23]: ConversationView 脚本
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ChatDotRound, Close, Cpu, Plus, Promotion, User } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { marked } from 'marked'
import { motion } from 'motion-v'
import api from '../api/client'

const route = useRoute()
const router = useRouter()

const conversations = ref([])
const currentId = ref(null)
const currentMessages = ref([])
const inputText = ref('')
const loading = ref(false)
const creating = ref(false)
const activeAgent = ref('MainAgent')
const messagesWrap = ref(null)
const inputEl = ref(null)

// ybw [2026-05-23]: 快捷提示，引导用户快速上手
const quickPrompts = [
  '生成今日大模型前沿日报',
  '帮我分析一篇论文',
  '如何下载 arXiv 论文？',
  '生成论文代码框架',
]

function agentLabel(name) {
  const map = {
    MainAgent: '🤖 MainAgent',
    TrackerAgent: '📡 TrackerAgent',
    ReaderAgent: '📖 ReaderAgent',
    BuilderAgent: '🔨 BuilderAgent',
    LibrarianAgent: '📚 LibrarianAgent',
  }
  return map[name] || name
}

function renderMd(text) {
  if (!text) return ''
  try {
    return marked.parse(text)
  } catch {
    return text
  }
}

function formatTime(isoStr) {
  if (!isoStr) return ''
  const d = new Date(isoStr)
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

// 自动调整 textarea 高度
function autoResize() {
  if (!inputEl.value) return
  inputEl.value.style.height = 'auto'
  inputEl.value.style.height = Math.min(inputEl.value.scrollHeight, 160) + 'px'
}

async function loadConversations() {
  try {
    const res = await api.get('/conversations')
    conversations.value = res.data
  } catch {
    conversations.value = []
  }
}

async function loadMessages(id) {
  try {
    const res = await api.get(`/conversations/${id}`)
    currentMessages.value = res.data.messages || []
    activeAgent.value = res.data.active_agent || 'MainAgent'
    scrollToBottom()
  } catch {
    currentMessages.value = []
    activeAgent.value = 'MainAgent'
  }
}

// ybw [2026-05-27]: 仅用户点击「+」/侧栏「新建对话」/空态快捷问题 chip 时创建
async function newConversation() {
  if (creating.value) return
  creating.value = true
  try {
    const res = await api.post('/conversations', { title: '新对话' })
    conversations.value.unshift(res.data)
    await openConversation(res.data.id)
  } catch (e) {
    console.error('创建对话失败', e)
    ElMessage.error('创建对话失败')
  } finally {
    creating.value = false
  }
}

async function openConversation(id) {
  currentId.value = id
  await loadMessages(id)
  router.replace(`/conversations/${id}`)
}

async function deleteConversation(id) {
  try {
    await api.delete(`/conversations/${id}`)
    conversations.value = conversations.value.filter(c => c.id !== id)
    if (currentId.value === id) {
      currentId.value = null
      currentMessages.value = []
      activeAgent.value = 'MainAgent'
      router.replace('/conversations')
    }
  } catch (e) {
    console.error('删除对话失败', e)
  }
}

async function startWithPrompt(prompt) {
  await newConversation()
  inputText.value = prompt
  await sendMessage()
}

async function sendMessage() {
  const text = inputText.value.trim()
  if (!text || loading.value) return
  if (!currentId.value) {
    ElMessage.info('请先点击左侧 + 或侧栏「新建对话」')
    return
  }

  inputText.value = ''
  if (inputEl.value) inputEl.value.style.height = 'auto'

  // 乐观更新：立即显示用户消息
  currentMessages.value.push({
    id: Date.now(),
    role: 'user',
    content: text,
    created_at: new Date().toISOString(),
  })
  loading.value = true
  scrollToBottom()

  try {
    const res = await api.post(`/conversations/${currentId.value}/chat`, {
      message: text,
    })
    const reply = res.data

    // ybw [2026-05-27]: Handoff 时先展示 MainAgent 交接语，再展示专家回复
    if (reply.handoff_notice) {
      currentMessages.value.push({
        id: reply.handoff_notice_id || Date.now() + 0.5,
        role: 'assistant',
        content: reply.handoff_notice,
        agent_name: 'MainAgent',
        meta: { type: 'handoff' },
        created_at: new Date().toISOString(),
      })
    }

    currentMessages.value.push({
      id: reply.message_id,
      role: 'assistant',
      content: reply.reply,
      agent_name: reply.agent_name,
      meta: reply.meta,
      created_at: new Date().toISOString(),
    })

    if (reply.active_agent) {
      activeAgent.value = reply.active_agent
    }

    await loadConversations()
  } catch (e) {
    currentMessages.value.push({
      id: Date.now() + 1,
      role: 'assistant',
      content: `⚠️ 请求失败：${e.message}\n\n请检查大模型 API 配置。`,
      agent_name: 'MainAgent',
      created_at: new Date().toISOString(),
    })
  } finally {
    loading.value = false
    scrollToBottom()
  }
}

function scrollToBottom() {
  nextTick(() => {
    if (messagesWrap.value) {
      messagesWrap.value.scrollTop = messagesWrap.value.scrollHeight
    }
  })
}

async function openGeneratedPpt(msg) {
  const meta = msg?.meta || {}
  if (meta.pptx_path && window.dianzianli?.openLocalFile) {
    const res = await window.dianzianli.openLocalFile(meta.pptx_path)
    if (res?.ok) return
  }
  if (meta.download_url) {
    const host = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8765'
    const url = `${host}${meta.download_url}`
    window.open(url, '_blank')
    return
  }
  ElMessage.warning('未找到可打开的 PPT 文件')
}

// 路由参数变化时加载对应对话
watch(() => route.params.id, async (id) => {
  if (id) {
    currentId.value = parseInt(id, 10)
    await loadMessages(currentId.value)
  } else {
    currentId.value = null
    currentMessages.value = []
    activeAgent.value = 'MainAgent'
  }
}, { immediate: true })

onMounted(async () => {
  await loadConversations()
  // 若 URL 中已有对话 ID
  if (route.params.id) {
    currentId.value = parseInt(route.params.id)
    await loadMessages(currentId.value)
  }
})
</script>

<style scoped>
/* ── 整体布局 ── */
/* ybw [2026-05-23]: height:100% 依赖父级 App.vue .main-full 提供确定高度；
   min-height:0 防止 flex 子项撑破容器 */
.chat-shell {
  display: flex;
  height: 100%;
  min-height: 0;
  background: var(--bg);
}

/* ── 左侧历史面板 ── */
.history-panel {
  width: 220px;
  flex-shrink: 0;
  border-right: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  background: var(--bg-secondary);
}
.history-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 14px 10px;
  flex-shrink: 0;
}
.history-title {
  font-size: 13px;
  font-weight: 700;
  color: #0f0f0f;
  letter-spacing: -0.01em;
}
.new-btn {
  width: 26px;
  height: 26px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: var(--text-secondary);
  transition: background 0.12s, color 0.12s;
}
.new-btn:hover { background: var(--bg); color: var(--text); }

.history-list {
  flex: 1;
  overflow-y: auto;
  padding: 4px 8px;
}
.history-item {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 8px 8px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.12s;
  position: relative;
}
.history-item:hover { background: rgba(0,0,0,0.05); }
.history-item.active { background: var(--surface); box-shadow: var(--shadow-nav); }
.hi-icon { color: var(--muted); flex-shrink: 0; }
.hi-title {
  flex: 1;
  font-size: 12.5px;
  color: #2a2a2a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.hi-del {
  display: none;
  padding: 2px;
  border: none;
  background: transparent;
  cursor: pointer;
  color: var(--muted);
  border-radius: 4px;
}
.hi-del:hover { color: #ef4444; background: rgba(239,68,68,0.08); }
.history-item:hover .hi-del { display: flex; }
.history-empty {
  padding: 20px 10px;
  text-align: center;
  font-size: 12px;
  color: var(--muted);
}

/* ── 右侧聊天区 ── */
.chat-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  position: relative;
}

/* 空态 */
.empty-state {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.empty-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  text-align: center;
  max-width: 380px;
}
.empty-logo {
  width: 60px;
  height: 60px;
  border-radius: 18px;
  background: #1a1a1a;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 4px;
}
.empty-title {
  font-size: 22px;
  font-weight: 700;
  color: #0f0f0f;
  margin: 0;
  letter-spacing: -0.03em;
}
.empty-sub {
  font-size: 14px;
  color: var(--muted);
  margin: 0;
}
.empty-prompts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 8px;
}
.prompt-chip {
  padding: 7px 14px;
  border: 1px solid var(--border);
  border-radius: 20px;
  background: var(--surface);
  font-size: 13px;
  color: #2a2a2a;
  cursor: pointer;
  transition: background 0.12s, border-color 0.12s;
}
.prompt-chip:hover { background: var(--bg-secondary); border-color: #ccc; }

/* 消息列表 */
.messages-wrap {
  flex: 1;
  overflow-y: auto;
  padding: 20px 0;
}
.messages {
  max-width: 720px;
  margin: 0 auto;
  padding: 0 24px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.msg-row {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.msg-row.user { flex-direction: row-reverse; }

.msg-avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 2px;
}
.agent-avatar { background: #1a1a1a; }
.user-avatar  { background: #4a6cf7; }

.msg-content-wrap {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: 80%;
}
.user-wrap { align-items: flex-end; }

.msg-agent-badge {
  font-size: 11px;
  font-weight: 600;
  color: var(--muted);
  padding-left: 2px;
}

.msg-bubble {
  padding: 12px 16px;
  border-radius: 16px;
  font-size: 14px;
  line-height: 1.65;
  word-break: break-word;
}
.assistant-bubble {
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border);
  border-top-left-radius: 4px;
}
/* ybw [2026-05-27]: Orchestrator 交接语气泡 */
.handoff-bubble {
  background: linear-gradient(135deg, #f0f4ff 0%, #f8f9fc 100%);
  border-color: #c7d2fe;
  font-size: 13.5px;
}
.user-bubble {
  background: #1a1a1a;
  color: #fff;
  border-top-right-radius: 4px;
}

/* Markdown 样式 */
.assistant-bubble :deep(h1),
.assistant-bubble :deep(h2),
.assistant-bubble :deep(h3) {
  margin: 12px 0 6px;
  font-weight: 600;
  color: #0f0f0f;
}
.assistant-bubble :deep(p) { margin: 6px 0; }
.assistant-bubble :deep(code) {
  background: var(--bg-secondary);
  padding: 2px 5px;
  border-radius: 4px;
  font-size: 13px;
  font-family: 'JetBrains Mono', 'Fira Code', monospace;
}
.assistant-bubble :deep(pre) {
  background: #f5f5f5;
  border-radius: 10px;
  padding: 12px 16px;
  overflow-x: auto;
  margin: 8px 0;
}
.assistant-bubble :deep(pre code) { background: transparent; padding: 0; }
.assistant-bubble :deep(ul), .assistant-bubble :deep(ol) {
  padding-left: 20px;
  margin: 6px 0;
}
.assistant-bubble :deep(li) { margin: 3px 0; }
.assistant-bubble :deep(blockquote) {
  border-left: 3px solid var(--border);
  padding-left: 12px;
  color: var(--text-secondary);
  margin: 8px 0;
}

/* 思考中动画 */
.thinking {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 14px 20px;
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #ccc;
  animation: thinking-pulse 1.2s ease-in-out infinite;
}
.dot:nth-child(2) { animation-delay: 0.2s; }
.dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes thinking-pulse {
  0%, 80%, 100% { transform: scale(0.8); opacity: 0.4; }
  40% { transform: scale(1.1); opacity: 1; }
}

.msg-time {
  font-size: 11px;
  color: var(--muted);
  padding: 0 2px;
}
.msg-actions {
  margin: 8px 2px 4px;
}
.open-file-btn {
  border: 1px solid #c7d2fe;
  background: #eef2ff;
  color: #3730a3;
  border-radius: 10px;
  font-size: 12px;
  padding: 5px 10px;
  cursor: pointer;
}
.open-file-btn:hover {
  background: #e0e7ff;
}

/* ── 底部输入栏 ── */
.input-bar {
  border-top: 1px solid var(--border);
  padding: 14px 24px 16px;
  background: var(--bg);
  flex-shrink: 0;
}
.input-wrap {
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  align-items: flex-end;
  gap: 10px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 10px 10px 10px 16px;
  box-shadow: var(--shadow-input);
  transition: box-shadow 0.15s;
}
.input-wrap:focus-within {
  box-shadow: 0 0 0 2px rgba(26,26,26,0.12), var(--shadow-input);
}
.input-area {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: 14px;
  color: var(--text);
  resize: none;
  line-height: 1.6;
  max-height: 160px;
  min-height: 24px;
  font-family: inherit;
}
.input-area::placeholder { color: var(--muted); }
.input-area:disabled { cursor: not-allowed; opacity: 0.5; }

.send-btn {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: #1a1a1a;
  border: none;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  transition: background 0.12s, transform 0.1s;
}
.send-btn:hover:not(:disabled) { background: #333; transform: scale(1.05); }
.send-btn:disabled { background: #ccc; cursor: not-allowed; transform: none; }

.input-hint {
  max-width: 720px;
  margin: 6px auto 0;
  font-size: 11px;
  color: var(--muted);
  text-align: center;
}
.active-agent-tag {
  color: #4f46e5;
  font-weight: 600;
}
</style>
