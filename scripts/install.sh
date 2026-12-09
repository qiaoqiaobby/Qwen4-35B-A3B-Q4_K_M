#!/bin/bash
set -euo pipefail

# Portable, idempotent installer for Qwen4-35B-A3B Local AI Infrastructure (Apple Silicon + Splash 1.7.8)
# Zero hardcoded user paths; auto-detects hardware, Metal limits, disk space, and installed Agents.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AI_HOME="${AI_HOME:-$HOME/AI}"
BIN_DIR="${LOCAL_AI_BIN_DIR:-$HOME/.local/bin}"
SPLASH_VERSION="1.7.8"
SPLASH_TARBALL="splash-${SPLASH_VERSION}-arm64-macos26.tar.gz"
SPLASH_URL="https://github.com/incoai/splash/releases/download/${SPLASH_VERSION}/${SPLASH_TARBALL}"
SPLASH_SHA_URL="${SPLASH_URL}.sha256"

DRY_RUN=0
PREFLIGHT_ONLY=0
SKIP_DOWNLOAD=0
SKIP_LAUNCHAGENT=0
WITH_DESKTOP_DSH=0
FORCE=0
CONTEXT_OPT="auto"
DL_ROUTE="direct"
DL_WORKERS="32"

usage() {
  cat <<'EOF'
Usage: ./scripts/install.sh [options]

Options:
  --preflight-only          Run read-only hardware/OS/disk/agent audit and exit
  --dry-run                 Audit environment and print planned actions without modifying files
  --ai-home <path>          Override runtime/model root directory (default: ~/AI)
  --context <val>           Context window: auto | 32K | 64K | 128K | 500K (default: auto)
  --skip-download           Skip downloading model weights (~36.5 GiB)
  --skip-launchagent        Skip installing/starting macOS LaunchAgent com.localai.qwen4
  --with-desktop-dsh        Also add local-qwen4 provider to ~/.dsh/profiles/desktop/cordis.patch.yml (backs up first)
  --route <direct|proxy>    CDN route for model downloader (default: direct)
  --workers <N>             Parallel chunk streams for model downloader (default: 32)
  --force                   Proceed even when hardware/RAM warnings are raised
  -h, --help                Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --preflight-only) PREFLIGHT_ONLY=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --ai-home) AI_HOME="$2"; shift 2 ;;
    --context) CONTEXT_OPT="$2"; shift 2 ;;
    --skip-download) SKIP_DOWNLOAD=1; shift ;;
    --skip-launchagent) SKIP_LAUNCHAGENT=1; shift ;;
    --with-desktop-dsh) WITH_DESKTOP_DSH=1; shift ;;
    --route) DL_ROUTE="$2"; shift 2 ;;
    --workers) DL_WORKERS="$2"; shift 2 ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[install] Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

log() { printf '[install] %s\n' "$*"; }
warn() { printf '[install] WARNING: %s\n' "$*" >&2; }
die() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

# --- Step 1: Hardware & OS Preflight ---
OS_NAME="$(uname -s)"
ARCH="$(uname -m)"
[[ "$OS_NAME" == "Darwin" && "$ARCH" == "arm64" ]] || die "Requires Apple Silicon macOS (detected ${OS_NAME}/${ARCH}). For Linux/CUDA/x86, use llama.cpp."

MACOS_VER="$(sw_vers -productVersion)"
CHIP_BRAND="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo "Apple Silicon")"
RAM_BYTES="$(sysctl -n hw.memsize)"
RAM_GB="$(( RAM_BYTES / 1073741824 ))"
FREE_KB="$(df -k "$HOME" | awk 'NR==2{print $4}')"
FREE_GIB="$(( FREE_KB / 1048576 ))"

