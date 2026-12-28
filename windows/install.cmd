@echo off
rem Run by the installer: Python and the packages, as locked, into this folder. install.log says what went wrong.
rem --inexact: an update keeps what was added in the window, such as voice cloning.
set "UV_PYTHON_INSTALL_DIR=%~dp0python"
set "UV_PROJECT_ENVIRONMENT=%~dp0venv"
set "UV_CACHE_DIR=%~dp0cache"
"%~dp0uv.exe" sync --frozen --inexact --no-dev --extra pocket --python 3.12 --python-preference only-managed --project "%~dp0app" > "%~dp0install.log" 2>&1
if errorlevel 1 exit /b 1
rd /s /q "%~dp0cache"
exit /b 0
