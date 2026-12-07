@echo off
rem ControllerClaude without VS Code: start the engine (hidden) and open the menus in the browser.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0engine\engine.py"
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:47800/
