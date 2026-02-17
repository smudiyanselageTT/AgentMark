"""Structural verification of benchmark output against golden files."""
import json
from pathlib import Path

from .config import GOLDEN_DIR


def _normalize_verification_value(val):
    """Ensure value is JSON-serializable and comparable (no floats in verification)."""
    if isinstance(val, list):
        return [_normalize_verification_value(v) for v in val]
    if isinstance(val, dict):
        return {k: _normalize_verification_value(v) for k, v in val.items()}
    if isinstance(val, (int, str, bool, type(None))):
        return val
    if isinstance(val, float):
        # Golden files should not contain floats in verification; if present, compare as repr
        return repr(val)
    return val


def verify_output(
    stdout: str,
    golden_path: Path,
) -> tuple[bool, list[str]]:
    """
    Compare benchmark stdout (single JSON line) verification block to golden file.
    Golden file can have verification block with optional "type"/"value" wrapper or direct values.
    Returns (passed, list of error messages).
    """
    errors = []
    try:
        # Last line is often the result JSON
        lines = [l.strip() for l in stdout.strip().splitlines() if l.strip()]
        if not lines:
            return False, ["No output"]
        data = json.loads(lines[-1])
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]
    out_verification = data.get("verification")
    if not out_verification:
        return False, ["Missing 'verification' in output"]
    if not golden_path.exists():
        return False, [f"Golden file not found: {golden_path}"]
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    golden_verification = golden.get("verification", golden)
    if isinstance(golden_verification.get("record_count"), dict):
        # Format: {"type": "exact", "value": 15000}
        for key, spec in golden_verification.items():
            if not isinstance(spec, dict) or "value" not in spec:
                continue
            expected = spec["value"]
            if key not in out_verification:
                errors.append(f"Missing key: {key}")
                continue
            actual = out_verification[key]
            if isinstance(expected, list) and isinstance(actual, list):
                if expected != actual:
                    errors.append(f"Mismatch {key}: expected {expected}, got {actual}")
            elif expected != actual:
                errors.append(f"Mismatch {key}: expected {expected}, got {actual}")
    else:
        # Direct value format: same keys, exact match
        for key, expected in golden_verification.items():
            if key not in out_verification:
                errors.append(f"Missing key: {key}")
                continue
            actual = out_verification[key]
            if isinstance(expected, list) and isinstance(actual, list):
                if expected != actual:
                    errors.append(f"Mismatch {key}: expected {expected}, got {actual}")
            elif expected != actual:
                errors.append(f"Mismatch {key}: expected {expected}, got {actual}")
    return len(errors) == 0, errors


def parse_result_line(stdout: str) -> dict | None:
    """Parse the last JSON line from stdout into a result dict."""
    try:
        lines = [l.strip() for l in stdout.strip().splitlines() if l.strip()]
        if not lines:
            return None
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        return None


def get_wall_ms(result: dict) -> float | None:
    """Extract wall_clock_ms from a parsed result. Returns None if missing."""
    timing = result.get("timing") if isinstance(result.get("timing"), dict) else {}
    if not timing:
        return None
    return timing.get("wall_clock_ms")
