#!/usr/bin/env python3
"""Generate deterministic SSE stream simulating LLM streaming responses.

--size test  → ~5MB single stream  (CI)
--size ref   → ~500MB, 1000 distinct responses  (production)
"""
import argparse
import json
import sys
from pathlib import Path

SEED = 42

WORDS = "the be to of and a in that have I it for not on with he as you do at this but his by from they we say her she or an will my one all would there their what so up out if about who get which go me when make can like time no just him know take people into year your good some could them see other than then now look only come its over think also back after use two how our work first well way even new want because any these give day most us".split()
TOOL_NAMES = ["search", "read_file", "write_file", "execute", "browser_open",
              "memory_store", "cron_set", "sessions_list", "canvas_push", "edit_file"]
CODE_TOKENS = ["def ", "class ", "import ", "return ", "if ", "for ", "  ", "\n", "    ", "(", ")", ":", ",", " = ", "."]


def _gen_response(rng, resp_id, num_tokens):
    """Generate one complete SSE streaming response with num_tokens content chunks."""
    chat_id = f"chatcmpl-{resp_id:06d}"
    lines = []
    num_tool_calls = rng.randint(0, 5) if rng.random() < 0.15 else 0
    is_code = rng.random() < 0.3

    for t in range(num_tokens):
        if t < num_tool_calls:
            tool = rng.choice(TOOL_NAMES)
            args = json.dumps({"path": f"/workspace/src/f{rng.randint(0,9999)}.py", "q": rng.randint(0,999)})
            chunk = {"id": chat_id, "object": "chat.completion.chunk",
                     "choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": {"name": tool, "arguments": args}}]}, "finish_reason": None}]}
        elif rng.random() < 0.005:
            lines.append(f"data: {{\"id\":\"{chat_id}\",\"broken\n\n")
            continue
        else:
            if is_code:
                tok = "".join(rng.choice(CODE_TOKENS) for _ in range(rng.randint(1, 4)))
            else:
                tok = " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 6)))
                if rng.random() < 0.08:
                    tok += "\n"
            chunk = {"id": chat_id, "object": "chat.completion.chunk",
                     "choices": [{"index": 0, "delta": {"content": tok}, "finish_reason": None}]}
        lines.append(f"data: {json.dumps(chunk)}\n\n")

    lines.append("data: [DONE]\n\n")
    return "".join(lines)


def generate(out_path, rng, target_bytes):
    total = 0
    resp_id = 0
    parts = []
    while total < target_bytes:
        num_tokens = rng.randint(10, 4000)
        resp = _gen_response(rng, resp_id, num_tokens)
        parts.append(resp)
        total += len(resp)
        resp_id += 1
    content = "".join(parts)
    out_path.write_text(content, encoding="utf-8")
    return resp_id, len(content)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "sse"
    out_dir = base / args.size
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.size == "test":
        target = 5 * 1024 * 1024
    else:
        target = 500 * 1024 * 1024

    out_path = out_dir / "stream.txt"
    n_resp, n_bytes = generate(out_path, rng, target)
    print(f"Wrote {out_path} ({n_bytes / (1024*1024):.1f} MB, {n_resp} responses)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
