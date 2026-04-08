"""Parse agentmark.cfg (INI-style) into profile dicts."""
import configparser
import platform
from pathlib import Path
from typing import Optional

from .config import ROOT

DEFAULT_CFG_PATH = ROOT / "agentmark.cfg"


def _detect_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "x86_64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    return machine


def load_config(path: Optional[Path] = None) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(
        interpolation=None,
        comment_prefixes=("#",),
        inline_comment_prefixes=("#",),
    )
    cfg_path = path or DEFAULT_CFG_PATH
    if cfg_path.exists():
        cfg.read(str(cfg_path))
    return cfg


def resolve_profile(
    cfg: configparser.ConfigParser,
    profile_name: Optional[str] = None,
    cli_threads: Optional[int] = None,
    cli_bind: Optional[str] = None,
    cli_cxx_flags: Optional[str] = None,
) -> dict:
    """Merge config file sections + CLI overrides into a single dict.

    Resolution order (later wins):
      1. [default] section
      2. [hardware.<arch>] section (auto-detected)
      3. [<profile_name>] section  (base / peak / custom)
      4. [portability] section (platform flags appended)
      5. CLI overrides (--threads, --bind, --cxx-flags)
    """
    result = {
        "threads": 0,
        "bind": "none",
        "warmup": 1,
        "runs": 3,
        "cxx_flags": "",
        "march": "native",
        "lto": "off",
        "portability_flags": "",
        "profile": profile_name or "default",
    }

    # 1. [default]
    if cfg.has_section("default"):
        for key in ("threads", "bind", "warmup", "runs"):
            if cfg.has_option("default", key):
                val = cfg.get("default", key).strip()
                if key in ("threads", "warmup", "runs"):
                    result[key] = int(val)
                else:
                    result[key] = val

    # 2. [hardware.<arch>]
    arch = _detect_arch()
    hw_section = f"hardware.{arch}"
    if cfg.has_section(hw_section):
        for key in ("cxx_flags", "threads", "bind", "march"):
            if cfg.has_option(hw_section, key):
                val = cfg.get(hw_section, key).strip()
                if key == "threads":
                    result[key] = int(val)
                else:
                    result[key] = val

    # 3. [profile_name] (base / peak / custom)
    if profile_name and cfg.has_section(profile_name):
        for key in ("cxx_flags", "march", "lto", "threads", "bind"):
            if cfg.has_option(profile_name, key):
                val = cfg.get(profile_name, key).strip()
                if key == "threads":
                    result[key] = int(val)
                else:
                    result[key] = val

    # 4. [portability] platform flags
    if cfg.has_section("portability"):
        plat = platform.system().lower()
        key = f"{plat}_flags"
        if cfg.has_option("portability", key):
            result["portability_flags"] = cfg.get("portability", key).strip()

    # 5. CLI overrides
    if cli_threads is not None:
        result["threads"] = cli_threads
    if cli_bind is not None:
        result["bind"] = cli_bind
    if cli_cxx_flags is not None:
        result["cxx_flags"] = cli_cxx_flags

    return result


def build_cmake_flags(profile: dict) -> list:
    """Convert a resolved profile into extra CMake arguments."""
    flags = []
    parts = []
    if profile.get("cxx_flags"):
        parts.append(profile["cxx_flags"])
    march = profile.get("march", "")
    if march:
        parts.append(f"-march={march}" if march != "native" or True else "-march=native")
    if profile.get("lto") == "on":
        parts.append("-flto")
    if profile.get("portability_flags"):
        parts.append(profile["portability_flags"])

    combined = " ".join(p for p in parts if p)
    if combined:
        flags.append(f"-DAGENTMARK_EXTRA_CXX_FLAGS={combined}")
    return flags
