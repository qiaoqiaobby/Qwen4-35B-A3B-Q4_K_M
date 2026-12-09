# 安全与隐私策略

本文档定义本机 Qwen4 本地 AI 基础设施的网络边界、权限控制、配置隔离、缓存保护、第三方扩展审计及合规边界。

## 1. 核心安全原则：非限制化模型与 Agent 权限严格解耦

`DealignAI Qwen4-35B-A3B` 降低了正常业务场景中的过度拒答率，但**模型层面的低拒答特性绝不等同于授予 Agent 无限制的系统操作权限**。所有文件读写、终端命令执行与 Git 变更均由上层 Agent 运行时（DSH、Claude Code、Codex）执行最小权限约束与人工确认机制。

## 2. 网络与监听边界

- **严格回环监听**：推理服务默认仅绑定 `127.0.0.1:8000`（`--host 127.0.0.1 --port 8000`），禁止默认绑定 `0.0.0.0` 或暴露到局域网/公网。
- **代理隔离**：服务启动脚本与全部 Agent 启动器显式设置 `NO_PROXY=127.0.0.1,localhost,::1` 并清除推理服务端进程继承的外部代理环境变量，防止本地请求绕行代理。
- **数据不出本机**：使用 `local-ai dsh`、`local-ai claude`、`local-ai codex` 发起的任务仅与 `127.0.0.1:8000` 通信，不默认向云端发送本地代码或文档；同时在 Claude Code 与 Codex 本地入口中显式禁用 `WebSearch` / `web_search`。
- **自动化检查**：`local-ai doctor` 持续校验端口 8000 未出现 `*:8000` 全局监听。

## 3. 凭据与既有配置保护

- **不覆盖云端配置**：
  - 不修改 `~/.codex/config.toml` 与 `~/.codex/auth.json`，Codex 本地接入使用独立的 `~/.codex/local_qwen4.config.toml`（权限 `0600`）。
  - 不修改 `~/.claude/` 全局云端设置，Claude Code 本地接入通过进程级私有环境变量与独立入口 `qwen-claude` / `local-ai claude` 实现。
  - 不修改 `~/.dsh/.credentials.yaml`，DSH 本地接入通过非侵入式 `--patch ~/AI/configs/dsh-local-qwen4.patch.yml` 覆盖层实现。
- **不触碰系统密钥与账户**：不修改 `~/.ssh`、全局 Git 凭据或既有云端 API Key。
- **日志脱敏**：占位符密钥（如 `local`）仅在客户端要求非空 API Key 时通过环境变量传递，不在日志中记录真实云端密钥或敏感凭据。

## 4. Agent 审批与最小权限

| Agent 入口 | 权限与审批策略 | 说明 |
|---|---|---|
| DSH (`local-ai dsh`) | 保留原生权限预设与审批机制（默认 `ask`） | 仅在隔离测试目录执行自动化验收，日常使用保留人工确认 |
| Claude Code (`local-ai claude` / `qwen-claude`) | 强制 `--permission-mode default` 并禁用 `WebSearch` | 写入文件与执行 Shell 命令前需人工审批 |
| Codex CLI (`local-ai codex` / `qwen-codex`) | 保留原生沙箱与审批策略，禁用 `web_search` | 继承既有 `AGENTS.md`、Skills 与受信任项目边界 |

## 5. 持久化前缀缓存安全与清理

持久化前缀缓存（KV Cache 与循环状态）可能包含过往对话上下文的特征表示，必须视同敏感工作区数据进行保护：

- **目录位置**：`~/AI/cache/splash-prefix/`
- **访问权限**：启动脚本强制设置 `chmod 700 ~/AI/cache/splash-prefix`，仅当前用户可读写。
- **容量上限**：通过 `--max-cache-disk 16G` 硬性限制最大磁盘占用。
- **按需清理**：处理高敏数据后，可执行以下命令立即清空缓存：

```bash
local-ai stop
rm -rf ~/AI/cache/splash-prefix/*
local-ai start
```

## 6. 供应链与第三方组件审计

- **推理引擎**：Splash `1.7.8` 从官方 GitHub Releases 下载并完成官方 `.sha256` 摘要比对（`6d92a0fdf7b4347e19290519750496b11f365ee4033ed5fdb457a72dc63fa1c2`）。
- **模型权重**：主模型、视觉投影与 DFlash2 草稿均锁定精确 Git commit SHA，并逐文件校验字节数与 Hugging Face LFS SHA-256；绝不执行模型仓库内任何未经审计的脚本。
- **第三方 GUI 扩展**：对 `Codingns4DSH` 坚持独立审查其仓库来源、开源协议（`GPL-3.0-or-later`）、版本状态（beta）及依赖项，不将其作为核心推理基础设施的必要依赖，且默认不开启局域网暴露与中转访问模块。
- **许可证合规**：仅限本机个人开发与内部知识工作，严格遵守 `DealignAI Community Model License v0.3` 禁止对外提供托管推理服务的条款。
