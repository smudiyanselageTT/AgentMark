"""Collect machine and compiler info for reports."""
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import ROOT, BUILD_DIR


def collect(profile: Optional[dict] = None) -> dict:
    """Collect machine and build info, including optional profile configuration."""
    info = {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "processor": platform.processor() or platform.machine(),
        "python_version": sys.version.split()[0],
    }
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
                info["cxx_compiler"] = line.split("=", 1)[1].strip()
            elif line.startswith("CMAKE_CXX_COMPILER_VERSION:"):
                info["cxx_compiler_version"] = line.split("=", 1)[1].strip()
            elif line.startswith("AGENTMARK_EXTRA_CXX_FLAGS:"):
                info["extra_cxx_flags"] = line.split("=", 1)[1].strip()
            elif line.startswith("CMAKE_BUILD_TYPE:"):
                info["cmake_build_type"] = line.split("=", 1)[1].strip()

    if profile:
        info["config"] = {
            "profile": profile.get("profile", "default"),
            "threads": profile.get("threads", 0),
            "bind": profile.get("bind", "none"),
            "cxx_flags": profile.get("cxx_flags", ""),
            "march": profile.get("march", ""),
            "lto": profile.get("lto", "off"),
        }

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
