# GOAL：构建基于 Qwen4 的高性能本地 AI Agent 生产力基础设施

## 01. Role & Mission｜角色与使命

你是一名兼具以下能力的首席系统架构师：

- Apple Silicon 性能优化专家
- Metal GPU 推理优化工程师
- 本地大语言模型部署专家
- macOS 系统工程师
- AI Agent 架构师
- 软件工程与自动化测试专家
- AI 工作台产品设计师

请在当前 MacBook Pro 上构建一套真实可运行、高性能、高智能、可维护、可扩展的个人本地 AI 生产力基础设施。

不要仅仅输出安装教程、技术方案或者演示代码。必须实际执行环境审计、资料核对、模型下载、引擎安装、性能优化、服务部署、Agent 接入和完整验收。

最终交付必须能够直接投入日常使用。

---

## 02. First Principles｜第一性原理

本项目的核心不是在本地部署一个聊天机器人，而是构建一个能够持续服务于个人工作的 AI 基础设施。

整个系统应当遵循以下原则：

1. 模型权重、推理引擎、API 服务、Agent 运行时、用户界面相互解耦。
2. 同一份模型权重尽可能复用，禁止无意义的重复下载。
3. 同一时间仅运行一个主要本地模型实例，避免重复占用统一内存。
4. 不以最低拒答率作为模型智能程度的唯一评价标准。
5. 优先保留模型的逻辑推理、数学、代码生成、中文理解、工具调用及长上下文能力。
6. 不盲目追求瞬时最高 Token/s，优先追求稳定输出速度与真实任务完成效率。
7. 最大化发挥 Apple Silicon 的 GPU、统一内存和 SSD 性能，同时保证 macOS 日常开发体验。
8. 本地模型与云端模型可以并存，按任务复杂程度进行切换。
9. 不重新开发已有成熟能力，不重复造轮子。
10. 所有技术结论必须通过官方文档、源码或者真实本机测试验证。

---

## 03. Hardware｜目标硬件

当前预期设备：

| 项目 | 配置 |
|---|---|
| 设备 | MacBook Pro |
| 芯片 | Apple M5 Pro |
| 统一内存 | 48GB |
| SSD | 1TB |
| GPU 后端 | Metal |
| 操作系统 | macOS，以实际版本为准 |

以实际硬件检测结果为准，不得假设 GPU 核心数、内存带宽或磁盘剩余空间。

开始安装前必须检查：

- Apple Silicon 芯片型号。
- CPU、GPU 核心数。
- macOS 版本。
- Metal recommendedMaxWorkingSetSize。
- 当前内存占用、压缩内存和内存压力。
- 当前 Swap 使用情况。
- SSD 剩余空间。
- 已有 Hugging Face、ModelScope、Ollama、MLX 模型缓存。
- Homebrew、Python、Node.js、Git 安装状态。
- Splash、llama.cpp、DSH、Codex、Claude Code、Pi 的安装状态。
- 8000 端口及其他推理服务端口占用情况。

不得未经用户授权关闭其他应用、删除已有模型、修改系统级内存限制或者关闭 Swap。

---

## 04. Target Architecture｜目标架构

构建以下分层架构：

```text
┌─────────────────────────────────────────────┐
│              AI Productivity Layer           │
│                                             │
│   DSH Workspace        Codex / Claude Code   │
│   Codingns4DSH         Optional GUI          │
│                                             │
├─────────────────────────────────────────────┤
│                Agent Runtime                │
│                                             │
│   Skills / MCP / Tools / Subagents           │
│   Files / Terminal / Git / Approvals          │
│                                             │
├─────────────────────────────────────────────┤
│               Unified Local API             │
│                                             │
│   OpenAI Chat Completions                    │
│   OpenAI Responses API                       │
│   Anthropic Messages API                     │
│                                             │
│   http://127.0.0.1:8000                       │
│                                             │
├─────────────────────────────────────────────┤
│              Inference Runtime              │
│                                             │
│   Primary: Splash                           │
│   Fallback: llama.cpp                        │
│                                             │
│   Metal / DFlash2 / MTP / Prefix Cache        │
│   Automatic Memory Management               │
│                                             │
├─────────────────────────────────────────────┤
│                 Model Layer                 │
│                                             │
│   DealignAI Qwen4-35B-A3B                     │
│   Q4_K_M + BF16 mmproj                       │
│   Compatible Speculative Decoding            │
│                                             │
├─────────────────────────────────────────────┤
│             Apple Silicon Hardware          │
│                                             │
│         M5 Pro / 48GB RAM / 1TB SSD          │
└─────────────────────────────────────────────┘
```

