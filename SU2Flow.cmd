@echo off
setlocal
set "SU2FLOW_PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%SU2FLOW_PYTHON%" set "SU2FLOW_PYTHON=python"
"%SU2FLOW_PYTHON%" "%~dp0app\main.py" %*
exit /b %errorlevel%
