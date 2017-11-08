@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  exit /b 1
)
set "MODE=%~1"
if "%MODE%"=="" set "MODE=fast"
set "PIP_NO_INDEX=1"
if not defined PEM_DATA_DIR set "PEM_DATA_DIR=%CD%\.runtime"
set "MPLCONFIGDIR=%PEM_DATA_DIR%\matplotlib"
if /i "%MODE%"=="fast" goto fast
if /i "%MODE%"=="full" goto full
echo Usage: verify.bat [fast^|full]
exit /b 2
:fast
.venv\Scripts\python.exe -m ruff check pem tests scripts || exit /b 1
.venv\Scripts\python.exe -m mypy || exit /b 1
.venv\Scripts\python.exe -m pytest --ignore=tests/test_smoke.py --ignore=tests/test_offline_e2e.py --ignore=tests/test_setup_scripts.py --ignore=tests/test_startup.py --ignore=tests/test_rows.py --ignore=tests/test_feedback.py --ignore=tests/test_ui.py --ignore=tests/test_ui_core.py --ignore=tests/test_crash.py --ignore=tests/test_import_ui.py --ignore=tests/test_import_crash.py --ignore=tests/test_planning_ui.py --ignore=tests/test_report_ui.py --ignore=tests/test_backup_ui.py --ignore=tests/test_backup_crash.py --ignore=tests/test_timeouts.py --ignore=tests/test_db.py --ignore=tests/test_boundaries.py --ignore=tests/test_accessibility.py || exit /b 1
exit /b 0
:full
call "%~dp0verify.bat" fast || exit /b 1
.venv\Scripts\python.exe -m pytest tests/test_smoke.py tests/test_offline_e2e.py tests/test_setup_scripts.py tests/test_startup.py tests/test_rows.py tests/test_feedback.py tests/test_ui.py tests/test_ui_core.py tests/test_crash.py tests/test_import_ui.py tests/test_import_crash.py tests/test_planning_ui.py tests/test_report_ui.py tests/test_backup_ui.py tests/test_backup_crash.py tests/test_timeouts.py tests/test_db.py tests/test_boundaries.py tests/test_accessibility.py -q || exit /b 1
exit /b 0