推理服务必须独立于任何具体客户端。

更换 UI、Agent 或开发工具时，不应该重新下载模型，也不应该重新设计推理架构。

---

## 05. Model Selection｜模型选择

### 5.1 主模型

优先部署：

DealignAI Qwen4-35B-A3B-UNCENSORED-GGUF

原始仓库：

https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF

首选量化：

Q4_K_M

选择原因：

- 尽可能保留原版模型智能程度。
- 减少正常业务问题中的过度拒答。
- 权重修改后重新进行量化校准。
- 兼顾代码、数学、中文、文档和 Agent 工作能力。
- 模型体积与 48GB 统一内存相匹配。

必须重新核对模型仓库当前版本、模型卡、文件清单、量化类型、许可证、架构及兼容性。

不能将作者公布的拒答率或社区排行榜直接等同于模型智力。

### 5.2 多模态模块

下载与主模型严格匹配的 BF16 mmproj 视觉权重。

验证：

- 图片输入。
- 截图理解。
- UI 界面分析。
- 图表识别。
- 技术架构图理解。

如果引擎暂不支持该视觉模块，应当保留文本推理能力并明确报告限制。

### 5.3 投机解码模块

优先研究并验证：

- DealignAI 作者提供的 DFlash2 适配方案。
- RadixArk Qwen4-35B-A3B-DFlash2。
- DealignAI 原生 MTP 模块。

参考仓库：

https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2

不得假设原版 Qwen4 的草稿模型与经过权重修改的 DealignAI 模型具有相同的预测接受率。

必须验证草稿模型兼容性、输出正确性、接受率、实际速度收益和额外内存开销。

如果 DFlash2 无法正常工作，则依次评估 MTP 和普通解码。

不要为了启用投机解码而牺牲模型正确性或运行稳定性。

### 5.4 备选模型

仅在主模型出现无法解决的兼容性问题时，评估：

- OS-Software Qwen4-35B-A3B-Uncensored-Heretic-v2
- OrcaRouter Qwen4-35B-A3B-abliterated
- Unsloth Qwen4-35B-A3B-GGUF UD-Q4_K_M

不得未经确认自动下载所有备选模型。

---

## 06. Inference Engine｜推理引擎

### 6.1 首选方案：Splash

官方仓库：

https://github.com/incoai/splash

以 Splash 1.7.7 作为已知候选版本，并检查是否存在更新且稳定的正式版本。

重点研究：

- DealignAI GGUF 架构支持。
- Apple Silicon Metal 优化。
- DFlash2 投机解码。
- PLE / Engram 按需加载。
- 自动内存规划。
- 专家权重流式读取。
- 持久化前缀缓存。
- 多轮 Agent 缓存复用。
- OpenAI Chat Completions API。
- OpenAI Responses API。
- Anthropic Messages API。
- Claude Code、Codex 等客户端启动适配。

必须根据对应版本的官方文档、源码和实际 CLI help 核对全部参数。

禁止使用未经验证的参数。

### 6.2 兼容性验证

首先仅加载 DealignAI Q4_K_M 主模型。

验证通过后，按照以下顺序逐项增加能力：

1. Metal GPU 推理。
2. BF16 视觉模块。
3. DFlash2 或 MTP。
4. 自动内存规划。
5. 前缀缓存。
6. 64K 和 128K 上下文。
7. 工具调用。
8. 多轮 Agent。

每增加一个模块都执行独立测试，以便定位兼容性问题。

### 6.3 回退方案：llama.cpp

官方仓库：

https://github.com/ggml-org/llama.cpp

如果 Splash 无法可靠运行 DealignAI 主模型，优先使用模型作者已经验证的 llama.cpp 版本与参数。

确保支持相应模型架构、Metal、视觉模块及兼容的投机解码方式。

不要为了使用 Splash 而直接放弃 DealignAI 主模型。

模型能力与运行稳定性优先于推理引擎品牌。

---

## 07. Download Strategy｜模型下载策略

模型统一存放在专用目录。

建议目录：

