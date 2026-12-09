# 变更日志（CHANGELOG）

记录本机 Qwen4 本地 AI 生产力基础设施的版本演进、关键调优决策与实测里程碑。

## [1.0.0] - 2026-12-09

### 新增
- **硬件与环境审计（Phase 0）**：实测确认 Apple M5 Pro（15 核 CPU / 16 核 Metal 4 GPU）、48 GB 统一内存（Metal 最大推荐工作集 `37.44 GiB`）、macOS 26.5.1、795 GiB 可用 SSD 及端口 8000 空闲状态。
- **推理引擎部署（Phase 1）**：安装并 SHA-256 校验官方 Splash `1.7.8`（`splash-1.7.8-arm64-macos26.tar.gz`）至 `~/AI/runtime/splash/`，远程 GGUF 头部预检确认与 DealignAI 主模型完全兼容。
- **模型下载与校验（Phase 2）**：构建 40 并发分片断点续传与慢流自愈下载脚本 `scripts/download_models.py`，单份下载并全量 SHA-256 校验：
  - `DealignAI Qwen4-35B-A3B-Q4_K_M.gguf`（`34.877 GiB`，rev `0f8c3565`）
  - `mmproj-Qwen4-35B-A3B-BF16.gguf`（`0.841 GiB`，rev `0f8c3565`）
  - `RadixArk/Qwen4-35B-A3B-Dflash2`（`0.736 GiB`，rev `162f0a55`）
- **性能优化与实证调参（Phase 3–4）**：
  - 完成 `activations`（`bf16` vs `auto`）与 `verify-rows`（`auto` vs `all`）对照实验，定型 `activations=auto`、`verify-rows=auto`、`kv-format=int8`、`ple-memory=auto`。
  - 实测验证 DFlash2 在 DealignAI 权重上获得 `33.7%–39.4%` 接受率，中文生成 `103.5–110.9 tok/s`、代码生成 `187.8–200.6 tok/s`。
  - 实测 `128,405` Token 长上下文大海捞针通过且零新增 Swap，将生产默认上下文定型为 `131072`（128K）。
  - 实测持久化 Prefix Cache 命中率 `99.17%`（TTFT `1,737.7 ms → 58.4 ms`，加速 `29.8×`），空闲释放耗时 `0.036 s`（空闲内存回升至 `70%`）、自动恢复 `3.03 s`。
  - 完成 11/11 全协议 API 验证与 13/13（100%）多领域智能评测（含真实 Python、SQLite 与 UI 架构图视觉验证）。
- **多 Agent 非侵入接入与端到端交付（Phase 5–7）**：
  - 复用本机 DeepSeek Harness `0.2.2-rc.1`，通过 `dsh-local-qwen4.patch.yml`（启用 `reasoningEffort: low` 解决 23 工具标签采样偏移）跑通隔离仓库修 Bug 闭环（`42.44 s`，5/5 单测通过）。
  - 安装 Claude Code `2.1.332` 并建立独立启动器 `qwen-claude` / `local-ai claude`，跑通隔离仓库修 Bug 闭环（`44.01 s`，5/5 单测通过）。
  - 复用本机 Codex CLI `0.173.0-alpha.4.1`，通过独立 Profile `~/.codex/local_qwen4.config.toml` 跑通隔离仓库修 Bug 闭环（`97.86 s`，5/5 单测通过），`~/.codex/config.toml` 零修改。
  - 核实 ChatGPT Desktop 兼容性边界并完成 `Codingns4DSH` 安全/依赖评估。
- **macOS 服务化与运维体系（Phase 8–9）**：
  - 部署并 `plutil` 校验 `~/Library/LaunchAgents/com.localai.qwen4.plist`（`ProcessType=Interactive`、`RunAtLoad=true`、空闲释放零误重启已实测通过）。
  - 交付统一管理工具 `~/.local/bin/local-ai`（`start|stop|restart|status|logs|doctor|benchmark|dsh|claude|codex`），`local-ai doctor` 13/13 全绿。
  - 交付全套 12 份中文技术文档至 `docs/` 并同步镜像至 `~/AI/docs/`。
