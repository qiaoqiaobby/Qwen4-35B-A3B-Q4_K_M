# Agent 接入与客户端兼容性说明

本文档提供 DeepSeek Harness (DSH)、Claude Code、Codex CLI 接入本地 Qwen4 的完整方法、非侵入隔离机制、ChatGPT Desktop 兼容性结论，以及对 `Codingns4DSH` 的安全与工程评估。本项目严格不安装 Cherry Studio。

## 1. DeepSeek Harness (DSH) — 首选 AI 工作台

本机已预装 `/Applications/DeepSeek Harness.app`（`0.2.2-rc.1`），无需重复安装。

### 1.1 非侵入配置（`~/AI/configs/dsh-local-qwen4.patch.yml`）

采用 DSH 原生 `--patch` 叠加层接入本地模型，不改动 `~/.dsh/profiles/desktop/cordis.patch.yml` 中既有的 `deepseek-account`、`opencode-go` 等云端配置，也不触碰 `~/.dsh/.credentials.yaml`：

```yaml
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      local-qwen4:
        displayName: "Local Qwen4 (Apple Silicon Metal)"
        api: "openai-completions"
        baseURL: "http://127.0.0.1:8000/v1"
        apiKeyEnv: "LOCAL_QWEN4_API_KEY"
        timeoutMs: 300000
        reasoning: "low"
        models:
          - id: "qwen4-35b-a3b-local"
            name: "Qwen4-35B-A3B Q4_K_M (Local)"
            contextWindow: 131072
            maxTokens: 32768
            input:
              - text
              - image
            reasoningEfforts:
              off: "none"
              low: "low"
              high: "high"
              xhigh: "xhigh"

- id: agent-default-model
  config:
    provider: local-qwen4
    model: qwen4-35b-a3b-local
    reasoningEffort: low
```

> **工程调优记录**：实测发现 DSH 在挂载 23 个工具且完全关闭思考（`thinking=off`）+ `temperature=1.0` 时，偶尔会在首个工具调用标签中漏写 `\n<function=`；开启轻量思考（`reasoningEffort: low`）并配置 `reasoningEfforts` 映射后，多轮工具调用完全稳定，端到端修复全部 3 处 Bug 仅耗时 `42.44 s`。

### 1.2 日常启动命令

```bash
# 启动 DSH Web 工作台（默认模式，保留人工审批）
local-ai dsh

# 启动 DSH 终端界面（TUI）
local-ai dsh tui

# 无头单任务执行（默认保留权限控制）
local-ai dsh headless "总结当前目录的工程结构"
```

### 1.3 恢复原云端 DSH

直接像往常一样打开 `/Applications/DeepSeek Harness.app` 或直接运行原生 `dsh` 即可，既有云端配置完全未受影响。

## 2. Claude Code 接入

本机已通过 npm 安装官方稳定版 `@anthropic-ai/claude-code@2.1.332`。

### 2.1 隔离与权限策略

通过 Splash 原生启动器封装为 `local-ai claude` 与独立命令 `qwen-claude`（位于 `~/.local/bin/qwen-claude`）：

- 仅在子进程私有环境中注入 `ANTHROPIC_BASE_URL=http://127.0.0.1:8000`、`ANTHROPIC_AUTH_TOKEN=local`、`ANTHROPIC_MODEL=qwen4-35b-a3b-local`、`CLAUDE_CODE_AUTO_MODE_SERVER=0` 及 `NO_PROXY=127.0.0.1,localhost,::1`。
- 显式传递 `--permission-mode default`（保留文件修改与终端命令人工审批）与 `--disallowedTools WebSearch`（防止无意触发云端搜索）。
- **不覆盖 `~/.claude/` 全局云端设置**；既有 Skills、MCP 与目录权限逻辑原样保留。

### 2.2 启动与恢复

```bash
# 使用本地 Qwen4（Anthropic Messages API）
qwen-claude
# 或
local-ai claude

# 恢复官方 Anthropic 云端账号
claude
```

### 2.3 实测验证结果

在隔离测试仓库内通过 `local-ai claude` 完成多轮文件读取、单测执行、3 处 Bug 修复、新增边界单测与 `FIX_REPORT.md` 编写，耗时 **`44.01 s`**，最终 `unittest` **5/5 OK**。

> 注意：接入 Claude Code 框架复用的是其工具链与交互体验，不代表本地 Qwen4 具备云端 Claude 模型的全部智能上限；复杂架构重构仍可随时切换回云端 `claude`。

