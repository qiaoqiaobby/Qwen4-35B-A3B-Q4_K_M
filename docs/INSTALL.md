# 安装、升级、回滚与卸载手册

本文档提供本机 Qwen4 本地 AI 基础设施的幂等安装步骤、校验命令、版本升级流程、回滚方案及完整卸载说明。所有命令均已在本机 Apple M5 Pro（macOS 26.5.1）实测验证。

## 1. 前置依赖与实装版本

| 组件 | 实装版本 | 安装路径 | 来源 |
|---|---|---|---|
| Splash 推理引擎 | `1.7.8` | `~/AI/runtime/splash/` | `github.com/incoai/splash/releases/tag/1.7.8` |
| 主模型 | `DealignAI Qwen4-35B-A3B Q4_K_M`（rev `0f8c3565`） | `~/AI/models/qwen4/dealignai-q4-k-m/Qwen4-35B-A3B-Q4_K_M.gguf` | Hugging Face |
| 视觉投影 | `mmproj-Qwen4-35B-A3B-BF16.gguf`（rev `0f8c3565`） | `~/AI/models/qwen4/vision/mmproj-Qwen4-35B-A3B-BF16.gguf` | Hugging Face |
| 投机解码草稿 | `RadixArk/Qwen4-35B-A3B-Dflash2`（rev `162f0a55`） | `~/AI/models/qwen4/draft/RadixArk-Qwen4-35B-A3B-Dflash2/` | Hugging Face |
| DeepSeek Harness (DSH) | `0.2.2-rc.1`（复用本机） | `/Applications/DeepSeek Harness.app` | 本机既有安装 |
| Codex CLI | `0.173.0-alpha.4.1`（复用本机） | `/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex` | 本机既有安装 |
| Claude Code | `2.1.332` | `/Users/qiao/.nvm/versions/node/v26.13.0/bin/claude` | `npm install -g @anthropic-ai/claude-code@stable` |
| 管理命令与启动器 | `local-ai` / `qwen-claude` / `qwen-codex` | `~/.local/bin/` | 本仓库 `scripts/` |
| LaunchAgent | `com.localai.qwen4` | `~/Library/LaunchAgents/com.localai.qwen4.plist` | 本仓库 `configs/` |

## 2. 完整幂等安装流程

### 2.0 推荐：一键幂等安装脚本（自动适配当前用户路径与内存规格）

```bash
# 只读硬件/内存/磁盘/客户端预检
./scripts/install.sh --preflight-only

# 干跑预览计划动作
./scripts/install.sh --dry-run

# 执行完整安装（自动安装 Splash 1.7.8、下载校验权重、渲染 LaunchAgent 并验收）
./scripts/install.sh

# 如需 500K 上下文并同步接入 Desktop DSH
./scripts/install.sh --context 500K --with-desktop-dsh
```

> 若使用 AI Agent（Claude Code / Codex / DSH / Cursor / Antigravity）辅助部署，直接令其遵循仓库根目录的 [`AGENTS.md`](../AGENTS.md) 即可。

### 2.1 手动分步初始化目录结构

```bash
mkdir -p ~/AI/models/qwen4/{dealignai-q4-k-m,vision,draft} \
  ~/AI/{runtime/splash,configs,cache/splash-prefix,benchmarks,scripts,logs,docs}
chmod 700 ~/AI/cache/splash-prefix
```

### 2.2 安装并校验 Splash 1.7.8（无需 Homebrew）

```bash
curl -fL --retry 3 -o ~/AI/runtime/splash-1.7.8-arm64-macos26.tar.gz.sha256 \
  https://github.com/incoai/splash/releases/download/1.7.8/splash-1.7.8-arm64-macos26.tar.gz.sha256
curl -fL --retry 3 -o ~/AI/runtime/splash-1.7.8-arm64-macos26.tar.gz \
  https://github.com/incoai/splash/releases/download/1.7.8/splash-1.7.8-arm64-macos26.tar.gz

EXPECTED=$(tr -d '[:space:]' < ~/AI/runtime/splash-1.7.8-arm64-macos26.tar.gz.sha256)
ACTUAL=$(shasum -a 256 ~/AI/runtime/splash-1.7.8-arm64-macos26.tar.gz | awk '{print $1}')
test "$EXPECTED" = "$ACTUAL"

tar -xzf ~/AI/runtime/splash-1.7.8-arm64-macos26.tar.gz -C ~/AI/runtime/splash --strip-components=1
~/AI/runtime/splash/engine/splash device-check
```

