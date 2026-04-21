# Gap-candidate benchmark scaffolds

Auto-generated from `verification/benchmark-map.json` `gap_candidates`. 32 entries.

These are **scaffolds** — directory + README + bench.json + placeholder build/run scripts.
No implementations yet. Once a kernel is implemented, replace `build.sh` + `run.sh` and the
scaffold becomes a full bench.

## Status legend

- `measured`     — Phase C profiling on H-NAT confirmed CPU spent here (see `findings/`)
- `hypothesized` — Static reading of OpenClaw + AgentMark; awaits Phase C confirmation
- `blocked`      — Cannot be exercised on H-NAT today (e.g., no local provider)

## Index

| # | Name | Tier | Driving scenario | Weight | Status |
|---|---|---|---|---|---|
|  1 | [`mime_parse`](./01-mime-parse/) | component | W3a | `b_high` | hypothesized |
|  2 | [`qp_decode`](./02-qp-decode/) | micro | W3a | `b_med` | hypothesized |
|  3 | [`base64_decode_bulk`](./03-base64-decode-bulk/) | micro | W3a | `b_med` | hypothesized |
|  4 | [`rfc2047_header_parse`](./04-rfc2047-header-parse/) | micro | W3a | `b_low` | hypothesized |
|  5 | [`address_list_parse`](./05-address-list-parse/) | micro | W3a | `b_low` | hypothesized |
|  6 | [`thread_by_message_id`](./06-thread-by-message-id/) | component | W3b | `b_high` | hypothesized |
|  7 | [`quoted_reply_strip`](./07-quoted-reply-strip/) | micro | W3b | `b_low` | hypothesized |
|  8 | [`url_normalize`](./08-url-normalize/) | micro | W2 | `b_low` | hypothesized |
|  9 | [`robots_sitemap_parse`](./09-robots-sitemap-parse/) | micro | W2 | `b_low` | hypothesized |
| 10 | [`readability_extract`](./10-readability-extract/) | component | W2 | `b_high` | hypothesized |
| 11 | [`charset_detect`](./11-charset-detect/) | micro | W2 | `b_low` | hypothesized |
| 12 | [`simhash_dedup`](./12-simhash-dedup/) | micro | W2 | `b_med` | hypothesized |
| 13 | [`webvtt_srt_parse`](./13-webvtt-srt-parse/) | micro | W4a | `b_low` | hypothesized |
| 14 | [`whisper_encoder`](./14-whisper-encoder/) | component | W4b | `b_high` | hypothesized ⚠ blocked |
| 15 | [`whisper_decoder`](./15-whisper-decoder/) | component | W4b | `b_high` | hypothesized ⚠ blocked |
| 16 | [`opus_decode`](./16-opus-decode/) | micro | W4b | `b_med` | hypothesized |
| 17 | [`aac_decode`](./17-aac-decode/) | micro | W4b | `b_med` | hypothesized |
| 18 | [`media_demux`](./18-media-demux/) | component | W4b | `b_med` | hypothesized |
| 19 | [`scene_change_detect`](./19-scene-change-detect/) | component | W4b | `b_med` | hypothesized |
| 20 | [`speaker_diarize`](./20-speaker-diarize/) | component | W4b | `b_low` | hypothesized |
| 21 | [`git_pack_read`](./21-git-pack-read/) | component | W1-repo | `b_med` | hypothesized |
| 22 | [`ripgrep_stream_scan`](./22-ripgrep-stream-scan/) | micro | W1-repo | `b_med` | hypothesized |
| 23 | [`line_range_slice`](./23-line-range-slice/) | micro | W1-repo | `b_low` | hypothesized |
| 24 | [`tool_docker_sandbox`](./24-tool-docker-sandbox/) | component | W1-repo / W3 | `b_high` | hypothesized |
| 25 | [`jwt_hmac_verify`](./25-jwt-hmac-verify/) | micro | W6 | `b_low` | hypothesized |
| 26 | [`ws_backpressure`](./26-ws-backpressure/) | component | W6 | `b_med` | hypothesized |
| 27 | [`embedding_cache_hit`](./27-embedding-cache-hit/) | micro | W5a | `b_low` | hypothesized |
| 28 | [`memory_promote_rank`](./28-memory-promote-rank/) | component | W5a | `b_med` | hypothesized |
| 29 | [`node_plugin_bootstrap`](./29-node-plugin-bootstrap/) | component | P1 / P2a / P2b (primitives) | `b_critical` | measured |
| 30 | [`node_module_resolution`](./30-node-module-resolution/) | micro | P1 / P2a / P2b | `b_high` | measured |
| 31 | [`node_path_ops`](./31-node-path-ops/) | micro | P1 / P2a / P2b | `b_med` | measured |
| 32 | [`node_fs_module_load`](./32-node-fs-module-load/) | micro | P1 / P2a / P2b | `b_med` | measured |

## Regenerating

```bash
python3 verification/tools/gen_gap_scaffolds.py
```

Re-running is idempotent for `bench.json` and the placeholder shell scripts. READMEs that
have been hand-edited (no longer contain the scaffold marker) are preserved.
