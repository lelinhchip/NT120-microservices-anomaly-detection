@echo off
setlocal
cd /d "%~dp0"
set "BASE=%~dp0.venv"
if not exist "%BASE%\Scripts\python.exe" set "BASE=F:\NT120-demo-env"
if not exist "%BASE%\Scripts\python.exe" (
 echo Python environment missing. See README.md.
 pause
 exit /b 1
)
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "OMP_NUM_THREADS=1"
set "OPENBLAS_NUM_THREADS=1"
if exist "%BASE%\tmp" set "TEMP=%BASE%\tmp"
set "TMP=%TEMP%"
curl.exe --noproxy "*" -fsS --max-time 2 http://127.0.0.1:8512/_stcore/health >nul 2>nul
if not errorlevel 1 (
 start "" http://127.0.0.1:8512/
 exit /b 0
)
"%BASE%\Scripts\python.exe" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8512 --browser.serverAddress 127.0.0.1 --server.headless false --browser.gatherUsageStats false --server.fileWatcherType none --server.maxUploadSize 50 --theme.base light --theme.primaryColor "#08796e"
if errorlevel 1 pause
