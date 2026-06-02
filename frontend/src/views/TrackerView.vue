<template>
  <div class="tracker-page">
    <header class="workspace-head">
      <div>
        <div class="eyebrow">前沿跟踪 / {{ displayPageTitle }}</div>
        <h1>{{ displayPageTitle }}</h1>
        <p>{{ displayPageDesc }}</p>
      </div>
      <div v-if="mode" class="runbar">
        <el-select v-model="selectedSub" placeholder="选择订阅" size="small" :disabled="!subs.length">
          <el-option v-for="s in subs" :key="s.id" :label="s.name" :value="s.id" />
        </el-select>
        <el-button size="small" type="primary" :loading="isRunning(mode)" :disabled="!selectedSub" @click="run(mode)">
          {{ runButtonLabel }}
        </el-button>
        <el-button
          v-if="activeRun?.id"
          size="small"
          :loading="isRunning(mode)"
          :disabled="!selectedSub || isRunning(mode)"
          @click="refreshCurrentRun"
        >
          重新采集
        </el-button>
      </div>
    </header>

    <el-alert v-if="!llmConfigured && mode !== 'fetch_only'" type="info" show-icon :closable="false" class="cfg-alert">
      <template #title>
        报告生成需要大模型 API Key。请先前往
        <a @click="$router.push('/settings')" style="cursor:pointer;color:#4a6cf7">设置</a>
        配置。
      </template>
    </el-alert>
    <el-alert v-if="lastError" type="error" show-icon :title="lastError" :closable="true" @close="lastError=''" class="cfg-alert" />

    <section v-if="section === 'subscriptions'" class="subscriptions-workspace">
      <div class="sub-editor">
        <div class="section-head">
          <h2>新增订阅</h2>
          <p>选择 arXiv 大领域并填写研究方向，后端会生成实际检索关键词。</p>
        </div>
        <el-form label-position="top" class="sub-form">
          <el-form-item label="名称">
            <el-input v-model="form.name" placeholder="大模型 Agent" size="small" />
          </el-form-item>
          <el-form-item label="arXiv 大领域">
            <el-select v-model="form.arxiv_category" placeholder="请选择大领域" size="small" filterable>
              <el-option v-for="item in arxivCategoryOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="研究方向 / 关键词">
            <el-input
              v-model="form.user_query"
              type="textarea"
              :rows="3"
              placeholder="例如：面向代码生成的多智能体协作、RAG 评测、LLM agent planning"
            />
          </el-form-item>
          <div class="tracking-settings">
            <div class="settings-title">跟踪参数</div>
            <div class="settings-grid">
              <el-form-item label="日报采集">
                <el-input-number v-model="form.daily_fetch_limit" :min="1" :max="100" size="small" />
              </el-form-item>
              <el-form-item label="日报简报">
                <el-input-number v-model="form.daily_brief_limit" :min="0" :max="form.daily_fetch_limit" size="small" />
              </el-form-item>
              <el-form-item label="周报采集">
                <el-input-number v-model="form.weekly_fetch_limit" :min="1" :max="200" size="small" />
              </el-form-item>
              <el-form-item label="周报简报">
                <el-input-number v-model="form.weekly_brief_limit" :min="0" :max="form.weekly_fetch_limit" size="small" />
              </el-form-item>
            </div>
          </div>
          <el-button size="small" type="primary" :disabled="!form.name || !form.arxiv_category || !form.user_query" @click="createSub">
            保存订阅
          </el-button>
        </el-form>
      </div>

      <div class="sub-directory">
        <div class="section-head">
          <h2>订阅列表</h2>
          <p>按名称、研究方向或 arXiv 大领域查询订阅，并管理跟踪参数。</p>
        </div>
        <div class="sub-toolbar">
          <el-input
            v-model="subQuery"
            placeholder="搜索名称、研究方向、arXiv 大领域"
            clearable
            size="small"
            @keyup.enter="searchSubscriptions"
            @clear="searchSubscriptions"
          />
          <el-button size="small" @click="searchSubscriptions">查询</el-button>
        </div>
        <div v-if="!subTotal" class="sub-empty">
          <strong>暂无订阅</strong>
          <span>先在左侧新增一个订阅，日报、周报和自动化计划都会围绕订阅运行。</span>
        </div>
        <el-table
          v-else
          :data="subPageItems"
          size="small"
          class="sub-table"
          @row-click="row => selectedSub = row.id"
        >
          <el-table-column prop="name" label="名称" min-width="120" />
          <el-table-column label="研究方向" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ row.user_query || row.keywords }}</template>
          </el-table-column>
          <el-table-column label="arXiv" width="120">
            <template #default="{ row }">{{ categoryLabel(row.arxiv_category, row.arxiv_category_label) }}</template>
          </el-table-column>
          <el-table-column label="日报" width="84">
            <template #default="{ row }">{{ subLimit(row, 'daily_fetch_limit') }}/{{ subLimit(row, 'daily_brief_limit') }}</template>
          </el-table-column>
          <el-table-column label="周报" width="84">
            <template #default="{ row }">{{ subLimit(row, 'weekly_fetch_limit') }}/{{ subLimit(row, 'weekly_brief_limit') }}</template>
          </el-table-column>
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button size="small" link type="primary" @click.stop="openEditSub(row)">编辑</el-button>
              <el-button size="small" link type="danger" @click.stop="deleteSub(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          v-model:current-page="subPage"
          v-model:page-size="subPageSize"
          small
          layout="prev, pager, next, total"
          :total="subTotal"
          :page-sizes="[10, 20, 50]"
          @current-change="loadSubscriptionsPage"
          @size-change="handleSubPageSizeChange"
        />
      </div>

      <div class="automation-panel">
        <div class="section-head">
          <h2>自动化计划</h2>
          <p>最多选择 5 个订阅，到点自动生成日报或周报。调度器会按下一次执行时间休眠，最长每 2 小时检查一次。</p>
        </div>
        <div class="automation-grid">
          <div v-for="item in automations" :key="item.mode" class="automation-card">
            <div class="automation-card-head">
              <div>
                <strong>{{ modeLabel(item.mode) }}</strong>
                <small>{{ item.next_run_at ? `下次：${formatTime(item.next_run_at)}` : '未启用' }}</small>
              </div>
              <el-switch v-model="item.is_enabled" size="small" />
            </div>
            <div class="automation-selected">
              <span>{{ automationSelectionText(item) }}</span>
              <el-button size="small" @click="openAutomationPicker(item)">选择订阅</el-button>
            </div>
            <div class="automation-controls">
              <el-time-picker
                v-model="item.run_time"
                format="HH:mm"
                value-format="HH:mm"
                size="small"
                placeholder="执行时间"
              />
              <el-select v-if="item.mode === 'weekly'" v-model="item.weekday" size="small" placeholder="周几">
                <el-option v-for="d in weekdays" :key="d.value" :label="d.label" :value="d.value" />
              </el-select>
            </div>
            <div class="automation-footer">
              <span>{{ item.last_run_at ? `上次：${formatTime(item.last_run_at)}` : '暂无执行记录' }}</span>
              <el-button size="small" type="primary" :loading="automationSaving === item.mode" @click="saveAutomation(item)">
                保存计划
              </el-button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section v-else-if="section === 'records'" class="records-workspace">
      <div class="records-toolbar">
        <el-input
          v-model="recordFilters.keyword"
          placeholder="搜索订阅、关键词或任务"
          clearable
          size="small"
          @keyup.enter="searchRecords"
          @clear="searchRecords"
        />
        <el-select v-model="recordFilters.mode" placeholder="类型" clearable size="small">
          <el-option label="日报" value="daily" />
          <el-option label="周报" value="weekly" />
          <el-option label="趋势分析" value="trends" />
          <el-option label="仅采集" value="fetch_only" />
        </el-select>
        <el-select v-model="recordFilters.status" placeholder="状态" clearable size="small">
          <el-option label="排队中" value="pending" />
          <el-option label="运行中" value="running" />
          <el-option label="已完成" value="completed" />
          <el-option label="失败" value="failed" />
        </el-select>
        <el-select v-model="recordFilters.trigger_type" placeholder="来源" clearable size="small">
          <el-option label="手动提交" value="manual" />
          <el-option label="重新采集" value="manual_refresh" />
          <el-option label="自动计划" value="automation" />
        </el-select>
        <el-button size="small" type="primary" @click="searchRecords">查询</el-button>
      </div>

      <el-table v-loading="recordsLoading" :data="recordItems" size="small" class="records-table" empty-text="暂无生成记录">
        <el-table-column label="任务" min-width="180">
          <template #default="{ row }">
            <div class="record-title">
              <strong>{{ row.mode_label }}</strong>
              <span>{{ row.subscription_name || row.topic_key }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="recordStatusType(row.status)" size="small">{{ row.status_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="来源" width="100">
          <template #default="{ row }">{{ triggerLabel(row.trigger_type) }}</template>
        </el-table-column>
        <el-table-column label="提交时间" width="170">
          <template #default="{ row }">{{ formatTime(row.submitted_at) }}</template>
        </el-table-column>
        <el-table-column label="结果" min-width="230" show-overflow-tooltip>
          <template #default="{ row }">{{ recordResultText(row) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openRecordDetail(row)">详情</el-button>
            <el-button
              v-if="row.subscription_id"
              size="small"
              link
              type="warning"
              :disabled="['pending', 'running'].includes(row.status)"
              @click="refreshRun(row)"
            >
              重新采集
            </el-button>
            <el-button v-if="row.subscription_id" size="small" link @click="goRecord(row)">
              {{ row.digest_id ? '查看结果' : '查看任务' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="recordPage"
        v-model:page-size="recordPageSize"
        small
        layout="prev, pager, next, total"
        :total="recordTotal"
        :page-sizes="[10, 20, 50]"
        @current-change="loadRecords"
        @size-change="handleRecordPageSizeChange"
      />
    </section>

    <section v-else class="mode-workspace">
      <div class="context-strip">
        <div>
          <span>当前订阅</span>
          <strong>{{ selectedSubscription?.name || '未选择' }}</strong>
        </div>
        <div>
          <span>已采集论文</span>
          <strong>{{ displayPapers.length }}</strong>
        </div>
        <div>
          <span>{{ periodLabel }}</span>
          <strong>{{ currentPeriodKey || '待同步' }}</strong>
        </div>
        <div :class="['status-tile', statusTone]">
          <span>执行状态</span>
          <strong>{{ statusText }}</strong>
          <small v-if="statusError">{{ statusError }}</small>
        </div>
      </div>

      <div v-if="mode !== 'fetch_only'" class="history-strip">
        <button :class="{ active: !selectedHistory }" @click="selectedHistory = null">
          当前周期
        </button>
        <button
          v-for="item in historyChoices"
          :key="item.run.id"
          :class="{ active: selectedHistory?.run?.id === item.run.id }"
          @click="selectedHistory = item"
        >
          <span>{{ item.run.period_key }}</span>
          <em>{{ statusLabel(item.run.status) }}</em>
        </button>
      </div>

      <div v-if="mode !== 'fetch_only'" class="view-switch">
        <button :class="{ active: currentView === 'report' }" @click="setModeView(mode, 'report')">报告</button>
        <button :class="{ active: currentView === 'papers' }" @click="setModeView(mode, 'papers')">新论文</button>
      </div>

      <template v-if="mode === 'fetch_only'">
        <div class="fetch-summary">
          <div>
            <span>本次拉取</span>
            <strong>{{ fetchSummaryValue('fetched_count') }}</strong>
          </div>
          <div>
            <span>去重后</span>
            <strong>{{ fetchSummaryValue('deduped_count') }}</strong>
          </div>
          <div>
            <span>本次新增</span>
            <strong>{{ fetchSummaryValue('tracked_count') }}</strong>
          </div>
          <p>{{ fetchSummary.message || '点击开始采集后显示本次采集结果' }}</p>
        </div>
        <div class="paper-section-label">本次采集结果</div>
        <PaperShowcase
          :papers="displayPapers"
          :empty-text="fetchEmptyText"
          @copy="copyPaperLink"
          @expand="expandedPaper = $event"
        />
        <div class="paper-section-label">最近论文池</div>
        <PaperShowcase
          :papers="feed"
          empty-text="当前订阅还没有保存过论文"
          @copy="copyPaperLink"
          @expand="expandedPaper = $event"
        />
      </template>
      <template v-else>
        <DigestDocument v-if="currentView === 'report'" :digest="displayDigest" :empty-text="emptyReportText" />
        <PaperShowcase
          v-else
          :papers="displayPapers"
          empty-text="暂无采集论文"
          @copy="copyPaperLink"
          @expand="expandedPaper = $event"
        />
      </template>
    </section>

    <el-dialog v-model="editVisible" title="编辑订阅" width="520px">
      <el-form label-position="top" class="sub-form">
        <el-form-item label="名称">
          <el-input v-model="editForm.name" size="small" />
        </el-form-item>
        <el-form-item label="arXiv 大领域">
          <el-select v-model="editForm.arxiv_category" placeholder="请选择大领域" size="small" filterable>
            <el-option v-for="item in arxivCategoryOptions" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="研究方向 / 关键词">
          <el-input v-model="editForm.user_query" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="当前生成检索词">
          <el-input v-model="editForm.search_query" size="small" disabled />
        </el-form-item>
        <div class="tracking-settings">
          <div class="settings-title">跟踪参数</div>
          <div class="settings-grid">
            <el-form-item label="日报采集">
              <el-input-number v-model="editForm.daily_fetch_limit" :min="1" :max="100" size="small" />
            </el-form-item>
            <el-form-item label="日报简报">
              <el-input-number v-model="editForm.daily_brief_limit" :min="0" :max="editForm.daily_fetch_limit" size="small" />
            </el-form-item>
            <el-form-item label="周报采集">
              <el-input-number v-model="editForm.weekly_fetch_limit" :min="1" :max="200" size="small" />
            </el-form-item>
            <el-form-item label="周报简报">
              <el-input-number v-model="editForm.weekly_brief_limit" :min="0" :max="editForm.weekly_fetch_limit" size="small" />
            </el-form-item>
          </div>
        </div>
      </el-form>
      <template #footer>
        <el-button size="small" @click="editVisible = false">取消</el-button>
        <el-button size="small" type="primary" :disabled="!editForm.name || !editForm.arxiv_category || !editForm.user_query" @click="saveEditSub">
          保存修改
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="automationPickerVisible" title="选择自动化订阅" width="680px">
      <div class="picker-toolbar">
        <el-input
          v-model="automationPickerQuery"
          placeholder="搜索名称、研究方向、arXiv 大领域"
          clearable
          size="small"
          @keyup.enter="searchAutomationSubscriptions"
          @clear="searchAutomationSubscriptions"
        />
        <el-button size="small" @click="searchAutomationSubscriptions">查询</el-button>
        <span>已选择 {{ automationDraftIds.length }}/5</span>
      </div>
      <el-table :data="automationPickerItems" size="small" height="320" empty-text="暂无订阅">
        <el-table-column width="52">
          <template #default="{ row }">
            <el-checkbox
              :model-value="automationDraftIds.includes(row.id)"
              :disabled="!automationDraftIds.includes(row.id) && automationDraftIds.length >= 5"
              @change="toggleAutomationDraft(row.id)"
            />
          </template>
        </el-table-column>
        <el-table-column prop="name" label="名称" min-width="130" />
        <el-table-column label="研究方向" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.user_query || row.keywords }}</template>
        </el-table-column>
        <el-table-column label="arXiv" width="130">
          <template #default="{ row }">{{ categoryLabel(row.arxiv_category, row.arxiv_category_label) }}</template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="automationPickerPage"
        small
        layout="prev, pager, next, total"
        :page-size="automationPickerPageSize"
        :total="automationPickerTotal"
        @current-change="loadAutomationPickerPage"
      />
      <template #footer>
        <el-button size="small" @click="automationPickerVisible = false">取消</el-button>
        <el-button size="small" type="primary" @click="confirmAutomationPicker">保存选择</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="recordDetailVisible" title="生成记录详情" width="760px">
      <div v-if="recordDetail" class="record-detail">
        <div class="detail-grid">
          <div><span>任务类型</span><strong>{{ recordDetail.record?.mode_label }}</strong></div>
          <div><span>状态</span><strong>{{ recordDetail.record?.status_label }}</strong></div>
          <div><span>订阅</span><strong>{{ recordDetail.record?.subscription_name || '-' }}</strong></div>
          <div><span>来源</span><strong>{{ triggerLabel(recordDetail.record?.trigger_type) }}</strong></div>
          <div><span>提交时间</span><strong>{{ formatTime(recordDetail.record?.submitted_at) }}</strong></div>
          <div><span>开始时间</span><strong>{{ formatTime(recordDetail.record?.started_at) || '-' }}</strong></div>
          <div><span>结束时间</span><strong>{{ formatTime(recordDetail.record?.finished_at) || '-' }}</strong></div>
          <div><span>周期</span><strong>{{ recordDetail.record?.period_key || '-' }}</strong></div>
        </div>
        <div class="detail-summary">
          <h3>执行结果</h3>
          <p>{{ recordResultText(recordDetail.record || {}) }}</p>
        </div>
        <div v-if="recordDetail.record?.error_message" class="detail-error">
          <h3>失败原因</h3>
          <p>{{ recordDetail.record.error_message }}</p>
        </div>
        <div class="detail-summary">
          <h3>执行参数</h3>
          <pre>{{ JSON.stringify(recordDetail.record?.input_payload || {}, null, 2) }}</pre>
        </div>
      </div>
      <template #footer>
        <el-button size="small" @click="recordDetailVisible = false">关闭</el-button>
        <el-button
          v-if="recordDetail?.record?.subscription_id"
          size="small"
          type="warning"
          :disabled="['pending', 'running'].includes(recordDetail.record?.status)"
          @click="refreshRun(recordDetail.record)"
        >
          重新采集
        </el-button>
        <el-button v-if="recordDetail?.record?.subscription_id" size="small" type="primary" @click="goRecord(recordDetail.record)">
          查看对应页面
        </el-button>
      </template>
    </el-dialog>

    <teleport to="body">
      <transition name="modal-fade">
        <div v-if="expandedPaper" class="paper-overlay" @click.self="expandedPaper = null">
          <div class="paper-modal">
            <button class="modal-close" @click="expandedPaper = null">×</button>
            <div class="modal-cover" :style="{ '--accent': cardColors[0] }">
              <div class="modal-cover-glow" />
              <div class="modal-cover-content">
                <span v-for="t in (expandedPaper.topic_tags || expandedPaper.categories || []).slice(0, 4)" :key="t">{{ t }}</span>
              </div>
            </div>
            <div class="modal-body">
              <h2>{{ expandedPaper.title }}</h2>
              <p class="modal-authors">{{ expandedPaper.authors }}</p>
              <p v-if="expandedPaper.arxiv_id" class="modal-arxiv">arXiv: {{ expandedPaper.arxiv_id }}</p>
              <div class="modal-section-label">{{ expandedPaper.brief_markdown ? '简报' : '摘要' }}</div>
              <div v-if="expandedPaper.brief_markdown" class="markdown-body" v-html="md(expandedPaper.brief_markdown)" />
              <p v-else class="modal-abstract">{{ expandedPaper.abstract }}</p>
              <div class="modal-actions">
                <button class="modal-btn primary" :disabled="!paperLink(expandedPaper)" @click.stop="copyPaperLink(expandedPaper)">
                  <el-icon :size="13"><CopyDocument /></el-icon> Copy link
                </button>
              </div>
              </div>
            </div>
          </div>
      </transition>
    </teleport>
  </div>
</template>

<script setup>
import { computed, defineComponent, h, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CopyDocument } from '@element-plus/icons-vue'
import { marked } from 'marked'
import api from '../api/client'

const route = useRoute()
const router = useRouter()

const subs = ref([])
const subPageItems = ref([])
const subQuery = ref('')
const subPage = ref(1)
const subPageSize = ref(10)
const subTotal = ref(0)
const digests = ref([])
const feed = ref([])
const automations = ref([])
const automationSaving = ref('')
const automationPickerVisible = ref(false)
const automationPickerMode = ref('')
const automationDraftIds = ref([])
const automationPickerQuery = ref('')
const automationPickerPage = ref(1)
const automationPickerPageSize = ref(8)
const automationPickerTotal = ref(0)
const automationPickerItems = ref([])
const recordsLoading = ref(false)
const recordItems = ref([])
const recordPage = ref(1)
const recordPageSize = ref(20)
const recordTotal = ref(0)
const recordFilters = ref({ keyword: '', mode: '', status: '', trigger_type: '' })
const recordDetailVisible = ref(false)
const recordDetail = ref(null)
const defaultTrackingConfig = {
  daily_fetch_limit: 5,
  daily_brief_limit: 2,
  weekly_fetch_limit: 15,
  weekly_brief_limit: 4,
}
const arxivCategoryOptions = [
  { value: 'cs', label: '计算机科学 (Computer Science)' },
  { value: 'econ', label: '经济学 (Economics)' },
  { value: 'eess', label: '电气工程与系统科学 (Electrical Engineering and Systems Science)' },
  { value: 'math', label: '数学 (Mathematics)' },
  { value: 'physics', label: '物理 (Physics)' },
  { value: 'q-bio', label: '定量生物学 (Quantitative Biology)' },
  { value: 'q-fin', label: '定量金融 (Quantitative Finance)' },
  { value: 'stat', label: '统计学 (Statistics)' },
]
const emptySubForm = () => ({
  name: '',
  user_query: '',
  keywords: '',
  search_query: '',
  arxiv_category: '',
  arxiv_category_label: '',
  ...defaultTrackingConfig,
})
const form = ref(emptySubForm())
const editVisible = ref(false)
const editForm = ref({ id: null, is_active: true, ...emptySubForm() })
const selectedSub = ref(null)
const runningTasks = ref({})
const currentRunInfo = ref(null)
const historyItems = ref([])
const selectedHistory = ref(null)
let runContextRequestSeq = 0
const modeViews = ref({ daily: 'report', weekly: 'report', trends: 'report' })
const lastError = ref('')
const llmConfigured = ref(true)
const expandedPaper = ref(null)
const cardColors = ['#4a6cf7', '#06b6d4', '#22c55e', '#f97316', '#a855f7']
const weekdays = [
  { label: '周一', value: 1 },
  { label: '周二', value: 2 },
  { label: '周三', value: 3 },
  { label: '周四', value: 4 },
  { label: '周五', value: 5 },
  { label: '周六', value: 6 },
  { label: '周日', value: 7 },
]

const md = (t) => marked.parse(t || '')
const selectedSubscription = computed(() => subs.value.find(s => s.id === selectedSub.value))
const section = computed(() => normalizeSection(route.query.tab))
const mode = computed(() => {
  if (section.value === 'daily') return 'daily'
  if (section.value === 'weekly') return 'weekly'
  if (section.value === 'trends') return 'trends'
  if (section.value === 'fetch') return 'fetch_only'
  return null
})
const currentView = computed(() => (mode.value === 'fetch_only' ? 'papers' : modeViews.value[mode.value] || 'report'))
const pageTitle = computed(() => ({
  subscriptions: '订阅管理',
  daily: '日报',
  weekly: '周报',
  trends: '趋势分析',
  fetch: '仅采集',
}[section.value]))
const pageDesc = computed(() => ({
  subscriptions: '维护订阅名、arXiv 大领域、研究方向和生成检索策略。',
  daily: '同一订阅一天只生成一份日报，前 5 篇论文生成简报。',
  weekly: '围绕当前订阅汇总近期论文动态。',
  trends: '观察热点方向、主题分布和重点论文。',
  fetch: '只拉取 arXiv、去重并保存论文，不调用 LLM。',
}[section.value]))
const displayPageTitle = computed(() => section.value === 'records' ? '生成记录' : pageTitle.value)
const displayPageDesc = computed(() => (
  section.value === 'records'
    ? '查看什么时候提交了什么任务、执行状态、结果摘要和失败原因。'
    : pageDesc.value
))
const runLabel = computed(() => ({
  daily: '生成今日日报',
  weekly: '生成本周周报',
  trends: '生成趋势分析',
  fetch_only: '开始采集',
}[mode.value] || '运行'))
const runButtonLabel = computed(() => {
  const status = currentTaskState.value.status
  if (status === 'pending') return '排队中'
  if (status === 'running') return '运行中'
  if (status === 'failed') return '重新运行'
  return runLabel.value
})
const currentPeriodKey = computed(() => currentRunInfo.value?.period_key || '')
const periodLabel = computed(() => (mode.value === 'weekly' ? '当前周' : '今天'))
const displayDigest = computed(() => selectedHistory.value?.digest || currentRunInfo.value?.digest || null)
const displayPapers = computed(() => selectedHistory.value?.papers || currentRunInfo.value?.papers || feed.value)
const fetchSummary = computed(() => selectedHistory.value?.summary || currentRunInfo.value?.summary || {})
const fetchEmptyText = computed(() => fetchSummary.value.message || '本次没有新增论文')
const historyChoices = computed(() => {
  const currentId = currentRunInfo.value?.run?.id
  return historyItems.value.filter(item => item.run?.id && item.run.mode === mode.value && item.run.id !== currentId)
})
const activeTask = computed(() => selectedHistory.value?.task || currentRunInfo.value?.task || null)
const activeRun = computed(() => selectedHistory.value?.run || currentRunInfo.value?.run || null)
const currentTaskState = computed(() => taskStateFor(mode.value, selectedSub.value))
const visibleTaskState = computed(() => {
  if (selectedHistory.value) {
    const task = selectedHistory.value.task
    const run = selectedHistory.value.run
    return {
      status: task?.status || run?.status || 'not_created',
      taskId: task?.id || run?.task_id || null,
      error: task?.error_message || '',
      source: 'history',
    }
  }
  return currentTaskState.value
})
const statusText = computed(() => statusLabel(visibleTaskState.value.status))
const statusError = computed(() => visibleTaskState.value.error || '')
const statusTone = computed(() => {
  const status = visibleTaskState.value.status
  if (status === 'failed') return 'failed'
  if (status === 'running' || status === 'pending') return 'running'
  if (status === 'completed') return 'completed'
  return 'idle'
})
const emptyReportText = computed(() => {
  if (selectedHistory.value) return '这次历史记录没有生成报告'
  if (statusError.value) return statusError.value
  return `点击“${runLabel.value}”生成报告`
})

function normalizeSection(value) {
  const key = String(value || 'daily')
  if (key === 'subs') return 'subscriptions'
  if (key === 'briefs' || key === 'digests') return 'daily'
  if (key === 'fetch_only') return 'fetch'
  return ['subscriptions', 'daily', 'weekly', 'trends', 'fetch', 'records'].includes(key) ? key : 'daily'
}

function runKey(runMode, subId = selectedSub.value) {
  return `${subId}:${runMode}`
}

function isTerminalStatus(status) {
  return ['completed', 'failed'].includes(status)
}

function backendTaskStateFor(runMode, subId) {
  if (!runMode || !subId || runMode !== mode.value || subId !== selectedSub.value) {
    return null
  }
  const task = currentRunInfo.value?.task
  const run = currentRunInfo.value?.run
  if (!task && !run) return null
  return {
    status: task?.status || run?.status || 'not_created',
    taskId: task?.id || run?.task_id || null,
    error: task?.error_message || '',
    source: 'backend',
  }
}

function taskStateFor(runMode, subId = selectedSub.value) {
  const local = runningTasks.value[runKey(runMode, subId)] || null
  const backend = backendTaskStateFor(runMode, subId)
  if (local && !local.taskId && !isTerminalStatus(local.status)) {
    return { status: local.status, taskId: null, error: local.error || '', source: 'local' }
  }
  if (backend && backend.status !== 'not_created') {
    if (local?.taskId && backend.taskId && local.taskId !== backend.taskId && !isTerminalStatus(local.status)) {
      return { status: local.status, taskId: local.taskId, error: local.error || '', source: 'local' }
    }
    return backend
  }
  if (local) {
    return { status: local.status, taskId: local.taskId || null, error: local.error || '', source: 'local' }
  }
  return { status: 'not_created', taskId: null, error: '', source: 'empty' }
}

function isRunning(runMode, subId = selectedSub.value) {
  return ['pending', 'running'].includes(taskStateFor(runMode, subId).status)
}

function setRunningTask(subId, runMode, task) {
  runningTasks.value = { ...runningTasks.value, [runKey(runMode, subId)]: task }
}

function clearRunningTask(subId, runMode) {
  const next = { ...runningTasks.value }
  delete next[runKey(runMode, subId)]
  runningTasks.value = next
}

function modeLabel(runMode) {
  return {
    daily: '日报',
    weekly: '周报',
    trends: '趋势分析',
    fetch_only: '仅采集',
  }[runMode] || runMode
}

function statusLabel(status) {
  return {
    not_created: '未生成',
    pending: '排队中',
    running: '运行中',
    completed: '已完成',
    failed: '失败',
  }[status] || status || '未生成'
}

function triggerLabel(triggerType) {
  return {
    automation: '自动计划',
    manual_refresh: '重新采集',
    manual: '手动提交',
  }[triggerType] || '手动提交'
}

function fetchSummaryValue(key) {
  const value = fetchSummary.value?.[key]
  return value === undefined || value === null ? '-' : value
}

function subLimit(sub, key) {
  return sub?.[key] ?? defaultTrackingConfig[key]
}

function categoryLabel(value, fallback = '') {
  if (fallback) return fallback
  return arxivCategoryOptions.find(item => item.value === value)?.label || value || '-'
}

function normalizedSubPayload(source) {
  const userQuery = (source.user_query || source.keywords || '').trim()
  const payload = {
    name: (source.name || '').trim(),
    user_query: userQuery,
    keywords: userQuery,
    arxiv_category: source.arxiv_category,
    is_active: source.is_active ?? true,
    daily_fetch_limit: Number(source.daily_fetch_limit) || defaultTrackingConfig.daily_fetch_limit,
    daily_brief_limit: Number(source.daily_brief_limit) || 0,
    weekly_fetch_limit: Number(source.weekly_fetch_limit) || defaultTrackingConfig.weekly_fetch_limit,
    weekly_brief_limit: Number(source.weekly_brief_limit) || 0,
  }
  payload.daily_brief_limit = Math.min(payload.daily_brief_limit, payload.daily_fetch_limit)
  payload.weekly_brief_limit = Math.min(payload.weekly_brief_limit, payload.weekly_fetch_limit)
  return payload
}

function openEditSub(sub) {
  editForm.value = {
    id: sub.id,
    name: sub.name,
    user_query: sub.user_query || sub.keywords || '',
    keywords: sub.keywords || sub.user_query || '',
    search_query: sub.search_query || '',
    arxiv_category: sub.arxiv_category || '',
    arxiv_category_label: sub.arxiv_category_label || '',
    is_active: sub.is_active,
    daily_fetch_limit: subLimit(sub, 'daily_fetch_limit'),
    daily_brief_limit: subLimit(sub, 'daily_brief_limit'),
    weekly_fetch_limit: subLimit(sub, 'weekly_fetch_limit'),
    weekly_brief_limit: subLimit(sub, 'weekly_brief_limit'),
  }
  editVisible.value = true
}

function subscriptionName(id) {
  return subs.value.find(s => s.id === id)?.name || `订阅 ${id}`
}

function automationSelectionText(item) {
  const ids = item.subscription_ids || []
  if (!ids.length) return '未选择订阅'
  const names = ids.slice(0, 3).map(subscriptionName).join('、')
  return `已选择 ${ids.length}/5：${names}${ids.length > 3 ? ' 等' : ''}`
}

function openAutomationPicker(item) {
  automationPickerMode.value = item.mode
  automationDraftIds.value = [...(item.subscription_ids || [])]
  automationPickerQuery.value = ''
  automationPickerPage.value = 1
  automationPickerVisible.value = true
  loadAutomationPickerPage()
}

function toggleAutomationDraft(id) {
  if (automationDraftIds.value.includes(id)) {
    automationDraftIds.value = automationDraftIds.value.filter(x => x !== id)
    return
  }
  if (automationDraftIds.value.length >= 5) {
    ElMessage.warning('最多选择 5 个订阅')
    return
  }
  automationDraftIds.value = [...automationDraftIds.value, id]
}

function confirmAutomationPicker() {
  const item = automations.value.find(x => x.mode === automationPickerMode.value)
  if (item) item.subscription_ids = [...automationDraftIds.value]
  automationPickerVisible.value = false
}

function setModeView(runMode, view) {
  modeViews.value = { ...modeViews.value, [runMode]: view }
}

function digestTypeForMode(runMode) {
  return runMode === 'trends' ? 'trends' : runMode === 'weekly' ? 'weekly' : 'daily'
}

function latestDigest(runMode) {
  const digestType = digestTypeForMode(runMode)
  return digests.value.find(d => d.digest_type === digestType && (!selectedSub.value || d.subscription_id === selectedSub.value))
}

function paperPreview(paper) {
  return (paper.brief_markdown || paper.abstract || '').replace(/[#*`]/g, '')
}

function paperTags(paper) {
  return (paper.topic_tags || paper.categories || []).slice(0, 4)
}

function shortAuthors(authors) {
  if (!authors) return ''
  const list = authors.split(',').map(a => a.trim())
  if (list.length <= 2) return list.join(', ')
  return `${list[0]} 等`
}

function formatTime(value) {
  if (!value) return ''
  const raw = String(value)
  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw)
  const normalized = hasTimezone ? raw : `${raw.replace(' ', 'T')}Z`
  return new Date(normalized).toLocaleString()
}

function formatApiError(e) {
  const d = e.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map(x => x.msg || JSON.stringify(x)).join('; ')
  return e.message || '请求失败'
}

function recordStatusType(status) {
  return {
    pending: 'warning',
    running: 'primary',
    completed: 'success',
    failed: 'danger',
  }[status] || 'info'
}

function recordResultText(row) {
  if (!row) return '-'
  if (row.error_message) return row.error_message
  const summary = row.summary || {}
  const fetched = summary.fetched_count
  const deduped = summary.deduped_count
  const tracked = summary.tracked_count
  if ([fetched, deduped, tracked].some(v => v !== undefined && v !== null)) {
    const prefix = summary.partial ? '部分完成：' : ''
    const suffix = summary.partial_reason ? `；${summary.partial_reason}` : ''
    return `${prefix}拉取 ${fetched ?? '-'}，去重后 ${deduped ?? '-'}，新增 ${tracked ?? '-'}${suffix}`
  }
  if (row.status === 'pending') return '任务已提交，等待执行'
  if (row.status === 'running') return '任务正在执行'
  if (row.status === 'completed') return row.digest_id ? '报告已生成' : '任务已完成'
  return '-'
}

async function loadRecords() {
  recordsLoading.value = true
  try {
    const { data } = await api.get('/tracker/runs', {
      params: {
        page: recordPage.value,
        page_size: recordPageSize.value,
        keyword: recordFilters.value.keyword || undefined,
        mode: recordFilters.value.mode || undefined,
        status: recordFilters.value.status || undefined,
        trigger_type: recordFilters.value.trigger_type || undefined,
      },
    })
    recordItems.value = data.items
    recordTotal.value = data.total
  } catch (e) {
    lastError.value = `加载生成记录失败：${formatApiError(e)}`
  } finally {
    recordsLoading.value = false
  }
}

function searchRecords() {
  recordPage.value = 1
  loadRecords()
}

function handleRecordPageSizeChange(size) {
  recordPageSize.value = size
  recordPage.value = 1
  loadRecords()
}

async function openRecordDetail(row) {
  try {
    const { data } = await api.get(`/tracker/runs/${row.id}`)
    recordDetail.value = data
    recordDetailVisible.value = true
  } catch (e) {
    ElMessage.error(formatApiError(e))
  }
}

async function goRecord(row) {
  if (!row?.subscription_id) return
  selectedSub.value = row.subscription_id
  recordDetailVisible.value = false
  const tab = row.mode === 'fetch_only' ? 'fetch' : row.mode
  await router.push({ path: '/tracker', query: { tab } })
}

async function refreshRun(row) {
  const target = row?.run || row?.record || row
  const runId = target?.id
  const subId = target?.subscription_id || selectedSub.value
  const runMode = target?.mode || mode.value
  if (!runId || !subId || !runMode) {
    ElMessage.warning('没有可重新采集的记录')
    return
  }
  if (isRunning(runMode, subId)) return

  setRunningTask(subId, runMode, { taskId: null, status: 'pending' })
  lastError.value = ''
  try {
    const { data } = await api.post(`/tracker/runs/${runId}/refresh`, null, { timeout: 600000 })
    setRunningTask(subId, runMode, {
      taskId: data.task_id,
      status: data.data?.status || 'pending',
      reused: false,
    })
    recordDetailVisible.value = false
    if (section.value === 'records') await loadRecords()
    if (selectedSub.value === subId && mode.value === runMode) await loadRunContext({ preserve: true })
    ElMessage.info(`${modeLabel(runMode)}重新采集任务已启动`)
    pollResults(data.task_id, runMode, subId)
  } catch (e) {
    clearRunningTask(subId, runMode)
    lastError.value = formatApiError(e)
    if (section.value === 'records') await loadRecords()
    if (selectedSub.value === subId && mode.value === runMode) await loadRunContext({ preserve: true })
    ElMessage.error(lastError.value)
  }
}

function refreshCurrentRun() {
  return refreshRun(activeRun.value)
}

function resetRunContext() {
  runContextRequestSeq += 1
  currentRunInfo.value = null
  historyItems.value = []
  selectedHistory.value = null
}

async function load() {
  try {
    const [h, s, f, a] = await Promise.all([
      api.get('/health').catch(() => ({ data: { llm_configured: false } })),
      api.get('/subscriptions'),
      api.get('/tracker/feed', { params: selectedSub.value ? { subscription_id: selectedSub.value } : {} }),
      api.get('/tracker/automations'),
    ])
    llmConfigured.value = h.data.llm_configured
    subs.value = s.data
    feed.value = f.data
    automations.value = a.data.map(normalizeAutomation)
    if (subs.value.length && !selectedSub.value) selectedSub.value = subs.value[0].id
    await loadSubscriptionsPage()
    if (section.value === 'records') {
      await loadRecords()
    } else {
      await loadRunContext()
    }
  } catch (e) {
    lastError.value = `加载数据失败：${formatApiError(e)}`
  }
}

async function loadSubscriptionsPage() {
  const { data } = await api.get('/subscriptions', {
    params: {
      q: subQuery.value || undefined,
      page: subPage.value,
      page_size: subPageSize.value,
    },
  })
  subPageItems.value = data.items
  subTotal.value = data.total
}

function searchSubscriptions() {
  subPage.value = 1
  loadSubscriptionsPage()
}

function handleSubPageSizeChange(size) {
  subPageSize.value = size
  subPage.value = 1
  loadSubscriptionsPage()
}

async function loadAutomationPickerPage() {
  const { data } = await api.get('/subscriptions', {
    params: {
      q: automationPickerQuery.value || undefined,
      page: automationPickerPage.value,
      page_size: automationPickerPageSize.value,
    },
  })
  automationPickerItems.value = data.items
  automationPickerTotal.value = data.total
}

function searchAutomationSubscriptions() {
  automationPickerPage.value = 1
  loadAutomationPickerPage()
}

function normalizeAutomation(item) {
  return {
    ...item,
    subscription_ids: item.subscription_ids || [],
    run_time: item.run_time || (item.mode === 'weekly' ? '09:30' : '09:00'),
    weekday: item.weekday || 1,
  }
}

async function saveAutomation(item) {
  if (item.is_enabled && !item.subscription_ids.length) {
    ElMessage.warning('请至少选择一个订阅')
    return
  }
  automationSaving.value = item.mode
  try {
    const { data } = await api.put(`/tracker/automations/${item.mode}`, {
      is_enabled: item.is_enabled,
      subscription_ids: item.subscription_ids.slice(0, 5),
      run_time: item.run_time,
      weekday: item.mode === 'weekly' ? item.weekday : null,
    })
    const idx = automations.value.findIndex(x => x.mode === item.mode)
    if (idx >= 0) automations.value[idx] = normalizeAutomation(data)
    ElMessage.success('自动化计划已保存')
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  } finally {
    automationSaving.value = ''
  }
}

async function loadRunContext(options = {}) {
  if (!selectedSub.value || !mode.value) {
    resetRunContext()
    return
  }
  const preserve = Boolean(options.preserve)
  const requestId = ++runContextRequestSeq
  const requestSub = selectedSub.value
  const requestMode = mode.value
  if (!preserve) {
    currentRunInfo.value = null
    historyItems.value = []
    selectedHistory.value = null
  }
  const params = { subscription_id: requestSub, mode: requestMode }
  const [current, history] = await Promise.all([
    api.get('/tracker/runs/current', { params }),
    requestMode === 'fetch_only'
      ? Promise.resolve({ data: [] })
      : api.get('/tracker/runs/history', { params: { ...params, limit: 24 } }),
  ])
  if (requestId !== runContextRequestSeq || selectedSub.value !== requestSub || mode.value !== requestMode) {
    return
  }
  currentRunInfo.value = current.data?.run?.mode && current.data.run.mode !== requestMode
    ? { ...current.data, run: null, task: null, digest: null }
    : current.data
  historyItems.value = history.data.filter(item => item.run?.mode === requestMode)
  if (selectedHistory.value && !historyItems.value.some(item => item.run.id === selectedHistory.value?.run?.id)) {
    selectedHistory.value = null
  }
}

async function pollResults(taskId, runMode, subId, attempts = 120) {
  for (let i = 0; i < attempts; i++) {
    await new Promise(r => setTimeout(r, 3000))
    try {
      const { data: task } = await api.get(`/agents/tasks/${taskId}`)
      if (task.status === 'failed') {
        lastError.value = task.error_message || '任务失败'
        setRunningTask(subId, runMode, { taskId, status: task.status, error: task.error_message || '' })
        if (selectedSub.value === subId && mode.value === runMode) await loadRunContext({ preserve: true })
        if (section.value === 'records') await loadRecords()
        clearRunningTask(subId, runMode)
        return
      }
      if (task.status === 'completed') {
        setRunningTask(subId, runMode, { taskId, status: task.status })
        selectedHistory.value = null
        if (selectedSub.value === subId && mode.value === runMode) await loadRunContext({ preserve: true })
        if (section.value === 'records') await loadRecords()
        clearRunningTask(subId, runMode)
        if (runMode !== 'fetch_only') setModeView(runMode, 'report')
        ElMessage.success(`${modeLabel(runMode)}已完成`)
        return
      }
      if (task.status === 'pending' || task.status === 'running') {
        setRunningTask(subId, runMode, { taskId, status: task.status })
        if (selectedSub.value === subId && mode.value === runMode) await loadRunContext({ preserve: true })
        if (section.value === 'records') await loadRecords()
      }
    } catch { /* ignore transient polling failures */ }
  }
  clearRunningTask(subId, runMode)
  ElMessage.warning('处理时间较长，请稍后刷新')
}

async function createSub() {
  if (!form.value.name || !form.value.arxiv_category || !form.value.user_query) {
    ElMessage.warning('请填写名称、arXiv 大领域和研究方向')
    return
  }
  lastError.value = ''
  try {
    const { data } = await api.post('/subscriptions', normalizedSubPayload(form.value))
    ElMessage.success('订阅已保存')
    form.value = emptySubForm()
    await load()
    selectedSub.value = data.id
    subPage.value = 1
    await loadSubscriptionsPage()
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  }
}

async function saveEditSub() {
  if (!editForm.value.id || !editForm.value.name || !editForm.value.arxiv_category || !editForm.value.user_query) {
    ElMessage.warning('请填写名称、arXiv 大领域和研究方向')
    return
  }
  lastError.value = ''
  try {
    const { id, ...source } = editForm.value
    const { data } = await api.put(`/subscriptions/${id}`, normalizedSubPayload(source))
    ElMessage.success('订阅已更新')
    editVisible.value = false
    await load()
    selectedSub.value = data.id
    await loadSubscriptionsPage()
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  }
}

async function deleteSub(sub) {
  try {
    await ElMessageBox.confirm(
      `确定删除订阅「${sub.name}」吗？已生成的日报/周报历史会保留，自动化计划会自动移除它。`,
      '删除订阅',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await api.delete(`/subscriptions/${sub.id}`)
    ElMessage.success('订阅已删除')
    if (selectedSub.value === sub.id) selectedSub.value = null
    const maxPage = Math.max(1, Math.ceil((subTotal.value - 1) / subPageSize.value))
    if (subPage.value > maxPage) subPage.value = maxPage
    await load()
    if (!selectedSub.value && subs.value.length) selectedSub.value = subs.value[0].id
  } catch (e) {
    lastError.value = formatApiError(e)
    ElMessage.error(lastError.value)
  }
}

async function run(runMode) {
  if (!selectedSub.value) {
    ElMessage.warning('请先选择订阅')
    return
  }
  const subId = selectedSub.value
  if (isRunning(runMode, subId)) return

  setRunningTask(subId, runMode, { taskId: null, status: 'pending' })
  lastError.value = ''
  try {
    const { data } = await api.post(`/subscriptions/${subId}/run-digest`, null, {
      params: { mode: runMode },
      timeout: 600000,
    })
    const status = data.data?.status
    const reused = data.data?.reused
    setRunningTask(subId, runMode, {
      taskId: data.task_id,
      status: status || 'pending',
      reused,
    })

    if (status === 'completed') {
      clearRunningTask(subId, runMode)
      selectedHistory.value = null
      if (selectedSub.value === subId) await load()
      if (runMode !== 'fetch_only') setModeView(runMode, 'report')
      ElMessage.success(reused ? '已有结果，已加载现有内容' : `${modeLabel(runMode)}已完成`)
      return
    }

    ElMessage.info(reused ? '已有任务正在执行，继续等待结果' : `${modeLabel(runMode)}任务已启动`)
    pollResults(data.task_id, runMode, subId)
  } catch (e) {
    clearRunningTask(subId, runMode)
    lastError.value = formatApiError(e)
    if (selectedSub.value === subId) await load()
    ElMessage.error(lastError.value)
  }
}

function paperLink(p) {
  if (p?.arxiv_id) return `https://arxiv.org/abs/${p.arxiv_id}`
  return p?.pdf_url || ''
}

async function copyPaperLink(p) {
  const url = paperLink(p)
  if (!url) {
    ElMessage.warning('No paper link to copy')
    return
  }
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(url)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = url
      textarea.setAttribute('readonly', '')
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      document.execCommand('copy')
      document.body.removeChild(textarea)
    }
    ElMessage.success('Link copied')
  } catch {
    ElMessage.error('Copy failed; please copy manually')
  }
}

watch(selectedSub, () => {
  resetRunContext()
  load()
})

watch(section, (value) => {
  resetRunContext()
  if (String(route.query.tab || '') !== value && !route.query.tab) {
    router.replace({ path: '/tracker', query: { tab: value } })
  }
  load()
})

onMounted(load)

const DigestDocument = defineComponent({
  name: 'DigestDocument',
  props: {
    digest: { type: Object, default: null },
    emptyText: { type: String, default: '暂无报告' },
  },
  setup(props) {
    return () => props.digest
      ? h('article', { class: 'digest-document' }, [
        h('div', { class: 'digest-head' }, [
          h('div', [
            h('h2', props.digest.title),
            h('p', `生成时间：${formatTime(props.digest.created_at)}`),
          ]),
          h('span', { class: 'digest-pill' }, props.digest.digest_type),
        ]),
        h('div', { class: 'markdown-body', innerHTML: md(props.digest.content_markdown) }),
      ])
      : h('div', { class: 'empty-state' }, props.emptyText)
  },
})

const PaperShowcase = defineComponent({
  name: 'PaperShowcase',
  props: {
    papers: { type: Array, required: true },
    emptyText: { type: String, default: '暂无论文' },
  },
  emits: ['copy', 'expand'],
  setup(props, { emit }) {
    return () => props.papers.length
      ? h('div', { class: 'paper-showcase' }, [
        h('div', { class: 'paper-showcase-head' }, [
          h('div', [
            h('span', '最新采集'),
            h('strong', `${props.papers.length} 篇论文 · ${props.papers.filter(p => p.brief_markdown).length} 篇已生成简报`),
          ]),
        ]),
        h('div', { class: 'cards-grid' }, props.papers.slice(0, 3).map((p, idx) => h('article', {
          class: 'paper-card',
          key: p.id || p.arxiv_id,
          style: { '--accent': cardColors[idx % cardColors.length] },
          onClick: () => emit('expand', p),
        }, [
          h('div', { class: 'pc-rank' }, String(idx + 1).padStart(2, '0')),
          h('div', { class: 'pc-content' }, [
            h('h3', { class: 'pc-title' }, p.title),
            h('div', { class: 'pc-meta' }, [
              h('span', shortAuthors(p.authors) || '未知作者'),
              p.arxiv_id ? h('span', `arXiv: ${p.arxiv_id}`) : null,
            ]),
            h('div', { class: 'pc-tags' }, [
              h('span', { class: 'pc-mode-tag' }, p.brief_markdown ? '已生成简报' : '摘要'),
              ...paperTags(p).map(t => h('span', { class: 'pc-tag', key: t }, t)),
            ]),
            h('p', { class: 'pc-abstract' }, paperPreview(p)),
          ]),
          h('div', { class: 'pc-footer', onClick: e => e.stopPropagation() }, [
            h('div', { class: 'pc-score' }, [
              h('span', '相关度'),
              h('div', { class: 'pc-score-track' }, h('div', {
                class: 'pc-score-bar',
                style: { width: `${Math.round((p.relevance_score || 0) * 100)}%` },
              })),
              h('em', p.relevance_score ? `${(p.relevance_score * 100).toFixed(0)}%` : '--'),
            ]),
            h('div', { class: 'pc-actions' }, [
              h('button', { disabled: !paperLink(p), onClick: () => emit('copy', p) }, 'Copy link'),
            ]),
          ]),
        ]))),
        props.papers.length > 3 ? h('div', { class: 'paper-more' }, [
          h('div', { class: 'paper-more-title' }, `更多论文（${props.papers.length - 3} 篇）`),
          ...props.papers.slice(3).map(p => h('div', { class: 'paper-row', key: p.id || p.arxiv_id, onClick: () => emit('expand', p) }, [
            h('div', { class: 'paper-row-main' }, [
              h('strong', p.title),
              h('span', `${shortAuthors(p.authors)}${p.arxiv_id ? ` · ${p.arxiv_id}` : ''} · ${p.brief_markdown ? '已生成简报' : '摘要'}`),
            ]),
            h('div', { class: 'paper-row-actions', onClick: e => e.stopPropagation() }, [
              h('button', { disabled: !paperLink(p), onClick: () => emit('copy', p) }, 'Copy link'),
            ]),
          ])),
        ]) : null,
      ])
      : h('div', { class: 'empty-state' }, props.emptyText)
  },
})
</script>

<style scoped>
.tracker-page {
  display: flex;
  flex-direction: column;
  min-height: 100%;
  gap: 16px;
}
.workspace-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  padding-bottom: 4px;
}
.eyebrow {
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  margin-bottom: 6px;
}
.workspace-head h1 {
  margin: 0;
  color: #111;
  font-size: 24px;
  font-weight: 750;
}
.workspace-head p {
  margin: 6px 0 0;
  color: var(--muted);
  font-size: 13px;
}
.runbar {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 360px;
}
.runbar :deep(.el-select) {
  flex: 1;
}
.cfg-alert {
  margin-bottom: 2px;
}
.subscriptions-workspace {
  display: grid;
  grid-template-columns: minmax(260px, 340px) minmax(0, 1fr);
  gap: 16px;
}
.sub-editor,
.sub-directory,
.automation-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  min-width: 0;
  padding: 16px;
}
.automation-panel {
  grid-column: 1 / -1;
}
.section-head h2 {
  margin: 0;
  color: #111;
  font-size: 15px;
}
.section-head p {
  margin: 5px 0 14px;
  color: var(--muted);
  font-size: 12px;
}
.sub-form :deep(.el-form-item) {
  margin-bottom: 12px;
}
.tracking-settings {
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fafafa;
  padding: 10px 12px 2px;
  margin-bottom: 12px;
}
.settings-title {
  color: #111;
  font-size: 12px;
  font-weight: 750;
  margin-bottom: 8px;
}
.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 10px;
}
.settings-grid :deep(.el-input-number) {
  width: 100%;
}
.sub-toolbar,
.picker-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.sub-toolbar :deep(.el-input),
.picker-toolbar :deep(.el-input) {
  max-width: 320px;
}
.picker-toolbar span {
  color: var(--muted);
  font-size: 12px;
  margin-left: auto;
}
.sub-table {
  border: 1px solid var(--border-light);
  border-radius: 8px;
  margin-bottom: 10px;
  max-width: 100%;
  width: 100%;
}
.sub-empty {
  align-items: flex-start;
  background: #fafafa;
  border: 1px dashed var(--border);
  border-radius: 8px;
  color: var(--muted);
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
  min-height: 120px;
  justify-content: center;
  padding: 18px;
}
.sub-empty strong {
  color: #111;
  font-size: 14px;
}
.sub-empty span {
  font-size: 13px;
  line-height: 1.5;
}
.sub-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.sub-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  padding: 11px 12px;
  text-align: left;
  cursor: pointer;
}
.sub-row:hover,
.sub-row.active {
  background: var(--bg-secondary);
  border-color: var(--border);
}
.sub-row span {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 3px;
}
.sub-row-side {
  align-items: flex-end;
  flex-shrink: 0;
}
.sub-row strong {
  color: #111;
  font-size: 13px;
}
.sub-row small,
.sub-row em {
  color: var(--muted);
  font-size: 12px;
  font-style: normal;
}
.sub-row b {
  color: #4a6cf7;
  font-size: 12px;
  font-weight: 700;
}
.automation-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.automation-card {
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
}
.automation-card-head,
.automation-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.automation-card-head > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.automation-card-head strong {
  color: #111;
  font-size: 14px;
}
.automation-card-head small,
.automation-footer span {
  color: var(--muted);
  font-size: 12px;
}
.automation-controls {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.automation-controls :deep(.el-date-editor),
.automation-controls :deep(.el-select) {
  width: 100%;
}
.automation-selected {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fafafa;
  padding: 8px 10px;
}
.automation-selected span {
  color: var(--text-secondary);
  flex: 1;
  font-size: 12px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mode-workspace {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.records-workspace {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.records-toolbar {
  align-items: center;
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  display: grid;
  gap: 8px;
  grid-template-columns: minmax(220px, 1fr) 130px 130px 130px auto;
  padding: 12px;
}
.records-table {
  border: 1px solid var(--border-light);
  border-radius: 8px;
}
.record-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.record-title strong {
  color: #111;
  font-size: 13px;
}
.record-title span {
  color: var(--muted);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.record-detail {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.detail-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
.detail-grid > div,
.detail-summary,
.detail-error {
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  padding: 10px 12px;
}
.detail-grid span {
  color: var(--muted);
  display: block;
  font-size: 11px;
  margin-bottom: 4px;
}
.detail-grid strong {
  color: #111;
  font-size: 13px;
}
.detail-summary h3,
.detail-error h3 {
  color: #111;
  font-size: 13px;
  margin: 0 0 8px;
}
.detail-summary p,
.detail-error p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.55;
  margin: 0;
}
.detail-summary pre {
  background: #f8fafc;
  border-radius: 6px;
  color: #334155;
  font-size: 12px;
  line-height: 1.5;
  margin: 0;
  max-height: 220px;
  overflow: auto;
  padding: 10px;
  white-space: pre-wrap;
}
.detail-error {
  background: #fef2f2;
  border-color: #fecaca;
}
.context-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.context-strip > div {
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.context-strip span {
  color: var(--muted);
  font-size: 11px;
}
.context-strip strong {
  color: #111;
  font-size: 14px;
}
.context-strip small {
  color: #b42318;
  display: -webkit-box;
  font-size: 11px;
  line-height: 1.35;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.status-tile.completed {
  border-color: #bbf7d0;
  background: #f0fdf4;
}
.status-tile.running {
  border-color: #bfdbfe;
  background: #eff6ff;
}
.status-tile.failed {
  border-color: #fecaca;
  background: #fef2f2;
}
.history-strip {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 2px;
}
.history-strip button {
  flex: 0 0 auto;
  min-width: 96px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  color: #111;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 7px 10px;
  text-align: left;
}
.history-strip button.active,
.history-strip button:hover {
  border-color: #4a6cf7;
  background: #f6f8ff;
}
.history-strip span {
  font-size: 12px;
  font-weight: 750;
}
.history-strip em {
  color: var(--muted);
  font-size: 11px;
  font-style: normal;
}
.fetch-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 140px)) 1fr;
  gap: 10px;
  align-items: stretch;
}
.fetch-summary > div,
.fetch-summary > p {
  margin: 0;
  background: #fff;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  padding: 10px 12px;
}
.fetch-summary > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.fetch-summary span {
  color: var(--muted);
  font-size: 11px;
}
.fetch-summary strong {
  color: #111;
  font-size: 18px;
}
.fetch-summary p {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.paper-section-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 800;
  margin-top: 2px;
}
.view-switch {
  display: inline-grid;
  grid-template-columns: repeat(2, 1fr);
  align-self: flex-start;
  background: #eef0f3;
  border-radius: 8px;
  padding: 3px;
}
.view-switch button {
  min-width: 82px;
  height: 30px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
}
.view-switch button.active {
  background: #fff;
  color: #111;
  box-shadow: 0 1px 4px rgba(0,0,0,0.08);
}
.digest-document {
  max-width: 920px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 24px 28px;
}
.digest-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--border-light);
  padding-bottom: 16px;
  margin-bottom: 18px;
}
.digest-head h2 {
  margin: 0 0 5px;
  color: #111;
  font-size: 19px;
}
.digest-head p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}
.digest-pill {
  align-self: flex-start;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 700;
  padding: 3px 9px;
}
.markdown-body :deep(h1) {
  font-size: 20px;
  margin: 14px 0 8px;
}
.markdown-body :deep(h2) {
  font-size: 16px;
  margin: 16px 0 7px;
}
.markdown-body :deep(h3) {
  font-size: 14px;
  margin: 14px 0 6px;
}
.markdown-body :deep(p),
.markdown-body :deep(li) {
  font-size: 14px;
  line-height: 1.75;
}
.paper-showcase {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.paper-showcase-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.paper-showcase-head div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.paper-showcase-head span {
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.paper-showcase-head strong {
  color: #111;
  font-size: 15px;
}
.cards-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
  align-items: stretch;
}
.paper-card {
  display: grid;
  grid-template-columns: 62px minmax(0, 1fr);
  grid-template-rows: 1fr 42px;
  height: 268px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow-card);
  cursor: pointer;
  overflow: hidden;
  padding: 0;
  text-align: left;
  transition: transform 0.18s, box-shadow 0.18s;
}
.paper-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(0,0,0,0.1);
}
.pc-rank {
  grid-row: 1 / 3;
  background: color-mix(in srgb, var(--accent), #fff 88%);
  border-right: 3px solid var(--accent);
  color: var(--accent);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  font-size: 24px;
  font-weight: 850;
  line-height: 1;
  padding-top: 18px;
}
.pc-content {
  min-width: 0;
  display: grid;
  grid-template-rows: 74px 22px 30px 1fr;
  gap: 8px;
  padding: 16px 18px 10px;
}
.pc-title {
  margin: 0;
  color: #111;
  display: -webkit-box;
  font-size: 17px;
  font-weight: 760;
  line-height: 1.45;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}
.pc-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.pc-meta span {
  color: var(--muted);
  font-size: 12px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.pc-tags {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
}
.pc-tag {
  flex: 0 1 auto;
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 3px 8px;
  background: var(--bg-secondary);
  border-radius: 999px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 650;
}
.pc-mode-tag {
  display: inline-flex;
  flex: 0 0 auto;
  padding: 3px 8px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--accent), #fff 88%);
  color: color-mix(in srgb, var(--accent), #000 18%);
  font-size: 11px;
  font-weight: 650;
}
.pc-abstract {
  margin: 0;
  color: var(--text-secondary);
  display: -webkit-box;
  font-size: 13px;
  line-height: 1.6;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 5;
}
.pc-footer {
  grid-column: 2;
  display: grid;
  grid-template-columns: minmax(180px, 1fr) auto;
  align-items: center;
  gap: 14px;
  border-top: 1px solid var(--border-light);
  padding: 0 18px;
}
.pc-score {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.pc-score-track {
  width: min(180px, 42%);
  height: 3px;
  background: var(--bg-secondary);
  border-radius: 999px;
  overflow: hidden;
}
.pc-score-bar {
  height: 100%;
  background: var(--accent);
}
.pc-score span {
  color: var(--muted);
  font-size: 11px;
}
.pc-score em {
  color: #111;
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
  min-width: 28px;
}
.pc-actions {
  display: flex;
  gap: 6px;
}
.pc-actions button {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 5px 10px;
}
.paper-more {
  margin-top: 4px;
}
.paper-more-title {
  color: var(--muted);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 8px;
}
.paper-row {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  margin-bottom: 7px;
}
.paper-row:hover {
  background: var(--bg-secondary);
}
.paper-row-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.paper-row-main strong {
  color: #111;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.paper-row-main span {
  color: var(--muted);
  font-size: 11px;
}
.paper-row-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}
.paper-row-actions button {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 9px;
}
.empty-state {
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: #fff;
  color: var(--muted);
  font-size: 13px;
  padding: 42px 16px;
  text-align: center;
}
.paper-overlay {
  position: fixed;
  inset: 0;
  z-index: 2000;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0,0,0,0.45);
  backdrop-filter: blur(8px);
  padding: 24px;
}
.paper-modal {
  position: relative;
  width: min(660px, 92vw);
  max-height: 86vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #fff;
  border-radius: 10px;
  box-shadow: 0 24px 60px rgba(0,0,0,0.25);
}
.modal-close {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 3;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: none;
  background: rgba(255,255,255,0.34);
  color: #fff;
  cursor: pointer;
}
.modal-cover {
  height: 132px;
  background: linear-gradient(135deg, var(--accent), color-mix(in srgb, var(--accent), #000 32%));
  position: relative;
  overflow: hidden;
  flex-shrink: 0;
}
.modal-cover-glow {
  position: absolute;
  inset: 0;
  background: radial-gradient(circle at 24% 40%, rgba(255,255,255,0.22), transparent 58%);
}
.modal-cover-content {
  position: absolute;
  left: 22px;
  right: 54px;
  bottom: 18px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.modal-cover-content span {
  background: rgba(255,255,255,0.2);
  border-radius: 999px;
  color: #fff;
  font-size: 11px;
  padding: 3px 10px;
}
.modal-body {
  overflow-y: auto;
  padding: 22px 28px 28px;
}
.modal-body h2 {
  margin: 0 0 8px;
  color: #111;
  font-size: 18px;
  line-height: 1.42;
}
.modal-authors,
.modal-arxiv {
  color: var(--muted);
  font-size: 12px;
  margin: 4px 0;
}
.modal-section-label {
  border-top: 1px solid var(--border-light);
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  margin-top: 16px;
  padding-top: 14px;
}
.modal-abstract {
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}
.modal-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 18px;
}
.modal-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  color: #111;
  cursor: pointer;
  font-size: 13px;
  font-weight: 650;
  padding: 8px 14px;
}
.modal-btn.primary {
  background: #1a1a1a;
  color: #fff;
  border-color: #1a1a1a;
}
.modal-fade-enter-active,
.modal-fade-leave-active {
  transition: opacity 0.18s;
}
.modal-fade-enter-from,
.modal-fade-leave-to {
  opacity: 0;
}
@media (max-width: 980px) {
  .workspace-head,
  .runbar {
    flex-direction: column;
    width: 100%;
    min-width: 0;
  }
  .subscriptions-workspace,
  .context-strip,
  .automation-grid,
  .fetch-summary {
    grid-template-columns: 1fr;
  }
  .cards-grid {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .cards-grid {
    grid-template-columns: 1fr;
  }
}

.mode-workspace :deep(.digest-document) {
  max-width: 920px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 24px 28px;
}
.mode-workspace :deep(.digest-head) {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--border-light);
  padding-bottom: 16px;
  margin-bottom: 18px;
}
.mode-workspace :deep(.digest-head h2) {
  margin: 0 0 5px;
  color: #111;
  font-size: 19px;
}
.mode-workspace :deep(.digest-head p) {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}
.mode-workspace :deep(.digest-pill) {
  align-self: flex-start;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  font-size: 11px;
  font-weight: 700;
  padding: 3px 9px;
}
.mode-workspace :deep(.paper-showcase) {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.mode-workspace :deep(.paper-showcase-head) {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.mode-workspace :deep(.paper-showcase-head div) {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.mode-workspace :deep(.paper-showcase-head span) {
  color: var(--muted);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.mode-workspace :deep(.paper-showcase-head strong) {
  color: #111;
  font-size: 15px;
}
.mode-workspace :deep(.cards-grid) {
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
  align-items: stretch;
}
.mode-workspace :deep(.paper-card) {
  display: grid;
  grid-template-columns: 62px minmax(0, 1fr);
  grid-template-rows: 1fr 42px;
  height: 268px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: #fff;
  box-shadow: var(--shadow-card);
  cursor: pointer;
  overflow: hidden;
  padding: 0;
  text-align: left;
  transition: transform 0.18s, box-shadow 0.18s;
}
.mode-workspace :deep(.paper-card:hover) {
  transform: translateY(-2px);
  box-shadow: 0 8px 24px rgba(0,0,0,0.1);
}
.mode-workspace :deep(.pc-rank) {
  grid-row: 1 / 3;
  background: color-mix(in srgb, var(--accent), #fff 88%);
  border-right: 3px solid var(--accent);
  color: var(--accent);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  font-size: 24px;
  font-weight: 850;
  line-height: 1;
  padding-top: 18px;
}
.mode-workspace :deep(.pc-content) {
  min-width: 0;
  display: grid;
  grid-template-rows: 74px 22px 30px 1fr;
  gap: 8px;
  padding: 16px 18px 10px;
}
.mode-workspace :deep(.pc-title) {
  margin: 0;
  color: #111;
  display: -webkit-box;
  font-size: 17px;
  font-weight: 760;
  line-height: 1.45;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}
.mode-workspace :deep(.pc-meta) {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.mode-workspace :deep(.pc-meta span) {
  color: var(--muted);
  font-size: 12px;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mode-workspace :deep(.pc-tags) {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
}
.mode-workspace :deep(.pc-tag) {
  flex: 0 1 auto;
  max-width: 150px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding: 3px 8px;
  background: var(--bg-secondary);
  border-radius: 999px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 650;
}
.mode-workspace :deep(.pc-mode-tag) {
  display: inline-flex;
  flex: 0 0 auto;
  padding: 3px 8px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--accent), #fff 88%);
  color: color-mix(in srgb, var(--accent), #000 18%);
  font-size: 11px;
  font-weight: 650;
}
.mode-workspace :deep(.pc-abstract) {
  margin: 0;
  color: var(--text-secondary);
  display: -webkit-box;
  font-size: 13px;
  line-height: 1.6;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 5;
}
.mode-workspace :deep(.pc-footer) {
  grid-column: 2;
  display: grid;
  grid-template-columns: minmax(180px, 1fr) auto;
  align-items: center;
  gap: 14px;
  border-top: 1px solid var(--border-light);
  padding: 0 18px;
}
.mode-workspace :deep(.pc-score) {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.mode-workspace :deep(.pc-score-track) {
  width: min(180px, 42%);
  height: 3px;
  background: var(--bg-secondary);
  border-radius: 999px;
  overflow: hidden;
}
.mode-workspace :deep(.pc-score-bar) {
  height: 100%;
  background: var(--accent);
}
.mode-workspace :deep(.pc-score span) {
  color: var(--muted);
  font-size: 11px;
}
.mode-workspace :deep(.pc-score em) {
  color: #111;
  font-size: 11px;
  font-style: normal;
  font-weight: 700;
  min-width: 28px;
}
.mode-workspace :deep(.pc-actions) {
  display: flex;
  gap: 6px;
}
.mode-workspace :deep(.pc-actions button) {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 5px 10px;
}
.mode-workspace :deep(.paper-more) {
  margin-top: 4px;
}
.mode-workspace :deep(.paper-more-title) {
  color: var(--muted);
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 8px;
}
.mode-workspace :deep(.paper-row) {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border-light);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  margin-bottom: 7px;
}
.mode-workspace :deep(.paper-row:hover) {
  background: var(--bg-secondary);
}
.mode-workspace :deep(.paper-row-main) {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.mode-workspace :deep(.paper-row-main strong) {
  color: #111;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mode-workspace :deep(.paper-row-main span) {
  color: var(--muted);
  font-size: 11px;
}
.mode-workspace :deep(.paper-row-actions) {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}
.mode-workspace :deep(.paper-row-actions button) {
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  color: #333;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 9px;
}
.mode-workspace :deep(.empty-state) {
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: #fff;
  color: var(--muted);
  font-size: 13px;
  padding: 42px 16px;
  text-align: center;
}
@media (max-width: 980px) {
  .mode-workspace :deep(.cards-grid) {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 640px) {
  .mode-workspace :deep(.cards-grid) {
    grid-template-columns: 1fr;
  }
}
</style>
