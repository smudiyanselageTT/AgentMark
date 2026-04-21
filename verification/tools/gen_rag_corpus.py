#!/usr/bin/env python3
"""Generate a 500-fact markdown RAG corpus for W5.

Each fact is a single-topic markdown file with a title, 3-5 paragraphs, and a
machine-generated deterministic ID so that queries against the corpus are
repeatable. Topics are technical so the embedding model (nomic-embed-text) gets
meaningful signal rather than random noise.
"""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path


TOPICS = [
    ("RISC-V Vector Extension", ["VLEN", "LMUL", "vsetvli", "tail-agnostic", "mask register", "strided load"]),
    ("Arm SVE", ["SVE", "scalable vector", "predicate register", "z0", "SVE2", "speculative"]),
    ("x86 AVX-512", ["AVX-512", "zmm register", "mask register", "EVEX", "gather instruction", "scatter instruction"]),
    ("Linux kernel scheduling", ["CFS scheduler", "EEVDF", "runqueue", "SMP", "CPU affinity", "cgroup"]),
    ("V8 garbage collector", ["new-space", "old-space", "scavenger", "mark-sweep", "write barrier", "concurrent marking"]),
    ("libuv", ["event loop", "epoll", "kqueue", "IOCP", "threadpool", "polling phase"]),
    ("HTTP/2", ["stream", "HPACK", "frame type", "window update", "server push", "flow control"]),
    ("PostgreSQL MVCC", ["MVCC", "xid", "vacuum", "hot update", "tuple header", "snapshot"]),
    ("TCP congestion control", ["CUBIC", "BBR", "slow start", "congestion window", "RTT", "ECN"]),
    ("Rust ownership", ["borrow checker", "lifetime", "move semantics", "trait object", "Arc", "Send + Sync"]),
    ("Go runtime", ["goroutine", "GMP scheduler", "channel", "M:N", "segmented stack", "work-stealing"]),
    ("LLVM IR", ["SSA form", "basic block", "PHI node", "calling convention", "inline", "constant folding"]),
    ("Kubernetes scheduling", ["kube-scheduler", "node affinity", "taints and tolerations", "pod priority", "preemption", "topology"]),
    ("Apache Kafka", ["partition", "consumer group", "ISR", "log compaction", "offset", "replication factor"]),
    ("CRDT", ["G-Counter", "LWW register", "vector clock", "Yjs", "convergence", "causal history"]),
    ("WebAssembly", ["wasm module", "import", "memory grow", "table", "SIMD", "component model"]),
    ("Cryptography AEAD", ["AES-GCM", "ChaCha20-Poly1305", "nonce reuse", "authentication tag", "misuse resistance", "SIV"]),
    ("TLS 1.3 handshake", ["0-RTT", "client hello", "server hello", "key share", "ECDHE", "session ticket"]),
    ("Transformer attention", ["Q K V", "softmax", "multi-head", "positional encoding", "masked attention", "causal"]),
    ("GPU warps", ["warp", "thread block", "shared memory", "occupancy", "coalesced access", "register pressure"]),
    ("Compiler loop transformations", ["loop unrolling", "loop tiling", "vectorization", "strength reduction", "induction variable", "software pipelining"]),
    ("Database B+ tree", ["leaf node", "fanout", "split", "redistribute", "level", "clustered index"]),
    ("Rendering pipeline", ["rasterization", "fragment shader", "Z-buffer", "culling", "tessellation", "anti-aliasing"]),
    ("Cache coherence", ["MESI", "MOESI", "snooping", "directory", "invalidate", "false sharing"]),
    ("Virtual memory", ["TLB", "page table", "shootdown", "huge page", "COW", "mmap"]),
]


def make_fact(rng: random.Random, i: int) -> tuple[str, str]:
    topic, words = rng.choice(TOPICS)
    para_count = rng.randint(3, 5)
    paras = []
    for p in range(para_count):
        ws = rng.randint(40, 120)
        pool = words + [
            "architecture", "implementation", "trade-off", "measurement", "benchmark",
            "cache", "memory", "CPU", "latency", "throughput", "concurrency", "scalability",
            "correctness", "determinism", "liveness", "safety", "availability", "consistency",
            "standard", "specification", "reference", "instruction", "operation", "protocol",
        ]
        paras.append(" ".join(rng.choice(pool) for _ in range(ws)) + ".")
    title = f"Fact #{i:04d}: {topic} — note {rng.randint(1,999)}"
    body = "\n\n".join(paras)
    return title, f"# {title}\n\n{body}\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    manifest = []
    total_bytes = 0
    for i in range(args.n):
        title, body = make_fact(rng, i)
        fp = out / f"fact-{i:04d}.md"
        fp.write_text(body)
        total_bytes += len(body)
        manifest.append({"id": i, "file": fp.name, "bytes": len(body), "title": title})

    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=2))
    print(f"[gen_rag] wrote {args.n} facts → {out} (total {total_bytes/1024:.0f} KiB, seed={args.seed})")


if __name__ == "__main__":
    main()
