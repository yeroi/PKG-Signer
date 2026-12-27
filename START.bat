@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
py -3 "%~dp0convertir.py" %*
set "rc=%errorlevel%"
exit /b %rc%
