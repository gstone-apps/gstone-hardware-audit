#!/usr/bin/env bash
# Launch the gStone Hardware Audit collector from this folder.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="${ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
export GSTONE_COLLECTOR_ROOT="${ROOT}"
if ! python3 -c "import PySide6" >/dev/null 2>&1; then
  echo "This collector needs Python 3 and PySide6."
  exit 1
fi
exec python3 -m gstone_hardware_audit --collect "$@"
