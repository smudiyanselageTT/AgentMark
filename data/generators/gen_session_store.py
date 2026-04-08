#!/usr/bin/env python3
"""Generate deterministic sessions.json matching OpenClaw's real structure.

--size test  → 50 sessions (~3MB)
--size ref   → 500 sessions (~30MB)
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

SEED = 42

SKILL_NAMES = [
    "code-review", "git-operations", "file-management", "web-search",
    "memory-management", "task-planning", "documentation", "testing",
    "debugging", "deployment", "monitoring", "security-audit",
    "database-ops", "api-integration", "data-analysis", "refactoring",
    "code-generation", "dependency-management", "ci-cd-pipeline", "log-analysis",
]

MODELS = ["claude-sonnet-4.6", "claude-opus-4.6", "claude-haiku-4.5",
          "gpt-4o", "gemini-2.5-pro", "deepseek-r1"]


def _gen_skills_snapshot(rng, num_skills=None):
    """Generate a skillsSnapshot (~43KB) matching OpenClaw's real structure."""
    n = num_skills or rng.randint(15, 40)
    skills = {}
    for i in range(n):
        name = rng.choice(SKILL_NAMES) + f"-v{rng.randint(1, 5)}"
        skill_hash = hashlib.sha256(f"{name}-{rng.randint(0,99999)}".encode()).hexdigest()
        env_overrides = {}
        for _ in range(rng.randint(0, 8)):
            key = f"SKILL_{name.upper().replace('-','_')}_{rng.randint(0,99)}"
            env_overrides[key] = "".join(rng.choice("abcdefghijklmnop0123456789") for _ in range(rng.randint(10, 60)))
        instructions = " ".join(
            rng.choice("configure deploy monitor optimize test validate verify check ensure maintain analyze report generate update create".split())
            for _ in range(rng.randint(50, 300))
        )
        skills[f"skill_{i:03d}_{name}"] = {
            "name": name,
            "hash": skill_hash,
            "version": f"{rng.randint(1,5)}.{rng.randint(0,20)}.{rng.randint(0,99)}",
            "enabled": rng.random() > 0.1,
            "priority": rng.randint(1, 100),
            "envOverrides": env_overrides,
            "instructions": instructions,
            "dependencies": [f"skill_{rng.randint(0, max(1, i-1)):03d}" for _ in range(rng.randint(0, 3))],
            "metadata": {
                "author": "".join(rng.choice("abcdefghijklmnop") for _ in range(8)),
                "description": " ".join(rng.choice("fast reliable scalable robust efficient".split()) for _ in range(rng.randint(5, 20))),
                "tags": [rng.choice(SKILL_NAMES) for _ in range(rng.randint(1, 5))],
            }
        }
    return skills


def _gen_system_prompt_report(rng):
    """Generate systemPromptReport (~5.5KB) with context weight data."""
    components = ["base_personality", "safety_constraints", "tool_definitions",
                  "workflow_instructions", "memory_context", "skill_instructions",
                  "bootstrap_files", "conversation_history", "user_preferences"]
    report = {}
    for comp in components:
        report[comp] = {
            "tokens": rng.randint(100, 5000),
            "chars": rng.randint(400, 20000),
            "weight": round(rng.random(), 4),
            "truncated": rng.random() < 0.1,
            "source": f"/workspace/.openclaw/{comp.replace('_', '-')}.md",
        }
    report["total_tokens"] = sum(v["tokens"] for v in report.values())
    report["context_utilization"] = round(rng.random() * 0.8 + 0.1, 4)
    return report


def _gen_session(rng, session_idx):
    session_id = hashlib.sha256(f"session-{session_idx}-{rng.randint(0,999999)}".encode()).hexdigest()[:24]
    started = 1709251200 + session_idx * rng.randint(60, 3600)
    runtime = rng.randint(1000, 3600000)
    return {
        "sessionId": session_id,
        "updatedAt": started + runtime // 1000,
        "startedAt": started,
        "endedAt": started + runtime // 1000 if rng.random() > 0.3 else None,
        "runtimeMs": runtime,
        "systemSent": True,
        "abortedLastRun": rng.random() < 0.05,
        "model": rng.choice(MODELS),
        "channel": rng.choice(["cli", "discord", "slack", "telegram", "web"]),
        "turnCount": rng.randint(1, 500),
        "totalInputTokens": rng.randint(1000, 500000),
        "totalOutputTokens": rng.randint(500, 200000),
        "totalCost": round(rng.random() * 5.0, 4),
        "skillsSnapshot": _gen_skills_snapshot(rng),
        "systemPromptReport": _gen_system_prompt_report(rng),
        "tags": [rng.choice(["coding", "research", "debug", "deploy", "review"]) for _ in range(rng.randint(0, 3))],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="test", choices=("test", "ref"))
    args = ap.parse_args()

    rng = __import__("random").Random(SEED)
    base = Path(__file__).resolve().parent.parent / "sessions" / args.size
    base.mkdir(parents=True, exist_ok=True)

    num_sessions = 50 if args.size == "test" else 500
    sessions = [_gen_session(rng, i) for i in range(num_sessions)]
    store = {"sessions": sessions, "version": "2.0.0", "lastCompactedAt": 1709251200}

    out_path = base / "sessions.json"
    content = json.dumps(store, separators=(",", ":"))
    out_path.write_text(content, encoding="utf-8")
    print(f"Wrote {out_path} ({len(content) / (1024*1024):.1f} MB, {num_sessions} sessions)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
