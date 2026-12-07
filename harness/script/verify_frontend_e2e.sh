#!/usr/bin/env bash
# Single-entry tiered Playwright E2E verifier for 校园论文分析与协作平台 (G2 + G3).
# Hardened against AUD-003, AUD-004, AUD-005, AUD-008, AUD-009.
# Usage: ./script/verify_frontend_e2e.sh [smoke|core|deep]
set -euo pipefail

TIER="${1:-smoke}"
case "${TIER}" in
  smoke)
    GREP_EXPR='@smoke(?![A-Za-z0-9_-])'
    EXTRA_ARGS="--max-failures=1"
    BUDGET_MS="${HARNESS_TARGET_BUDGET_SMOKE_MS:-60000}"
    ;;
  core)
    GREP_EXPR='@(?:smoke|core)(?![A-Za-z0-9_-])'
    EXTRA_ARGS=""
    BUDGET_MS="${HARNESS_TARGET_BUDGET_CORE_MS:-300000}"
    ;;
  deep)
    GREP_EXPR='@(?:smoke|core|deep)(?![A-Za-z0-9_-])'
    EXTRA_ARGS=""
    BUDGET_MS="${HARNESS_TARGET_BUDGET_DEEP_MS:-600000}"
    ;;
  *)
    echo "Usage: $0 [smoke|core|deep]" >&2
    exit 2
    ;;
esac

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
DEFAULT_FRONTEND_DIR=frontend
DEFAULT_PKG_MANAGER=pnpm
FRONTEND_DIR="${HARNESS_FRONTEND_DIR:-${DEFAULT_FRONTEND_DIR}}"
PKG_MANAGER="${HARNESS_PKG_MANAGER:-${DEFAULT_PKG_MANAGER}}"
FRONTEND_PORT="${HARNESS_FRONTEND_PORT:-5173}"
BASE_URL="${HARNESS_BASE_URL:-http://127.0.0.1:${FRONTEND_PORT}}"
PW_RETRIES="${PW_RETRIES:-0}"
PW_REUSE_SERVER="${PW_REUSE_SERVER:-false}"
PW_FAIL_ON_FLAKY="${PW_FAIL_ON_FLAKY:-false}"
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd -P)"
GATE_SCRIPT="${SCRIPT_DIR}/pw_report_gate.py"
STRUCTURED=0
if [ -f "${SCRIPT_DIR}/harness" ]; then
  if [ -n "${HARNESS_BUILD_ID:-}" ] && [ -n "${HARNESS_SPEC_REV:-}" ] && [ -n "${HARNESS_RULE:-}" ]; then
    STRUCTURED=1
    exec 3>&1 1>&2
  fi
  REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd -P)"
fi

if [ "${FRONTEND_DIR}" = "." ]; then
  WORK_DIR="${REPO_ROOT}"
else
  WORK_DIR="${REPO_ROOT}/${FRONTEND_DIR}"
fi

now_ms() {
  /usr/bin/python3 -I -c "import time; print(int(time.time() * 1000))"
}

run_pw() {
  if [ -n "${HARNESS_PW_BIN:-}" ]; then
    "${HARNESS_PW_BIN}" "$@"
  else
    case "${PKG_MANAGER}" in
      pnpm) pnpm exec playwright "$@" ;;
      yarn) yarn playwright "$@" ;;
      npm)  npx --no-install playwright "$@" ;;
      *)    echo "[verify_frontend_e2e] Unsupported package manager: ${PKG_MANAGER}" >&2; return 2 ;;
    esac
  fi
}

LOG_DIR="${SCRIPT_DIR}/logs"
if [ -L "${LOG_DIR}" ]; then
  echo "Refusing symlink log directory: ${LOG_DIR}" >&2
  exit 3
fi
mkdir -p "${LOG_DIR}"
if [ -f "${SCRIPT_DIR}/harness" ] && [ ! -e "${LOG_DIR}/.gitignore" ]; then
  (set -C; printf '*\n' > "${LOG_DIR}/.gitignore") 2>/dev/null || true
fi
RUN_STAMP="${HARNESS_COMPANION_RUN_ID:-}"
if [[ ! "${RUN_STAMP}" =~ ^[0-9]{8}-[0-9]{6}_[0-9a-f]{6}$ ]]; then
  RUN_STAMP="$(/usr/bin/python3 -I -c 'import datetime, uuid; print(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6])')"
