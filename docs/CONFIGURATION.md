# 配置说明与服务管理参考

本文档说明推理服务配置、经 `splash serve --help` 核实的可执行启动命令、LaunchAgent 托管配置、统一管理命令 `local-ai` 及本地 API 端点规范。

## 1. 生产推理服务配置（`~/AI/configs/server.env`）

| 配置项 | 生产值 | 对应 Splash 参数 | 说明 |
|---|---|---|---|
| `HOST` | `127.0.0.1` | `--host 127.0.0.1` | 严格回环地址监听，禁止默认暴露局域网 |
| `PORT` | `8000` | `--port 8000` | 统一本地推理端口 |
| `MODEL_DISPLAY_ID` | `dealignai/Qwen4-35B-A3B-Q4_K_M` | `--model` | 底层模型标识（`/status` 展示） |
| `SERVED_MODEL_NAME` | `qwen4-35b-a3b-local` | `--served-model-name ... --announce-served-name` | 所有 API 响应与 `/v1/models` 首位对外模型 ID |
| `MAX_CONTEXT` | `131072` | `--max-context 131072` | 经实测 128K 零新增 Swap 验证后的生产上下文上限 |
| `MAX_CONCURRENT_REQUESTS` | `1` | `--max-concurrent-requests 1` | 单并发资源调度，优先保障个人开发延迟与内存稳定 |
| `DEFAULT_REASONING_EFFORT` | `none` | `--default-reasoning-effort none` | 默认关闭思考，按请求字段或客户端配置动态开启 |
| `ACTIVATIONS` | `auto` | `--activations auto` | 遵循引擎对当前硬件与模型家族的最优激活精度策略 |
| `VERIFY_ROWS` | `auto` | `--verify-rows auto` | 自适应 DFlash2 校验行数，兼顾吞吐与长上下文效率 |
| `KV_FORMAT` | `int8` | `--kv-format int8` | 对称 INT8 KV Cache，大幅降低长上下文内存占用 |
| `PLE_MEMORY` | `auto` | `--ple-memory auto` | 按需行缓存 PLE/Engram 表，其余自 SSD 流式读取 |
| `EXPERT_MEMORY` | `auto` | `--expert-memory auto` | 自动将路由专家常驻 Metal 统一内存 |
| `MAX_CACHE_DISK` | `16G` | `--max-cache-disk 16G --persistent-cache` | 持久化前缀缓存上限 `16 GiB`，落盘于 `~/AI/cache/splash-prefix` |
| `IDLE_RELEASE` | `15m` | `--idle-release 15m` | 空闲 15 分钟自动卸载权重释放统一内存，不退出进程 |
| `ENABLE_VISION` | `1` | `--mmproj .../mmproj-Qwen4-35B-A3B-BF16.gguf` | 启用 BF16 多模态视觉理解 |
| `ENABLE_DRAFT` | `1` | `--draft-model .../RadixArk-Qwen4-35B-A3B-Dflash2` | 启用 DFlash2 投机解码 |
| 采样默认值 | `1.0 / 0.95 / 20` | `--sampling-default temperature=1.0 --sampling-default top_p=0.95 --sampling-default top_k=20` | 遵循 Qwen4 官方采样默认值 |

## 2. 实际可执行的等效启动命令

`~/AI/scripts/start-qwen4-server.sh` 会自动检查 8000 端口冲突、清除外部代理变量、设置缓存目录 `0700` 权限，并执行以下经本机验证的启动命令：

