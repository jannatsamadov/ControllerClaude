@echo off
rem ControllerClaude setup (run once; again after a Windows reinstall):
rem Python venv with pygame, the editor extension, and the pointer the extension uses to find the engine.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (python -m venv .venv || goto :eof)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pygame || goto :eof
git config core.hooksPath .githooks 2>nul
if not exist "%USERPROFILE%\.controller-claude" mkdir "%USERPROFILE%\.controller-claude"
>"%USERPROFILE%\.controller-claude\home.txt" echo %~dp0
for %%f in (controller-claude-*.vsix) do set "VSIX=%%~ff"
set "ANTI=%LOCALAPPDATA%\Programs\Antigravity IDE\bin\antigravity-ide.cmd"
if exist "%ANTI%" call "%ANTI%" --install-extension "%VSIX%" --force
where code >nul 2>nul && call code --install-extension "%VSIX%" --force
echo.
echo Done. Next: add the Claude Code hook (README.md, Quick start, step 3) and reload the editor.
