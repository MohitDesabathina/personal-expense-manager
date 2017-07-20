@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  exit /b 1
)
if /i "%~1"=="full" (
  echo This app has only one profile. Use run.bat or run.bat sample.
  exit /b 1
)
if not "%~1"=="" if /i not "%~1"=="sample" (
  echo Usage: run.bat [sample]
  exit /b 2
)
if not defined PEM_DATA_DIR set "PEM_DATA_DIR=%CD%\.runtime"
set "MPLCONFIGDIR=%PEM_DATA_DIR%\matplotlib"
if /i "%~1"=="sample" (
  .venv\Scripts\python.exe -m pem --sample --data-dir "%PEM_DATA_DIR%"
) else (
  .venv\Scripts\python.exe -m pem --data-dir "%PEM_DATA_DIR%"
)
exit /b %ERRORLEVEL%