```bash
NO_PROXY=127.0.0.1,localhost,::1 ~/AI/runtime/splash/bin/splash serve \
  --model dealignai/Qwen4-35B-A3B-Q4_K_M \
  --model-dir /Users/qiao/AI/models/qwen4/dealignai-q4-k-m/Qwen4-35B-A3B-Q4_K_M.gguf \
  --mmproj /Users/qiao/AI/models/qwen4/vision/mmproj-Qwen4-35B-A3B-BF16.gguf \
  --draft-model /Users/qiao/AI/models/qwen4/draft/RadixArk-Qwen4-35B-A3B-Dflash2 \
  --served-model-name qwen4-35b-a3b-local \
  --announce-served-name \
  --host 127.0.0.1 \
  --port 8000 \
  --max-context 131072 \
  --max-concurrent-requests 1 \
  --default-reasoning-effort none \
  --activations auto \
  --verify-rows auto \
  --kv-format int8 \
  --idle-release 15m \
  --max-cache-disk 16G \
  --persistent-cache \
  --cache-dir /Users/qiao/AI/cache/splash-prefix \
  --request-timeout 15m \
  --shutdown-timeout 10s \
  --sampling-default temperature=1.0 \
  --sampling-default top_p=0.95 \
  --sampling-default top_k=20
```

## 3. 统一本地 API 端点

Base URL：`http://127.0.0.1:8000`，默认模型 ID：`qwen4-35b-a3b-local`。

| 方法与路径 | 用途 | 实测状态 |
|---|---|---|
| `GET /health` | 轻量健康探针，返回 `{"status":"ok"}` | 已验证 |
| `GET /status` | 引擎状态、内存账本、DFlash2 接受率与缓存命中率 | 已验证 |
| `GET /v1/models` | 列出已加载模型（首位 `qwen4-35b-a3b-local`） | 已验证 |
| `POST /v1/chat/completions` | OpenAI Chat（流式 SSE、工具调用、JSON Schema、Base64 图像） | 已验证 |
| `POST /v1/responses` | OpenAI Responses API（Codex CLI 主协议） | 已验证 |
| `POST /v1/messages` | Anthropic Messages API（Claude Code 主协议，含 `tool_use`） | 已验证 |
| `POST /v1/memory/release` | 主动卸载常驻权重并归还统一内存 | 已验证 |
| `GET /` | Splash 内置本地 Web UI | 已验证（HTTP 200） |

## 4. macOS LaunchAgent 服务托管

配置文件位于 `~/Library/LaunchAgents/com.localai.qwen4.plist`（仓库模板位于 `configs/com.localai.qwen4.plist`），已通过 `plutil -lint` 校验：

- **标签**：`com.localai.qwen4`
- **优先级类型**：`ProcessType = Interactive`（确保 Metal GPU 与前台交互获得高优先级调度）
- **登录自启**：`RunAtLoad = true`
- **异常自愈与防风暴**：`KeepAlive.SuccessfulExit = false` + `ThrottleInterval = 20` + `ExitTimeOut = 20`（主动 `local-ai stop` 退出码为 0 不重启；意外崩溃间隔 20 秒重启；空闲释放不退出进程，已实测验证 PID 保持不变且零误重启）
- **独立日志**：`~/AI/logs/qwen4.stdout.log` 与 `~/AI/logs/qwen4.stderr.log`

## 5. 统一管理命令（`local-ai`）

可执行文件已安装至 `~/.local/bin/local-ai`：

| 命令 | 作用 |
|---|---|
| `local-ai start` | 注册或拉起 `com.localai.qwen4` 并等待 `/health` 就绪 |
| `local-ai stop` | 通过 `launchctl bootout` 优雅停止服务并确认 8000 端口释放 |
| `local-ai restart` | 重启服务并等待就绪 |
| `local-ai status` | 汇总 LaunchAgent 状态、PID、端口、模型、缓存、内存压力与 Swap |
| `local-ai logs [-f] [-n N]` | 查看或实时跟踪 stdout / stderr 日志 |
| `local-ai doctor` | 执行 13 项硬件、权重、LaunchAgent、安全监听与 Agent 体检 |
| `local-ai benchmark [args...]` | 运行可重复的性能基准套件 |
| `local-ai dsh [web\|tui\|headless]` | 以本地 Qwen4 Overlay 启动 DeepSeek Harness |
| `local-ai claude [args...]` | 启动独立本地模式的 Claude Code（等同 `qwen-claude`） |
| `local-ai codex [args...]` | 以独立 `local_qwen4` Profile 启动 Codex CLI（等同 `qwen-codex`） |
