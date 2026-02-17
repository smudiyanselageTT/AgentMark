"""Benchmark execution: run executables and capture stdout."""
import subprocess
from pathlib import Path

from .config import BUILD_DIR, DATA_DIR


def run_benchmark(
    executable: Path,
    timeout_seconds: int = 300,
    cwd: Path | None = None,
    env: dict | None = None,
) -> tuple[bool, str, str, int]:
    """
    Run a benchmark executable. Returns (success, stdout, stderr, returncode).
    """
    cwd = cwd or BUILD_DIR
    try:
        result = subprocess.run(
            [str(executable)],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        return (
            result.returncode == 0,
            result.stdout or "",
            result.stderr or "",
            result.returncode,
        )
    except subprocess.TimeoutExpired:
        return False, "", "Timeout", -1
    except FileNotFoundError:
        return False, "", f"Executable not found: {executable}", -1
    except Exception as e:
        return False, "", str(e), -1
