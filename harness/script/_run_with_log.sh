#!/usr/bin/env bash
# Unified execution logger for Project Harness scripts (compact token-saving output by default).
set -euo pipefail

if [ "${1:-}" = "--protocol" ]; then
  if [ "$#" -lt 4 ] || [ "$3" != "--" ]; then
    echo "Usage: $0 --protocol check|legacy -- argv..." >&2
    exit 3
  fi
  PROTOCOL="$2"
  shift 3
  case "${PROTOCOL}" in
    check) exec "$@" ;;
    legacy) ;;
    *) echo "Unknown execution protocol" >&2; exit 3 ;;
  esac
fi

if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <script-path> [args...]" >&2
  exit 2
fi

TARGET="$1"
shift

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd -P)"
LOG_PREFIX=script/logs
if [ -f "${SCRIPT_DIR}/harness" ]; then
  REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd -P)"
  LOG_PREFIX=harness/script/logs
fi
LOG_DIR="${REPO_ROOT}/${LOG_PREFIX}"
if [ -L "${LOG_DIR}" ]; then
  echo "Refusing symlink log directory: ${LOG_DIR}" >&2
  exit 3
fi
mkdir -p "${LOG_DIR}"
if [ "${LOG_PREFIX}" = "harness/script/logs" ] && [ ! -e "${LOG_DIR}/.gitignore" ]; then
  (set -C; printf '*\n' > "${LOG_DIR}/.gitignore") 2>/dev/null || true
fi

RUN_STAMP="$(/usr/bin/python3 -I -c 'import datetime, uuid; print(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S") + "_" + uuid.uuid4().hex[:6])')"
FULL_SHA="$(git -C "${REPO_ROOT}" rev-parse --verify HEAD 2>/dev/null || echo nosha)"
SHORT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo nosha)"
STEM="$(basename "${TARGET}" | sed 's/\.[^.]*$//; s/[^A-Za-z0-9._-]/_/g')"
PREFIX="${LOG_DIR}/${RUN_STAMP}_${STEM}_${SHORT_SHA}"
LOG_FILE="${PREFIX}.log"
META_FILE="${PREFIX}.meta.json"
EVIDENCE_FILE="${PREFIX}.evidence.json"
DIRTY="$(/usr/bin/python3 -I - "${REPO_ROOT}" <<'PY'
import os, pathlib, re, subprocess, sys
root = pathlib.Path(sys.argv[1])
cp = subprocess.run(
    ["git", "-C", str(root), "status", "--porcelain", "-z", "--no-renames", "--untracked-files=normal"],
    capture_output=True,
)
if cp.returncode != 0:
    print("unknown")
    sys.exit(0)
signoff_files = {"docs/ACCEPTANCE.md", "docs/TASK_SEQUENCE.md", "docs/INDEX.md", "README.md", "docs/evidence/manifest.json"}
run_re = re.compile(r"^docs/test/runs/[A-Za-z0-9][A-Za-z0-9._-]*\.md$")
def allowed(path):
    if path in signoff_files or path.startswith(("docs/evidence/", "docs/assets/acceptance/", "script/logs/")):
        return True
    return bool(run_re.fullmatch(path)) and pathlib.Path(path).name not in ("_template.md", "README.md")
dirty = [os.fsdecode(e[3:]) for e in cp.stdout.split(b"\0") if e and not allowed(os.fsdecode(e[3:]))]
print("\n".join(dirty))
PY
)"

now() {
  /usr/bin/python3 -I -c 'import datetime; print(datetime.datetime.now(datetime.timezone.utc).isoformat())'
}
START_ISO="$(now)"

set +e
HARNESS_EVIDENCE_OUT="${EVIDENCE_FILE}" HARNESS_COMPANION_RUN_ID="${RUN_STAMP}" "${TARGET}" "$@" > "${LOG_FILE}" 2>&1
RC=$?
set -e

END_ISO="$(now)"
LOG_REL="${LOG_PREFIX}/$(basename "${LOG_FILE}")"
META_REL="${LOG_PREFIX}/$(basename "${META_FILE}")"
VERBOSE="${HARNESS_VERBOSE:-0}"

if [ "${VERBOSE}" = "1" ]; then
  if [ "${LOG_PREFIX}" = "harness/script/logs" ]; then
    cat "${LOG_FILE}" >&2
  else
    cat "${LOG_FILE}"
  fi
fi

SUMMARY_OUT="$(/usr/bin/python3 -I - "${META_FILE}" "${EVIDENCE_FILE}" "${REPO_ROOT}" "${TARGET}" "${RUN_STAMP}" "${FULL_SHA}" "${SHORT_SHA}" "${START_ISO}" "${END_ISO}" "${RC}" "${LOG_REL}" "${META_REL}" "${DIRTY}" "${VERBOSE}" "$@" <<'PY'
import datetime
import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import sys

