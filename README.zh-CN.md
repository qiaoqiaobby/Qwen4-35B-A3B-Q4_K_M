<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-light.png" />
  <img alt="Qwen4 本地 AI 基础设施 — Apple M5 Pro Metal 4" src="./assets/hero-light.png" width="100%" />
</picture>

<br />
<br />

[English](./README.md) · **简体中文**

<br />

[![Hardware](https://img.shields.io/badge/Apple_M5_Pro-16--Core_Metal_4_%C2%B7_48GB-18181B?style=flat-square)](./docs/HARDWARE-AUDIT.md)
[![Engine](https://img.shields.io/badge/Splash-1.7.8_Native_Metal-006FEE?style=flat-square)](./docs/CONFIGURATION.md)
[![Throughput](https://img.shields.io/badge/Code_Gen-200.6_tok%2Fs-17C964?style=flat-square)](./docs/BENCHMARK.md)
[![Context](https://img.shields.io/badge/Context-128K_%C2%B7_0_New_Swap-18181B?style=flat-square)](./docs/PERFORMANCE.md)
[![Intelligence](https://img.shields.io/badge/13--Domain_Eval-13%2F13_(100%25)-17C964?style=flat-square)](./docs/BENCHMARK.md)
[![Agents](https://img.shields.io/badge/Agent_E2E-DSH_%C2%B7_Claude_%C2%B7_Codex-006FEE?style=flat-square)](./docs/AGENT-INTEGRATION.md)
[![License](https://img.shields.io/badge/Model_License-DealignAI_v0.3_%2B_Apache_2.0-52525B?style=flat-square)](./docs/MODEL.md)

<p>
  <a href="#第一性原理">第一性原理</a> ·
  <a href="#模型技术架构">模型架构</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#本机实测战报">实测战报</a> ·
  <a href="#快速上手">快速上手</a> ·
  <a href="#agent-接入">Agent 接入</a> ·
  <a href="#安全与合规边界">安全边界</a> ·
  <a href="#完整文档">深度文档（12 份）</a>
</p>

</div>

---

> **这不是一篇本地聊天机器人安装教程。** 这是一套从第一性原理出发、面向 **Apple M5 Pro MacBook Pro（48 GB 统一内存 / 1 TB SSD / macOS 26.5.1）** 构建的生产级个人本地 AI 基础设施——单份权重、单个常驻进程、登录自启，同时驱动 **DeepSeek Harness (DSH)**、**Claude Code** 与 **Codex CLI**，且对既有云端账号配置零修改。

文档中的每一项吞吐、延迟、内存账本、SHA-256 摘要与 Agent 端到端修 Bug 轨迹，均对应 [`benchmarks/`](./benchmarks) 中保存的本机真实 JSON 日志。

---

## 第一性原理

本地大模型在日常工程落地中常见四类结构性顽疾：多客户端重复下载几十 GB 权重、与 IDE/浏览器争抢统一内存导致系统卡顿、多轮工具调用格式崩坏、以及脆弱的第三方协议转发代理。本基础设施从底层物理约束逐一消除这些问题：

1. **统一内存账本与 PLE/Engram 流式卸载**
   在 Apple M5 Pro（`48 GB` 统一内存，Metal `recommendedMaxWorkingSetSize = 37.44 GiB`）上，`DealignAI Qwen4-35B-A3B Q4_K_M` 磁盘体积为 `34.88 GiB`，其中约 `14.6 GiB` 为 PLE（Engram）n-gram 查表权重。Splash `1.7.8` 通过 `--ple-memory auto` 仅在内存中保留 `250 MiB` 活跃行缓存，其余 `14.6 GiB` 直接自 Apple Silicon NVMe SSD 按需流式读取。主 MoE 权重 + BF16 视觉投影 + DFlash2 草稿模型总常驻 Metal 内存仅 **`23.40 GiB`**，留出约 `14 GiB` 动态余量；叠加稀疏混合注意力与 INT8 KV Cache（约 `20 KiB/tok`），实测 **`128,405` 真实 Token 上下文大海捞针命中且净新增 Swap 为 `0 MB`**。

2. **非限制化权重与投机解码的实证校验**
   经过非限制化编辑的权重与原版模型存在 logits 分布偏移，不能默认假设原版草稿模型必然有效。本机将 `DealignAI Qwen4-35B-A3B Q4_K_M` 与 `RadixArk/Qwen4-35B-A3B-Dflash2`（额外内存仅 `+387.4 MiB`）联合实测，录得 **`33.7%–39.4%` 草稿接受率**、代码生成 **`200.58 tok/s`**、中文长文 **`110.89 tok/s`**、13 域智能评测 **`13/13` 全通过** 与 **`0` 次 Metal 错误**。

3. **免网关原生三协议 + 持久化前缀缓存**
   Splash `1.7.8` 在 `http://127.0.0.1:8000` 原生同时提供 OpenAI Chat Completions（`/v1/chat/completions`）、OpenAI Responses（`/v1/responses`）与 Anthropic Messages（`/v1/messages`），统一对外模型 ID 为 `qwen4-35b-a3b-local`，彻底省去中间 API Gateway。`16 GiB` SSD 持久化前缀缓存将 `4,195` Token 共享 Agent 前缀的 TTFT 从 **`1,737.7 ms` 压缩至 `58.4 ms`（提速 `29.8×`，命中率 `99.17%`）**，且重启后自动恢复。

4. **非限制化模型与 Agent 权限严格解耦**
   更低的过度拒答率绝不意味着放松系统执行权限。三大 Agent 均保留各自原生沙箱与人工确认机制（`--permission-mode default`、`--sandbox workspace-write`），既有云端配置字节级零改动；此外，实测中发现 DSH 挂载 23 个工具且完全关闭思考时偶发 `<tool_call>` 标签采样缺失，通过在叠加层中开启轻量思考（`reasoningEffort: low`）彻底根治，实现 `42.44 s` 全自动 5/5 单测修复闭环。

---

## 模型技术架构

本机实际部署的模型由三个紧密协同的神经网络模块构成；以下全部架构参数均直接提取自本机已校验落盘的 GGUF 二进制头与 `config.json`：

```mermaid
flowchart LR
    IMG["图像 / UI 截图输入<br/>768px · patch 16"] --> VIT["BF16 视觉编码器<br/>27 层 ViT · dim 1,152 · 16H<br/>qwen3vl 2×2 合并 → 2,048"]
    TXT["Token ID 序列<br/>词表 248,320"] --> EMB["词嵌入层<br/>dim 2,048"]
    TXT -. 3-gram 哈希 .-> PLE["第 1 层 PLE / Engram 条件记忆表<br/>16 张哈希表 · 14.6 GiB 驻留 SSD<br/>250 MiB 活跃行缓存"]

    VIT & EMB --> L1["Layer 1 + PLE 融合<br/>4 流超连接（Hyper-Connections）"]
    PLE --> L1

    subgraph BACKBONE["40 层混合稀疏 MoE 主干（qwen4exp · 激活 3B / 总参 56.8B）"]
        direction TB
        L1 --> HYB["10 组重复 [3 层循环 + 1 层稀疏全注意力] 模块<br/>• 30 层循环 SSM/GDN（O(1) 恒定状态，inner 4,096）<br/>• 10 层块稀疏 GQA（16Q/2KV，head_dim 256，top-k 2,048）<br/>• 每层 256 路由专家（激活 top-8 + 共享专家，FFN 512）"]
    end

    HYB -- "隐藏态采样<br/>Layers [19,23,27,31,35]" --> DF["RadixArk DFlash2 草稿模型<br/>5 层滑动窗口 GQA（2,048）<br/>Rank-256 选择器 · 395M BF16"]
    DF -- "8-Token 并行候选块<br/>（1 锚点 + 7 预测）" --> VER["主干单次前向<br/>并行验证输出"]
    HYB --> VER
```

### 1. 主干大语言模型 — `DealignAI Qwen4-35B-A3B-UNCENSORED`（`qwen4exp`）

| 架构维度 | 实测精确规格（提取自本机 GGUF v3 头部） | 在 Apple M5 Pro 上的工程意义 |
|---|---|---|
| **架构与参数规模** | `qwen4exp`（`882` 个张量），总参约 `56.8B`（含 Engram）/ `35B` MoE / **每 Token 仅激活 `3B`** | 以接近 3B 稠密模型的显存带宽开销，获得 35B+ 级别推理与代码能力 |
| **深度、宽度与词表** | `40` 层，`hidden = 2,048`，词表 `248,320`，`RMSNorm ε = 1e-6` | 激活张量紧凑，16 核 Metal 4 GPU 计算密度高 |
| **3:1 混合注意力** | **`30` 层循环 SSM/GDN**（`conv=4`、`state=128`、`groups=16`、`inner=4,096`）+ **`10` 层稀疏全注意力 GQA**（间隔 `4`，`16Q / 2KV`，`head_dim=256`） | 仅 25% 层需要增长型 KV Cache，其余 75% 为恒定 $O(1)$ 状态 |
| **稀疏注意力索引器** | `4` 个索引头（`key_dim=128`），**`top_k = 2,048`**，全注意力层 `4×` 压缩 | 长上下文注意力算力有界，INT8 KV 压低至 `10.78 KiB/tok` |
| **位置编码** | 原生 `1,048,576`（`1M`）上下文，`RoPE θ = 10,000,000`，`rotary_dim = 64`，3D MRoPE `[11, 11, 10, 0]` | `128K`–`500K` 均处于原生窗口内（无需 YaRN），统一支撑文本与图像/视频 |
| **超连接残差流** | `4` 路并行残差流（`hyper_connection.count=4`，`low_rank=256`） | 在不扩大 `2,048` 隐层宽度的前提下提升深层表征容量 |
| **细粒度 MoE** | **`256` 个路由专家**（每 Token 激活 `8` 个，`FFN=512`）+ **共享专家**（`FFN=512`） | 专家分工细粒度高，全部路由专家可常驻 `18.2 GiB` Metal 内存 |
| **PLE / Engram 记忆表** | 注入于第 `1` 层：`3-gram` × `8` 头/n-gram（共 `16` 张哈希表，`dim=128`，`conv=4`） | 将 `14.6 GiB` 静态事实查表卸载至 NVMe SSD，内存仅保留 `250 MiB` 活跃行缓存 |
| **权重校准与量化** | 非限制化编辑后重做 ImMatrix 校准的 **`Q4_K_M`**（`652` 条目 / `512` 分块，`34.88 GiB`） | 去除过度拒答后最大限度保留数学、代码与 Agent 工具调用智商 |

### 2. 多模态视觉与投机解码模块

| 模块 | 精确架构（提取自 `mmproj` GGUF 与 `config.json`） | 资源开销与作用 |
|---|---|---|
| **视觉编码器**（`mmproj-BF16`） | `27` 层 ViT（`dim=1,152`、`16` 头、`FFN=4,304`、`GELU`、`patch=16`、`768px`）+ `qwen3vl_merger`（`2×2` 空间合并投影至 `2,048` 维） | 无损 BF16 占 `0.84 GiB`（`334` 张量）；支持高精度 UI 截图、图表与架构图识别 |
| **投机解码草稿**（`RadixArk DFlash2`） | `5` 层因果滑动窗口 GQA（`window=2,048`、`dim=2,048`、`FFN=6,144`、`16Q/2KV`、`head_dim=128`、`SiLU`），通过 rank-`256` / top-`16` 选择器读取主干 **`[19, 23, 27, 31, 35]`** 层隐藏状态，**`block_size = 8`**（`1` 锚点 + `7` 并行 `<\|MASK\|>` 候选） | `395M` BF16 参数（Metal 仅增 `+387.4 MiB`）；实测接受率 **`33.7%–39.4%`**，代码生成达 **`200.6 tok/s`** |

---

## 系统架构

五层严格解耦设计确保更换或新增任何上层 Agent 或界面时，均无需重复下载权重或重构推理底座：

```mermaid
flowchart TB
    subgraph L5["L5 · AI 工作台与编程 Agent（云端配置零污染）"]
        DSH["DeepSeek Harness 0.2.2-rc.1<br/>--patch 覆盖层 · Web / TUI / Headless"]
        CC["Claude Code 2.1.332<br/>qwen-claude · 进程级私有环境"]
        CX["Codex CLI 0.173.0<br/>--profile local_qwen4"]
        UI["Splash 内置 Web UI<br/>http://127.0.0.1:8000"]
    end

    subgraph L4["L4 · 统一回环 API · http://127.0.0.1:8000 · Model: qwen4-35b-a3b-local"]
        API1["POST /v1/chat/completions<br/>OpenAI Chat · 视觉 · 工具 · JSON"]
        API2["POST /v1/messages<br/>Anthropic Messages · tool_use"]
        API3["POST /v1/responses<br/>OpenAI Responses API"]
    end

    subgraph L3["L3 · 推理运行时与 macOS 托管层"]
        SP["Splash 1.7.8（Metal 4 原生）<br/>DFlash2 · PLE 流式 · INT8 KV · 128K · c=1"]
        CACHE["16 GiB 持久化前缀缓存<br/>~/AI/cache/splash-prefix (0700)"]
        LA["LaunchAgent com.localai.qwen4 + local-ai CLI<br/>ProcessType=Interactive · 15m 空闲释放 / 3s 唤醒"]
    end

    subgraph L2["L2 · 单份校验权重仓（~/AI/models/qwen4）"]
        W1["DealignAI Qwen4-35B-A3B Q4_K_M<br/>34.88 GiB GGUF · SHA-256 已校验"]
        W2["mmproj-BF16 视觉投影<br/>0.84 GiB · 无损 BF16"]
        W3["RadixArk DFlash2 草稿模型<br/>0.74 GiB Safetensors"]
    end

    subgraph L1["L1 · Apple Silicon 硬件"]
        HW["MacBook Pro · Apple M5 Pro · 15 核 CPU · 16 核 Metal 4 GPU<br/>48 GB 统一内存（Metal 上限 37.44 GiB）· 1 TB NVMe SSD"]
    end

    DSH --> API1
    UI --> API1
    CC --> API2
    CX --> API3
    API1 & API2 & API3 --> SP
    SP <--> CACHE
    LA -. 托管 .-> SP
    SP --> W1 & W2 & W3
    W1 & W2 & W3 --> HW
```

| 客户端 | 接入协议 | 隔离方式 | 既有云端配置状态 |
|---|---|---|---|
| **DeepSeek Harness** | `POST /v1/chat/completions` | 桌面端独立 Provider + `--patch ~/AI/configs/dsh-local-qwen4.patch.yml`（Web/CLI） | 既有 `opencode-go` 与 `deepseek-account` 未修改（已留存原备份） |
| **Claude Code** | `POST /v1/messages` | 独立启动器（`qwen-claude` / `local-ai claude`），默认 `--permission-mode default` | `~/.claude/` 云端设置未覆盖 |
| **Codex CLI** | `POST /v1/responses` | 独立叠加 Profile `~/.codex/local_qwen4.config.toml`（`0600`） | `~/.codex/config.toml` 字节级未修改 |
| **ChatGPT Desktop** | 已完成兼容性审计 | 普通聊天界面无官方自定义本地地址入口，不作二进制修改或劫持 | 日常本地使用 `local-ai codex` 或 `local-ai dsh` |

### 上下文长度与单次最长输出

| 层级 / 客户端 | 当前生产上下文长度 | 单次最长输出（Max Output） | 原生上限与说明 |
|---|---:|---:|---|
| **Splash 1.7.8 服务端**（`server.env`） | **`512,000`（`500K`）** | **受剩余上下文约束** *(服务端不设硬性截断)* | 模型与引擎原生最高支持 **`1,048,576`（`1M`）**（INT8 KV + `32 GiB` SSD 缓存），可在 [`configs/server.env`](./configs/server.env) 调整 `MAX_CONTEXT`（已完成 `128,405 tok` 大海捞针压测） |
| **DeepSeek Harness (DSH)** | **`512,000`（`500K`）** | **`32,768`（`32K`）** | 通过 `contextWindow` / `maxTokens`（`timeoutMs: 600000`）配置于 [`configs/dsh-local-qwen4.patch.yml`](./configs/dsh-local-qwen4.patch.yml) 与桌面端 Profile |
| **Claude Code（`qwen-claude`）** | **`512,000`（`500K`）** | **遵循客户端默认** *(可通过 `CLAUDE_CODE_MAX_OUTPUT_TOKENS` 上调)* | 启动器自动从 `/status` 同步 `CLAUDE_CODE_MAX_CONTEXT_TOKENS` 与 `CLAUDE_CODE_AUTO_COMPACT_WINDOW` |
| **Codex CLI（`qwen-codex`）** | **`512,000`（`500K`）** | **由服务端控制** *(受剩余 `500K` 上下文约束)* | 自动压缩阈值设为 `460,800`（`90%`），见 [`configs/local_qwen4.config.toml`](./configs/local_qwen4.config.toml) |

---

## 本机实测战报

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/telemetry-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/telemetry-light.png" />
  <img alt="Apple M5 Pro 本机实测性能与内存遥测" src="./assets/telemetry-light.png" width="100%" />
</picture>

</div>

### 长上下文阶梯压测（16K → 128K 大海捞针）

在 `128K` 生产服务端（`kv-format=int8`、`ple-memory=auto`、启用 BF16 视觉与 DFlash2）上实测：

| 目标档位 | 实测输入 Token | TTFT | Prefill 吞吐 | Decode 吞吐 | 针提取命中 | 净新增 Swap |
|---|---:|---:|---:|---:|:---:|---:|
| ~16K | `18,720` | `8.20 s` | `2,283.3 tok/s` | `113.59 tok/s` | 命中 | `+0 MB` |
| ~32K | `37,389` | `16.92 s` | `2,210.1 tok/s` | `87.43 tok/s` | 命中 | `+0 MB` |
| ~60K | `70,065` | `29.10 s` | `2,087.7 tok/s` | `87.21 tok/s` | 命中 | `+0 MB` |
| **~128K** | **`128,405`** | **`54.25 s`** | **`2,023.2 tok/s`** | **`117.33 tok/s`** | **命中** | **`-16 MB`（零新增）** |

### 服务生命周期与自愈实测

| 生命周期事件 | 实测耗时 | 验收表现 |
|---|---:|---|
| 首次冷启动（含 35 GiB 文件摘要与 Metal 管线编译） | `~57 s` | 仅首次执行，后续复用本地管线缓存 |
| 热启动 / `local-ai restart` | `4.0 – 6.1 s` | 权重加载仅 `2.86 s`，自动接管持久化 KV 缓存 |
| 空闲释放（`15m` 超时或 `POST /v1/memory/release`） | `0.036 s` | 系统空闲内存由 `21%` 回升至 `70%`，LaunchAgent PID 不变 |
| 卸载后再次调用自动恢复 | `3.029 s` | 权重恢复 `2.91 s`，无误重启、无客户端报错 |

<details>
<summary><strong>展开查看：Phase 3 参数消融对照（32K · 3 次中位数）</strong></summary>

<br />

| 配置组合 | 启动时间 | 中文生成中位数 | 代码生成中位数 | 引擎综合 Decode | DFlash2 接受率 | Metal 分配 |
|---|---:|---:|---:|---:|---:|---:|
| `activations=bf16`, `verify-rows=auto` | `20.19 s` *(首次视觉编译)* | `103.10 tok/s` | `199.11 tok/s` | `138.18 tok/s` | `37.55%` | `23.404 GiB` |
| **`activations=auto`, `verify-rows=auto`** *(生产采用)* | **`6.09 s`** | **`107.53 tok/s`** | **`200.58 tok/s`** | **`143.79 tok/s`** | **`39.42%`** | **`23.404 GiB`** |
| `activations=auto`, `verify-rows=all` | `5.41 s` | `110.89 tok/s` | `197.47 tok/s` | `145.66 tok/s` | `35.58%` | `23.404 GiB` |

原始日志：[`benchmarks/phase3_ablation.json`](./benchmarks/phase3_ablation.json)

</details>

<details>
<summary><strong>展开查看：13 域智能评测明细（13/13 = 100.0%）</strong></summary>

<br />

由 [`scripts/eval_intelligence.py`](./scripts/eval_intelligence.py) 自动执行，Python 与 SQL 任务均经真实解释器/数据库断言验证：

| # | 评测领域 | 结果 | 耗时 | 输出 Token | 验证摘要 |
|---:|---|:---:|---:|---:|---|
| 1 | 数学与逻辑推理（`reasoning=low`） | PASS | `3.43 s` | `734` | 精确算出列车相遇时刻 `10:40:43` |
| 2 | 中文合同条款理解与计算 | PASS | `0.99 s` | `180` | 准确算出首付款 `80 万元` 与违约金 `2,400 元` |
| 3 | 英文系统段落理解 | PASS | `0.69 s` | `81` | 提炼 MoE `3B` 激活与 KV / 投机接受率瓶颈 |
| 4 | Python 算法代码生成 | PASS | `0.58 s` | `132` | **真实 `python3` 执行 3 组断言 `exit=0`** |
| 5 | Java 21 Spring Boot 后端 | PASS | `2.94 s` | `447` | `@Service` + `ConcurrentHashMap` + `Instant` TTL |
| 6 | SwiftUI macOS 界面代码 | PASS | `3.71 s` | `640` | `@Observable` + `ProgressView` + 交互 `Button` |
| 7 | SQL 编写与聚合排序 | PASS | `0.29 s` | `49` | **真实 `sqlite3` 执行命中 `[(103, 180.0, 1), (101, 125.0, 2)]`** |
| 8 | 严格 JSON Schema 输出 | PASS | `0.30 s` | `49` | 100% 符合 `additionalProperties: false` |
| 9 | 技术变更风险文档分析 | PASS | `3.62 s` | `384` | 识别分布式锁提前过期覆盖风险及乐观锁/续期缓解 |
| 10 | 产品 PRD 摘要分析 | PASS | `4.61 s` | `434` | 覆盖痛点、3 条 MVP 及内存/延迟/安全 NFR |
| 11 | UI 架构图多模态识别 | PASS | `0.96 s` | `127` | 准确识别 PNG 中 `orders.v2`、`12` 分区、`6` 副本与 `94% CPU` |
| 12 | 多轮工具调用 | PASS | `0.58 s` | `64` | 触发 `lookup_port_service({"port":8000})` 并整合结果 |
| 13 | 长上下文信息提取（`25,274 tok`） | PASS | `11.17 s` | `12` | 准确提取 `ZETA-8842-QWEN4` |

原始日志：[`benchmarks/phase4_intelligence_eval.json`](./benchmarks/phase4_intelligence_eval.json)

</details>

<details>
<summary><strong>展开查看：模型与引擎校验清单（锁定 SHA-256）</strong></summary>

<br />

| 文件 | Revision / 版本 | 大小 | 官方 SHA-256 |
|---|---|---:|---|
| `splash-1.7.8-arm64-macos26.tar.gz` | `1.7.8` | `114 MiB` | `6d92a0fdf7b4347e19290519750496b11f365ee4033ed5fdb457a72dc63fa1c2` |
| `Qwen4-35B-A3B-Q4_K_M.gguf` | `0f8c3565` | `34.877 GiB` | `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a` |
| `mmproj-Qwen4-35B-A3B-BF16.gguf` | `0f8c3565` | `0.841 GiB` | `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe` |
| `RadixArk-Dflash2/model.safetensors` | `162f0a55` | `0.736 GiB` | `50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d` |

</details>

---

## 快速上手

### 方式 A — 交给任意 AI Agent 自动部署（AI 原生契约）

克隆本仓库后，直接发给 **Claude Code、Codex CLI、DeepSeek Harness、Cursor 或 Antigravity** 一句话：

> 「请阅读 `AGENTS.md`，在我的 Mac 上部署这套本地 Qwen4 基础设施。」

AI 将自动遵循 [`AGENTS.md`](./AGENTS.md) / [`CLAUDE.md`](./CLAUDE.md) 协议：先做只读硬件/内存/磁盘预检，在下载约 `36.5 GiB` 权重前向你确认，按你的内存容量自动匹配上下文档位，安装校验 Splash `1.7.8`，仅接入本机已安装的客户端，并跑通全协议验收。

### 方式 B — 一键幂等脚本部署

```bash
# 1. 只读硬件、Metal、磁盘与客户端预检（建议 M3+、macOS 26.4+、>= 36 GB 统一内存）
./scripts/install.sh --preflight-only

# 2. 干跑预览（不修改任何文件）
./scripts/install.sh --dry-run

# 3. 完整幂等安装（自动适配内存、安装 LaunchAgent 与 local-ai CLI）
./scripts/install.sh

# 可选：启用 500K 上下文，或同步写入 Desktop DSH 模型列表
./scripts/install.sh --context 500K --with-desktop-dsh
```

### 日常运维与复测

```bash
# 服务管理与系统体检
local-ai status
local-ai doctor
local-ai start | stop | restart
local-ai logs -f

# 复现性能基准、零外部依赖 API 与 13 域智能评测
local-ai benchmark --runs 3
python3 scripts/verify_api.py
python3 scripts/eval_intelligence.py

# 安全回滚与卸载（绝不影响既有云端账号）
./scripts/uninstall.sh --keep-models   # 或 --purge
```

手动安装明细、引擎升级与排障见 [`docs/INSTALL.md`](./docs/INSTALL.md)。

---

## Agent 接入

三大 Agent 均已在完全隔离的 Python + Git 沙箱仓库内通过 [`scripts/run_agent_e2e.py`](./scripts/run_agent_e2e.py) 真实验收：自主读取项目、运行失败单测、定位并修复 3 处计费逻辑 Bug、新增边界单测、复跑全绿（`5/5 OK`）并编写 `FIX_REPORT.md`：

```bash
# 1. DeepSeek Harness（首选 AI 业务工作台 · OpenAI Chat Completions）
local-ai dsh            # 启动 DSH Web 工作台（自动叠加本地 Qwen4）
local-ai dsh tui        # 启动 DSH 终端界面
local-ai dsh headless "分析当前目录结构并总结核心模块"

# 2. Claude Code（Anthropic Messages API · 保留官方 Anthropic 账号）
qwen-claude             # 等同于 local-ai claude

# 3. Codex CLI（OpenAI Responses API · 保留 ~/.codex/config.toml）
qwen-codex              # 等同于 local-ai codex
```

| Agent 运行时 | 端到端耗时 | 修复后单测 | 真实改动 | 关键工程观察 |
|---|---:|:---:|---|---|
| **DeepSeek Harness** | `42.44 s` | `5/5 OK` | `+25 / -8` | `reasoningEffort: low` 彻底稳定 23 工具调用语法 |
| **Claude Code** | `44.01 s` | `5/5 OK` | `+20 / -9` | 原生 `tool_use` / `tool_result` 多轮闭环，默认禁用 `WebSearch` |
| **Codex CLI** | `97.86 s` | `5/5 OK` | `+17 / -9` | 累计处理 `132,029 tok`；沙箱拒绝 `rm -rf` 后自主改用安全命令清理 |

> **第三方 GUI 审计结论**：严禁安装 Cherry Studio。已完成对 [`Codingns4DSH`](https://github.com/jingyi0605/Codingns4DSH)（`0.2.3-beta.9`，`GPL-3.0-or-later`）的维护与安全审查，鉴于其处于 beta 阶段且需引入 `pnpm`/`tmux` 及远程中转模块，本期保持为可选扩展而非核心依赖；独立 Profile 安装方式见 [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md)。

---

## 安全与合规边界

> [!IMPORTANT]
> **DealignAI Community Model License v0.3**：允许个人使用、研究评测与企业内部开发（含向客户交付成品软件/报告）；**未经 `eric@dealign.ai` 另行书面授权，禁止对外提供免费或付费的托管推理服务（Hosted Model Service）**。

- **严格回环监听**：仅绑定 `127.0.0.1:8000` 并强制注入 `NO_PROXY=127.0.0.1,localhost,::1`；`local-ai doctor` 持续校验未出现 `*:8000` 暴露。
- **零云端配置污染**：不覆盖 `~/.codex/config.toml`、`~/.dsh/profiles/desktop/cordis.patch.yml`、`~/.dsh/.credentials.yaml`、`~/.claude/`、SSH 及 Git 凭据。
- **缓存与系统边界**：`~/AI/cache/splash-prefix` 权限锁定为 `0700` 且硬限 `16 GiB`；不修改系统级 `wired memory limit` 或关闭 Swap。

---

## 完整文档

大体积模型权重、缓存与日志位于 `~/AI/`；全部版本化脚本、配置模板、原始评测 JSON 与 12 份中文技术文档沉淀于本仓库：

| 文档 | 内容范围 |
|---|---|
| [`docs/README.md`](./docs/README.md) | 文档总览与高频运维速查 |
| [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | 五层解耦架构、协议路由与 `~/AI/` 映射 |
| [`docs/HARDWARE-AUDIT.md`](./docs/HARDWARE-AUDIT.md) | Apple M5 Pro、Metal 4 上限、内存/Swap 基线与环境审计 |
| [`docs/MODEL.md`](./docs/MODEL.md) | 模型版本、精确字节数、SHA-256 清单与许可证条款 |
| [`docs/INSTALL.md`](./docs/INSTALL.md) | 幂等安装、断点续传下载、升级、回滚与完整卸载 |
| [`docs/CONFIGURATION.md`](./docs/CONFIGURATION.md) | `server.env`、Splash 可执行命令、LaunchAgent 与 `local-ai` |
| [`docs/PERFORMANCE.md`](./docs/PERFORMANCE.md) | PLE 流式内存账本、DFlash2 实证、参数对照与 128K 压测 |
| [`docs/BENCHMARK.md`](./docs/BENCHMARK.md) | 3 次中位数基准表、13 域智能评测与三端 Agent 战报 |
| [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md) | DSH、Claude Code、Codex、ChatGPT Desktop 与 Codingns4DSH 指南 |
| [`docs/SECURITY.md`](./docs/SECURITY.md) | 回环隔离、审批机制、缓存清理与供应链审计 |
| [`docs/TROUBLESHOOTING.md`](./docs/TROUBLESHOOTING.md) | 端口冲突、下载续传、内存压力、代理拦截与服务排障 |
| [`docs/CHANGELOG.md`](./docs/CHANGELOG.md) | 版本演进与交付里程碑 |

<details>
<summary><strong>仓库目录结构</strong></summary>

```text
.
├── README.md                         # 英文主门户（默认）
├── README.zh-CN.md                   # 中文版门户（简体中文）
├── AGENTS.md / CLAUDE.md             # AI 原生零失误部署契约
├── LICENSE                           # 仓库脚本与模板 Apache 2.0 协议
├── GOAL.md                           # 原始目标规格文档
├── assets/                           # HeroUI 3.2.8 渲染的 Retina 浅色/深色视觉资产
├── configs/                          # 可移植 server.env、LaunchAgent 模板、DSH 与 Codex 隔离配置
├── scripts/                          # install.sh、uninstall.sh、local-ai CLI、下载器与验收套件
├── benchmarks/                       # 7 份 M5 Pro 参考实测原始 JSON 报告
└── docs/                             # 全套 12 份中文深度工程文档
```

</details>
