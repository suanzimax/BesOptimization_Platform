#!/bin/zsh
set -eu
cd "${0:A:h}"
/usr/bin/shasum -a 256 -c SHA256SUMS
/usr/bin/python3 -B -c "from delivery import publish; from pathlib import Path; publish('SID4_Check.exe',Path('SID4_Check.exe').read_bytes(),'check')"
