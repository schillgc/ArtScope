#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "python3 not found. Install Python 3.10+ and retry." >&2
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "==> creating virtualenv"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "==> installing artscope (editable, zero required deps)"
pip install --quiet --upgrade pip
pip install --quiet -e .

echo "==> initializing local data (offline)"
export ARTSCOPE_ENABLE_NETWORK=0
artscope init
artscope doctor

cat <<'EOF'

ArtScope is installed. Activate the venv in new shells with:

    source .venv/bin/activate

Then:

    artscope init
    artscope research artist --artist "Hilma af Klint" --offline
EOF