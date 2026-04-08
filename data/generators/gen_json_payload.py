#!/usr/bin/env python3
"""Generate deterministic JSON payload for micro/json_parse benchmark."""
import argparse
import json
import sys
from pathlib import Path

SEED = 42
SIZES = {
    "test": 5 * 1024 * 1024,    # 5 MB
    "ref":  50 * 1024 * 1024,   # 50 MB
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    TARGET_BYTES = SIZES[args.size]
    out_dir = Path(__file__).resolve().parent.parent / "json" / args.size
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "payload.json"

    rng = __import__("random").Random(SEED)
    data = []
    total_len = 0
    while total_len < TARGET_BYTES:
        obj = {
            "id": len(data),
            "name": "item_" + str(len(data)),
            "nested": {
                "a": rng.randint(0, int(1e9)),
                "b": "str_" + str(rng.randint(0, int(1e6))),
                "inner": {"x": rng.random(), "y": rng.randint(0, 100)},
            },
            "tags": ["tag1", "tag2", "tag3"][: rng.randint(1, 3)],
        }
        data.append(obj)
        total_len += len(json.dumps(obj)) + 2

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=0, separators=(",", ":"))

    record_count = len(data)
    actual_bytes = out_path.stat().st_size
    print(f"Wrote {out_path} ({actual_bytes} bytes, {record_count} records)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
