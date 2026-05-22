@echo off
REM Quick start: skip Vue rebuild. Use run_app.bat only after frontend code changes.
cd /d "%~dp0"

if not exist "frontend\dist\index.html" (
  echo [hint] frontend\dist not found, running full build once...
  call "%~dp0run_app.bat"
  exit /b %errorlevel%
)

cd electron
if not exist node_modules (
  echo Installing electron deps...
  call npm install
)

call conda activate dianzianli 2>nul
if defined CONDA_PREFIX (
  set DIANZI_PYTHON=%CONDA_PREFIX%\python.exe
) else (
  set DIANZI_PYTHON=D:\Programing\miniconda3\envs\dianzianli\python.exe
)

call npm start
