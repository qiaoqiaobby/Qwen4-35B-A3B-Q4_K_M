# CLAUDE.md

Please read and strictly follow [AGENTS.md](./AGENTS.md) before performing any installation, configuration, or troubleshooting actions in this repository.

Quick rules:
1. Always start with `./scripts/install.sh --preflight-only` (read-only).
2. Obtain explicit user confirmation before downloading ~36.5 GiB of model weights, registering `LaunchAgent`, or passing `--with-desktop-dsh`.
3. Never overwrite existing cloud configs (`~/.codex/config.toml`, `~/.claude/`, `~/.dsh/.credentials.yaml`), never alter macOS wired memory / Swap settings, and keep `127.0.0.1:8000` loopback-only.
