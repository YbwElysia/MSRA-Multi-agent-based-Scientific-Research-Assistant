@echo off
cd /d "%~dp0"

echo [1/3] Frontend build...
cd frontend
call npm install
call npm run build
cd ..

echo [2/3] Electron deps...
cd electron
call npm install
cd ..

echo [3/3] Package installer (needs conda python on target machine for API)...
cd electron
call npm run dist
cd ..

echo Done. Installer in dist-electron\
explorer dist-electron
pause
