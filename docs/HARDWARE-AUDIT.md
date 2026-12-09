# 硬件与本地环境审计报告

本文档记录在安装推理引擎与下载模型前，对本机硬件、Metal GPU 能力、统一内存、存储空间、已有模型缓存、开发工具链、Agent 运行时及端口占用情况的实测审计结果。所有数据均于 2026-12-08 在目标设备现场采集，不包含假设或估算值。

## 1. 主机与芯片配置

| 项目 | 实测结果 | 采集方式 |
|---|---|---|
| 设备型号 | MacBook Pro（`Mac17,9`） | `system_profiler SPHardwareDataType` |
| 芯片 | Apple M5 Pro | `sysctl -n machdep.cpu.brand_string` |
| CPU 核心数 | 15 核（5 个 Super 核 + 10 个 Performance 核） | `system_profiler` / `sysctl hw.perflevel*` |
| GPU 核心数 | 16 核 Apple M5 Pro GPU | `system_profiler SPDisplaysDataType` |
| 图形与计算后端 | Metal 4 | `system_profiler SPDisplaysDataType` |
| 统一内存总量 | 48 GB（`51,539,607,552` 字节，3,145,728 页 × 16 KiB） | `sysctl -n hw.memsize` / `memory_pressure` |
| 操作系统 | macOS 26.5.1（Build `25F80`，`arm64`） | `sw_vers` / `uname -m` |
| 系统固件版本 | `18000.120.36` | `system_profiler SPHardwareDataType` |

## 2. Metal GPU 内存边界

通过直接调用 `Metal.framework` 的 `MTLCreateSystemDefaultDevice()` 获取以下硬件上限：

| Metal 属性 | 实测值 | 说明 |
|---|---|---|
| `hasUnifiedMemory` | `True` | CPU 与 GPU 共享统一物理内存池 |
| `recommendedMaxWorkingSetSize` | `40,200,896,512` 字节（**37.44 GiB**） | Metal 推荐最大常驻工作集，约占 48 GB 统一内存的 78.0% |
| `maxBufferLength` | `30,150,672,384` 字节（**28.08 GiB**） | 单个 Metal Buffer 上限 |

工程含义：

- `DealignAI Qwen4-35B-A3B Q4_K_M` 单个 GGUF 文件为 `34.877 GiB`，其中包含约 `11.5 GiB` 的 PLE（Engram）n-gram 表。
- Splash 1.7.8 默认启用 `--ple-memory auto` 按需行缓存（仅缓存活跃行，其余从 NVMe SSD 流式读取），使核心 MoE 与稠密权重常驻体积控制在约 `23–25 GiB`，落在 `37.44 GiB` 的 Metal 工作集甜点区间内，同时为 IDE、浏览器、Blender 与系统进程保留充足余量。
- 本项目不修改系统级 `iogpu.wired_limit_mb` 或关闭 Swap。

## 3. 审计基线：内存压力、Swap 与 SSD 空间

| 指标 | 安装前基线实测值 | 评估 |
|---|---|---|
| 系统可用内存比例（`memory_pressure`） | **87%** | 正常，内存压力极低 |
| 活跃页（Active） | 1,304,060 页（约 19.9 GiB） | 含常驻桌面应用与文件缓存 |
| 联动页（Wired） | 240,970 页（约 3.68 GiB） | 正常 |
| 压缩器占用（Occupied by compressor） | 141,337 页（约 2.16 GiB） | 正常 |
| Swap 使用量（`sysctl vm.swapusage`） | `total = 0.00M, used = 0.00M, free = 0.00M` | 零 Swap 基线 |
| 根分区存储（`df -h /`） | 总容量 `926 GiB`，已用 `16 GiB`，**可用 `795 GiB`**（使用率 2%） | 空间极其充裕 |

## 4. 已有模型缓存与软件环境

### 4.1 既有模型缓存检查

| 缓存路径 | 审计状态 |
|---|---|
| `~/.cache/huggingface` | 不存在 |
| `~/.cache/modelscope` | 不存在 |
| `~/.ollama` | 不存在 |
| `~/.lmstudio` | 不存在 |
| `~/.cache/mlx` | 不存在 |
| `~/.splash` | 不存在 |
| `~/AI` | 初始不存在（已按规范新建） |

结论：本机无既有 Qwen4 模型权重可复用，需从官方源按需下载单份权重至 `~/AI/models/qwen4/` 并全局共享。

### 4.2 开发工具链与推理/Agent 软件状态

| 软件 / 工具 | 审计前状态 | 路径 / 版本 | 处理策略 |
|---|---|---|---|
| Homebrew (`brew`) | 未安装 | `/opt/homebrew` 不存在 | 不强制安装；使用 Splash 官方 macOS 26 arm64 独立压缩包 |
| Python (Miniconda) | 已安装 | `/Users/qiao/miniconda3/bin/python3`（Python `3.14.9`，含 `httpx`、`requests`、`PIL`） | 直接复用 |
| Python (System) | 已安装 | `/usr/bin/python3`（Python `3.9.6`） | 保留系统默认 |
| Node.js / npm | 已安装 | `/Users/qiao/.nvm/versions/node/v26.13.0/bin/node`（`v26.13.0` / `npm 11.20.0`） | 直接复用 |
| Git | 已安装 | `/usr/bin/git`（`2.50.1 (Apple Git-155)`） | 直接复用 |
| Splash | 未安装 | — | 安装官方校验版 `1.7.8` 至 `~/AI/runtime/splash/` |
| `llama.cpp` | 未安装 | — | 作为已调研回退方案保留，未默认安装 |
| DeepSeek Harness (DSH) | **已安装** | `/Applications/DeepSeek Harness.app`（`0.2.2-rc.1`），内置 CLI `.../runtime/cli/bin/dsh`，配置目录 `~/.dsh/` | 复用既有环境，采用 `--patch` 非侵入接入 |
| ChatGPT Desktop / Codex CLI | **已安装** | `/Applications/ChatGPT.app`（`com.openai.codex`，`26.1123.101703`），内置 `codex-cli 0.173.0-alpha.4.1`，配置目录 `~/.codex/` | 复用既有环境，采用独立 Profile `local_qwen4.config.toml` 非侵入接入 |
| Claude Code | 未安装 | — | 通过 npm 全局安装官方稳定版 `@anthropic-ai/claude-code@2.1.332` |
| Pi | 未安装 | — | 本期非必需，不额外安装 |
| Cherry Studio | 未安装 | — | 按项目规范严禁安装 |

## 5. 网络代理与端口占用审计

- **端口 8000**：审计时完全空闲，无任何其他本地推理服务占用常见端口（`8000`、`8080`、`11434`、`1234`）。
- **系统代理**：本机运行 Clash Verge，系统 HTTP/HTTPS/SOCKS 代理指向 `127.0.0.1:7897`，且 `127.0.0.1`、`localhost`、`*.local` 已位于系统代理例外列表（`ExceptionsList`）。
- **本地服务隔离**：所有本地推理脚本与 Agent 启动器均显式设置 `NO_PROXY=127.0.0.1,localhost,::1`，确保本地模型请求不经过代理，防止本机数据意外外发。