```text
~/AI/
├── models/
│   └── qwen4/
│       ├── dealignai-q4-k-m/
│       ├── vision/
│       └── draft/
├── runtime/
├── configs/
├── cache/
├── benchmarks/
├── scripts/
├── logs/
└── docs/
```

根据已有目录及磁盘空间合理调整。

下载要求：

- 优先使用官方可信仓库。
- 检查 Hugging Face 与 ModelScope 是否存在对应模型。
- 比较实际连接速度。
- 支持断点续传。
- 支持合理并发。
- 支持失败重试。
- 复用已有模型缓存。
- 记录模型版本及 Git revision。
- 验证文件大小及可信 SHA-256。
- 检查 GGUF 分片完整性。
- 避免下载整个模型仓库。
- 避免下载不需要的其他量化版本。
- 避免多个推理引擎重复下载同一份模型权重。

如果 ModelScope 不存在可靠的 DealignAI 对应仓库，则使用 Hugging Face，不得擅自将主模型替换为 Unsloth。

不得执行模型仓库内未经审计的脚本。

---

## 08. Performance Optimization｜性能优化

### 8.1 初始运行参数

以下为候选配置，不代表所有版本均支持：

| 项目 | 初始目标 |
|---|---|
| 模型 | DealignAI Q4_K_M |
| GPU | Metal |
| 上下文 | 32768 |
| 并发 | 1 |
| 默认思考 | 关闭，可按任务开启 |
| 投机解码 | DFlash2，验证后启用 |
| Activations | auto，与 BF16 对照 |
| Verify Rows | auto，与 all 对照 |
| PLE Memory | auto |
| Expert Memory | auto |
| Metal Memory | 自动规划 |
| Prefix Cache | 按需启用 |
| 磁盘缓存上限 | 初始 16GiB |
| Idle Release | 15 分钟 |
| Host | 127.0.0.1 |
| Port | 8000 |
| Model ID | qwen4-35b-a3b-local |

所有参数必须通过实际 CLI help 验证后才能写入最终启动命令。

### 8.2 内存优化

目标：

- 正常系统内存压力。
- 尽可能减少新增 Swap。
- 保留 IDE、浏览器、Blender 等应用的可用内存。
- 模型空闲时能够释放主要资源。
- 再次调用时能够自动恢复服务。
- 不修改系统级 wired memory limit，除非单独获得用户授权。

优先使用推理引擎原生内存规划，不自行构建复杂的 PLE 内存分配算法。

禁止承诺永久零 Swap。

### 8.3 上下文优化

分别测试：

- 32K：基础聊天与性能基线。
- 64K：日常代码开发与技术文档。
- 128K：多轮 Agent 工作流。
- 更长上下文：仅在硬件和性能允许时探索。

必须根据实际上下文使用量、缓存命中率及内存压力选择最终生产参数。

### 8.4 推理速度优化

至少对照测试：

- 普通解码。
- DFlash2。
- MTP。
- Activations auto / BF16。
- Verify Rows auto / all。
- 不同上下文长度。
- 冷缓存与热缓存。
- 单轮对话与连续多轮 Agent。
- 思考模式与非思考模式。

不能使用 Unsloth 原版模型的测试速度替代 DealignAI 的实际性能。

---

## 09. API Service｜统一推理服务

建立统一的本地推理 API：

```text
Base URL: http://127.0.0.1:8000
Model ID: qwen4-35b-a3b-local
```

优先支持并验证：

```text
GET  /health
GET  /v1/models
POST /v1/chat/completions
POST /v1/responses
POST /v1/messages
```

具体健康检查及 API 路径以引擎实际实现为准。

要求：

- SSE 流式输出。
- 标准化模型 ID。
- 正常处理错误响应。
- 工具调用与结构化输出。
- 多轮对话。
- 模型状态查询。
- 图片输入。
- 合理的请求超时。
- 单并发资源调度。
- 客户端断开时取消不必要的推理。
- 默认仅监听本机回环地址。

如果某种协议不受原生支持，优先检查引擎升级或官方适配方案。

仅在确有必要时引入轻量协议转换层，不默认部署复杂的 API Gateway。

---

## 10. Agent Workspace｜AI 业务工作台

### 10.1 禁止安装 Cherry Studio

本项目不使用 Cherry Studio 作为主要交互入口。

不需要重复构建普通聊天客户端。

