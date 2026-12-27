@echo off
setlocal
py -3 "%~dp0convertir.py" %*
set "rc=%errorlevel%"
if not "%rc%"=="0" echo ERROR: operacion detenida. Consulta el log.
if not "%rc%"=="0" pause
exit /b %rc%
