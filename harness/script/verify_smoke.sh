#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
echo "[verify_smoke] Running Harness strict lint for 校园论文分析与协作平台..."
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd -P)"
if [ -x "${SCRIPT_DIR}/harness" ]; then
  REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd -P)"
  "${SCRIPT_DIR}/harness" lint --workspace "${REPO_ROOT}" --strict
else
  /usr/bin/python3 -I "${REPO_ROOT}/script/harness_lint.py" --workspace "${REPO_ROOT}" --strict
fi
echo "[verify_smoke] Smoke check passed."
