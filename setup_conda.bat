@echo off
cd /d "%~dp0"

where conda >nul 2>&1
if errorlevel 1 (
    echo [ERROR] conda not found. Please install Miniconda/Anaconda and add to PATH.
    pause
    exit /b 1
)

echo === Create conda env: dianzianli (Python 3.12) ===
conda env list | findstr /B "dianzianli " >nul 2>&1
if errorlevel 1 (
    conda create -n dianzianli python=3.12 -y
    if errorlevel 1 (
        echo [ERROR] conda create failed
        pause
        exit /b 1
    )
) else (
    echo Env dianzianli already exists, skip create.
)

echo.
echo === Install dependencies ===
conda run -n dianzianli pip install -r backend\requirements.txt
if errorlevel 1 (
    echo [ERROR] pip install failed
    pause
    exit /b 1
)

if not exist ".env" (
    copy /Y .env.example .env >nul
    echo Created .env from .env.example - please set LLM_API_KEY
)

echo.
echo === Done ===
echo Run app: start_app.bat
echo Dev API: conda activate dianzianli ^& python backend\run_server.py
pause
