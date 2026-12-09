# 系统架构设计

本文档说明本机 Qwen4 本地 AI 生产力基础设施的分层架构、数据流、内存治理原则与目录组织方式。

## 1. 架构核心原则

1. **五层严格解耦**：模型权重、推理引擎、统一本地 API、Agent 运行时与用户入口相互独立；更换上层客户端无需重新下载权重或改动推理底座。
2. **单份权重、单常驻实例**：全机仅在 `~/AI/models/qwen4/` 保存一份主模型、视觉投影与 DFlash2 草稿权重；同一时间仅运行一个常驻 Splash 实例，避免 48 GB 统一内存被重复占用。
3. **云端与本地彻底隔离**：DSH、Claude Code 与 Codex 的既有云端账号、配置、Skills、MCP 与 `AGENTS.md` 均保持原样，本地模型通过独立 Profile、Patch 覆盖层或独立启动入口按需启用。
4. **硬件友好与自动伸缩**：默认按需缓存 PLE/Engram 行、持久化前缀缓存限制为 `16 GiB`、空闲 `15 分钟` 自动释放内存并在下次请求时无感恢复。

## 2. 分层架构图

```text
┌──────────────────────────────────────────────────────────────┐
│                  AI Productivity & Agent UI                  │
│                                                              │
│  DSH (Web / Desktop / Headless)   Claude Code (qwen-claude)  │
│  Codex CLI (local_qwen4 profile)  Splash Built-in Web UI     │
├──────────────────────────────────────────────────────────────┤
│                   Unified Management CLI                     │
│                                                              │
│  ~/.local/bin/local-ai  (start|stop|restart|status|logs|     │
│                          doctor|benchmark|dsh|claude|codex)  │
│  LaunchAgent: ~/Library/LaunchAgents/com.localai.qwen4.plist │
├──────────────────────────────────────────────────────────────┤
│                     Unified Local API                        │
│                 http://127.0.0.1:8000 (Loopback Only)        │
│                 Model ID: qwen4-35b-a3b-local                │
│                                                              │
│  GET  /health   GET  /status   GET  /v1/models               │
│  POST /v1/chat/completions  (OpenAI Chat + Vision + Tools)   │
│  POST /v1/responses         (OpenAI Responses for Codex)     │
│  POST /v1/messages          (Anthropic Messages for Claude)  │
│  POST /v1/memory/release    (Manual Memory Unload)           │
├──────────────────────────────────────────────────────────────┤
│                    Inference Runtime                         │
│             Primary: Splash 1.7.8 (Metal 4 Native)           │
│                                                              │
│  DFlash2 Speculative Decoding · PLE/Engram Auto Streaming    │
│  INT8 KV Cache · Persistent SSD Prefix Cache (16 GiB)        │
│  Idle Release (15m) & Auto-Wake · Single-Concurrency (c=1)   │
├──────────────────────────────────────────────────────────────┤
│                       Model Layer                            │
│                    ~/AI/models/qwen4/                        │
│                                                              │
│  DealignAI Qwen4-35B-A3B Q4_K_M (34.88 GiB, GGUF)            │
│  DealignAI mmproj-BF16 (0.84 GiB, Vision/Video)              │
│  RadixArk Qwen4-35B-A3B-Dflash2 (0.74 GiB, Safetensors)      │
├──────────────────────────────────────────────────────────────┤
│                 Apple Silicon Hardware                       │
│     MacBook Pro M5 Pro · 15-Core CPU · 16-Core Metal 4 GPU   │
│      48 GB Unified Memory (37.44 GiB Metal Max) · 1 TB SSD   │
└──────────────────────────────────────────────────────────────┘
```

## 3. 协议映射关系

Splash 1.7.8 原生同时提供三套主流协议端点，因此无需额外引入第三方 API Gateway 或协议转换代理：

| 客户端 | 接入协议 | 端点路径 | 隔离方式 |
|---|---|---|---|
| DeepSeek Harness (DSH) | OpenAI Chat Completions | `http://127.0.0.1:8000/v1/chat/completions` | `--patch ~/AI/configs/dsh-local-qwen4.patch.yml` |
| Claude Code | Anthropic Messages | `http://127.0.0.1:8000/v1/messages` | `local-ai claude` / `qwen-claude`（私有环境变量） |
| Codex CLI | OpenAI Responses | `http://127.0.0.1:8000/v1/responses` | `~/.codex/local_qwen4.config.toml`（`--profile local_qwen4`） |
| 自动化评测 / 脚本 | 全协议 | `http://127.0.0.1:8000/*` | `NO_PROXY=127.0.0.1,localhost,::1` |

## 4. 目录组织与仓库映射

大体积模型权重、运行缓存与日志统一存放于 `~/AI/`，避免污染 Git 仓库；脚本、配置模板、评测报告与全套文档同步沉淀在当前 Git 仓库，便于版本管理与审计。

```text
~/AI/                                         # 运行时与大文件根目录
├── models/qwen4/
│   ├── dealignai-q4-k-m/                     # 主模型 GGUF 与 LICENSE/README
│   ├── vision/                               # BF16 mmproj 视觉投影权重
│   ├── draft/RadixArk-Qwen4-35B-A3B-Dflash2/ # DFlash2 草稿模型（Safetensors）
│   └── manifest.json                         # 版本、revision 与 SHA-256 清单
├── runtime/splash/                           # Splash 1.7.8 官方二进制与 Python 运行时
├── configs/                                  # server.env 与 DSH patch 覆盖层
├── cache/splash-prefix/                      # 持久化前缀缓存（0700，上限 16 GiB）
├── benchmarks/                               # 本机实测原始 JSON 与隔离 Agent 测试仓库
├── scripts/                                  # 同步自仓库的可执行脚本
├── logs/                                     # LaunchAgent stdout / stderr 日志
└── docs/                                     # 同步文档镜像

/Users/qiao/GitHub/Qwen4-35B-A3B-Q4_K_M/      # 版本化工程仓库
├── GOAL.md
├── configs/                                  # 配置模板与 LaunchAgent plist
├── scripts/                                  # 下载、验证、评测、服务启动与 CLI 脚本
├── benchmarks/                               # 实测结果摘要 JSON
└── docs/                                     # 全套 12 份交付文档
```
