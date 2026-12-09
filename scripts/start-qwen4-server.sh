#!/bin/bash
set -euo pipefail

AI_HOME="${AI_HOME:-$HOME/AI}"
CONFIG_FILE="${LOCAL_AI_SERVER_ENV:-$AI_HOME/configs/server.env}"
if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "[local-ai] ERROR: Missing server config: $CONFIG_FILE" >&2
  exit 1
fi
# shellcheck source=/dev/null
source "$CONFIG_FILE"

SPLASH_BIN="$SPLASH_ROOT/bin/splash"
if [[ ! -x "$SPLASH_BIN" ]]; then
  echo "[local-ai] ERROR: Splash launcher not executable: $SPLASH_BIN" >&2
  exit 1
fi
if [[ ! -f "$MODEL_GGUF" ]]; then
  echo "[local-ai] ERROR: Main model GGUF missing: $MODEL_GGUF" >&2
  exit 1
fi

# Guard against duplicate launch or port conflict
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "[local-ai] ERROR: TCP port $PORT is already in use:" >&2
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >&2 || true
  exit 1
fi

mkdir -p "$CACHE_DIR" "$AI_HOME/logs"
chmod 700 "$CACHE_DIR"

# Ensure loopback never traverses any inherited proxy
export NO_PROXY="127.0.0.1,localhost,::1"
export no_proxy="127.0.0.1,localhost,::1"
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy || true

ARGS=(
  serve
  --model "$MODEL_DISPLAY_ID"
  --model-dir "$MODEL_GGUF"
  --served-model-name "$SERVED_MODEL_NAME"
  --announce-served-name
  --host "$HOST"
  --port "$PORT"
  --max-context "$MAX_CONTEXT"
  --max-concurrent-requests "$MAX_CONCURRENT_REQUESTS"
  --default-reasoning-effort "$DEFAULT_REASONING_EFFORT"
  --activations "$ACTIVATIONS"
  --verify-rows "$VERIFY_ROWS"
  --kv-format "$KV_FORMAT"
  --idle-release "$IDLE_RELEASE"
  --max-cache-disk "$MAX_CACHE_DISK"
  --request-timeout "$REQUEST_TIMEOUT"
  --shutdown-timeout "$SHUTDOWN_TIMEOUT"
  --sampling-default "temperature=1.0"
  --sampling-default "top_p=0.95"
  --sampling-default "top_k=20"
)

if [[ -n "${MAX_MEMORY:-}" && "${MAX_MEMORY}" != "auto" ]]; then
  ARGS+=(--max-memory "$MAX_MEMORY")
fi
if [[ -n "${PLE_MEMORY:-}" && "${PLE_MEMORY}" != "auto" ]]; then
  ARGS+=(--ple-memory "$PLE_MEMORY")
fi
if [[ -n "${EXPERT_MEMORY:-}" && "${EXPERT_MEMORY}" != "auto" ]]; then
  ARGS+=(--expert-memory "$EXPERT_MEMORY")
fi
if [[ "${PERSISTENT_CACHE:-1}" == "1" ]]; then
  ARGS+=(--persistent-cache --cache-dir "$CACHE_DIR")
fi
if [[ "${ENABLE_VISION:-1}" == "1" && -f "$MMPROJ_GGUF" ]]; then
  ARGS+=(--mmproj "$MMPROJ_GGUF")
else
  ARGS+=(--language-only)
fi
if [[ "${ENABLE_DRAFT:-1}" == "1" && -d "$DRAFT_DIR" ]]; then
  ARGS+=(--draft-model "$DRAFT_DIR")
fi

echo "[local-ai] Starting Splash on http://${HOST}:${PORT} (model=${SERVED_MODEL_NAME}, ctx=${MAX_CONTEXT})"
exec "$SPLASH_BIN" "${ARGS[@]}"