fi
FULL_SHA="$(git -C "${REPO_ROOT}" rev-parse HEAD 2>/dev/null || echo nosha)"
SHORT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo nosha)"
REPORT_FILE="${LOG_DIR}/${RUN_STAMP}_pw_${TIER}_${SHORT_SHA}.report.json"
SUMMARY_FILE="${LOG_DIR}/${RUN_STAMP}_pw_${TIER}_${SHORT_SHA}.summary.json"
LIST_FILE="${LOG_DIR}/${RUN_STAMP}_pw_${TIER}_${SHORT_SHA}.list.tmp"
COUNT_FILE="${LOG_DIR}/${RUN_STAMP}_pw_${TIER}_${SHORT_SHA}.count.tmp"

RUN_BINDING=(--git-sha "${FULL_SHA}" --run-id "${RUN_STAMP}")
DIRTY="$(git -C "${REPO_ROOT}" status --porcelain --untracked-files=normal -- . ':!docs/ACCEPTANCE.md' ':!docs/TASK_SEQUENCE.md' ':!README.md' ':!docs/evidence' ':!docs/assets/acceptance' ':!script/logs' 2>/dev/null || echo unknown)"
if [ -n "${DIRTY}" ]; then
  RUN_BINDING+=(--worktree-dirty)
fi

on_exit() {
  local rc=$?
  rm -f "${LIST_FILE}" "${COUNT_FILE}"
  if [ "${rc}" -ne 0 ] && [ ! -f "${SUMMARY_FILE}" ]; then
    /usr/bin/python3 -I "${GATE_SCRIPT}" check-report --tier "${TIER}" \
      --report "${REPORT_FILE}.missing" --pw-exit-code "${rc}" \
      --out-summary "${SUMMARY_FILE}" "${RUN_BINDING[@]}" >/dev/null 2>&1 || true
  fi
  if [ "${STRUCTURED}" = "1" ]; then
    trap - EXIT
    set +e
    /usr/bin/python3 -I "${GATE_SCRIPT}" probe-result --summary "${SUMMARY_FILE}" --raw-exit "${rc}" >&3
    exit "$?"
  fi
}
trap on_exit EXIT
rm -f "${REPORT_FILE}"
if [ ! -d "${WORK_DIR}" ]; then
  echo "[verify_frontend_e2e] ERROR: frontend directory not found: ${WORK_DIR}" >&2
  exit 1
fi

# Phase 1: Environment & strict 4-dimension + origin server-reuse verification (AUD-005)
T_ENV_START="$(now_ms)"
if [ "${PW_REUSE_SERVER}" = "true" ]; then
  if [ -n "${CI:-}" ]; then
    echo "[verify_frontend_e2e] ERROR: CI forbids reusing an unverified existing server (PW_REUSE_SERVER=true)." >&2
    exit 1
  fi
  if [ -z "${HARNESS_HEALTH_URL:-}" ] && [ -z "${HARNESS_HEALTH_FILE:-}" ]; then
    echo "[verify_frontend_e2e] ERROR: PW_REUSE_SERVER=true requires HARNESS_HEALTH_URL to verify env/workspace/version/db/origin isolation." >&2
    exit 1
  fi
  REUSE_ARGS=(--expected-workspace "${REPO_ROOT}" --expected-sha "${FULL_SHA}" --base-url "${BASE_URL}")
  if [ -n "${HARNESS_HEALTH_FILE:-}" ]; then
    REUSE_ARGS+=(--health-file "${HARNESS_HEALTH_FILE}")
  else
    REUSE_ARGS+=(--health-url "${HARNESS_HEALTH_URL}")
  fi
  /usr/bin/python3 -I "${GATE_SCRIPT}" verify-reuse "${REUSE_ARGS[@]}"
fi
T_ENV_END="$(now_ms)"
ENV_STARTUP_MS=$((T_ENV_END - T_ENV_START))

# Phase 2: Optional deterministic test data / auth setup
T_SETUP_START="$(now_ms)"
if [ -n "${HARNESS_DATA_SETUP_CMD:-}" ]; then
  sh -c "${HARNESS_DATA_SETUP_CMD}"
