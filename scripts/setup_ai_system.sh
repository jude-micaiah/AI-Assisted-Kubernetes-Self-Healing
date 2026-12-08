#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
python -m pip install -r requirements-ai.txt
python -m compileall -q src/self_healing
echo 'AI implementation installed. Live integration testing remains.'
