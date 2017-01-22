@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" goto online
if /i "%~1"=="offline" goto offline
echo Usage: setup.bat [offline]
exit /b 2
:online
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\setup.ps1"
exit /b %ERRORLEVEL%
:offline
powershell -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\setup.ps1" -Offline
exit /b %ERRORLEVEL%
