"""Isolated CLI integration test. Synthetic probe responses only test harness behavior."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROBE = """
import json, os
from pathlib import Path
case = os.environ["HARNESS_CASE"]
rule, rev = os.environ["HARNESS_RULE"].split("@")
passed = case in Path("observations").read_text().splitlines()
print(json.dumps(dict(rule=rule, rev=rev, case=case, exit=int(not passed), entry="fixture",
    evidence="observations", observed=dict(assertion="fixture contains " + case),
    build=os.environ["HARNESS_BUILD_ID"], spec_rev=os.environ["HARNESS_SPEC_REV"])))
raise SystemExit(int(not passed))
"""


def exercise(root):
    def run(*args, failure=None):
        proc = subprocess.run([str(root / "harness/script/harness"), *args, "--json"], cwd=root,
                              text=True, capture_output=True)
        output = proc.stdout + proc.stderr
        if failure is None:
            assert proc.returncode == 0, output[:650]
        else:
            assert proc.returncode != 0 and failure in output, output[:650]
        return output

    shutil.copytree(ROOT / "docs", root / "docs")
    shutil.copytree(ROOT / "harness/script", root / "harness/script",
                    ignore=shutil.ignore_patterns("logs", "__pycache__"))
    shutil.copy(ROOT / "harness/progress-log.md", root / "harness")
    config = json.loads((ROOT / "harness/config.json").read_text())
    for binding in config["modules"].values():
        if isinstance(binding, str):
            (root / binding).mkdir(parents=True, exist_ok=True)
    records = [row for row in config["checks"] if "s4_probe.py" in " ".join(row["argv"])]
    assert len(records) == 4
    for row in records:
        row["argv"] = [sys.executable, "-c", PROBE]
    config["checks"] = records
    config["build_inputs"] = ["docs/**"]
    (root / "harness/config.json").write_text(json.dumps(config))
    sequence = root / "harness/TASK_SEQUENCE.md"
    prefix = (ROOT / "harness/TASK_SEQUENCE.md").read_text().split("| GAP-01 |")[0]
    def register(alternates):
        sequence.write_text(prefix + """| GAP-91 | OPEN | CLI | - |
| GAP-92 | OPEN | WIP | - |

## 切片

| 切片 | GAP | 刻度 | 状态 | 基本流 | 备用流 | 范围 | start_build_id | spec_rev | 回退点 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S91 | GAP-91 | L1 | OPEN | CLI | """ + json.dumps(alternates) + """ | REQ-009@v1 | - | - | - |
| S92 | GAP-92 | L1 | OPEN | WIP | [] | REQ-009@v1 | - | - | - |
""")

    bind = ("bind", "S91", "--gap", "GAP-91", "--scope", "REQ-009@v1")
    for bad in ("invalid", [""], [1]):
        register(bad)
        run(*bind, failure="basic flow")
    register(["A", "B", "C", "D", "E", "F"])
    run(*bind)
    run("bind", "S92", "--gap", "GAP-92", "--scope", "REQ-009@v1", failure="WIP=1")
    run("close", "S91", failure="coverage is 0/4")
    observations = root / "observations"
    observations.write_text("\n".join(row["case"] for row in records))
    for i, row in enumerate(records):
        run("check", row["rule"], "--case", row["case"])
        if i < 3:
            run("close", "S91", failure=f"coverage is {i + 1}/4")
    # A failing attempt on a different build must block that build only.
    probe_input = root / "docs/fixture.txt"
    probe_input.write_text("failure")
    observations.write_text("")
    run("check", records[0]["rule"], "--case", records[0]["case"], failure='"exit":1')
    run("close", "S91", failure="failing or incomplete")
    probe_input.unlink()
    run("close", "S91")
    assert "| S91 | GAP-91 | L1 | DONE |" in sequence.read_text()
    print("PASS 6 alternates, malformed input, WIP, 0–3/4 blocked, failure blocked, 4/4 closed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory).resolve())