METAL_MAX_GIB="$(/usr/bin/python3 -c '
import ctypes
try:
    objc = ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
    metal = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Metal.framework/Metal")
    objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_msgSend.restype = ctypes.c_uint64
    objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    metal.MTLCreateSystemDefaultDevice.restype = ctypes.c_void_p
    dev = metal.MTLCreateSystemDefaultDevice()
    if dev:
        val = objc.objc_msgSend(dev, objc.sel_registerName(b"recommendedMaxWorkingSetSize"))
        print(f"{val / 1073741824:.2f}")
    else:
        print("unknown")
except Exception:
    print("unknown")
' 2>/dev/null || echo "unknown")"

# Check macOS >= 26.4 for Splash 1.7.8
MACOS_OK="$(/usr/bin/python3 -c '
v = tuple(int(x) for x in "'"$MACOS_VER"'".split(".")[:2])
print("1" if v >= (26, 4) else "0")
')"

# Check Apple M3+ (M3/M4/M5...)
CHIP_OK="$(/usr/bin/python3 -c '
import re
m = re.search(r"M(\d+)", "'"$CHIP_BRAND"'")
print("1" if (m and int(m.group(1)) >= 3) else "0")
')"

# Determine recommended sizing tier from unified RAM
ENABLE_VISION="1"
MAX_CACHE_DISK="16G"
case "$CONTEXT_OPT" in
  32K|32k) MAX_CONTEXT="32768" ;;
  64K|64k) MAX_CONTEXT="65536" ;;
  128K|128k) MAX_CONTEXT="131072" ;;
  500K|500k|512000) MAX_CONTEXT="512000"; MAX_CACHE_DISK="32G" ;;
  auto)
    if (( RAM_GB >= 48 )); then
      MAX_CONTEXT="131072"
      MAX_CACHE_DISK="16G"
    elif (( RAM_GB >= 36 )); then
      MAX_CONTEXT="32768"
      MAX_CACHE_DISK="16G"
      ENABLE_VISION="0"
    else
      MAX_CONTEXT="32768"
      ENABLE_VISION="0"
    fi
    ;;
  *) MAX_CONTEXT="$CONTEXT_OPT" ;;
esac
DSH_TIMEOUT_MS="300000"
(( MAX_CONTEXT >= 262144 )) && DSH_TIMEOUT_MS="600000"
CODEX_COMPACT="$(( MAX_CONTEXT * 90 / 100 ))"

# Discover optional clients
DSH_BIN="$(command -v dsh 2>/dev/null || true)"
[[ -z "$DSH_BIN" && -x "/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh" ]] && DSH_BIN="/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh"

CODEX_BIN="$(command -v codex 2>/dev/null || true)"
[[ -z "$CODEX_BIN" && -x "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex" ]] && CODEX_BIN="/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"

