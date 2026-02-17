"""Source integrity: SHA-256 manifest and verification."""
import hashlib
import json
from pathlib import Path

from .config import ROOT, SOURCE_EXTENSIONS, SOURCE_MANIFEST


def _source_files() -> list[Path]:
    """All tracked source files under ROOT."""
    out = []
    for ext in SOURCE_EXTENSIONS:
        out.extend(ROOT.rglob(f"*{ext}"))
    # Exclude build and third-party
    exclude = ("build", "_deps", "third_party", ".git")
    return sorted(
        p for p in out
        if not any(part in p.parts for part in exclude)
    )


def compute_manifest() -> dict[str, str]:
    """Compute SHA-256 for each source file. Keys are paths relative to ROOT."""
    manifest = {}
    for path in _source_files():
        rel = path.relative_to(ROOT)
        key = str(rel).replace("\\", "/")
        h = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest[key] = h
    return manifest


def seal() -> None:
    """Write current source hashes to SOURCE_MANIFEST."""
    SOURCE_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    manifest = compute_manifest()
    SOURCE_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def verify() -> tuple[bool, list[str]]:
    """
    Verify current source tree against SOURCE_MANIFEST.
    Returns (ok, list of error messages).
    """
    if not SOURCE_MANIFEST.exists():
        return False, [f"Manifest not found: {SOURCE_MANIFEST}. Run 'agentmark.py seal' first."]
    stored = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    current = compute_manifest()
    errors = []
    for key, expected in stored.items():
        path = ROOT / key
        if not path.exists():
            errors.append(f"Missing file: {key}")
            continue
        if key not in current:
            errors.append(f"Not in current manifest: {key}")
            continue
        if current[key] != expected:
            errors.append(f"Hash mismatch: {key}")
    for key in current:
        if key not in stored:
            errors.append(f"New file not in manifest: {key}")
    return len(errors) == 0, errors
