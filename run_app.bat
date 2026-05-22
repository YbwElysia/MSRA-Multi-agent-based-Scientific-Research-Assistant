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

call conda activate dianzianli 2>nul
if defined CONDA_PREFIX (
  set DIANZI_PYTHON=%CONDA_PREFIX%\python.exe
) else (
  set DIANZI_PYTHON=D:\Programing\miniconda3\envs\dianzianli\python.exe
)

call npm start
