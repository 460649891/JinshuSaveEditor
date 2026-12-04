@echo off
setlocal
set "HERE=%~dp0"
if exist "%HERE%.venv\Scripts\python.exe" (
    "%HERE%.venv\Scripts\python.exe" -B "%HERE%desktop.py" %*
    goto done
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py.exe -3.12 -c "import webview" >nul 2>&1
    if not errorlevel 1 (
        py.exe -3.12 -B "%HERE%desktop.py" %*
        goto done
    )
    py.exe -3 -c "import webview" >nul 2>&1
    if not errorlevel 1 (
        py.exe -3 -B "%HERE%desktop.py" %*
        goto done
    )
)
echo 需要 Python 3.12、pywebview 与已构建的 web\dist。请先运行：
echo     py -3.12 -m pip install pywebview
echo     cd web ^&^& npm install ^&^& npm run build
pause
:done
if errorlevel 1 pause
