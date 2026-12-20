#!/usr/bin/env bash
#
# Serve the documentation locally with live reload.
#
# Usage:
#   scripts/serve-docs.sh [--lang ja] [--host 127.0.0.1] [--port 8000]
#
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec uv run --frozen python -m docs_site serve "$@"
