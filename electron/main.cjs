const { app, BrowserWindow, dialog } = require('electron')
const path = require('path')
const { spawn } = require('child_process')
const fs = require('fs')
const http = require('http')

const PORT = process.env.DIANZI_PORT || '8765'
const API_URL = `http://127.0.0.1:${PORT}`

let mainWindow = null
let backendProc = null
let userDataDir = ''

function getResourcesRoot() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath)
  }
  return path.join(__dirname, '..')
}

function getPythonCommand() {
  if (process.env.DIANZI_PYTHON && fs.existsSync(process.env.DIANZI_PYTHON)) {
    return process.env.DIANZI_PYTHON
  }
  const candidates = [
    process.env.CONDA_PREFIX && path.join(process.env.CONDA_PREFIX, 'python.exe'),
    'D:\\Programing\\miniconda3\\envs\\dianzianli\\python.exe',
    path.join(process.env.USERPROFILE || '', 'miniconda3', 'envs', 'dianzianli', 'python.exe'),
    path.join(process.env.USERPROFILE || '', 'anaconda3', 'envs', 'dianzianli', 'python.exe'),
    path.join(process.env.LOCALAPPDATA || '', 'miniconda3', 'envs', 'dianzianli', 'python.exe'),
  ].filter(Boolean)
  for (const c of candidates) {
    if (fs.existsSync(c)) return c
  }
  return 'python'
}

function ensureEnv() {
  const envPath = path.join(userDataDir, '.env')
  const example = path.join(getResourcesRoot(), '.env.example')
  if (!fs.existsSync(envPath) && fs.existsSync(example)) {
    fs.copyFileSync(example, envPath)
  }
}

function pingApi() {
  return new Promise((resolve, reject) => {
    http
      .get(`${API_URL}/api/health`, (res) => {
        if (res.statusCode === 200) resolve()
        else reject()
      })
      .on('error', reject)
  })
}

function startBackend() {
  return new Promise((resolve, reject) => {
    const root = getResourcesRoot()
    const runScript = path.join(root, 'backend', 'run_server.py')
    const python = getPythonCommand()

    const env = {
      ...process.env,
      APP_MODE: 'desktop',
      VECTOR_BACKEND: 'local',
      DIANZI_PORT: PORT,
    }

    backendProc = spawn(python, [runScript], {
      cwd: root,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })

    backendProc.stdout.on('data', (d) => console.log('[api]', d.toString()))
    backendProc.stderr.on('data', (d) => console.error('[api]', d.toString()))
    backendProc.on('error', reject)

    let tries = 0
    const check = () => {
      pingApi()
        .then(resolve)
        .catch(() => {
          if (++tries < 60) setTimeout(check, 500)
          else reject(new Error('Backend did not start'))
        })
    }
    setTimeout(check, 800)
  })
}

async function ensureBackend() {
  try {
    await pingApi()
    console.log('[api] already running on', PORT)
  } catch {
    await startBackend()
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 960,
    minHeight: 640,
    title: '科研文献智能系统',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
    },
  })

  mainWindow.loadURL(API_URL)

  mainWindow.on('closed', () => {
    mainWindow = null
  })
}

function stopBackend() {
  if (backendProc && !backendProc.killed) {
    backendProc.kill()
    backendProc = null
  }
}

app.whenReady().then(async () => {
  userDataDir = app.getPath('userData')
  process.chdir(userDataDir)
  ensureEnv()

  try {
    await ensureBackend()
    createWindow()
  } catch (e) {
    dialog.showErrorBox(
      '启动失败',
      `无法启动后端服务。\n\n请安装 Conda 环境 dianzianli，或设置 DIANZI_PYTHON 指向 python.exe。\n\n${e.message}`
    )
    app.quit()
  }
})

app.on('window-all-closed', () => {
  stopBackend()
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', stopBackend)
