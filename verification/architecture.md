# AgentMark — System Architecture

This document is the single visual reference for how AgentMark's verification
harness, OpenClaw, the local LLM runtime (Ollama), agent tools, and storage
tiers connect. All diagrams are authored in **Mermaid** so they render natively
on GitHub and Cursor and can be re-exported to SVG/PNG via
[mermaid.live](https://mermaid.live) without editing any source of truth.

- **Colour legend** is defined once (`classDef`) and reused across diagrams:
  - *Harness* (AgentMark, measurement plane) — blue
  - *OpenClaw runtime* (SUT, Node.js) — orange
  - *Ollama* (LLM backend) — green
  - *Storage / tools* — grey

---

## 1. System overview — who talks to whom

Static architecture. Shows the three planes (harness / SUT / backend) and the
tools + storage surfaces the agent reaches through OpenClaw.

```mermaid
flowchart TB
    classDef harness  fill:#e3f0ff,stroke:#1f6feb,stroke-width:1.5px,color:#0a2540
    classDef sut      fill:#fff1d8,stroke:#d97706,stroke-width:1.5px,color:#5a3a00
    classDef backend  fill:#dff5e2,stroke:#16a34a,stroke-width:1.5px,color:#083d1d
    classDef storage  fill:#eeeeee,stroke:#555,stroke-width:1px,color:#111
    classDef user     fill:#fafafa,stroke:#111,stroke-width:1px,color:#111

    U["👤 User / CI<br/>(driver)"]:::user

    subgraph AM["🧪 AgentMark harness — measurement plane"]
        direction TB
        RUN["Scenario runners<br/>tools/run_p3.sh · run_w1_algo_sweep.sh<br/>run_w5.sh · run_w6.sh · run_w7.py · run_w8.py<br/>scenarios/N/*.sh (N1–N6)"]:::harness
        PROF["Profiler<br/>profile_oc.py → V8 --cpu-prof<br/>perf_oc.sh → Linux perf"]:::harness
        ANA["Analysis<br/>cpuprofile_to_folded.py<br/>flamegraph.sh · chronogram.py"]:::harness
        REP["Reports<br/>findings/F01–F08.md<br/>benchmark-map.json"]:::harness
        RUN --> PROF
        PROF -->|cpuprofile / perf.data| ANA
        ANA -->|folded stacks · SVGs · kernel buckets| REP
    end

    subgraph OC["⚙️ OpenClaw runtime (Node.js) — system under test"]
        direction TB
        ENTRY{{"Entry mode"}}:::sut
        CLI["openclaw CLI<br/>cold process per turn"]:::sut
        GW["openclaw gateway<br/>long-lived daemon"]:::sut
        BOOT["plugin_bootstrap<br/>jiti.normalizeAliases · cold module graph<br/>node:fs.readFileSync × N"]:::sut
        AGENT["Agent loop<br/>LLM ↔ tool calls"]:::sut
        ENTRY --> CLI
        ENTRY --> GW
        CLI --> BOOT
        GW --> BOOT
        BOOT --> AGENT
    end

    subgraph TOOLS["🧰 Agent tools (stdlib)"]
        direction TB
        T_FS["read · edit · shell<br/>direct fs + subprocess"]:::storage
        T_WEB["web_fetch<br/>HTTP client"]:::storage
        T_MEM["memory search · promote<br/>sqlite-vec semantic index"]:::storage
    end

    subgraph STORE["💾 OpenClaw storage tiers"]
        direction TB
        T1["T1 workspace<br/>~/.openclaw-&lt;profile&gt;/workspace-&lt;agent&gt;/"]:::storage
        T2["T2 MEMORY.md + sqlite-vec<br/>long-term semantic recall"]:::storage
        T3["T3 sessions<br/>sessions/&lt;session-id&gt;.json"]:::storage
    end

    subgraph OLL["🦙 Ollama — localhost:11434"]
        direction TB
        OAPI["REST API<br/>/api/chat · /api/generate · /api/embeddings"]:::backend
        OINF["Inference engine<br/>Metal / CUDA / ROCm"]:::backend
        OMOD["Model cache<br/>gemma4 · qwen2.5-coder {1.5B, 3B, 7B}<br/>qwen2.5:14b · nomic-embed-text"]:::backend
        OAPI --> OINF --> OMOD
    end

    U -->|invokes| RUN
    RUN -->|spawn + V8 cpuprofile attach| ENTRY
    AGENT -->|HTTP JSON streaming| OAPI
    AGENT -->|dispatch| TOOLS
    TOOLS --> T_FS
    TOOLS --> T_WEB
    TOOLS --> T_MEM
    T_FS --> T1
    T_MEM --> T2
    AGENT -->|snapshot on exit / resume on start| T3

    PROF -.attach/detach.-> OC
```

**Reading guide**

- `ENTRY` is a decision node — every run picks **CLI-per-turn** (F01/F02/F06/F08)
  or **gateway** (F03/W8b). The two sequence diagrams below show why that
  choice changes the active-CPU budget by ~6×.
- The `plugin_bootstrap` box is the hot region identified in F01–F08; its
  decomposition (via N-track) is in [`findings/F05-node-stress.md`](./findings/F05-node-stress.md).
- Storage tiers match the semantics used in W7 recall scenarios — see
  [`findings/F08-recall-and-triad.md`](./findings/F08-recall-and-triad.md) §1.

---

## 2. Sequence — single CLI-per-turn agent run

Shows where the `plugin_bootstrap` tax is paid on every turn (the F02 finding),
and how the profiler observes it.

```mermaid
sequenceDiagram
    autonumber
    participant H  as AgentMark harness
    participant OC as openclaw CLI (cold)
    participant JT as jiti + Node loader
    participant AG as Agent loop
    participant OL as Ollama (HTTP)
    participant FS as Workspace (T1)

    H->>OC: spawn `openclaw agent --local --message "…"`<br/>with NODE_OPTIONS=--cpu-prof
    activate OC
    rect rgba(255, 200, 120, 0.35)
        Note over OC,JT: plugin_bootstrap window<br/>≈ 60–65 % of active CPU<br/>(F01/F02/F06/F07)
        OC->>JT: require(plugins)
        loop hundreds of fs reads
            JT->>FS: node:fs.readFileSync / realpathSync / statSync
            FS-->>JT: bytes / stat
        end
        JT-->>OC: resolved module graph
    end
    OC->>AG: start agent loop
    loop for each tool-calling turn
        AG->>OL: POST /api/chat (prompt + history)
        OL-->>AG: streamed tokens
        AG->>FS: tool call (read/edit/shell)
        FS-->>AG: result
    end
    AG-->>OC: done
    OC-->>H: exit 0 + *.cpuprofile written
    deactivate OC
    H->>H: profile_oc.py → kernel buckets<br/>flamegraph.sh → SVG · chronogram.py → SVG
```

**Takeaway.** Every CLI invocation — whether P1 (single token echo) or W1-repo
(lodash refactor) — pays the full bootstrap cost. That's why F01 showed the
same kernel shape on primitives and personas.

---

## 3. Sequence — gateway-amortized agent run

The same agent loop, but bootstrap is paid **once** at gateway startup and
shared across all N turns. This is the path F03 measured (6× CPU reduction on
15 reps) and the baseline against which W8b in F08 is framed.

```mermaid
sequenceDiagram
    autonumber
    participant H  as AgentMark harness
    participant GW as openclaw gateway (warm)
    participant AG as Agent loop
    participant OL as Ollama
    participant FS as Workspace (T1)

    H->>GW: start gateway (once)
    activate GW
    rect rgba(255, 200, 120, 0.35)
        Note over GW: plugin_bootstrap paid 1×<br/>(F03 baseline)
    end

    loop for each turn i = 1..N
        H->>GW: IPC: agent turn i
        GW->>AG: dispatch (no bootstrap)
        AG->>OL: POST /api/chat
        OL-->>AG: tokens
        AG->>FS: tool call
        FS-->>AG: result
        AG-->>GW: done
        GW-->>H: result i
    end

    H->>GW: SIGTERM
    deactivate GW
    Note over H,GW: gateway_amortization_ratio ≈ N<br/>measured: ~6× at N=15 (F03)
```

**Takeaway.** `gateway_amortization_ratio` is the derived metric added in F03;
F08 §3.2 quantifies the equivalent savings for W8's multi-role triad
(3 × `plugin_bootstrap` per iteration reclaimable in gateway mode).

---

## 4. Where each sub-system is defined in the repo

| Plane | Directory | Key entry points |
|---|---|---|
| Harness — scenario runners | `verification/tools/`, `verification/scenarios/N/` | `run_*.sh`, `run_w7.py`, `run_w8.py`, `N1_spawn_storm.sh` … |
| Harness — profiling | `verification/tools/` | `profile_oc.py`, `perf_oc.sh`, `flamegraph.sh`, `chronogram.py`, `cpuprofile_to_folded.py` |
| Harness — portability | `verification/tools/_bootstrap.sh` | resolves `AGENTMARK_{REPO_ROOT,PY,PYTEST,PLATFORM,OPENCLAW_MODULES,TMPDIR}` |
| SUT (OpenClaw) | `$(npm root -g)/openclaw` (installed separately) | entry: `openclaw`, `openclaw gateway`, `openclaw agent`, `openclaw memory` |
| Backend (Ollama) | `http://localhost:11434` (installed separately) | see [README.md §Requirements](../README.md) for model-pull commands |
| Measured artifacts | `verification/runs/` (gitignored) | per-rep `*.cpuprofile`, `analysis.json`, `stdout.log` |
| Rendered artifacts | `verification/flames/F07-demo/` (gitignored) | flame SVGs + chronograms referenced from F07 |
| Documentation | `verification/findings/F01–F08.md`, `verification/scenarios.md`, `verification/benchmark-map.{json,md}` | narrative evidence + canonical catalog |

---

## 5. Exporting these diagrams as figures

### Inline (GitHub / Cursor)
No action needed — both render Mermaid natively in preview mode.

### Static export (for slides / papers)

Option A — mermaid.live (browser, zero-install):

1. Copy the ` ```mermaid … ``` ` block from this file.
2. Paste into <https://mermaid.live>.
3. Export SVG or PNG; save next to this file as `architecture-<n>.svg`.

Option B — mermaid-cli (local, scriptable):

```bash
# one-time
npm install -g @mermaid-js/mermaid-cli

# per-diagram (extract the fenced block to arch-1.mmd, arch-2.mmd, arch-3.mmd)
mmdc -i arch-1.mmd -o architecture-overview.svg   -t neutral -b white
mmdc -i arch-2.mmd -o architecture-cli-turn.svg   -t neutral -b white
mmdc -i arch-3.mmd -o architecture-gateway.svg    -t neutral -b white
```

The exported files are suitable for the README, papers, or slide decks.
