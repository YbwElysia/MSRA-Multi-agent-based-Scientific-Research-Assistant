# 科研文献分析与辅助生成系统

基于 **Vue 3 + Element Plus**、**FastAPI**、**LangGraph 多智能体** 的科研文献分析桌面应用。

---

## 快速开始

```bat
setup_conda.bat
```

配置 API：复制 `.env.example` 为 `.env`，或在应用内 **设置 (API Key)** 填写。

**日常使用：**

```bat
start_app.bat
```

改前端后完整构建：`run_app.bat`

桌面快捷方式：`create_shortcut.bat`

---

## DeepSeek 配置

见 [DeepSeek API 文档](https://api-docs.deepseek.com/zh-cn/)：

| 项 | 值 |
|----|-----|
| Base URL | `https://api.deepseek.com` |
| 模型 | `deepseek-v4-flash` 或 `deepseek-v4-pro` |

---

## 打包安装程序

```bat
build_desktop.bat
```

输出在 `dist-electron/`。本机需 Conda 环境 `dianzianli`（或设置 `DIANZI_PYTHON`）。

---

## 项目结构

| 目录 | 说明 |
|------|------|
| `backend/` | FastAPI + LangGraph 智能体 |
| `frontend/` | Vue 3 界面 |
| `electron/` | 桌面壳 |
| `ppt_outline.txt` | 需求大纲参考 |

---

## 开发

```bat
conda activate dianzianli
python backend/run_server.py
cd frontend && npm run dev
```

---

## 智能体

Coordinator、Tracker、Analyst、ImplementationExtractor、CodeGenerator、Presenter、RAG（本地 JSON 索引）。