fi
T_SETUP_END="$(now_ms)"
DATA_SETUP_MS=$((T_SETUP_END - T_SETUP_START))

# Sanitize external Playwright reporter env vars so G2/G3 cannot be hijacked (AUD-004)
unset PLAYWRIGHT_JSON_OUTPUT_FILE PLAYWRIGHT_JSON_OUTPUT_NAME PLAYWRIGHT_JSON_OUTPUT_DIR PLAYWRIGHT_REPORTER PLAYWRIGHT_TEST_REPORTER PLAYWRIGHT_JUNIT_OUTPUT_FILE

# Shared config flag across BOTH G2 discovery and execution (AUD-008)
CONFIG_ARGS=()
if [ -n "${HARNESS_PW_CONFIG:-}" ]; then
  CONFIG_ARGS=(--config "${HARNESS_PW_CONFIG}")
fi

# Phase 3 (G2): Native Playwright test discovery check (forbids 0-test match)
cd "${WORK_DIR}"
set +e
run_pw test --list --grep "${GREP_EXPR}" ${CONFIG_ARGS[@]+"${CONFIG_ARGS[@]}"} > "${LIST_FILE}" 2>&1
LIST_RC=$?
set -e
if [ "${LIST_RC}" -ne 0 ]; then
  cat "${LIST_FILE}" >&2
  echo "[verify_frontend_e2e:G2] ERROR: Playwright test discovery failed (exit=${LIST_RC})." >&2
  exit "${LIST_RC}"
fi
/usr/bin/python3 -I "${GATE_SCRIPT}" check-list --tier "${TIER}" --file "${LIST_FILE}" --count-out "${COUNT_FILE}"
DISCOVERED_COUNT="$(cat "${COUNT_FILE}" 2>/dev/null || echo 0)"

# Phase 4: Execute Playwright with isolated native JSON reporter & default retries=0
T_RUN_START="$(now_ms)"
set +e
PW_ARGS=(test --grep "${GREP_EXPR}" --retries="${PW_RETRIES}" --reporter=list,json)
if [ "${#CONFIG_ARGS[@]}" -gt 0 ]; then
  PW_ARGS+=("${CONFIG_ARGS[@]}")
fi
if [ -n "${EXTRA_ARGS}" ]; then
  PW_ARGS+=("${EXTRA_ARGS}")
fi
HARNESS_CAPTURE_ACCEPTANCE="${HARNESS_CAPTURE_ACCEPTANCE:-1}" \
  PLAYWRIGHT_JSON_OUTPUT_FILE="${REPORT_FILE}" PLAYWRIGHT_JSON_OUTPUT_NAME="${REPORT_FILE}" run_pw "${PW_ARGS[@]}"
PW_RC=$?
set -e
T_RUN_END="$(now_ms)"
WALL_TEST_MS=$((T_RUN_END - T_RUN_START))

# Phase 5 (G3): Structured report freshness, Flaky/xfail separation & unified 5-dim timing/budget gate
GATE_ARGS=(
  check-report
  --report "${REPORT_FILE}"
  --tier "${TIER}"
  --pw-exit-code "${PW_RC}"
  --env-startup-ms "${ENV_STARTUP_MS}"
  --data-setup-ms "${DATA_SETUP_MS}"
  --wall-test-ms "${WALL_TEST_MS}"
  --budget-ms "${BUDGET_MS}"
  --started-after-ms "${T_RUN_START}"
  --expected-min-discovered "${DISCOVERED_COUNT}"
  --out-summary "${SUMMARY_FILE}"
  "${RUN_BINDING[@]}"
  --artifacts-dir "${LOG_DIR}/attachments_${RUN_STAMP}"
)
if [ "${PW_FAIL_ON_FLAKY}" = "true" ]; then
  GATE_ARGS+=(--fail-on-flaky)
fi

set +e
/usr/bin/python3 -I "${GATE_SCRIPT}" "${GATE_ARGS[@]}"
GATE_RC=$?
set -e

echo "[verify_frontend_e2e] summary=${SUMMARY_FILE} pw_rc=${PW_RC} gate_rc=${GATE_RC}"
if [ "${PW_RC}" -ne 0 ]; then
  exit "${PW_RC}"
fi
exit "${GATE_RC}"
