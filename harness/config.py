"""Benchmark suite configuration."""
from pathlib import Path

# Paths relative to repo root
ROOT = Path(__file__).resolve().parent.parent
BUILD_DIR = ROOT / "build"
MANIFESTS_DIR = ROOT / "manifests"
GOLDEN_DIR = ROOT / "golden"
DATA_DIR = ROOT / "data"
SOURCE_EXTENSIONS = (".cpp", ".h", ".cmake", "CMakeLists.txt")
SOURCE_MANIFEST = MANIFESTS_DIR / "source_sha256.json"
VALID_SIZES = ("test", "ref")

# Benchmark tiers and executables (name -> optional subpath under tier)
BENCHMARKS = {
    "micro": [
        "bench_noop",
        "bench_json_parse",
        "bench_tokenizer",
        "bench_regex_extract",
        "bench_quantized_gemm",
        "bench_composite",
        "bench_toolcall_xml_parse",
        "bench_message_chunking",
        "bench_crypto_aead",
        "bench_markdown_parse",
        "bench_sse_stream_parse",
        "bench_json_schema_validate",
        "bench_guardrail_pii_scan",
        "bench_html_dom_parse",
        "bench_image_decode",
        "bench_bpe_tokenize",
        "bench_markdown_tool_extract",
        "bench_q4_gemv",
        "bench_q4_gemm_prefill",
        "bench_rmsnorm_rope",
        "bench_moe_routing",
        "bench_vocab_sampling",
    ],
    "component": [
        "bench_rag_vector_search",
        "bench_rag_embedding",
        "bench_tool_wasm_sandbox",
        "bench_tool_python_sim",
        "bench_orchestration_mcts",
        "bench_orchestration_prompt",
        "bench_edge_voice",
        "bench_env_simulation",
        "bench_replay_sum_tree",
        "bench_rollout_ipc",
        "bench_advantage_gae",
        "bench_memory_sqlite",
        "bench_provider_roundtrip",
        "bench_ws_message_routing",
        "bench_session_lifecycle",
        "bench_diff_patch",
        "bench_file_tree_walk",
        "bench_context_compaction",
        "bench_pdf_text_extract",
        "bench_ast_treesitter",
        "bench_agent_pubsub",
        "bench_jsonl_transcript",
        "bench_session_serialize",
        "bench_conversation_tree",
        "bench_causal_attention",
        "bench_kv_cache_ops",
    ],
    "e2e": [
        "bench_research_assistant",
        "bench_autonomous_coder",
        "bench_edge_voice_agent",
        "bench_agent_turn",
        "bench_cold_start",
    ],
}

def get_benchmark_executable_name(tier: str, name: str) -> str:
    return name  # e.g. bench_noop

def golden_path(tier: str, benchmark_id: str) -> Path:
    """Path to golden verification JSON for a benchmark."""
    return GOLDEN_DIR / tier / f"{benchmark_id}.json"
