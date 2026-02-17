"""Collect machine and compiler info for reports."""
import json
import platform
import subprocess
import sys
from pathlib import Path

from .config import ROOT, BUILD_DIR


def collect() -> dict:
    """Collect machine and build info."""
    info = {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "python_version": sys.version.split()[0],
    }
    # CPU count
    try:
        import os
        info["cpu_count"] = os.cpu_count() or 0
    except Exception:
        info["cpu_count"] = 0
    # Compiler from CMake cache if build exists
    cache = BUILD_DIR / "CMakeCache.txt"
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            if line.startswith("CMAKE_CXX_COMPILER:"):
                info["cxx_compiler"] = line.split(":", 1)[1].strip()
                break
            if line.startswith("CMAKE_CXX_COMPILER_VERSION:"):
                info["cxx_compiler_version"] = line.split(":", 1)[1].strip()
                break
    return info


def get_compiler_version(compiler_path: str) -> str:
    """Run compiler --version and return first line."""
    try:
        out = subprocess.run(
            [compiler_path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if out.returncode == 0 and out.stdout:
            return out.stdout.splitlines()[0].strip()
    except Exception:
        pass
    return ""

