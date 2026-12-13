"""Run exactly the named S2/P2 application scenario against isolated PG 18 and MongoDB 7.0."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

SCENARIOS = {
    "formal-submission-snapshot": "test_formal_submission_snapshot",
    "continuous-review-queue": "test_continuous_review_queue",
    "secretary-realtime-export": "test_secretary_realtime_export",
}


def main():
    root, rule, case, build, revision = sys.argv[1:]
    name, rev = rule.split("@")
    target = f"backend/tests/test_reviews.py::{SCENARIOS[case]}"
    base = dict(rule=name, rev=rev, case=case, build=build, spec_rev=revision, entry=target)

    def emit(code, reason):
        observed = {"status": reason}
        if code != 3:
            observed.update(executed=1, assertion=target)
        print(json.dumps(dict(base, exit=code, observed=observed, evidence=reason)))
        return code

    if (not all(os.getenv(key) for key in ("TEST_DATABASE_URL", "TEST_MONGO_URL"))
            or os.getenv("TEST_REQUIRE_MONGO") != "1"):
        return emit(3, "isolated test database settings required")
    with TemporaryDirectory() as directory:
        xml = Path(directory) / "pytest.xml"
        try:
            proc = subprocess.run(
                [str(Path(root) / "backend/.venv/bin/python"), "-m", "pytest", "-q", target, f"--junitxml={xml}"],
                cwd=root,
                capture_output=True,
                timeout=240,
            )
            cases = ElementTree.parse(xml).findall(".//testcase")
        except (OSError, subprocess.TimeoutExpired, ElementTree.ParseError):
            return emit(3, "test runner or report unavailable")
        if (len(cases) != 1 or cases[0].get("name") != SCENARIOS[case]
                or cases[0].find("skipped") is not None or cases[0].find("error") is not None):
            return emit(3, "scenario missing, skipped, or setup failed")
        if cases[0].find("failure") is not None:
            return emit(2, "scenario assertion failed")
        if proc.returncode:
            return emit(3, "pytest incomplete")
        return emit(0, "one named scenario passed")


if __name__ == "__main__":
    sys.exit(main())
