// ybw [2026-05-23]: 重构说明：
//   1. 改为无边框窗口（frame: false），配合前端自定义 Marvis 风格标题栏
//   2. 注册 IPC 处理程序：win-minimize / win-maximize / win-close
//   3. 保持原有后端启动、端口检测、环境变量逻辑不变

const { app, BrowserWindow, dialog, ipcMain, shell } = require('electron')
const path = require('path')
const { spawn } = require('child_process')
const fs = require('fs')
const http = require('http')

const PORT = process.env.DIANZI_PORT || '8765'
const API_URL = `http://127.0.0.1:${PORT}`

let mainWindow = null
let backendProc = null
let userDataDir = ''
let isShuttingDown = false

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

  const localPythonRoot = path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python')
  const localPythonCandidates = fs.existsSync(localPythonRoot)
    ? fs
        .readdirSync(localPythonRoot)
        .filter((name) => /^Python\d+/i.test(name))
        .sort()
        .reverse()
        .map((name) => path.join(localPythonRoot, name, 'python.exe'))
    : []

  const candidates = [
    process.env.CONDA_PREFIX && path.join(process.env.CONDA_PREFIX, 'python.exe'),
    'D:\\Programing\\miniconda3\\envs\\dianzianli\\python.exe',
    path.join(process.env.USERPROFILE || '', 'miniconda3', 'envs', 'dianzianli', 'python.exe'),
    path.join(process.env.USERPROFILE || '', 'anaconda3', 'envs', 'dianzianli', 'python.exe'),
    path.join(process.env.LOCALAPPDATA || '', 'miniconda3', 'envs', 'dianzianli', 'python.exe'),
    ...localPythonCandidates,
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

function postShutdownCleanup() {
  return new Promise((resolve) => {
    const req = http.request(
      `${API_URL}/api/shutdown/cleanup`,
      { method: 'POST', timeout: 1500 },
      (res) => {
        res.resume()
        res.on('end', resolve)
      }
    )
    req.on('timeout', () => {
      req.destroy()
      resolve()
    })
    req.on('error', resolve)
    req.end()
  })
}

function startBackend() {
  return new Promise((resolve, reject) => {
    const root = getResourcesRoot()
    const runScript = path.join(root, 'backend', 'run_server.py')
    const python = getPythonCommand()
    const dataDir = path.join(userDataDir, 'data')
    const envFile = path.join(userDataDir, '.env')

    const env = {
      ...process.env,
      APP_MODE: 'desktop',
      VECTOR_BACKEND: 'local',
      DIANZI_PORT: PORT,
      DIANZI_USER_DATA: userDataDir,
      DIANZI_DATA_DIR: dataDir,
      DIANZI_ENV_FILE: envFile,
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

// ybw [2026-05-23]: 注册窗口控制 IPC，供前端自定义标题栏调用
function registerWindowIpc() {
  ipcMain.on('win-minimize', () => {
    if (mainWindow) mainWindow.minimize()
  })
  ipcMain.on('win-maximize', () => {
    if (!mainWindow) return
    if (mainWindow.isMaximized()) mainWindow.unmaximize()
    else mainWindow.maximize()
  })
  ipcMain.on('win-close', () => {
    shutdownAndQuit()
  })
  // 前端可通过此 IPC 查询当前是否最大化状态
  ipcMain.handle('win-is-maximized', () => {
    return mainWindow ? mainWindow.isMaximized() : false
  })
  // 打开本地文件（用于一键打开导出的 PPTX）
  ipcMain.handle('open-local-file', async (_, filePath) => {
    if (!filePath || typeof filePath !== 'string') return { ok: false, error: 'invalid_path' }
    try {
      const err = await shell.openPath(filePath)
      if (err) return { ok: false, error: err }
      return { ok: true }
    } catch (e) {
      return { ok: false, error: e?.message || 'open_failed' }
    }
  })
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 840,
    minWidth: 960,
    minHeight: 640,
    title: '科研文献智能系统',
    // ybw [2026-05-23]: 无边框窗口，配合前端 Marvis 风格自定义标题栏
    frame: false,
    // Windows 11 圆角
    roundedCorners: true,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
    },
  })

  // mainWindow.loadURL(API_URL)
  mainWindow.loadFile(path.join(__dirname, "..", "frontend", "dist", "index.html"))

  mainWindow.on('closed', () => {
    mainWindow = null
  })
  mainWindow.on('close', (event) => {
    if (isShuttingDown) return
    event.preventDefault()
    shutdownAndQuit()
  })
}

function stopBackend() {
  if (backendProc && !backendProc.killed) {
    backendProc.kill()
    backendProc = null
  }
}

async function shutdownAndQuit() {
  if (isShuttingDown) return
  isShuttingDown = true
  await postShutdownCleanup()
  stopBackend()
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.destroy()
  }
  app.quit()
}

app.whenReady().then(async () => {
  userDataDir = app.getPath('userData')
  process.chdir(userDataDir)
  ensureEnv()
  registerWindowIpc() // ybw [2026-05-23]: 在创建窗口前注册 IPC

  try {
    await ensureBackend()
    createWindow()
  } catch (e) {
    dialog.showErrorBox(
      'Startup Failed',
      `Cannot start backend service.\n\nPlease install Conda env "dianzianli", or set DIANZI_PYTHON to python.exe.\n\n${e.message}`
    )
    app.quit()
  }
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') shutdownAndQuit()
})

app.on('before-quit', stopBackend)