主要目标是具有真实业务执行能力的 AI Agent 工作台。

### 10.2 首选入口：DeepSeek Harness（DSH）

候选官方仓库：

https://github.com/deepseek-ai/deepseek-harness

核实项目真实发布状态、安装方式、运行命令和自定义模型配置文档。

优先复用本机已有 DSH 环境。

接入本地 Qwen4 API。

候选配置：

```text
Provider: Local Qwen4
Protocol: OpenAI Compatible
Base URL: http://127.0.0.1:8000/v1
Model ID: qwen4-35b-a3b-local
Context Window: 32768
API Key: local
```

API Key 仅在服务无认证且客户端要求非空值时作为占位符。

实际配置必须以对应版本的官方接口为准。

重点验证：

- 普通对话。
- 自定义模型切换。
- 本地文件读取。
- 文件创建与编辑。
- Terminal 命令执行。
- Skills 加载。
- MCP 工具接入。
- Subagent 能力。
- 项目工作区。
- 长时间任务执行。
- 工具调用格式兼容性。
- 人工审批机制。

不得为追求自动化而关闭安全审批和文件权限控制。

### 10.3 DSH 图形化扩展

候选项目：

https://github.com/jingyi0605/Codingns4DSH

研究其实际能力和当前版本兼容性。

重点评估是否能够提供：

- 多 Agent 管理。
- Claude Code 和 Codex 接入。
- 项目工作区。
- 持久化终端。
- 任务状态管理。
- 文件操作记录。
- Git 工作流。
- 更完整的图形化交互体验。

只有在确认仓库可信、维护状态良好、版本兼容且能够改善实际业务体验后才进行安装。

不将第三方扩展作为基础推理服务的必要依赖。

### 10.4 UI/UX 要求

工作台应当具备专业生产力工具的视觉体验，而不是普通聊天软件的堆叠式界面。

优先选择具有以下能力的成熟 UI：

- 项目与工作区导航。
- 清晰的任务执行过程。
- Agent 状态展示。
- 文件与代码预览。
- 工具调用结果展示。
- Markdown 与图表渲染。
- 多模型切换。
- 历史任务管理。
- 暗色与浅色主题切换。

优先使用现有成熟项目。

本阶段不从零开发新的 AI 客户端，不为纯粹的视觉效果引入大量无业务价值的依赖。

---

## 11. Claude Code Integration｜Claude Code 接入

优先复用已有 Claude Code 安装。

官方文档：

https://code.claude.com/docs/

验证 Splash 或其他推理引擎是否提供原生 Claude Code 启动器。

如果存在官方支持的启动方式，则优先使用。

否则依据实际 Anthropic Messages API 兼容性建立独立的本地模型配置。

要求：

- Claude Code 可以选择使用本地 Qwen4。
- 保留现有 Anthropic 官方账号及云端模型配置。
- 本地模式与云端模式相互独立。
- 支持项目目录读取。
- 支持代码文件编辑。
- 支持 Terminal、Git 和测试执行。
- 支持现有 Skills 和 MCP。
- 保留工具权限和人工审批。
- 验证工具调用、工具结果回传和多轮执行。

不得覆盖用户已有 Claude Code 全局配置。

应提供独立启动入口，例如 qwen-claude，并记录如何恢复原有使用方式。

注意：使用 Claude Code 的 Agent 框架不代表本地 Qwen4 拥有 Claude 模型的智能程度。

---

## 12. Codex & ChatGPT Integration｜Codex 与 ChatGPT 接入

优先复用已经安装的 Codex CLI。

参考官方文档：

https://developers.openai.com/codex/

检查当前版本对自定义 Model Provider、Responses API 和本地模型的支持情况。

候选配置：

```toml
[model_providers.local_qwen4]
name = "Local Qwen4"
base_url = "http://127.0.0.1:8000/v1"
wire_api = "responses"
requires_openai_auth = false
```

实际字段必须依据当前版本文档验证。

要求：

- 创建独立的本地模型 Profile 或启动命令。
- 保留原有 ChatGPT 账号和 Codex 云端模型配置。
- 保留原有 AGENTS.md、Skills 和 MCP。
- 验证代码读取、编辑、测试和 Git 操作。
- 验证多轮工具调用和流式响应。
- 不影响原有 Codex 工作流。

对于 ChatGPT Desktop：

