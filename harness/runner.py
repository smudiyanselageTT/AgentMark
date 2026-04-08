"""Benchmark execution: run executables and capture stdout."""
import os
import subprocess
from pathlib import Path
from typing import Optional

from .config import BUILD_DIR, DATA_DIR


def _build_env(
    threads: Optional[int] = None,
    bind: Optional[str] = None,
    min_duration: Optional[int] = None,
    size: Optional[str] = None,
    extra_env: Optional[dict] = None,
) -> dict:
    """Build environment dict with AgentMark runtime variables."""
    env = os.environ.copy()
    if threads is not None:
        env["AGENTMARK_THREADS"] = str(threads)
    if bind is not None:
        env["AGENTMARK_BIND_CPU"] = bind
    if min_duration is not None and min_duration > 0:
        env["AGENTMARK_MIN_DURATION_SEC"] = str(min_duration)
    if size is not None:
        env["AGENTMARK_SIZE"] = size
    if extra_env:
        env.update(extra_env)
    return env


def run_benchmark(
    executable: Path,
    timeout_seconds: int = 300,
    cwd: Optional[Path] = None,
    env: Optional[dict] = None,
    threads: Optional[int] = None,
    bind: Optional[str] = None,
    min_duration: Optional[int] = None,
    size: Optional[str] = None,
) -> tuple:
    """
    Run a benchmark executable. Returns (success, stdout, stderr, returncode).

    If *threads* or *bind* are provided they are injected as
    AGENTMARK_THREADS / AGENTMARK_BIND_CPU environment variables so that the
    C++ benchmark can read them via agentmark::get_thread_config().
    """
    cwd = cwd or BUILD_DIR
    run_env = _build_env(threads, bind, min_duration, size, env)
    try:
        result = subprocess.run(
            [str(executable)],
            cwd=str(cwd),
            env=run_env,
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
