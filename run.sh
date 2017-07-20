#!/bin/sh
# macOS counterpart: NOT RUNTIME-VERIFIED until executed on a Mac.
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
[ -x .venv/bin/python ] || { echo "Run ./setup.sh first."; exit 1; }
[ "${1:-}" != full ] || { echo "This app has only one profile. Use ./run.sh or ./run.sh sample."; exit 1; }
case ${1:-} in ''|sample) ;; *) echo "Usage: ./run.sh [sample]"; exit 2;; esac
PEM_DATA_DIR=${PEM_DATA_DIR:-"$PWD/.runtime"}
export PEM_DATA_DIR MPLCONFIGDIR="$PEM_DATA_DIR/matplotlib"
if [ "${1:-}" = sample ]; then
  exec .venv/bin/python -m pem --sample --data-dir "$PEM_DATA_DIR"
fi
exec .venv/bin/python -m pem --data-dir "$PEM_DATA_DIR"
