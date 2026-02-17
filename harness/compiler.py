"""Build orchestration: invoke CMake to compile benchmarks."""
import subprocess
import sys
from pathlib import Path

from .config import ROOT, BUILD_DIR


def build(
    build_dir: Path | None = None,
    config: str = "Release",
    extra_cmake: list[str] | None = None,
) -> bool:
    """
    Configure and build the project. Returns True on success.
    """
    build_dir = build_dir or BUILD_DIR
    build_dir.mkdir(parents=True, exist_ok=True)
    cmake_args = [
        "cmake", str(ROOT),
        f"-DCMAKE_BUILD_TYPE={config}",
    ]
    if extra_cmake:
        cmake_args.extend(extra_cmake)
    if subprocess.run(cmake_args, cwd=build_dir, check=False).returncode != 0:
        return False
    if subprocess.run(["cmake", "--build", ".", "--config", config], cwd=build_dir, check=False).returncode != 0:
        return False
    return True


# Subpath for benchmarks built in a subdirectory (e.g. json_parse/bench_json_parse)
BENCHMARK_SUBPATHS = {
    "bench_json_parse": "json_parse",
    "bench_tokenizer": "tokenizer",
    "bench_regex_extract": "regex_extract",
    "bench_quantized_gemm": "quantized_gemm",
    "bench_composite": "composite",
    "bench_rag_vector_search": "rag_vector_search",
    "bench_rag_embedding": "rag_embedding",
    "bench_tool_wasm_sandbox": "tool_wasm_sandbox",
    "bench_tool_python_sim": "tool_python_sim",
    "bench_orchestration_mcts": "orchestration_mcts",
    "bench_orchestration_prompt": "orchestration_prompt",
    "bench_edge_voice": "edge_voice",
    "bench_research_assistant": "research_assistant",
    "bench_autonomous_coder": "autonomous_coder",
    "bench_edge_voice_agent": "edge_voice_agent",
}

def get_executable_path(build_dir: Path, tier: str, name: str) -> Path:
    """Resolve benchmark executable path. tier is micro/component/e2e.
    For bench_tool_wasm_sandbox, prefer bench_tool_wasm_sandbox_wamr when present."""
    base = build_dir / "benchmarks" / tier
    sub = BENCHMARK_SUBPATHS.get(name)
    if sub:
        path = base / sub / name
        if name == "bench_tool_wasm_sandbox":
            wamr_path = base / sub / "bench_tool_wasm_sandbox_wamr"
            if wamr_path.exists():
                return wamr_path
        return path
    return base / name
