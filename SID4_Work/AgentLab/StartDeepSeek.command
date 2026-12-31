#!/bin/zsh
cd "$(dirname "$0")" || exit 1
PYTHON=/opt/miniconda3/bin/python
[[ -x "$PYTHON" ]] || PYTHON=python3
exec "$PYTHON" -B server.py --open --deepseek --port 8771
