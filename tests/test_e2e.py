"""End-to-end test: build, run all benchmarks, verify all pass."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTMARK = ROOT / "agentmark.py"
PY = [sys.executable, str(AGENTMARK)]


class TestE2E(unittest.TestCase):
    """Run full pipeline; requires built benchmarks and data."""

    def test_run_all_pass(self):
        """Build, run with verify; expect all benchmarks to pass."""
        result = subprocess.run(
            [*PY, "run-all", "--skip-integrity", "--report", str(ROOT / "build" / "e2e_results.json")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(result.returncode, 0, f"run-all failed: {result.stderr}\n{result.stdout}")
        report_path = ROOT / "build" / "e2e_results.json"
        self.assertTrue(report_path.exists(), "Report JSON should be written")
        data = json.loads(report_path.read_text(encoding="utf-8"))
        summary = data.get("summary", {})
        total = summary.get("total", 0)
        passed = summary.get("passed", 0)
        self.assertGreater(total, 0, "At least one benchmark should run")
        self.assertEqual(passed, total, f"All {total} benchmarks should pass (passed={passed})")


class TestE2ERunOnly(unittest.TestCase):
    """E2E run-only (no build); use when build already exists."""

    def test_run_verify_pass(self):
        """Run and verify; expect exit 0 and all pass in report."""
        result = subprocess.run(
            [*PY, "run", "--skip-integrity", "--report", str(ROOT / "build" / "e2e_run_results.json")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        # If build missing, we may skip; otherwise must pass
        if result.returncode != 0 and "not built" in result.stdout + result.stderr:
            self.skipTest("Benchmarks not built; run build first")
        self.assertEqual(result.returncode, 0, f"run failed: {result.stderr}\n{result.stdout}")
        report_path = ROOT / "build" / "e2e_run_results.json"
        if report_path.exists():
            data = json.loads(report_path.read_text(encoding="utf-8"))
            summary = data.get("summary", {})
            self.assertEqual(summary.get("failed", 1), 0, "No benchmark should fail verification")
