@echo off
rem Builds controller-claude-<version>.vsix in the repo root (setup.cmd installs it).
rem The package carries a copy of engine\ (with SDL3.dll) and hooks\menu-signal.py, so it also works without a clone:
rem it lays the engine out in %USERPROFILE%\.controller-claude and runs it with any Python 3.8+ (extension\setup.js).
rem Needs Node.js (npx). Bump "version" in package.json first.
rem Publish (needs a publisher account; "publisher" in package.json must be its id):
rem   VS Code Marketplace:            npx @vscode/vsce publish --packagePath ..\controller-claude-<version>.vsix
rem   Open VSX (Antigravity, Cursor): npx ovsx publish ..\controller-claude-<version>.vsix -p <token>
cd /d "%~dp0"
if exist engine rmdir /s /q engine
if exist hooks rmdir /s /q hooks
mkdir engine hooks
copy /y ..\engine\*.py engine\ >nul
copy /y ..\engine\defaults.json engine\ >nul
copy /y ..\engine\SDL3.dll engine\ >nul
copy /y ..\engine\SDL3-LICENSE.txt engine\ >nul
xcopy /e /i /q ..\engine\ui engine\ui >nul
copy /y ..\hooks\menu-signal.py hooks\ >nul
copy /y ..\README.md README.md >nul
del /q ..\controller-claude-*.vsix 2>nul
call npx --yes @vscode/vsce package --out ..\
