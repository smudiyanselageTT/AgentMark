"""Unit tests for the AgentMark Python harness."""
import json
import tempfile
import unittest
from pathlib import Path

# Run from repo root so harness is importable
import sys
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness.config import ROOT as CONFIG_ROOT, GOLDEN_DIR, golden_path, BENCHMARKS
from harness.verifier import (
    parse_result_line,
    get_wall_ms,
    verify_output,
)
from harness.integrity import compute_manifest, seal, verify
from harness.reporter import _median, _p95, _normalized_score, report_single


class TestVerifier(unittest.TestCase):
    def test_parse_result_line_valid(self):
        line = '{"benchmark":"micro.noop","timing":{"wall_clock_ms":10.5},"verification":{}}'
        out = parse_result_line(line)
        self.assertIsNotNone(out)
        self.assertEqual(out.get("benchmark"), "micro.noop")
        self.assertEqual(out["timing"]["wall_clock_ms"], 10.5)

    def test_parse_result_line_multiline(self):
        stdout = "some log line\nanother\n" + '{"benchmark":"x","timing":{"wall_clock_ms":1.0}}'
        out = parse_result_line(stdout)
        self.assertIsNotNone(out)
        self.assertEqual(out["benchmark"], "x")

    def test_parse_result_line_invalid(self):
        self.assertIsNone(parse_result_line(""))
        self.assertIsNone(parse_result_line("not json"))

    def test_get_wall_ms(self):
        self.assertIsNone(get_wall_ms({}))
        self.assertIsNone(get_wall_ms({"timing": {}}))
        self.assertEqual(get_wall_ms({"timing": {"wall_clock_ms": 42.0}}), 42.0)

    def test_verify_output_match(self):
        golden = {"benchmark": "x", "verification": {"a": 1, "b": [2, 3]}}
        stdout = '{"benchmark":"x","verification":{"a":1,"b":[2,3]}}'
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(golden, f)
            path = Path(f.name)
        try:
            ok, errs = verify_output(stdout, path)
            self.assertTrue(ok, errs)
            self.assertEqual(errs, [])
        finally:
            path.unlink(missing_ok=True)

    def test_verify_output_mismatch(self):
        golden = {"verification": {"index_size": 100}}
        stdout = '{"verification":{"index_size": 200}}'
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(golden, f)
            path = Path(f.name)
        try:
            ok, errs = verify_output(stdout, path)
            self.assertFalse(ok)
            self.assertTrue(any("index_size" in e for e in errs))
        finally:
            path.unlink(missing_ok=True)

    def test_verify_output_no_golden(self):
        stdout = '{"verification":{"x":1}}'
        path = Path("/nonexistent/golden.json")
        ok, errs = verify_output(stdout, path)
        self.assertFalse(ok)
        self.assertTrue(any("not found" in e.lower() or "Golden" in e for e in errs))


class TestIntegrity(unittest.TestCase):
    def test_compute_manifest_structure(self):
        manifest = compute_manifest()
        self.assertIsInstance(manifest, dict)
        for k, v in manifest.items():
            self.assertIsInstance(k, str)
            self.assertIsInstance(v, str)
            self.assertEqual(len(v), 64)  # SHA-256 hex

    def test_seal_and_verify(self):
        from harness.config import SOURCE_MANIFEST
        orig_exists = SOURCE_MANIFEST.exists()
        seal()
        self.assertTrue(SOURCE_MANIFEST.exists())
        ok, errs = verify()
        self.assertTrue(ok, errs)


class TestConfig(unittest.TestCase):
    def test_golden_path(self):
        p = golden_path("micro", "noop")
        self.assertEqual(p, GOLDEN_DIR / "micro" / "noop.json")

    def test_benchmarks_structure(self):
        self.assertIn("micro", BENCHMARKS)
        self.assertIn("component", BENCHMARKS)
        self.assertIn("e2e", BENCHMARKS)
        self.assertIn("bench_noop", BENCHMARKS["micro"])


class TestReporter(unittest.TestCase):
    def test_median(self):
        self.assertEqual(_median([]), 0.0)
        self.assertEqual(_median([10.0]), 10.0)
        self.assertEqual(_median([1.0, 2.0, 3.0]), 2.0)
        self.assertEqual(_median([1.0, 2.0, 3.0, 4.0]), 2.5)

    def test_p95(self):
        self.assertEqual(_p95([]), 0.0)
        self.assertEqual(_p95([10.0]), 10.0)
        vals = list(range(1, 101))  # 1..100
        self.assertGreaterEqual(_p95(vals), 94)
        self.assertLessEqual(_p95(vals), 96)

    def test_normalized_score_uses_median(self):
        result = {"benchmark": "micro.noop", "timing": {"median_wall_ms": 5.0}, "metrics": {}}
        s = _normalized_score(result)
        self.assertGreater(s, 0)
        result["timing"]["wall_clock_ms"] = 5.0
        s2 = _normalized_score(result)
        self.assertEqual(s, s2)

    def test_report_single(self):
        line = report_single(
            {"benchmark": "x", "timing": {"wall_clock_ms": 12.5}},
            True,
            [],
        )
        self.assertIn("x", line)
        self.assertIn("PASS", line)
        self.assertIn("12.5", line)


if __name__ == "__main__":
    unittest.main()
