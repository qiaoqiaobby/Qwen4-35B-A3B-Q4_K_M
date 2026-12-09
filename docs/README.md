# Qwen4 本地 AI Agent 生产力基础设施文档总览

本套文档记录在 Apple M5 Pro（48 GB 统一内存 / 1 TB SSD / macOS 26.5.1）上构建、调优并验收 **DealignAI Qwen4-35B-A3B Q4_K_M + Splash 1.7.8（Metal 4 + DFlash2 + BF16 视觉）** 个人本地 AI 基础设施的完整工程事实与操作指南。所有性能、内存与 Agent 测试结果均来自本机实测。

## 核心成果速览

- **推理底座**：Splash `1.7.8`（Metal 4 原生）+ `DealignAI Qwen4-35B-A3B Q4_K_M` + `BF16 mmproj` + `RadixArk DFlash2`，统一监听 `http://127.0.0.1:8000`，标准对外模型 ID `qwen4-35b-a3b-local`。
- **实测性能**：中文生成 **`103.5–110.9 tok/s`**、代码生成 **`187.8–200.6 tok/s`**、128K 长上下文（`128,405 tok`）大海捞针通过且 Prefill **`2,023 tok/s`**、热 Prefix Cache TTFT **`58.4 ms`**（加速 `29.8×`）。
- **内存与自愈**：常驻 Metal `23.40 GiB`，空闲 15 分钟自动卸载权重（释放耗时 `0.04 s`，空闲内存回升至 `70%`），下次请求 `3.03 s` 自动唤醒恢复，LaunchAgent 零误重启。
- **智能与 Agent 闭环**：API 全协议 **11/11** 通过、13 域智能评测 **13/13（100%）** 通过；DSH（`42.4 s`）、Claude Code（`44.0 s`）、Codex CLI（`97.9 s`）三端均在隔离项目完成真实修 Bug、跑单测（5/5 OK）与写变更报告闭环，且云端账号配置零污染。

## 常用操作速查

```bash
# 服务管理与体检
local-ai status
local-ai doctor
local-ai start | stop | restart
local-ai logs -f

# 启动本地 Agent（保留全部既有云端配置）
local-ai dsh            # DeepSeek Harness Web 工作台
local-ai claude         # 或 qwen-claude（Anthropic Messages API）
local-ai codex          # 或 qwen-codex（OpenAI Responses API）

# 复现性能基准
local-ai benchmark --runs 3
```

## 文档导航（全套 12 份）

| 文档 | 覆盖内容 |
|---|---|
| [README.md](README.md) | 项目总览、核心实测指标与日常命令速查 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 五层解耦架构、协议映射与 `~/AI/` 仓库目录规划 |
| [HARDWARE-AUDIT.md](HARDWARE-AUDIT.md) | M5 Pro 芯片、Metal 4 内存边界、内存/Swap 基线与环境审计 |
| [MODEL.md](MODEL.md) | 主模型、BF16 视觉、DFlash2 草稿来源、SHA-256 校验清单与许可证 |
| [INSTALL.md](INSTALL.md) | 幂等安装、断点续传下载、升级、回滚与完整卸载步骤 |
| [CONFIGURATION.md](CONFIGURATION.md) | `server.env`、可执行启动命令、API 端点、LaunchAgent 与 `local-ai` |
| [PERFORMANCE.md](PERFORMANCE.md) | PLE 流式内存账本、DFlash2 实证、参数对照、128K 压测与空闲释放 |
| [BENCHMARK.md](BENCHMARK.md) | 3 次中位数性能表、13 域智能评测与三大 Agent 端到端验收数据 |
| [AGENT-INTEGRATION.md](AGENT-INTEGRATION.md) | DSH、Claude Code、Codex、ChatGPT Desktop 与 Codingns4DSH 集成指南 |
| [SECURITY.md](SECURITY.md) | 回环隔离、云端配置保护、最小权限审批、缓存清理与合规边界 |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | 端口冲突、下载续传、内存压力、代理拦截与服务异常排查 |
| [CHANGELOG.md](CHANGELOG.md) | 版本演进与交付里程碑记录 |
