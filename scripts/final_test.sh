#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m self_healing.main train
python -m self_healing.main once
echo 'Initial checks completed; run monitor for sustained observations and fault experiments.'