检查当前桌面客户端版本、账号权限和自定义 Provider / Gateway 支持情况。

如果官方允许在相应工作模式中接入本地模型，则进行配置。

如果普通 ChatGPT 聊天界面无法使用第三方本地模型，明确说明限制，并保留 Codex CLI 或 DSH 作为替代入口。

不得采用修改 ChatGPT 客户端、绕过账号限制或劫持官方请求的方式实现接入。

---

## 13. Service Management｜macOS 服务化部署

使用当前用户权限创建独立 LaunchAgent，实现用户登录后的自动启动。

候选服务名称：

```text
com.localai.qwen4
```

候选配置路径：

```text
~/Library/LaunchAgents/com.localai.qwen4.plist
```

要求：

- ProcessType=Interactive。
- RunAtLoad=true。
- 合理的异常重启策略。
- 避免无限重启循环。
- 所有模型和程序使用绝对路径。
- 独立标准输出与错误日志。
- 防止端口冲突。
- 防止重复启动。
- 使用 plutil 校验 plist。
- 使用 launchctl 正确注册及管理服务。
- 验证空闲资源释放不会触发错误重启。

提供统一的管理命令，建议封装为 local-ai：

```bash
local-ai start
local-ai stop
local-ai restart
local-ai status
local-ai logs
local-ai doctor
local-ai benchmark
```

根据验证结果提供 Agent 启动入口：

```bash
local-ai dsh
local-ai claude
local-ai codex
```

以上为期望交付的管理接口，不代表已有软件原生命令。

必须实际实现并测试。

安装过程应当幂等、可维护、可回滚。

---

## 14. Benchmark｜真实性能基准测试

不能仅凭进程启动成功判断项目完成。

必须建立真实、可重复的本机性能测试体系。

### 14.1 基础性能

记录：

- 模型冷启动时间。
- 模型热启动时间。
- TTFT 首 Token 延迟。
- Prefill Token/s。
- Decode Token/s。
- P50 / P95 请求延迟。
- DFlash2 草稿接受率（若支持）。
- 持久化缓存命中率（若支持）。
- 模型常驻内存。
- 峰值内存占用。
- GPU 使用情况。
- 内存压力。
- Swap 增量。
- 模型空闲释放时间。
- 再次调用恢复时间。

每项主要性能测试至少重复三次，记录中位数。

### 14.2 模型智能程度

建立小型但可重复的能力测试集：

- 数学与逻辑推理。
- 中文理解。
- 英文理解。
- Python 代码生成。
- Java 后端开发。
- SwiftUI 代码生成。
- SQL 编写与优化。
- JSON 结构化输出。
- 技术文档分析。
- 产品需求分析。
- 图片与 UI 截图理解。
- 工具调用。
- 长上下文信息提取。

代码任务必须尽可能执行真实测试，不仅依赖模型自我评价。

记录正确率、失败原因、生成 Token 数和任务完成时间。

### 14.3 Agent 业务能力

创建隔离的测试项目，分别通过 DSH、Claude Code、Codex 执行：

1. 读取项目目录。
2. 分析代码结构。
3. 定位指定 Bug。
4. 修改测试代码。
5. 执行测试。
6. 分析失败日志。
7. 修复问题。
8. 生成技术文档。
9. 输出最终变更报告。

验证模型是否能够完成连续多轮工具调用，而不是仅生成看起来正确的回答。

所有测试文件和修改必须限制在隔离测试目录内。

### 14.4 性能验收目标

以下为优化目标，不是保证值：

| 指标 | 初始目标 | 进阶目标 |
|---|---|---|
| 中文生成 | 50–80 tok/s | 80–100+ tok/s |
| 代码生成 | 70–100 tok/s | 100–150 tok/s |
| 上下文 | 32K | 64K–128K |
| DFlash2 | 正常工作 | 获得稳定正向收益 |
| 内存压力 | 正常 | 长时间保持正常 |
| Swap | 无明显新增 | 尽可能接近零增量 |
| API | 稳定调用 | 连续多轮调用 |
| Agent | 基础工具调用 | 完整开发任务交付 |
| 运行方式 | 手动启动 | 自动启动及空闲释放 |

以上数值属于探索性性能目标，DealignAI 在当前硬件上的真实成绩必须通过测试确认。

