#!/usr/bin/env bash
# Launch gStone Hardware Audit from this folder.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
export PYTHONPATH="${ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
exec python3 -m gstone_hardware_audit "$@"
