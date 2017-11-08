#!/bin/sh
# macOS counterpart: NOT RUNTIME-VERIFIED until executed on a Mac.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
[ -x .venv/bin/python ] || { echo "Run ./setup.sh first."; exit 1; }
mode=${1:-fast}
export PIP_NO_INDEX=1
PEM_DATA_DIR=${PEM_DATA_DIR:-"$PWD/.runtime"}
export PEM_DATA_DIR MPLCONFIGDIR="$PEM_DATA_DIR/matplotlib"
case "$mode" in
  fast)
    .venv/bin/python -m ruff check pem tests scripts
    .venv/bin/python -m mypy
    .venv/bin/python -m pytest --ignore=tests/test_smoke.py --ignore=tests/test_offline_e2e.py --ignore=tests/test_setup_scripts.py --ignore=tests/test_startup.py --ignore=tests/test_rows.py --ignore=tests/test_feedback.py --ignore=tests/test_ui.py --ignore=tests/test_ui_core.py --ignore=tests/test_crash.py --ignore=tests/test_import_ui.py --ignore=tests/test_import_crash.py --ignore=tests/test_planning_ui.py --ignore=tests/test_report_ui.py --ignore=tests/test_backup_ui.py --ignore=tests/test_backup_crash.py --ignore=tests/test_timeouts.py --ignore=tests/test_db.py --ignore=tests/test_boundaries.py --ignore=tests/test_accessibility.py
    ;;
  full)
    ./verify.sh fast
    .venv/bin/python -m pytest tests/test_smoke.py tests/test_offline_e2e.py tests/test_setup_scripts.py tests/test_startup.py tests/test_rows.py tests/test_feedback.py tests/test_ui.py tests/test_ui_core.py tests/test_crash.py tests/test_import_ui.py tests/test_import_crash.py tests/test_planning_ui.py tests/test_report_ui.py tests/test_backup_ui.py tests/test_backup_crash.py tests/test_timeouts.py tests/test_db.py tests/test_boundaries.py tests/test_accessibility.py -q
    ;;
  *) echo "Usage: ./verify.sh [fast|full]"; exit 2;;
esac
