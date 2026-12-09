# AGENTS.md — AI-Native Deployment Contract

This file defines the authoritative, zero-assumption deployment protocol for any AI coding agent (Claude Code, Codex CLI, DeepSeek Harness, Cursor, Antigravity, etc.) asked to deploy or maintain this repository on a user's Mac.

## Mission

Deploy a single-weight, single-daemon **DealignAI Qwen4-35B-A3B Q4_K_M + BF16 Vision + RadixArk DFlash2** local inference core powered by **Splash 1.7.8** on `http://127.0.0.1:8000` (model ID `qwen4-35b-a3b-local`), managed via macOS `LaunchAgent` (`com.localai.qwen4`) and `~/.local/bin/local-ai`, with non-intrusive integration for whichever local agents (DSH, Claude Code, Codex CLI) are installed.

## Mandatory Execution Order

### Step 0 — Read-Only Preflight (NEVER skip, NEVER modify files yet)

Run the read-only hardware, OS, memory, disk, port, and client audit:

```bash
./scripts/install.sh --preflight-only
```

Interpret the output strictly:
- **Splash 1.7.8 requirements**: Apple Silicon **M3 or newer**, **macOS 26.4+**, **≥ 50 GiB free SSD space**, and **≥ 36 GB unified RAM** (`48 GB+` strongly recommended for `128K–500K` context + BF16 vision).
- **If the host fails M3+ or macOS 26.4+**: STOP. Do NOT force-install Splash. Inform the user and recommend the official `llama.cpp` fallback documented in `docs/MODEL.md` / `GOAL.md`.
- **If RAM is `36–47 GB`**: Recommend `--context 32K` (and disabling vision if memory is tight).
- **If RAM is `< 32 GB`**: STOP and warn the user that `Q4_K_M` requires `~23.4 GiB` resident Metal memory; ask before proceeding or suggest `IQ2_XXS` via `llama.cpp`.
- **If port `8000` is in use**: Identify the occupying process with `lsof -nP -iTCP:8000 -sTCP:LISTEN` and ask the user before taking any action. NEVER kill unrelated applications.

### Step 1 — Explicit User Confirmation Gate

Before writing files or downloading weights, summarize the Step 0 preflight result and obtain explicit user confirmation for:
1. Downloading **~36.5 GiB** of SHA-256 verified weights into `~/AI/models/qwen4/`.
2. Target context tier (`128K` default on 48 GB+, optional `500K` via `--context 500K`).
3. Installing macOS LaunchAgent `~/Library/LaunchAgents/com.localai.qwen4.plist` (`RunAtLoad=true`, `15m` idle memory release).
4. Whether to also register `local-qwen4` inside Desktop DeepSeek Harness (`--with-desktop-dsh`, off by default).

### Step 2 — Run the Idempotent Installer

Preview with `--dry-run` first if uncertain, then execute with confirmed flags:

```bash
./scripts/install.sh --dry-run
./scripts/install.sh --context auto   # or --context 500K, --with-desktop-dsh, --route proxy
```

Notes for agents:
- `scripts/download_models.py` uses 16 MiB chunked parallel Range downloads with crash-safe `.part.json` resume and stall auto-recovery. Do **not** replace it with default single-stream `curl` or slow `hf_xet` unless requested.
- If direct CDN throughput is blocked on the user's network, re-run with `--route proxy` (resumes cleanly from saved chunks).
- Never download the full Hugging Face repository or unused quantizations.

### Step 3 — Objective Verification (Evidence Only)

Do not declare deployment complete until all checks pass with real output:

```bash
~/.local/bin/local-ai status
~/.local/bin/local-ai doctor
~/AI/runtime/splash/python/bin/python3 scripts/verify_api.py
```

Optional deeper verification (if requested by the user):

```bash
~/.local/bin/local-ai benchmark --runs 3
~/AI/runtime/splash/python/bin/python3 scripts/eval_intelligence.py
```

## Non-Negotiable Red Lines

1. **Zero Cloud Config Pollution**:
   - NEVER overwrite `~/.codex/config.toml` or `~/.codex/auth.json` (Codex uses the independent layered profile `~/.codex/local_qwen4.config.toml`).
   - NEVER overwrite `~/.claude/` global settings (Claude Code uses private per-process env via `local-ai claude` / `qwen-claude`).
   - NEVER manually edit or print secrets from `~/.dsh/.credentials.yaml`, `~/.ssh`, or Git credentials.
2. **Zero Destructive OS Tweaks**:
   - NEVER modify macOS `iogpu.wired_limit_mb` / `wired memory limit` or disable Swap.
   - NEVER kill unrelated running desktop applications or delete existing user model caches.
3. **Security & Compliance**:
   - Bind strictly to `127.0.0.1:8000` (never default to `0.0.0.0`).
   - Keep `~/AI/cache/splash-prefix` at `0700`.
   - Never disable interactive human approval modes (`--permission-mode default` in Claude Code, native sandbox in Codex/DSH).
   - Never install Cherry Studio, and never patch/hijack `ChatGPT.app`.
   - Never silently swap `DealignAI Qwen4-35B-A3B Q4_K_M` for another model (such as Unsloth) without user approval.
   - Respect `DealignAI Community Model License v0.3`: local personal/internal use only; do not configure public third-party hosted inference endpoints.

## Clean Rollback & Uninstall

```bash
./scripts/uninstall.sh --keep-models   # Removes service/runtime/CLI, keeps ~36.5 GiB weights
./scripts/uninstall.sh --purge         # Full removal including weights (cloud configs untouched)
```