CLAUDE_BIN="$(command -v claude 2>/dev/null || true)"
if [[ -z "$CLAUDE_BIN" ]]; then
  for c in "$HOME/.local/bin/claude" "/opt/homebrew/bin/claude" "/usr/local/bin/claude" "$HOME"/.nvm/versions/node/*/bin/claude; do
    if [[ -x "$c" ]]; then CLAUDE_BIN="$c"; break; fi
  done
fi

PORT8000_BUSY=0
if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then
  PORT8000_BUSY=1
fi

echo "=== Preflight Hardware & Environment Audit ==="
echo "  Chip:             ${CHIP_BRAND} (M3+ check: $([[ "$CHIP_OK" == "1" ]] && echo PASS || echo FAIL))"
echo "  macOS:            ${MACOS_VER} (>= 26.4 check: $([[ "$MACOS_OK" == "1" ]] && echo PASS || echo FAIL))"
echo "  Unified Memory:   ${RAM_GB} GB (Metal recommendedMaxWorkingSetSize: ${METAL_MAX_GIB} GiB)"
echo "  Disk Free (~):    ${FREE_GIB} GiB (required >= 50 GiB for weights + cache)"
echo "  Target AI_HOME:   ${AI_HOME}"
echo "  Recommended Plan: context=${MAX_CONTEXT}, vision=${ENABLE_VISION}, disk_cache=${MAX_CACHE_DISK}"
echo "  Port 8000:        $([[ "$PORT8000_BUSY" == "1" ]] && echo "IN USE" || echo "FREE")"
echo "  Detected Clients: DSH=${DSH_BIN:-not found} | Claude=${CLAUDE_BIN:-not found} | Codex=${CODEX_BIN:-not found}"

COMPAT_FAIL=0
if [[ "$CHIP_OK" != "1" ]]; then
  warn "Splash requires Apple M3 or newer (detected: ${CHIP_BRAND}). Use llama.cpp fallback instead."
  COMPAT_FAIL=1
fi
if [[ "$MACOS_OK" != "1" ]]; then
  warn "Splash ${SPLASH_VERSION} requires macOS 26.4+ (detected: ${MACOS_VER}). Use llama.cpp fallback instead."
  COMPAT_FAIL=1
fi
if (( RAM_GB < 32 )); then
  warn "Qwen4-35B-A3B Q4_K_M requires ~23.4 GiB Metal memory (36 GB+ RAM strongly recommended; detected ${RAM_GB} GB). Consider IQ2_XXS or llama.cpp."
  COMPAT_FAIL=1
fi
if (( SKIP_DOWNLOAD == 0 && FREE_GIB < 50 )); then
  warn "Less than 50 GiB free disk space (${FREE_GIB} GiB). Model weights (~36.5 GiB) + cache require >= 50 GiB."
  COMPAT_FAIL=1
fi

if (( PREFLIGHT_ONLY == 1 )); then
  exit "$COMPAT_FAIL"
fi

if (( COMPAT_FAIL == 1 && FORCE == 0 )); then
  die "Preflight checks raised blocking warnings. Re-run with --force only if you accept the risk."
fi

if (( DRY_RUN == 1 )); then
  echo "=== Dry-Run Plan (no files modified) ==="
  echo "  1. Create directory hierarchy under ${AI_HOME}"
  echo "  2. Install & SHA-256 verify Splash ${SPLASH_VERSION} -> ${AI_HOME}/runtime/splash"
  echo "  3. Render ${AI_HOME}/configs/server.env (ctx=${MAX_CONTEXT}, vision=${ENABLE_VISION}, cache=${MAX_CACHE_DISK})"
  echo "  4. Install CLI tools -> ${BIN_DIR}/{local-ai,qwen-claude,qwen-codex}"
  echo "  5. Configure detected agents (DSH overlay, Codex independent profile if Codex present; desktop DSH=${WITH_DESKTOP_DSH})"
  echo "  6. Download & SHA-256 verify weights (skip=${SKIP_DOWNLOAD}, route=${DL_ROUTE}, workers=${DL_WORKERS})"
  echo "  7. Render & validate LaunchAgent ~/Library/LaunchAgents/com.localai.qwen4.plist (skip=${SKIP_LAUNCHAGENT})"
  exit 0
fi

# --- Step 2: Directory Layout ---
log "Creating directory layout under ${AI_HOME}..."
mkdir -p \
  "${AI_HOME}/models/qwen4/dealignai-q4-k-m" \
  "${AI_HOME}/models/qwen4/vision" \
  "${AI_HOME}/models/qwen4/draft" \
  "${AI_HOME}/runtime/splash/bin" \
  "${AI_HOME}/configs/backups" \
  "${AI_HOME}/cache/splash-prefix" \
  "${AI_HOME}/benchmarks" \
  "${AI_HOME}/scripts/fixtures" \
  "${AI_HOME}/logs" \
  "${AI_HOME}/docs" \
  "${BIN_DIR}"
chmod 700 "${AI_HOME}/cache/splash-prefix" "${AI_HOME}/configs/backups"

# --- Step 3: Install & Verify Splash 1.7.8 (idempotent) ---
if [[ -f "${AI_HOME}/runtime/splash/release.json" ]] && grep -q "\"${SPLASH_VERSION}\"" "${AI_HOME}/runtime/splash/release.json" && [[ -x "${AI_HOME}/runtime/splash/engine/splash" ]]; then
  log "Splash ${SPLASH_VERSION} already installed at ${AI_HOME}/runtime/splash (skipping download)."
else
  log "Downloading & verifying Splash ${SPLASH_VERSION}..."
  curl -fL --retry 3 -A "local-ai-installer/1.0" -o "${AI_HOME}/runtime/${SPLASH_TARBALL}.sha256" "${SPLASH_SHA_URL}"
  curl -fL --retry 3 -A "local-ai-installer/1.0" -o "${AI_HOME}/runtime/${SPLASH_TARBALL}" "${SPLASH_URL}"
  EXPECTED_SHA="$(tr -d '[:space:]' < "${AI_HOME}/runtime/${SPLASH_TARBALL}.sha256")"
  ACTUAL_SHA="$(shasum -a 256 "${AI_HOME}/runtime/${SPLASH_TARBALL}" | awk '{print $1}')"
  [[ "$EXPECTED_SHA" == "$ACTUAL_SHA" ]] || die "Splash SHA-256 mismatch! expected=${EXPECTED_SHA} actual=${ACTUAL_SHA}"
  tar -xzf "${AI_HOME}/runtime/${SPLASH_TARBALL}" -C "${AI_HOME}/runtime/splash" --strip-components=1
fi

cat > "${AI_HOME}/runtime/splash/bin/splash" <<EOF
#!/bin/sh
ROOT="${AI_HOME}/runtime/splash"
export PYTHONPATH="\$ROOT"
exec "\$ROOT/python/bin/python3" -s -P -m install.launcher "\$@"
EOF
chmod +x "${AI_HOME}/runtime/splash/bin/splash"
"${AI_HOME}/runtime/splash/engine/splash" device-check || die "Splash Metal device-check failed."
log "Splash $("${AI_HOME}/runtime/splash/bin/splash" --version) verified."

# --- Step 4: Sync Scripts & Render Configs ---
log "Installing portable scripts & CLI launchers..."
cp "${REPO_ROOT}"/scripts/*.sh "${REPO_ROOT}"/scripts/*.py "${AI_HOME}/scripts/"
cp "${REPO_ROOT}"/scripts/fixtures/*.png "${AI_HOME}/scripts/fixtures/" 2>/dev/null || true
cp "${REPO_ROOT}/scripts/local-ai" "${REPO_ROOT}/scripts/qwen-claude" "${REPO_ROOT}/scripts/qwen-codex" "${AI_HOME}/scripts/"
chmod +x "${AI_HOME}"/scripts/*.sh "${AI_HOME}"/scripts/*.py "${AI_HOME}/scripts/local-ai" "${AI_HOME}/scripts/qwen-claude" "${AI_HOME}/scripts/qwen-codex"

cp "${AI_HOME}/scripts/local-ai" "${BIN_DIR}/local-ai"
cp "${AI_HOME}/scripts/qwen-claude" "${BIN_DIR}/qwen-claude"
cp "${AI_HOME}/scripts/qwen-codex" "${BIN_DIR}/qwen-codex"
chmod +x "${BIN_DIR}/local-ai" "${BIN_DIR}/qwen-claude" "${BIN_DIR}/qwen-codex"

cat > "${AI_HOME}/configs/server.env" <<EOF
# Rendered by scripts/install.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ)
AI_HOME="${AI_HOME}"
SPLASH_ROOT="${AI_HOME}/runtime/splash"
MODEL_GGUF="${AI_HOME}/models/qwen4/dealignai-q4-k-m/Qwen4-35B-A3B-Q4_K_M.gguf"
MMPROJ_GGUF="${AI_HOME}/models/qwen4/vision/mmproj-Qwen4-35B-A3B-BF16.gguf"
DRAFT_DIR="${AI_HOME}/models/qwen4/draft/RadixArk-Qwen4-35B-A3B-Dflash2"
CACHE_DIR="${AI_HOME}/cache/splash-prefix"

HOST="127.0.0.1"
PORT="8000"
MODEL_DISPLAY_ID="dealignai/Qwen4-35B-A3B-Q4_K_M"
SERVED_MODEL_NAME="qwen4-35b-a3b-local"

MAX_CONTEXT="${MAX_CONTEXT}"
MAX_CONCURRENT_REQUESTS="1"
DEFAULT_REASONING_EFFORT="none"
ACTIVATIONS="auto"
VERIFY_ROWS="auto"
KV_FORMAT="int8"
PLE_MEMORY="auto"
EXPERT_MEMORY="auto"
MAX_CACHE_DISK="${MAX_CACHE_DISK}"
IDLE_RELEASE="15m"
REQUEST_TIMEOUT="15m"
SHUTDOWN_TIMEOUT="10s"

ENABLE_VISION="${ENABLE_VISION}"
ENABLE_DRAFT="1"
PERSISTENT_CACHE="1"
EOF

cat > "${AI_HOME}/configs/dsh-local-qwen4.patch.yml" <<EOF
# DeepSeek Harness (DSH) non-destructive patch overlay for Local Qwen4 (Splash)
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      local-qwen4:
        displayName: "Local Qwen4 (Apple Silicon Metal)"
        api: "openai-completions"
        baseURL: "http://127.0.0.1:8000/v1"
        apiKeyEnv: "LOCAL_QWEN4_API_KEY"
        timeoutMs: ${DSH_TIMEOUT_MS}
        reasoning: "low"
        models:
          - id: "qwen4-35b-a3b-local"
            name: "Qwen4-35B-A3B Q4_K_M (Local)"
            contextWindow: ${MAX_CONTEXT}
            maxTokens: 32768
            input:
              - text
              - image
            reasoningEfforts:
              off: "none"
              low: "low"
              high: "high"
              xhigh: "xhigh"

- id: agent-default-model
  config:
    provider: local-qwen4
    model: qwen4-35b-a3b-local
    reasoningEffort: low
EOF

# Non-intrusive Codex independent profile (only if Codex or ~/.codex exists)
if [[ -n "$CODEX_BIN" || -d "$HOME/.codex" ]]; then
  mkdir -p "$HOME/.codex"
  cat > "$HOME/.codex/local_qwen4.config.toml" <<EOF
# Independent Codex CLI profile for Local Qwen4 (never modifies ~/.codex/config.toml)
model = "qwen4-35b-a3b-local"
model_provider = "local_qwen4"
model_reasoning_effort = "none"
model_context_window = ${MAX_CONTEXT}
model_auto_compact_token_limit = ${CODEX_COMPACT}
web_search = "disabled"

[model_providers.local_qwen4]
name = "Local Qwen4 (Splash Metal)"
base_url = "http://127.0.0.1:8000/v1"
wire_api = "responses"
env_key = "SPLASH_API_KEY"
requires_openai_auth = false
EOF
  chmod 600 "$HOME/.codex/local_qwen4.config.toml"
  log "Installed independent Codex profile -> ~/.codex/local_qwen4.config.toml (cloud config untouched)."
fi

# Optional opt-in Desktop DSH integration
if (( WITH_DESKTOP_DSH == 1 )); then
  DSH_DESKTOP_PATCH="$HOME/.dsh/profiles/desktop/cordis.patch.yml"
  if [[ -f "$DSH_DESKTOP_PATCH" ]]; then
    cp -p "$DSH_DESKTOP_PATCH" "${AI_HOME}/configs/backups/dsh-desktop-cordis.patch.yml.bak"
    "${AI_HOME}/runtime/splash/python/bin/python3" -c '
import pathlib, sys
p = pathlib.Path(sys.argv[1])
ctx = int(sys.argv[2])
tout = int(sys.argv[3])
txt = p.read_text(encoding="utf-8")
if "local-qwen4:" not in txt and "    providers:\n" in txt:
    block = f"""    providers:
      local-qwen4:
        displayName: "Local Qwen4 (Apple Silicon Metal)"
        api: "openai-completions"
        baseURL: "http://127.0.0.1:8000/v1"
        apiKeyEnv: "LOCAL_QWEN4_API_KEY"
        timeoutMs: {tout}
        reasoning: "low"
        models:
          - id: "qwen4-35b-a3b-local"
            name: "Qwen4-35B-A3B Q4_K_M (Local)"
            contextWindow: {ctx}
            maxTokens: 32768
            input:
              - text
              - image
            reasoningEfforts:
              off: "none"
              low: "low"
              high: "high"
              xhigh: "xhigh"
"""
    p.write_text(txt.replace("    providers:\n", block, 1), encoding="utf-8")
    p.chmod(0o600)
    print("[install] Added local-qwen4 to Desktop DSH cordis.patch.yml (backup kept).")
else:
    print("[install] Desktop DSH already configured or providers block absent; skipping.")
' "$DSH_DESKTOP_PATCH" "$MAX_CONTEXT" "$DSH_TIMEOUT_MS"
    launchctl setenv LOCAL_QWEN4_API_KEY local || true
  else
    warn "Desktop DSH profile not found at $DSH_DESKTOP_PATCH; use 'local-ai dsh' instead."
  fi
fi

# Sync docs
cp "${REPO_ROOT}"/docs/*.md "${AI_HOME}/docs/" 2>/dev/null || true

# --- Step 5: Download & Verify Model Weights ---
if (( SKIP_DOWNLOAD == 0 )); then
  log "Downloading & verifying Qwen4-35B-A3B Q4_K_M + BF16 mmproj + DFlash2 (~36.5 GiB)..."
  AI_HOME="${AI_HOME}" "${AI_HOME}/runtime/splash/python/bin/python3" -u "${AI_HOME}/scripts/download_models.py" \
    --stage all --route "${DL_ROUTE}" --workers "${DL_WORKERS}"
else
  log "Skipping model weight download (--skip-download)."
fi

# --- Step 6: Render & Register macOS LaunchAgent ---
if (( SKIP_LAUNCHAGENT == 0 )); then
  mkdir -p "$HOME/Library/LaunchAgents"
  PLIST_OUT="$HOME/Library/LaunchAgents/com.localai.qwen4.plist"
  sed -e "s|{{HOME}}|${HOME}|g" -e "s|{{AI_HOME}}|${AI_HOME}|g" \
    "${REPO_ROOT}/configs/com.localai.qwen4.plist.tmpl" > "${PLIST_OUT}"
  plutil -lint "${PLIST_OUT}" >/dev/null || die "LaunchAgent plist validation failed."
  log "Installed & validated LaunchAgent -> ${PLIST_OUT}"
  if (( SKIP_DOWNLOAD == 0 )); then
    AI_HOME="${AI_HOME}" "${BIN_DIR}/local-ai" restart
    AI_HOME="${AI_HOME}" "${BIN_DIR}/local-ai" doctor
    "${AI_HOME}/runtime/splash/python/bin/python3" "${AI_HOME}/scripts/verify_api.py"
  fi
else
  log "Skipping LaunchAgent registration (--skip-launchagent)."
fi

if [[ ":$PATH:" != *":${BIN_DIR}:"* ]]; then
  echo ""
  echo "[install] NOTE: Add ${BIN_DIR} to your shell PATH:"
  echo "  export PATH=\"${BIN_DIR}:\$PATH\""
fi
log "Installation complete."
