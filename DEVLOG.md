# DEVLOG — 科研文献智能系统

> 记录每次重要改动、负责人、原因与影响范围。  
> 格式：`[日期] [负责人] [类型] 说明`  
> 类型：`feat`新功能 | `refactor`重构 | `fix`修复 | `style`样式 | `chore`工程

---

## 2026-05-23 ybw — 多智能体体系全面重构 + 对话管理 + UI 升级

### 背景

原架构存在以下问题（详见分析报告）：
1. **TrackerAgent 二重身**：`agents/nodes.py` 中的 `tracker_node` 是死代码，从未被调用；真正工作的是 `tracker_service.py` 工具链
2. **CoordinatorAgent 是伪协调者**：只用 LLM 把已知 goals 重复输出，没有真正理解自然语言意图的能力
3. **RAGAgent 与 AnalystAgent 重叠**：两者都在"理解论文内容"，触发路径和输出格式不同，用户感知混乱
4. **缺少全局对话入口**：没有类似 Marvis PM Agent 的全局对话 Agent
5. **缺少下载能力**：LibrarianAgent 完全缺失

### 新 Agent 架构（对标 Marvis 1PM+4专家）

```
MainAgent（PM，全局对话）
  ├── TrackerAgent（前沿跟踪，工具链不变）
  ├── ReaderAgent（论文理解，合并 Analyst+Extractor+RAG）
  ├── BuilderAgent（内容生成，合并 Code+Presenter）
  └── LibrarianAgent（资料管理，新增下载能力）
```

### 变更清单

#### 后端 `backend/`

| 文件 | 操作 | 说明 |
|------|------|------|
| `app/agents/main_agent.py` | **新建** | 全局对话 PM，支持多轮对话、意图路由 |
| `app/agents/reader_agent.py` | **新建** | 合并 AnalystAgent + ImplementationExtractorAgent + RAGAgent |
| `app/agents/builder_agent.py` | **新建** | 合并 CodeGeneratorAgent + PresenterAgent |
| `app/agents/librarian_agent.py` | **新建** | 论文下载、文件管理、BibTeX 导出 |
| `app/agents/nodes.py` | **精简** | 删除死代码 `tracker_node`；保留供向后兼容的 `analyst_node` 等作为 ReaderAgent 的底层调用 |
| `app/agents/graph.py` | **精简** | 移除 `tracker` 节点，简化路由 |
| `app/models/entities.py` | **新增** | `Conversation` + `ConversationMessage` 模型 |
| `app/core/migrate.py` | **更新** | 新增对话表自动迁移 |
| `app/api/conversations.py` | **新建** | CRUD `/api/conversations` + 发消息触发 MainAgent |
| `app/api/librarian.py` | **新建** | `/api/librarian/download` 下载 arXiv 论文 |
| `app/api/router.py` | **更新** | 注册 conversations、librarian 路由 |

#### 前端 `frontend/`

| 文件 | 操作 | 说明 |
|------|------|------|
| `src/App.vue` | **重写** | 新导航（Agent 分面板）+ Marvis 风格自定义标题栏区域 |
| `src/router/index.js` | **更新** | 新增对话路由 `/conversations` |
| `src/views/ConversationView.vue` | **新建** | MainAgent 对话界面，支持新建/历史对话 |
| `src/views/TrackerView.vue` | **重写** | 3 篇 Apple 式横向轮播卡片 + 下载按钮 |

#### Electron `electron/`

| 文件 | 操作 | 说明 |
|------|------|------|
| `electron/main.cjs` | **更新** | `frame:false` 无边框 + IPC 窗口控制 + 自定义标题拖拽区 |

---

## 注释规范

代码中所有 ybw 改动均在行内或块级用以下格式标注：

```python
# ybw [2026-05-23]: 说明
```

```javascript
// ybw [2026-05-23]: 说明
```

```vue
<!-- ybw [2026-05-23]: 说明 -->
```

---

## 历史记录

### [v2.3] 2026-05-23 — 文献阅读器重构 + 前沿跟踪卡片重构（ybw）

**`frontend/src/views/PaperDetailView.vue`**（完全重写）
- 布局改为"顶部工具栏 + 左右分栏"全高阅读器
- 左侧：PDF iframe 或解析文本（可切换），文本视图支持 mouseup 划选 → 自动填入右侧提问框
- 右侧上方：RAG 问答区（含划线引用块）；右侧下方：论文处理结果胶囊标签切换
- 工具栏：理解/代码/PPT/一键快捷按钮

**`frontend/src/views/TrackerView.vue`**（卡片区域重构）
- 简报从横向滚动轮播改为 3 列 CSS Grid，宽度自适应
- 点击卡片 → Teleport 弹出 Modal，背景 `backdrop-filter: blur(10px)` 虚化
- Modal 含 180px 彩色大封面、完整摘要/简报、操作按钮、入场动画

### [v2.6] 2026-05-27 — Orchestrator + Handoff 对话调度（ybw）

**架构**：MainAgent 用 LLM JSON 选专家 → 可见交接语 → 专家真实执行任务并接管会话（`active_agent`），用户可说「返回主助手」释放。

| 文件 | 操作 | 说明 |
|------|------|------|
| `backend/app/agents/orchestrator.py` | **新建** | `plan_route` + `handle_conversation_turn` |
| `backend/app/agents/specialist_dispatch.py` | **新建** | 真调 Tracker/Reader/Builder/Librarian（对齐 `tracker_service`） |
| `backend/app/agents/specialist_chat.py` | **新建** | Handoff 后专家续聊、跨域提示、刷新 Tracker |
| `backend/app/api/conversations.py` | **重写** | 交接消息双气泡、`active_agent` / `handoff_meta` |
| `backend/app/models/entities.py` | **更新** | `Conversation.active_agent`、`handoff_meta` |
| `backend/app/core/migrate.py` | **更新** | SQLite 补列迁移 |
| `backend/app/agents/main_agent.py` | **更新** | Tracker 意图关键词（LLM 失败回退） |
| `frontend/src/views/ConversationView.vue` | **更新** | 交接气泡、当前主控 Agent 提示 |

### [v2.4] 2026-05-23 — TrackerView 卡片布局 + 滚动 bug 修复（ybw）

**`frontend/src/views/TrackerView.vue`**（布局与滚动修复）
- 卡片布局调整：仅前 3 篇使用 3 列大卡片，第 4 篇起恢复横向列表（与旧版一致），两者均可点击弹出 Modal
- 修复卡片区域无法上下滚动：`.el-tab-pane` 加 `height:100%; display:flex; flex-direction:column`，`.briefs-scroll` 改为 `flex:1; min-height:0; overflow-y:auto`
- 修复 Modal 内容无法滚动：`.card-modal` 改为 `display:flex; flex-direction:column`，`.modal-body` 单独设 `flex:1; min-height:0; overflow-y:auto`，使封面固定、正文可滚动
- 日报/周报等其他 Tab 统一加 `overflow-y:auto` 兜底滚动
