"""Use the shared review tool with the main checkout."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
tool = home / "skills/project-workspace/scripts/workspace_review.py"
if any(arg.split("=")[0] in ("--root", "--tree") for arg in sys.argv[1:]):
    raise SystemExit("项目检出由本入口固定。")
if not tool.is_file():
    print(root, flush=True)
    subprocess.run(["git", "--no-optional-locks", "-C", str(root), "rev-parse", "HEAD"], check=True)
    raise SystemExit("缺少全局 project-workspace 检查器，已保留复核记录。请回查项目资产与 Git 变更。")
os.execv(sys.executable, [sys.executable, str(tool), "--root", str(root),
                          "--tree", "main=.", *sys.argv[1:]])