## 3. Codex CLI 接入

复用本机 ChatGPT Desktop 内置的 `codex-cli 0.173.0-alpha.4.1`（`/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex`）。

### 3.1 独立 Profile 配置（`~/.codex/local_qwen4.config.toml`）

利用 Codex CLI 0.173 的 `-p / --profile` 叠加机制（在 `~/.codex/config.toml` 之上按需加载 `$CODEX_HOME/<name>.config.toml`），实现零侵入隔离，**`~/.codex/config.toml` 字节级未修改**，原有 `gpt-6.2-sol`、ChatGPT 登录态、Skills、MCP（如 `node_repl`）、插件与受信任项目全部保留：

```toml
model = "qwen4-35b-a3b-local"
model_provider = "local_qwen4"
model_reasoning_effort = "none"
model_context_window = 131072
model_auto_compact_token_limit = 117964
web_search = "disabled"

[model_providers.local_qwen4]
name = "Local Qwen4 (Splash Metal)"
base_url = "http://127.0.0.1:8000/v1"
wire_api = "responses"
env_key = "SPLASH_API_KEY"
requires_openai_auth = false
```

### 3.2 启动与恢复

```bash
# 交互式本地 Codex（OpenAI Responses API）
local-ai codex
# 或
qwen-codex

# 恢复原云端 Codex / ChatGPT
"/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
```

### 3.3 实测验证结果

在隔离测试仓库通过 `local-ai codex exec --sandbox workspace-write` 完成多轮工具调用、Bug 修复、安全沙箱拒删后自动改用安全命令清理临时文件、新增单测并输出 `FIX_REPORT.md`，累计处理 `132,029` Token，耗时 **`97.86 s`**，`unittest` **5/5 OK**。

## 4. ChatGPT Desktop 兼容性结论

已核实本机 `/Applications/ChatGPT.app`（`com.openai.codex`，版本 `26.1123.101703`）：

- **Codex CLI 模式**：官方原生支持自定义 `model_providers` 与 `wire_api = "responses"`，已通过独立 Profile `local_qwen4` 完整跑通。
- **普通 ChatGPT Desktop 桌面聊天界面**：绑定官方 OpenAI 云端账户认证与云端模型，官方不提供面向第三方本地 OpenAI 兼容端点的自定义 Base URL 入口。
- **合规边界**：严格遵循项目安全规范，不对 `ChatGPT.app` 做二进制修改、账号绕过或本地代理劫持；日常桌面图形化本地对话请直接使用 `local-ai dsh`（DSH Web UI）或 Splash 内置界面 `http://127.0.0.1:8000`。

## 5. 第三方 GUI 扩展评估：`Codingns4DSH`

已核查 `https://github.com/jingyi0605/Codingns4DSH`（npm 包 `@jingyi0605/codingns4dsh`）：

- **版本与维护状态**：最新为预发布版 `0.2.3-beta.9`（更新于 `2026-12-07`），协议 `GPL-3.0-or-later`，维护活跃，兼容 DSH `>= 0.2.2-alpha.2` 与 Node `>= 24.9`。
- **核心能力**：在 DSH 中聚合外部 Agent（Codex、Claude Code、Antigravity 等）、右侧 Git 面板、工作区调试、持久化终端及可选局域网/中转远程访问。
- **工程评估结论（本期不作为默认必装依赖）**：
  1. 当前处于 `beta` 预发布阶段，安装需额外引入 `pnpm`（持久化终端另需 `tmux`），本机尚未安装这两项依赖。
  2. 插件内置局域网访问与互联网中转访问模块（虽默认关闭登录保护与中转，但仍增加攻击面审查成本）。
  3. 原生 DSH Web UI（`local-ai dsh`）与 Splash 内置 Web UI（`http://127.0.0.1:8000`）已能直接满足项目管理、终端、文件、Markdown 渲染与多轮 Agent 交付，无需为纯视觉外观引入第三方 beta 依赖。
- **可选隔离安装方式（若后续确需多 Agent 聚合面板）**：
  ```bash
  # 先安装 pnpm，再在独立 profile 中安装，严禁污染默认 desktop/web profile
  dsh codingns --from-default-profile web --dump-config
  dsh plugin --profile codingns add @jingyi0605/codingns4dsh@0.2.3-beta.9
  LOCAL_QWEN4_API_KEY=local dsh --profile codingns --patch ~/AI/configs/dsh-local-qwen4.patch.yml
  ```
  安装后请保持「局域网访问」与「中转访问服务」关闭。
