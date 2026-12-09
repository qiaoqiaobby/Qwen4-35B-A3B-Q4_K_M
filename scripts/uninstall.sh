#!/bin/bash
set -euo pipefail

# Clean, non-destructive uninstaller for Qwen4 Local AI Infrastructure.
# Preserves all cloud Agent configs (~/.codex/config.toml, ~/.claude/, ~/.dsh/.credentials.yaml).

AI_HOME="${AI_HOME:-$HOME/AI}"
BIN_DIR="${LOCAL_AI_BIN_DIR:-$HOME/.local/bin}"
PLIST_LABEL="com.localai.qwen4"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_LABEL}.plist"
GUI_DOMAIN="gui/$(id -u)"

PURGE_MODELS=0

usage() {
  cat <<'EOF'
Usage: ./scripts/uninstall.sh [--keep-models | --purge]

Options:
  --keep-models   Stop service and remove LaunchAgent, CLI, runtime & cache, keeping ~/AI/models (default)
  --purge         Remove everything under ~/AI including ~36.5 GiB downloaded model weights
  -h, --help      Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep-models) PURGE_MODELS=0; shift ;;
    --purge) PURGE_MODELS=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "[uninstall] Unknown option: $1" >&2; usage; exit 2 ;;
  esac
done

echo "[uninstall] Stopping LaunchAgent ${PLIST_LABEL}..."
launchctl bootout "${GUI_DOMAIN}/${PLIST_LABEL}" 2>/dev/null || true
rm -f "${PLIST_PATH}"

echo "[uninstall] Removing CLI launchers and independent Codex profile..."
rm -f "${BIN_DIR}/local-ai" "${BIN_DIR}/qwen-claude" "${BIN_DIR}/qwen-codex"
rm -f "$HOME/.codex/local_qwen4.config.toml"

if [[ -f "${AI_HOME}/configs/backups/dsh-desktop-cordis.patch.yml.bak" && -f "$HOME/.dsh/profiles/desktop/cordis.patch.yml" ]]; then
  echo "[uninstall] Note: A backup of your original Desktop DSH config exists at ${AI_HOME}/configs/backups/dsh-desktop-cordis.patch.yml.bak"
fi

if (( PURGE_MODELS == 1 )); then
  echo "[uninstall] Purging entire ${AI_HOME} directory (including models)..."
  rm -rf "${AI_HOME}"
else
  echo "[uninstall] Removing runtime, cache, logs, configs & scripts (preserving ${AI_HOME}/models)..."
  rm -rf "${AI_HOME}/runtime" "${AI_HOME}/cache" "${AI_HOME}/logs" "${AI_HOME}/configs" "${AI_HOME}/scripts" "${AI_HOME}/docs" "${AI_HOME}/benchmarks"
fi

echo "[uninstall] Done. Your cloud DSH, Claude Code, and Codex configurations were not touched."
