<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.png" />
  <img alt="Qwen4 Local AI Infrastructure — Apple M5 Pro Metal 4" src="./assets/hero-light.png" width="100%" />
</picture>

<br />
<br />

**English** · [简体中文](./README.zh-CN.md)

<br />

[![Hardware](https://img.shields.io/badge/Apple_M5_Pro-16--Core_Metal_4_%C2%B7_48GB-18181B?style=flat-square)](./docs/HARDWARE-AUDIT.md)
[![Engine](https://img.shields.io/badge/Splash-1.7.8_Native_Metal-006FEE?style=flat-square)](./docs/CONFIGURATION.md)
[![Throughput](https://img.shields.io/badge/Code_Gen-200.6_tok%2Fs-17C964?style=flat-square)](./docs/BENCHMARK.md)
[![Context](https://img.shields.io/badge/Context-128K_%C2%B7_0_New_Swap-18181B?style=flat-square)](./docs/PERFORMANCE.md)
[![Intelligence](https://img.shields.io/badge/13--Domain_Eval-13%2F13_(100%25)-17C964?style=flat-square)](./docs/BENCHMARK.md)
[![Agents](https://img.shields.io/badge/Agent_E2E-DSH_%C2%B7_Claude_%C2%B7_Codex-006FEE?style=flat-square)](./docs/AGENT-INTEGRATION.md)
[![License](https://img.shields.io/badge/Model_License-DealignAI_v0.3_%2B_Apache_2.0-52525B?style=flat-square)](./docs/MODEL.md)

<p>
  <a href="#configuration-summary">Config Summary</a> ·
  <a href="#core-design-rationale">Design Rationale</a> ·
  <a href="#model-architecture">Model Architecture</a> ·
  <a href="#system-architecture">System Architecture</a> ·
  <a href="#measured-telemetry">Telemetry</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#agent-integration">Agents</a> ·
  <a href="#security--compliance">Security</a> ·
  <a href="#documentation">Docs (12)</a>
</p>

</div>

---

This repository provides a single-weight, single-daemon local LLM inference infrastructure for Apple Silicon Macs, serving **DeepSeek Harness (DSH)**, **Claude Code**, and **Codex CLI** simultaneously over `http://127.0.0.1:8000` without modifying existing cloud account configurations by default.

- **Target audience:** Developers running Apple M3 or newer Macs on macOS 26.4+ with at least `36 GB` unified memory recommended; reference telemetry below was measured on an **Apple M5 Pro MacBook Pro (`48 GB` unified memory, `1 TB` SSD, macOS `26.5.1`)**.
- **Where to start:** Go to [Quick Start](#quick-start) to deploy, or review [Model Architecture](#model-architecture), [Measured Telemetry](#measured-telemetry), and the raw JSON logs under [`benchmarks/`](./benchmarks).

<a id="configuration-summary"></a>

## ⚙️ Configuration Summary

- 1️⃣ **Hardware:** Apple M5 Pro MacBook Pro (15-core CPU + 16-core Metal 4 GPU, `48 GB` unified memory with `37.44 GiB` Metal working-set limit, `1 TB` NVMe SSD, macOS `26.5.1`); portable deployment recommends Apple M3+, macOS `26.4+`, and `>= 36 GB` unified memory.
- 2️⃣ **Weights:** `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF` (ImMatrix-calibrated `Q4_K_M`, `34.88 GiB`) + lossless `mmproj-Qwen4-35B-A3B-BF16.gguf` vision tower (`0.84 GiB`) + `RadixArk/Qwen4-35B-A3B-Dflash2` speculative drafter (`0.74 GiB`); all artifacts pinned by revision and SHA-256, passing `13/13` on the 13-domain evaluation suite.
- 3️⃣ **Engine:** Splash `1.7.8` (native Metal 4); `--ple-memory auto` streams the `~14.6 GiB` PLE / Engram lookup tables from NVMe SSD on demand (keeping only a `250 MiB` active row cache in RAM), bringing total resident Metal memory for MoE + BF16 vision + DFlash2 to `23.40 GiB` (`~14 GiB` dynamic headroom).
- 4️⃣ **Context & Protocols:** Defaults to `128K` (`131,072` tokens + `16 GiB` SSD prefix cache), with `--context 500K` (`512,000` tokens + `32 GiB` cache) supported; `kv-format=int8` (`10.78 KiB/tok`) passed `128,405`-token needle-in-a-haystack testing with `0 MB` net Swap growth, serving OpenAI Chat, OpenAI Responses, and Anthropic Messages natively on `127.0.0.1:8000`.
- 5️⃣ **Speed & Pitfalls:** Unlike 8 GB discrete GPUs offloading MoE layers to CPU (where DFlash2 should be disabled), Apple Silicon unified memory lets Splash fuse DFlash2 natively (`+387.4 MiB`) for `33.7%` to `39.4%` acceptance, `200.58 tok/s` code gen, and `110.89 tok/s` Chinese gen; use `activations=auto` + `verify-rows=auto` in production, and enable `reasoningEffort: low` in DSH's 23-tool profile to prevent malformed `<tool_call>` tags when thinking is disabled.

---

## Core Design Rationale

Local LLM deployments commonly run into four practical problems during daily engineering: duplicated multi-gigabyte model downloads across clients, unified memory contention with IDEs and browsers, malformed multi-turn tool calls, and extra third-party API proxy layers. This setup addresses each issue directly:

1. **Unified Memory Budgeting & PLE / Engram Streaming:** On Apple M5 Pro (`48 GB` unified memory, Metal `recommendedMaxWorkingSetSize = 37.44 GiB`), `DealignAI Qwen4-35B-A3B Q4_K_M` occupies `34.88 GiB` on disk, of which `~14.6 GiB` is the PLE (Engram) n-gram lookup table. With `--ple-memory auto`, Splash `1.7.8` keeps a `250 MiB` active row cache in memory and streams the remaining lookup table from NVMe SSD on demand. The active MoE weights, BF16 vision tower, and DFlash2 drafter occupy `23.40 GiB` of resident Metal memory, leaving `~14 GiB` of dynamic headroom; combined with sparse hybrid attention and INT8 KV cache (`10.78 KiB/tok`), needle-in-a-haystack testing passed at `128,405` input tokens with `0 MB` net Swap growth.
2. **Empirical Speculative Decoding on Weight-Edited Checkpoints:** Uncensored weight edits shift token logits relative to the base checkpoint, so base-model draft compatibility must be verified rather than assumed. Pairing `DealignAI Qwen4-35B-A3B Q4_K_M` with `RadixArk/Qwen4-35B-A3B-Dflash2` (`+387.4 MiB` Metal memory) measured `33.7%` to `39.4%` draft acceptance, `200.58 tok/s` code generation, `110.89 tok/s` Chinese generation, `13/13` accuracy on the 13-domain evaluation suite, and `0` Metal failures.
3. **Native Tri-Protocol Server & Persistent Prefix Cache:** Splash `1.7.8` natively serves OpenAI Chat Completions (`/v1/chat/completions`), OpenAI Responses (`/v1/responses`), and Anthropic Messages (`/v1/messages`) on `http://127.0.0.1:8000` under a single announced model ID (`qwen4-35b-a3b-local`), removing the need for an API gateway. The SSD-backed persistent prefix cache (`16 GiB` default, `32 GiB` at `500K`) reduced TTFT for a `4,195`-token shared agent prompt from `1,737.7 ms` to `58.4 ms` (`29.8×` speedup, `99.17%` hit rate) and restores cached KV blocks across restarts.
4. **Output Policy Decoupled from Agent Authority:** Lower model refusal rates do not justify weaker OS permissions. All three agents retain their native sandboxes and interactive approval gates (`--permission-mode default`, `--sandbox workspace-write`), and existing cloud configurations remain untouched by default. During E2E testing, disabling thinking under DSH's 23-tool schema occasionally produced malformed `<tool_call>` tags; enabling `reasoningEffort: low` in the DSH overlay resolved the issue (`42.44 s` end-to-end fix passing `5/5` unit tests).

---

## Model Architecture

The inference stack consists of three neural components: the main LLM backbone, the BF16 vision encoder, and the DFlash2 speculative drafter. All architectural specifications below are extracted directly from the verified local GGUF headers and `config.json`:

```mermaid
flowchart LR
    IMG["Image / UI Input<br/>768px · patch 16"] --> VIT["BF16 Vision Encoder<br/>27-layer ViT · dim 1,152 · 16H<br/>qwen3vl 2×2 Merger → 2,048"]
    TXT["Token IDs<br/>vocab 248,320"] --> EMB["Token Embedding<br/>dim 2,048"]
    TXT -. 3-gram hash .-> PLE["Layer-1 PLE / Engram Table<br/>16 Hash Tables · 14.6 GiB on SSD<br/>250 MiB Active Row Cache"]

    VIT & EMB --> L1["Layer 1 + PLE Fusion<br/>4-Stream Hyper-Connections"]
    PLE --> L1

    subgraph BACKBONE["40-Layer Hybrid MoE Backbone (qwen4exp · 3B Active / 56.8B Total)"]
        direction TB
        L1 --> HYB["10× Repeating [3 Recurrent + 1 Sparse Full] Blocks<br/>• 30× Recurrent SSM/GDN (O(1) state, inner 4,096)<br/>• 10× Block-Sparse GQA (16Q/2KV, dim 256, top-k 2,048)<br/>• Every layer: 256-Expert MoE (top-8 + shared, FFN 512)"]
    end

    HYB -- "Hidden Taps<br/>Layers [19,23,27,31,35]" --> DF["RadixArk DFlash2 Drafter<br/>5-Layer Sliding-Window GQA (2,048)<br/>Rank-256 Selector · 395M BF16"]
    DF -- "8-Token Parallel Block<br/>(1 Anchor + 7 Drafts)" --> VER["Single-Pass Parallel<br/>Target Verification"]
    HYB --> VER
```

### 1. Core LLM Backbone: `DealignAI Qwen4-35B-A3B-UNCENSORED` (`qwen4exp`)

| Architectural Dimension | Exact Specification (from Local GGUF v3 Header) | Systems Impact on Apple M5 Pro |
|---|---|---|
| **Architecture & Scale** | `qwen4exp` (`882` tensors), `~56.8B` total incl. Engram / `35B` MoE / `3B` active per token | Memory-bandwidth footprint comparable to a 3B dense model with 35B-class capacity |
| **Depth, Width & Vocab** | `40` layers, `hidden = 2,048`, `vocab = 248,320`, `RMSNorm ε = 1e-6` | Compact activation tensors suited to 16-core Metal 4 GPU matmuls |
| **3:1 Hybrid Attention** | `30` Recurrent SSM/GDN layers (`conv=4`, `state=128`, `groups=16`, `inner=4,096`) + `10` Sparse Full GQA layers (`interval=4`, `16Q / 2KV`, `head_dim=256`) | Only 25% of layers allocate growing KV cache; the remaining 75% use constant $O(1)$ recurrent state |
| **Sparse Attention Indexer** | `4` indexer heads (`key_dim=128`), `top_k = 2,048`, `4×` compression on full layers | Bounds long-context attention compute and keeps INT8 KV cache at `10.78 KiB/tok` |
| **Position Encoding** | Native `1,048,576` (`1M`) context, `RoPE θ = 10,000,000`, `rotary_dim = 64`, 3D MRoPE `[11, 11, 10, 0]` | Serves `128K` to `500K` within the native window without YaRN scaling; supports text and image/video |
| **Hyper-Connections** | `4` parallel residual streams (`hyper_connection.count=4`, `low_rank=256`) | Expands residual channel capacity without widening the `2,048` hidden state |
| **Fine-Grained MoE** | `256` routed experts (`8` active/token, `FFN=512`) + shared expert (`FFN=512`) | Fine-grained expert specialization; all routed experts reside in `18.2 GiB` Metal memory |
| **PLE / Engram Memory** | Injected at Layer `1`: `3-gram` × `8` heads/n-gram (`16` hash tables, `dim=128`, `conv=4`) | Keeps `14.6 GiB` static lookup tables on NVMe SSD with a `250 MiB` active row cache in RAM |
| **Calibration & Quant** | Post-abliteration ImMatrix-calibrated `Q4_K_M` (`652` entries / `512` chunks, `34.88 GiB`) | Retains math, coding, and tool-calling quality after refusal-direction editing |

### 2. Vision & Speculative Decoding Modules

| Module | Exact Architecture (from `mmproj` GGUF & `config.json`) | Overhead & Role |
|---|---|---|
| **Vision Tower** (`mmproj-BF16`) | `27`-layer ViT (`dim=1,152`, `16` heads, `FFN=4,304`, `GELU`, `patch=16`, `768px`) + `qwen3vl_merger` (`2×2` spatial merge → `2,048`) | `0.84 GiB` lossless BF16 (`334` tensors); supports UI screenshot, chart, and diagram input |
| **Speculative Drafter** (`RadixArk DFlash2`) | `5`-layer causal sliding-window GQA (`window=2,048`, `dim=2,048`, `FFN=6,144`, `16Q/2KV`, `head_dim=128`, `SiLU`), taps target layers `[19, 23, 27, 31, 35]` via rank-`256` / top-`16` selector, `block_size = 8` (`1` anchor + `7` parallel `<\|MASK\|>` proposals) | `395M` BF16 params (`+387.4 MiB` Metal); measured `33.7%` to `39.4%` acceptance and `200.6 tok/s` code gen |

---

## System Architecture

Five decoupled layers allow adding or swapping client tools without re-downloading weights or changing the inference runtime:

```mermaid
flowchart TB
    subgraph L5["L5 · Agent Workspaces & Clients (Cloud Configs Untouched by Default)"]
        DSH["DeepSeek Harness 0.2.2-rc.1<br/>--patch overlay · Web / TUI / Headless"]
        CC["Claude Code 2.1.332<br/>qwen-claude · private env"]
        CX["Codex CLI 0.173.0<br/>--profile local_qwen4"]
        UI["Splash Built-in Web UI<br/>http://127.0.0.1:8000"]
    end

    subgraph L4["L4 · Unified Loopback API · http://127.0.0.1:8000 · Model: qwen4-35b-a3b-local"]
        API1["POST /v1/chat/completions<br/>OpenAI Chat · Vision · Tools · JSON"]
        API2["POST /v1/messages<br/>Anthropic Messages · tool_use"]
        API3["POST /v1/responses<br/>OpenAI Responses API"]
    end

    subgraph L3["L3 · Inference Runtime & macOS Service Control"]
        SP["Splash 1.7.8 (Metal 4 Native)<br/>DFlash2 · PLE Auto-Stream · INT8 KV · 128K Default (500K Optional) · c=1"]
        CACHE["Persistent Prefix Cache (16 GiB Default / 32 GiB @ 500K)<br/>~/AI/cache/splash-prefix (0700)"]
        LA["LaunchAgent com.localai.qwen4 + local-ai CLI<br/>ProcessType=Interactive · 15m Idle Unload / 3s Wake"]
    end

    subgraph L2["L2 · Single Verified Weight Store (~/AI/models/qwen4)"]
        W1["DealignAI Qwen4-35B-A3B Q4_K_M<br/>34.88 GiB GGUF · SHA-256 Verified"]
        W2["mmproj-BF16 Vision<br/>0.84 GiB · Lossless"]
        W3["RadixArk DFlash2 Draft<br/>0.74 GiB Safetensors"]
    end

    subgraph L1["L1 · Apple Silicon Hardware (Reference Host)"]
        HW["MacBook Pro · Apple M5 Pro · 15-Core CPU · 16-Core Metal 4 GPU<br/>48 GB Unified Memory (37.44 GiB Metal Max) · 1 TB NVMe SSD"]
    end

    DSH --> API1
    UI --> API1
    CC --> API2
    CX --> API3
    API1 & API2 & API3 --> SP
    SP <--> CACHE
    LA -. manages .-> SP
    SP --> W1 & W2 & W3
    W1 & W2 & W3 --> HW
```

| Client | Protocol | Isolation Mechanism | Existing Cloud Config |
|---|---|---|---|
| **DeepSeek Harness** | `POST /v1/chat/completions` | `--patch ~/AI/configs/dsh-local-qwen4.patch.yml` (Web/CLI); Desktop provider appended only with `--with-desktop-dsh` after backup | `opencode-go`, `deepseek-account`, and `~/.dsh/.credentials.yaml` untouched |
| **Claude Code** | `POST /v1/messages` | Private env launcher (`qwen-claude` / `local-ai claude`), `--permission-mode default` | `~/.claude/` cloud settings untouched |
| **Codex CLI** | `POST /v1/responses` | Layered profile `~/.codex/local_qwen4.config.toml` (`0600`) | `~/.codex/config.toml` and `~/.codex/auth.json` untouched |
| **ChatGPT Desktop** | Audited (Cloud-bound UI) | Standard desktop chat UI has no official custom local URL; no binary patching | Use `local-ai codex` or `local-ai dsh` instead |

### Context Window & Max Single-Turn Output

`scripts/install.sh` renders matching context budgets for the server and clients according to `--context`. On hosts with `48 GB+` unified memory, the default tier is `128K` (`131,072` tokens, `16 GiB` prefix cache). Passing `--context 500K` switches to `512,000` tokens with a `32 GiB` prefix cache. On `36–47 GB` hosts, auto sizing defaults to `32K` (`32,768` tokens) with vision disabled.

| Layer / Client | Default `128K` Tier | Optional `500K` Tier (`--context 500K`) | Max Single-Turn Output | Configuration & Notes |
|---|---:|---:|---|---|
| **Splash 1.7.8 Server** | `131,072` (`16 GiB` cache) | `512,000` (`32 GiB` cache) | Up to remaining context (no hard server cap) | Controlled by `MAX_CONTEXT` and `MAX_CACHE_DISK` in [`configs/server.env`](./configs/server.env); native ceiling is `1,048,576` (`1M`), needle-tested to `128,405` tokens |
| **DeepSeek Harness (DSH)** | `131,072` (`timeoutMs: 300000`) | `512,000` (`timeoutMs: 600000`) | `32,768` (`32K`) | Set via `contextWindow` / `maxTokens` in [`configs/dsh-local-qwen4.patch.yml`](./configs/dsh-local-qwen4.patch.yml) (template presets `512,000`; installer writes active tier) |
| **Claude Code (`qwen-claude`)** | Synced from server | Synced from server | Client default (tunable via `CLAUDE_CODE_MAX_OUTPUT_TOKENS`) | Launcher syncs `CLAUDE_CODE_MAX_CONTEXT_TOKENS` and `CLAUDE_CODE_AUTO_COMPACT_WINDOW` from `/status` |
| **Codex CLI (`qwen-codex`)** | `131,072` (compact `117,964`) | `512,000` (compact `460,800`) | Server-bounded (within remaining context) | Auto-compaction threshold set to `90%` of active context in [`configs/local_qwen4.config.toml`](./configs/local_qwen4.config.toml) |

---

## Measured Telemetry

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/telemetry-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/telemetry-light.png" />
  <img alt="Measured On-Device Telemetry on Apple M5 Pro" src="./assets/telemetry-light.png" width="100%" />
</picture>

</div>

### Context Scaling Ladder (16K to 128K Needle-in-a-Haystack)

Measured on the `128K` production server (`kv-format=int8`, `ple-memory=auto`, BF16 vision + DFlash2 enabled):

| Target Tier | Actual Prompt Tokens | TTFT | Prefill Speed | Decode Speed | Needle Hit | Net Swap Delta |
|---|---:|---:|---:|---:|:---:|---:|
| ~16K | `18,720` | `8.20 s` | `2,283.3 tok/s` | `113.59 tok/s` | Pass | `+0 MB` |
| ~32K | `37,389` | `16.92 s` | `2,210.1 tok/s` | `87.43 tok/s` | Pass | `+0 MB` |
| ~60K | `70,065` | `29.10 s` | `2,087.7 tok/s` | `87.21 tok/s` | Pass | `+0 MB` |
| **~128K** | **`128,405`** | **`54.25 s`** | **`2,023.2 tok/s`** | **`117.33 tok/s`** | **Pass** | **`-16 MB` (`0` new)** |

### Service Lifecycle & Auto-Recovery Metrics

| Lifecycle Event | Measured Time | Observed Behavior |
|---|---:|---|
| Initial cold start (35 GiB digest + Metal pipeline compile) | `~57 s` | One-time compilation cached locally |
| Warm start / `local-ai restart` | `4.0` to `6.1 s` | Weights load in `2.86 s`; restores persisted KV blocks |
| Idle weight release (`15m` timeout or `POST /v1/memory/release`) | `0.036 s` | Free system memory rises from `21%` to `70%`; LaunchAgent PID unchanged |
| Automatic wake on next request | `3.029 s` | Weights restore in `2.91 s`; no spurious restarts or client errors |

<details>
<summary><strong>Deep Dive: Phase 3 Parameter Ablation (32K · 3-Run Medians)</strong></summary>

<br />

| Configuration | Warm Boot | Chinese Median | Code Median | Engine Avg Decode | DFlash2 Acceptance | Metal Allocated |
|---|---:|---:|---:|---:|---:|---:|
| `activations=bf16`, `verify-rows=auto` | `20.19 s` (first vision compile) | `103.10 tok/s` | `199.11 tok/s` | `138.18 tok/s` | `37.55%` | `23.404 GiB` |
| **`activations=auto`, `verify-rows=auto`** (selected) | **`6.09 s`** | **`107.53 tok/s`** | **`200.58 tok/s`** | **`143.79 tok/s`** | **`39.42%`** | **`23.404 GiB`** |
| `activations=auto`, `verify-rows=all` | `5.41 s` | `110.89 tok/s` | `197.47 tok/s` | `145.66 tok/s` | `35.58%` | `23.404 GiB` |

Raw data: [`benchmarks/phase3_ablation.json`](./benchmarks/phase3_ablation.json)

</details>

<details>
<summary><strong>Deep Dive: 13-Domain Intelligence Evaluation (13/13 = 100.0%)</strong></summary>

<br />

Executed via [`scripts/eval_intelligence.py`](./scripts/eval_intelligence.py) with live `python3` and `sqlite3` assertion checks where applicable:

| # | Domain | Result | Latency | Output | Verification Method |
|---:|---|:---:|---:|---:|---|
| 1 | Math & Logic (`reasoning=low`) | PASS | `3.43 s` | `734 tok` | Exact train-meeting calculation (`10:40:43`) |
| 2 | Chinese Contract Analysis | PASS | `0.99 s` | `180 tok` | Exact milestone (`80万`) & penalty (`2,400元`) |
| 3 | English Systems Comprehension | PASS | `0.69 s` | `81 tok` | Extracted MoE `3B` active & KV/acceptance limiters |
| 4 | Python Algorithm Codegen | PASS | `0.58 s` | `132 tok` | **Live `python3` execution of 3 unit assertions (`exit=0`)** |
| 5 | Java 21 Spring Boot Backend | PASS | `2.94 s` | `447 tok` | Thread-safe `@Service` + `ConcurrentHashMap` + `Instant` TTL |
| 6 | SwiftUI macOS Interface | PASS | `3.71 s` | `640 tok` | `@Observable` store + `ProgressView` + interactive `Button` |
| 7 | SQL Aggregation & Sorting | PASS | `0.29 s` | `49 tok` | **Live `sqlite3` execution: `[(103, 180.0, 1), (101, 125.0, 2)]`** |
| 8 | Strict JSON Schema | PASS | `0.30 s` | `49 tok` | Schema conformance (`additionalProperties: false`) |
| 9 | Technical Risk Analysis | PASS | `3.62 s` | `384 tok` | Caught Redis lock expiry race + optimistic lock/renewal mitigation |
| 10 | Product PRD Synthesis | PASS | `4.61 s` | `434 tok` | User pain points, 3 MVP items, memory/latency/security NFRs |
| 11 | UI Architecture Vision | PASS | `0.96 s` | `127 tok` | Read `orders.v2`, `12` partitions, `6` replicas, `94% CPU` from PNG |
| 12 | Multi-Turn Tool Calling | PASS | `0.58 s` | `64 tok` | Dispatched `lookup_port_service({"port":8000})` & synthesized reply |
| 13 | Long-Context Extraction | PASS | `11.17 s` | `12 tok` | Extracted `ZETA-8842-QWEN4` from `25,274` prompt tokens |

Raw data: [`benchmarks/phase4_intelligence_eval.json`](./benchmarks/phase4_intelligence_eval.json)

</details>

<details>
<summary><strong>Deep Dive: Verified Model & Binary Manifest (Pinned SHA-256)</strong></summary>

<br />

| Artifact | Revision / Version | Size | Verified SHA-256 |
|---|---|---:|---|
| `splash-1.7.8-arm64-macos26.tar.gz` | `1.7.8` | `114 MiB` | `6d92a0fdf7b4347e19290519750496b11f365ee4033ed5fdb457a72dc63fa1c2` |
| `Qwen4-35B-A3B-Q4_K_M.gguf` | `0f8c3565` | `34.877 GiB` | `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a` |
| `mmproj-Qwen4-35B-A3B-BF16.gguf` | `0f8c3565` | `0.841 GiB` | `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe` |
| `RadixArk-Dflash2/model.safetensors` | `162f0a55` | `0.736 GiB` | `50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d` |

</details>

---

## Quick Start

### Prerequisites & Limits

- **Hardware & OS:** Apple M3 or newer, macOS `26.4+`, and at least `50 GiB` free SSD space (`~36.5 GiB` weights plus cache).
- **Memory:** `48 GB+` unified memory supports `128K` to `500K` context with BF16 vision; `36–47 GB` hosts should use `--context 32K` with vision disabled; hosts below `32 GB` are not recommended for `Q4_K_M` (`~23.4 GiB` resident Metal footprint)—see [`docs/MODEL.md`](./docs/MODEL.md) for the `llama.cpp` fallback.
- **Port:** `127.0.0.1:8000` must be available; the installer will not terminate unrelated processes occupying the port.

### Option A: Deploy via Any AI Coding Agent (AI-Native)

Clone this repository and hand it to **Claude Code, Codex CLI, DeepSeek Harness, Cursor, or Antigravity**:

> *"Read `AGENTS.md` and deploy this local Qwen4 infrastructure on my Mac."*

The agent follows [`AGENTS.md`](./AGENTS.md) and [`CLAUDE.md`](./CLAUDE.md): it runs a read-only hardware/RAM/disk/port preflight, requests confirmation before downloading `~36.5 GiB` of weights, sizes context to unified memory, installs Splash `1.7.8`, configures only the clients installed on the machine, and verifies all endpoints.

### Option B: One-Command Idempotent Installer

Run preflight, dry-run preview, and installation in order:

```bash
# 1. Read-only hardware, Metal, disk & client audit
./scripts/install.sh --preflight-only

# 2. Preview planned changes without modifying files
./scripts/install.sh --dry-run

# 3. Full idempotent install (auto-sizes context to RAM; installs LaunchAgent & local-ai CLI)
./scripts/install.sh

# Optional: enable 500K context and/or append Desktop DSH provider (with backup)
./scripts/install.sh --context 500K --with-desktop-dsh
```

### Daily Operations

```bash
# Service lifecycle & diagnostics
local-ai status
local-ai doctor
local-ai start | stop | restart
local-ai logs -f

# Reproducible benchmarking & API / intelligence verification
local-ai benchmark --runs 3
python3 scripts/verify_api.py
python3 scripts/eval_intelligence.py

# Clean rollback / uninstall (preserves cloud accounts)
./scripts/uninstall.sh --keep-models   # or --purge to also remove weights
```

For manual steps, upgrades, and troubleshooting, see [`docs/INSTALL.md`](./docs/INSTALL.md).

---

## Agent Integration

All three agent frameworks were validated end-to-end inside isolated Git + Python repositories ([`scripts/run_agent_e2e.py`](./scripts/run_agent_e2e.py)): each agent inspected the repo, executed failing tests, diagnosed and fixed 3 billing bugs, added a boundary test, re-verified `5/5 OK`, and wrote `FIX_REPORT.md`.

```bash
# 1. DeepSeek Harness (OpenAI Chat Completions)
local-ai dsh            # Launch DSH Web UI with Local Qwen4 overlay
local-ai dsh tui        # Launch DSH Terminal UI
local-ai dsh headless "Inspect this repository and summarize key modules"

# 2. Claude Code (Anthropic Messages API — preserves Anthropic cloud auth)
qwen-claude             # Alias for: local-ai claude

# 3. Codex CLI (OpenAI Responses API — preserves ~/.codex/config.toml)
qwen-codex              # Alias for: local-ai codex
```

| Agent | End-to-End Fix Time | Tests After Fix | Code Diff | Notable Verification |
|---|---:|:---:|---|---|
| **DeepSeek Harness** | `42.44 s` | `5/5 OK` | `+25 / -8` | `reasoningEffort: low` stabilized 23-tool dispatch |
| **Claude Code** | `44.01 s` | `5/5 OK` | `+20 / -9` | Native Anthropic `tool_use` / `tool_result` loop, WebSearch disabled |
| **Codex CLI** | `97.86 s` | `5/5 OK` | `+17 / -9` | Processed `132,029 tok`; recovered cleanly when sandbox rejected `rm -rf` |

> **Third-Party GUI Audit:** Cherry Studio is excluded and not installed. [`Codingns4DSH`](https://github.com/jingyi0605/Codingns4DSH) (`0.2.3-beta.9`, `GPL-3.0-or-later`) was audited and kept optional—native DSH Web UI and Splash's built-in Web UI already cover workspace workflows without introducing beta, `pnpm`/`tmux`, or remote-relay dependencies. See [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md) for isolated-profile instructions.

---

## Security & Compliance

> [!IMPORTANT]
> **DealignAI Community Model License v0.3:** Personal, research, and internal business use (including paid client deliverables) are permitted. **Operating a third-party hosted inference service (paid or free) is prohibited** without a separate written agreement with `eric@dealign.ai`.

- **Loopback-Only Surface:** Bound strictly to `127.0.0.1:8000` with explicit `NO_PROXY=127.0.0.1,localhost,::1`; `local-ai doctor` checks that no wildcard `*:8000` listener is exposed.
- **Zero Cloud Config Pollution:** Existing `~/.codex/config.toml`, `~/.codex/auth.json`, `~/.dsh/.credentials.yaml`, `~/.claude/`, SSH, and Git credentials are not overwritten. Desktop `~/.dsh/profiles/desktop/cordis.patch.yml` is untouched by default and only backed up and appended when `--with-desktop-dsh` is explicitly passed.
- **Hardened Cache & Clean OS Defaults:** `~/AI/cache/splash-prefix` is restricted to `0700` (`16 GiB` default quota, `32 GiB` at `500K`); macOS `iogpu.wired_limit_mb` (wired memory limit) and Swap settings are never altered.

---

## Documentation

Large weights, caches, and logs reside in `~/AI/`; versioned scripts, configs, raw benchmark JSONs, and all 12 technical documents are stored in this repository:

| Document | Scope |
|---|---|
| [`docs/README.md`](./docs/README.md) | Documentation index & command reference |
| [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | 5-layer topology, protocol routing & `~/AI/` directory map |
| [`docs/HARDWARE-AUDIT.md`](./docs/HARDWARE-AUDIT.md) | Apple M5 Pro, Metal 4 working set, memory/Swap baseline & toolchain audit |
| [`docs/MODEL.md`](./docs/MODEL.md) | Model revisions, exact byte counts, SHA-256 checksums & license terms |
| [`docs/INSTALL.md`](./docs/INSTALL.md) | Idempotent install, resumable download, upgrade, rollback & uninstall |
| [`docs/CONFIGURATION.md`](./docs/CONFIGURATION.md) | `server.env`, Splash flags, LaunchAgent plist & `local-ai` CLI |
| [`docs/PERFORMANCE.md`](./docs/PERFORMANCE.md) | PLE streaming math, DFlash2 acceptance, ablation & 128K scaling |
| [`docs/BENCHMARK.md`](./docs/BENCHMARK.md) | Full 3-run median tables, 13-domain eval & 3-agent E2E records |
| [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md) | DSH, Claude Code, Codex CLI, ChatGPT Desktop & Codingns4DSH guide |
| [`docs/SECURITY.md`](./docs/SECURITY.md) | Loopback isolation, approval gates, cache hygiene & supply-chain audit |
| [`docs/TROUBLESHOOTING.md`](./docs/TROUBLESHOOTING.md) | Diagnostics for port conflicts, download resume, memory pressure & launchd |
| [`docs/CHANGELOG.md`](./docs/CHANGELOG.md) | Release milestones & engineering decisions |

<details>
<summary><strong>Repository Layout</strong></summary>

```text
.
├── README.md                         # English landing page (default)
├── README.zh-CN.md                   # Chinese edition (简体中文)
├── AGENTS.md / CLAUDE.md             # AI-native deployment contract
├── LICENSE                           # Apache 2.0 for repo scripts & templates
├── GOAL.md                           # Original mission specification
├── assets/                           # HeroUI 3.2.8 Retina visuals (EN/ZH · light & dark)
├── configs/                          # Portable server.env, LaunchAgent .tmpl, DSH & Codex overlays
├── scripts/                          # install.sh, uninstall.sh, local-ai CLI, downloader & eval suites
├── benchmarks/                       # 7 raw M5 Pro reference JSON logs
└── docs/                             # Complete 12-document engineering handbook
```

</details>
