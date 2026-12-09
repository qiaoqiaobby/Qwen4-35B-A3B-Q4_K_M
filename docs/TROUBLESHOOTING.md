# 故障诊断与排障手册

本文档整理本机 Qwen4 本地 AI 基础设施在下载、启动、推理、长上下文、内存释放、Agent 接入与 LaunchAgent 托管中的常见故障现象、根因定位方式与恢复步骤。

## 1. 快速体检

任何异常发生时，优先运行内置诊断命令查看全局状态：

```bash
local-ai doctor
local-ai status
local-ai logs -n 100
```

## 2. 常见故障与处置流程

### 2.1 端口 8000 冲突导致无法启动

- **现象**：`local-ai start` 超时，`qwen4.stderr.log` 出现 `ERROR: TCP port 8000 is already in use`。
- **排查**：
  ```bash
  lsof -nP -iTCP:8000 -sTCP:LISTEN
  ```
- **处置**：确认占用进程是否为旧的 Splash 实例或用户其他开发服务；若为旧 Splash 进程，执行 `local-ai stop` 或终止对应旧 PID 后重新 `local-ai start`。不要擅自终止非本基础设施的业务进程。

### 2.2 模型下载速度过慢或中断

- **现象**：使用单线程或默认 Xet 客户端下载速度低于 500 KiB/s，或因网络抖动中断。
- **根因**：跨洋 CDN 单 TCP 流受带宽时延积限制。
- **处置**：使用支持 16 MiB 分片断点续传、慢流自动熔断与多流并发的官方脚本续传（已下载分片保存在 `.part.json`，零损失续传）：
  ```bash
  /Users/qiao/miniconda3/bin/python3 -u ~/AI/scripts/download_models.py --stage all --route direct --workers 40
  ```
  若直连 CDN 受限，可切换 `--route proxy` 通过系统代理续传；全部下载完毕后自动校验字节数与 SHA-256。

### 2.3 模型校验失败或文件损坏

- **现象**：启动时报 GGUF 格式/头错误或 SHA-256 校验不匹配。
- **处置**：
  ```bash
  /Users/qiao/miniconda3/bin/python3 -u ~/AI/scripts/download_models.py --stage verify
  ```
  如特定文件校验失败，仅删除该损坏文件并重跑下载脚本即可，无需清空整个模型目录。

### 2.4 内存压力升高或出现明显 Swap

- **现象**：`memory_pressure` 可用比例跌破 30%，或 `sysctl vm.swapusage` 持续新增 Swap。
- **排查**：检查当前是否有多个重内存应用同时运行，或上下文上限设得过高（如 `128K` 并发多轮）。
- **处置**：
  1. 立即手动释放推理引擎权重占用：
     ```bash
     curl -X POST --noproxy '*' http://127.0.0.1:8000/v1/memory/release
     ```
  2. 在 `~/AI/configs/server.env` 中将 `MAX_CONTEXT` 下调至 `32768` 或设置显式 `MAX_MEMORY="28G"`，随后执行 `local-ai restart`。
  3. 严禁随意修改系统级 `wired memory limit` 或关闭 Swap。

### 2.5 空闲 15 分钟后首次请求变慢

- **现象**：长时间未调用后，下一次请求出现数秒延迟。
- **说明**：属于正常预期行为。Splash 在空闲达到 `IDLE_RELEASE="15m"` 后主动卸载权重并归还统一内存给 macOS；再次收到请求时自动从本地 NVMe SSD 重新加载权重并恢复服务，不会触发 LaunchAgent 异常重启。

### 2.6 Agent 客户端请求被系统代理拦截或报 502/连接拒绝

- **现象**：`curl`、`dsh`、`claude` 或 `codex` 访问 `http://127.0.0.1:8000` 失败或被 Clash Verge 转发。
- **处置**：确保使用 `local-ai dsh`、`local-ai claude`、`local-ai codex` 启动入口（均内置 `NO_PROXY=127.0.0.1,localhost,::1`），手动调试时添加 `curl --noproxy '*' ...`。

### 2.7 LaunchAgent 无法注册或反复重启

- **排查**：
  ```bash
  plutil -lint ~/Library/LaunchAgents/com.localai.qwen4.plist
  launchctl print gui/$(id -u)/com.localai.qwen4
  local-ai logs -n 120
  ```
- **处置**：确认 `~/AI/scripts/start-qwen4-server.sh` 具备可执行权限且全部路径为绝对路径；`ThrottleInterval=20` 与 `KeepAlive.SuccessfulExit=false` 已防止崩溃风暴，修复配置错误后执行 `local-ai restart`。

### 2.8 回滚与完全卸载

- **仅停用本地服务（保留模型权重与全部云端配置）**：
  ```bash
  local-ai stop
  rm -f ~/Library/LaunchAgents/com.localai.qwen4.plist
  ```
- **彻底卸载全部本地基础设施（不影响云端 DSH、Claude Code、Codex 账号）**：
  ```bash
  local-ai stop
  rm -f ~/Library/LaunchAgents/com.localai.qwen4.plist
  rm -f ~/.local/bin/local-ai ~/.local/bin/qwen-claude ~/.local/bin/qwen-codex
  rm -f ~/.codex/local_qwen4.config.toml
  rm -rf ~/AI
  ```
