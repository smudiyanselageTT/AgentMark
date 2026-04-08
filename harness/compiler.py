"""Build orchestration: invoke CMake to compile benchmarks."""
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .config import ROOT, BUILD_DIR


def build(
    build_dir: Optional[Path] = None,
    config: str = "Release",
    extra_cmake: Optional[list] = None,
    profile: Optional[dict] = None,
) -> bool:
    """
    Configure and build the project. Returns True on success.

    If *profile* is provided (from config_file.resolve_profile), its compiler
    flags are forwarded to CMake via -DAGENTMARK_EXTRA_CXX_FLAGS.
    """
    build_dir = build_dir or BUILD_DIR
    build_dir.mkdir(parents=True, exist_ok=True)
    cmake_args = [
        "cmake", str(ROOT),
        f"-DCMAKE_BUILD_TYPE={config}",
    ]
    if profile:
        from .config_file import build_cmake_flags
        cmake_args.extend(build_cmake_flags(profile))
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
    "bench_env_simulation": "env_simulation",
    "bench_replay_sum_tree": "replay_sum_tree",
    "bench_rollout_ipc": "rollout_ipc",
    "bench_advantage_gae": "advantage_gae",
    "bench_research_assistant": "research_assistant",
    "bench_autonomous_coder": "autonomous_coder",
    "bench_edge_voice_agent": "edge_voice_agent",
    "bench_toolcall_xml_parse": "toolcall_xml_parse",
    "bench_message_chunking": "message_chunking",
    "bench_crypto_aead": "crypto_aead",
    "bench_memory_sqlite": "memory_sqlite",
    "bench_provider_roundtrip": "provider_roundtrip",
    "bench_ws_message_routing": "ws_message_routing",
    "bench_session_lifecycle": "session_lifecycle",
    "bench_agent_turn": "agent_turn",
    "bench_cold_start": "cold_start",
    "bench_markdown_parse": "markdown_parse",
    "bench_sse_stream_parse": "sse_stream_parse",
    "bench_json_schema_validate": "json_schema_validate",
    "bench_guardrail_pii_scan": "guardrail_pii_scan",
    "bench_html_dom_parse": "html_dom_parse",
    "bench_image_decode": "image_decode",
    "bench_diff_patch": "diff_patch",
    "bench_file_tree_walk": "file_tree_walk",
    "bench_context_compaction": "context_compaction",
    "bench_pdf_text_extract": "pdf_text_extract",
    "bench_ast_treesitter": "ast_treesitter",
    "bench_agent_pubsub": "agent_pubsub",
    "bench_bpe_tokenize": "bpe_tokenize",
    "bench_jsonl_transcript": "jsonl_transcript",
    "bench_session_serialize": "session_serialize",
    "bench_markdown_tool_extract": "markdown_tool_extract",
    "bench_conversation_tree": "conversation_tree",
    "bench_q4_gemv": "q4_gemv",
    "bench_q4_gemm_prefill": "q4_gemm_prefill",
    "bench_causal_attention": "causal_attention",
    "bench_kv_cache_ops": "kv_cache_ops",
    "bench_rmsnorm_rope": "rmsnorm_rope",
    "bench_moe_routing": "moe_routing",
    "bench_vocab_sampling": "vocab_sampling",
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
