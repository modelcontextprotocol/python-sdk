#!/usr/bin/env bash
#
# Build this checkout's documentation into `site/`, in every language.
#
# docs-preview.yml and scripts/build-docs.sh run this script from whichever
# branch they build, so its path and its output directory must not change.
#
# Usage:
#   scripts/docs/build.sh [--lang en]
#
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
exec uv run --frozen python -m docs_site build "$@"