(
    meta,
    evidence,
    root,
    target,
    run_id,
    sha,
    short_sha,
    start,
    end,
    rc_str,
    log,
    meta_rel,
    dirty,
    verbose,
    *args,
) = sys.argv[1:]
rc = int(rc_str)
root = pathlib.Path(root).resolve()
script = pathlib.Path(shutil.which(target) or target).resolve()
try:
    script = script.relative_to(root)
except ValueError:
    pass
duration = max(0, int((datetime.datetime.fromisoformat(end) - datetime.datetime.fromisoformat(start)).total_seconds() * 1000))
digest = hashlib.sha256()
log_path = root / log
with log_path.open("rb") as stream:
    for chunk in iter(lambda: stream.read(65536), b""):
        digest.update(chunk)

def env_tag(value):
    return value if re.fullmatch(r"[\w.-]{1,64}", value, re.ASCII) else ""

worktree_clean = not dirty
payload = {
    "run_id": run_id, "script": script.as_posix(), "args": args,
    "git_sha": sha, "short_sha": short_sha, "worktree_clean": worktree_clean,
    "started_at": start, "ended_at": end, "duration_ms": duration,
    "exit_code": rc, "log_file": log, "log_sha256": digest.hexdigest(),
    "env": {
        "os": platform.system().lower(), "arch": platform.machine(),
        "python": platform.python_version(),
        "app_env": env_tag(os.environ.get("HARNESS_ENV_TAG") or os.environ.get("APP_ENV", "")),
        "db_engine": env_tag(os.environ.get("DB_ENGINE", "")),
    },
}
for key, name in (("runtime", "HARNESS_RUNTIME"), ("browser", "HARNESS_BROWSER")):
    value = env_tag(os.environ.get(name, ""))
    if value:
        payload["env"][key] = value
evidence_path = pathlib.Path(evidence)
try:
    if evidence_path.is_file() and not evidence_path.is_symlink():
        extra = json.loads(evidence_path.read_text(encoding="utf-8"))
        if isinstance(extra, dict):
            for key, kind in (("counts", dict), ("assertions", list), ("exports", list),
                              ("acc_outcomes", dict), ("demand_outcomes", dict)):
                if isinstance(extra.get(key), kind):
                    payload[key] = extra[key]
except (OSError, ValueError):
    print("[run_with_log] WARN: invalid companion evidence", file=sys.stderr)
finally:
    evidence_path.unlink(missing_ok=True)

meta_path = pathlib.Path(meta)
temp_path = meta_path.with_suffix(".tmp")
temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
temp_path.replace(meta_path)

lines = [
    f"[run_with_log] exit={rc} duration_ms={duration} log={log}",
    f"[run_with_log] git_sha={short_sha} worktree_clean={str(worktree_clean).lower()} meta={meta_rel}",
]
counts = payload.get("counts")
if isinstance(counts, dict) and counts:
    parts = [f"{k}={counts[k]}" for k in ("executed", "passed_clean", "failed", "skipped", "flaky", "expected_fail", "total") if k in counts]
    if parts:
        lines.append("[run_with_log] counts: " + " ".join(parts))

if rc != 0 and verbose != "1":
    raw_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    fail_re = re.compile(r"(?:FAIL|ERROR|AssertionError|Traceback|Exception|✗|✘)", re.IGNORECASE)
    matched = [ln for ln in raw_lines if fail_re.search(ln)]
    if matched:
        excerpt = matched[-30:]
        lines.append(f"[run_with_log] failure excerpt ({len(excerpt)} matching line(s); full log: {log}):")
    else:
        excerpt = raw_lines[-40:]
        lines.append(f"[run_with_log] failure tail ({len(excerpt)} line(s); full log: {log}):")
    lines.extend("  " + ln for ln in excerpt)
    lines.append("[run_with_log] tip: re-run with HARNESS_VERBOSE=1 or read the log file for full output.")

print("\n".join(lines))
PY
)"

printf '%s\n' "${SUMMARY_OUT}"

if [ "${HARNESS_CREATE_RUN_RECORD:-0}" = "1" ] && [ -f "${REPO_ROOT}/script/harness_acceptance.py" ]; then
  RUN_SCOPE="${HARNESS_RUN_SCOPE:-${STEM}}"
  INIT_CMD=(/usr/bin/python3 -I "${REPO_ROOT}/script/harness_acceptance.py" init-run --workspace "${REPO_ROOT}" --meta "${META_REL}" --scope "${RUN_SCOPE}")
  if [ -n "${HARNESS_RUN_BATCH:-}" ]; then
    INIT_CMD+=(--batch "${HARNESS_RUN_BATCH}")
  fi
  if [ -n "${HARNESS_RUN_TASKS:-}" ]; then
    INIT_CMD+=(--tasks "${HARNESS_RUN_TASKS}")
  fi
  set +e
  INIT_OUT="$("${INIT_CMD[@]}" 2>&1)"
  INIT_RC=$?
  set -e
  if [ "${INIT_RC}" -eq 0 ]; then
    printf '%s\n' "${INIT_OUT}"
  else
    echo "[run_with_log] WARN: failed to create run record draft: ${INIT_OUT}" >&2
  fi
fi

exit "${RC}"