### 2.3 断点续传下载并校验模型权重

下载脚本仅拉取所需的 `Q4_K_M`、`BF16 mmproj` 与 `DFlash2` 文件，支持 16 MiB 分片断点续传、慢流自动重连、以及下载完成后全量 SHA-256 校验，不在 `~/.cache/huggingface` 产生重复副本：

```bash
python3 -u scripts/download_models.py --stage all --route direct --workers 32
```

仅复核本地权重完整性（不触发网络下载）：

```bash
python3 -u scripts/download_models.py --stage verify
```

### 2.4 安装 CLI、独立配置与 LaunchAgent

```bash
cp scripts/*.sh scripts/*.py scripts/local-ai scripts/qwen-claude scripts/qwen-codex ~/AI/scripts/
cp scripts/fixtures/*.png ~/AI/scripts/fixtures/
cp configs/server.env configs/dsh-local-qwen4.patch.yml ~/AI/configs/
cp configs/local_qwen4.config.toml ~/.codex/local_qwen4.config.toml
chmod 600 ~/.codex/local_qwen4.config.toml

cp scripts/local-ai scripts/qwen-claude scripts/qwen-codex ~/.local/bin/
chmod +x ~/.local/bin/local-ai ~/.local/bin/qwen-claude ~/.local/bin/qwen-codex

mkdir -p ~/Library/LaunchAgents
sed -e "s|{{HOME}}|$HOME|g" -e "s|{{AI_HOME}}|$HOME/AI|g" \
  configs/com.localai.qwen4.plist.tmpl > ~/Library/LaunchAgents/com.localai.qwen4.plist
plutil -lint ~/Library/LaunchAgents/com.localai.qwen4.plist
```

### 2.5 启动并验收

```bash
local-ai start
local-ai status
local-ai doctor
```

## 3. 升级流程

### 3.1 升级 Splash 引擎

1. 停止当前服务：`local-ai stop`
2. 备份旧运行时：`mv ~/AI/runtime/splash ~/AI/runtime/splash.prev`
3. 下载并 SHA-256 校验新版 `splash-<ver>-arm64-macos26.tar.gz`，解压至 `~/AI/runtime/splash` 并重建 `~/AI/runtime/splash/bin/splash`。
4. 启动并体检：`local-ai start && local-ai doctor`
5. 如新版本异常，执行回滚：`local-ai stop && rm -rf ~/AI/runtime/splash && mv ~/AI/runtime/splash.prev ~/AI/runtime/splash && local-ai start`。

### 3.2 升级模型权重或切换量化

1. 更新 `scripts/download_models.py` 中的 `revision`、字节数与官方 SHA-256。
2. 先下载至新目录并校验，再修改 `~/AI/configs/server.env` 中的 `MODEL_GGUF` 路径。
3. 执行 `local-ai restart && local-ai doctor` 验收，确认无误后再清理旧权重。

## 4. 回滚与卸载

### 4.1 仅停止后台自启动（保留权重与配置）

```bash
local-ai stop
rm -f ~/Library/LaunchAgents/com.localai.qwen4.plist
```

### 4.2 完全卸载（保留所有云端 DSH / Claude Code / Codex 配置）

```bash
local-ai stop
rm -f ~/Library/LaunchAgents/com.localai.qwen4.plist
rm -f ~/.local/bin/local-ai ~/.local/bin/qwen-claude ~/.local/bin/qwen-codex
rm -f ~/.codex/local_qwen4.config.toml
rm -rf ~/AI
```