如果某项性能没有达到目标，应定位瓶颈并说明原因，不得伪造结果。

---

## 15. Security & Privacy｜安全与隐私

- 推理服务默认仅监听 127.0.0.1。
- 不默认向局域网或公网暴露端口。
- Agent 使用最小必要权限。
- 保留危险操作人工确认。
- 禁止未经授权删除文件。
- 禁止读取或上传无关的私人文件。
- 不擅自修改 SSH、Git、API Key 或账户配置。
- 不在日志中记录明文密钥。
- 不默认将本地项目数据发送至云端。
- 明确区分本地模型任务与云端模型任务。
- 对持久化前缀缓存设置访问权限、容量限制及清理机制。
- 对第三方插件、Skills、MCP 和安装脚本进行可信度检查。
- 检查模型许可证，明确个人使用、内部使用及商业分发限制。

非限制化模型必须与 Agent 权限控制相互独立。

不得因为模型拒答较少而赋予其不受限制的系统操作权限。

---

## 16. Documentation｜最终交付文档

在项目文档目录生成：

```text
docs/
├── README.md
├── ARCHITECTURE.md
├── HARDWARE-AUDIT.md
├── MODEL.md
├── INSTALL.md
├── CONFIGURATION.md
├── PERFORMANCE.md
├── BENCHMARK.md
├── AGENT-INTEGRATION.md
├── SECURITY.md
├── TROUBLESHOOTING.md
└── CHANGELOG.md
```

文档必须包含：

- 实际硬件审计结果。
- 实际安装软件及版本。
- 模型文件清单与来源。
- 模型版本与校验信息。
- 最终架构。
- 实际可执行的启动命令。
- 本地 API 配置。
- DSH 接入配置。
- Claude Code 接入配置。
- Codex 接入配置。
- ChatGPT Desktop 兼容性结论。
- 推理性能测试数据。
- 内存与 Swap 测试数据。
- Agent 业务测试结果。
- 已知问题和技术限制。
- 故障诊断。
- 服务管理。
- 升级、回滚与卸载流程。

禁止生成没有经过验证的虚假测试报告。

---

## 17. Execution Phases｜执行阶段

按照以下顺序推进：

Phase 0：环境审计与官方资料验证。

Phase 1：确认 DealignAI 主模型文件及引擎兼容性。

Phase 2：下载主模型并完成基础 Metal 推理。

Phase 3：验证 DFlash2、MTP、多模态及内存优化。

Phase 4：建立统一 API 与性能基准。

Phase 5：接入 DSH，验证真实 Agent 工作流。

Phase 6：接入 Claude Code 和 Codex。

Phase 7：检查 ChatGPT Desktop 与第三方 GUI 的兼容性。

Phase 8：完成 LaunchAgent、管理脚本和持久化配置。

Phase 9：完成稳定性测试、性能调优及全部文档。

每个阶段通过验收后再进入下一阶段。

如果出现阻塞，优先定位根因并采用经过验证的回退方案。

涉及破坏性操作、替换主模型、系统级修改、账户变更或大规模额外下载时，必须明确说明并获得必要授权。

---

## 18. Definition of Done｜最终完成标准

项目完成后，应当实现：

1. Mac 用户登录后自动启动本地推理服务。
2. DealignAI Qwen4-35B-A3B Q4_K_M 能够稳定运行。
3. 充分利用 Apple Silicon Metal GPU。
4. 使用经过验证的投机解码方案获得实际加速收益。
5. 同一份模型同时服务多个客户端入口，但避免多模型重复驻留。
6. DSH 能够调用本地模型并执行真实业务任务。
7. Claude Code 和 Codex 能够通过独立配置使用本地 Qwen4。
8. 原有云端模型、账户、Skills、MCP 配置不受影响。
9. 提供统一的模型服务管理命令。
10. 支持合理的缓存、空闲释放及自动恢复。
11. 完成真实速度、智能程度、内存和 Agent 能力测试。
12. 不安装 Cherry Studio。
13. 提供完整安装、使用、优化、升级、回滚及卸载文档。
14. 在正常日常开发环境下长期稳定运行。

最终交付的不是一个聊天机器人，而是一套以本地大语言模型为推理核心、能够连接多个 Agent 运行时、实际参与软件开发和知识工作的个人 AI 基础设施。

现在开始执行，从 Phase 0 环境审计与官方资料验证开始。