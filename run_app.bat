@echo off
REM Full rebuild + start. Daily use: double-click start_app.bat or desktop shortcut.
cd /d "%~dp0"

echo [1/2] Build Vue UI...
cd frontend
if not exist node_modules call npm install
call npm run build
cd ..

echo [2/2] Start Electron (Vue desktop)... 
cd electron
if not exist node_modules call npm install

if defined DIANZI_PYTHON if exist "%DIANZI_PYTHON%" goto start_app

call conda activate dianzianli 2>nul
if defined CONDA_PREFIX (
  set DIANZI_PYTHON=%CONDA_PREFIX%\python.exe
) else (
  for /d %%P in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
    if exist "%%P\python.exe" set DIANZI_PYTHON=%%P\python.exe
  )
)

:start_app
call npm start
