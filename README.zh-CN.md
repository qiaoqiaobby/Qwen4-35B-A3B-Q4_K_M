<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/hero-zh-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/hero-zh-light.png" />
  <img alt="Qwen4 本地 AI 基础设施 — Apple M5 Pro Metal 4" src="./assets/hero-zh-light.png" width="100%" />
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
  <a href="#配置参数">配置参数</a> ·
  <a href="#核心设计依据">核心设计依据</a> ·
  <a href="#模型技术架构">模型架构</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#本机实测数据">实测数据</a> ·
  <a href="#快速上手">快速上手</a> ·
  <a href="#agent-接入">Agent 接入</a> ·
  <a href="#安全与合规边界">安全边界</a> ·
  <a href="#完整文档">技术文档（12 份）</a>
</p>

</div>

---

本仓库提供一套面向 Apple Silicon Mac 的本地大语言模型推理基础设施，基于单份校验权重与单个常驻服务进程，在回环地址 `http://127.0.0.1:8000` 上同时支持 **DeepSeek Harness（DSH）**、**Claude Code** 和 **Codex CLI**，且默认不修改既有云端账号配置。

- **适用对象**：使用 Apple M3 及以上芯片、macOS 26.4 及以上系统、建议配备 36 GB 及以上统一内存的开发者；以下实测基准均采自参考主机 **Apple M5 Pro MacBook Pro（48 GB 统一内存、1 TB SSD、macOS 26.5.1）**。
- **阅读入口**：需要直接安装可跳转至「[快速上手](#快速上手)」；需要核对技术细节与实测证据，可查阅「[模型技术架构](#模型技术架构)」、「[本机实测数据](#本机实测数据)」及 [`benchmarks/`](./benchmarks) 中的原始 JSON 日志。

<a id="配置参数"></a>

## ⚙️ 配置参数

- 1️⃣ **硬件**：Apple M5 Pro MacBook Pro（15 核 CPU + 16 核 Metal 4 GPU、48 GB 统一内存，Metal 工作集上限 `37.44 GiB`、1 TB NVMe SSD、macOS 26.5.1）；可移植部署建议 Apple M3 及以上、macOS 26.4 及以上、36 GB 及以上统一内存。
- 2️⃣ **权重**：`dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（ImMatrix 校准 `Q4_K_M`，`34.88 GiB`）+ 无损视觉投影 `mmproj-Qwen4-35B-A3B-BF16.gguf`（`0.84 GiB`）+ 投机解码草稿 `RadixArk/Qwen4-35B-A3B-Dflash2`（`0.74 GiB`）；全部锁定官方 Revision 与 SHA-256，13 域智能评测 `13/13` 通过。
- 3️⃣ **引擎**：Splash `1.7.8`（Metal 4 原生）；通过 `--ple-memory auto` 将约 `14.6 GiB` PLE / Engram 查找表保留在 NVMe SSD 按需流式读取（内存仅占 `250 MiB` 活跃行缓存），主权重 + BF16 视觉 + DFlash2 合计常驻 Metal `23.40 GiB`（余量约 `14 GiB`）。
- 4️⃣ **上下文与协议**：默认 `128K`（`131,072` Token + `16 GiB` SSD 前缀缓存），支持 `--context 500K`（`512,000` Token + `32 GiB` 缓存），配合 `kv-format=int8`（`10.78 KiB/tok`）实测 `128,405` Token 大海捞针命中且净新增 Swap 为 `0 MB`；单端口 `127.0.0.1:8000` 原生提供 OpenAI Chat、OpenAI Responses、Anthropic Messages 三协议。
- 5️⃣ **提速避坑**：与 8 GB 独显混跑 CPU MoE 需关闭投机解码不同，Apple Silicon 统一内存下 Splash 原生融合 DFlash2（仅增 `+387.4 MiB`）实测接受率 `33.7%` 至 `39.4%`，代码生成达 `200.58 tok/s`、中文 `110.89 tok/s`；生产参数选用 `activations=auto` + `verify-rows=auto`，且在 DSH 23 工具调用场景需开启 `reasoningEffort: low`，避免关闭思考时出现 `<tool_call>` 标签格式异常。

---

## 核心设计依据

本地部署大语言模型在日常开发中有四类常见问题：多客户端重复下载大体积权重、推理进程与 IDE 或浏览器争抢统一内存、多轮工具调用格式异常，以及额外维护第三方协议转发代理。本方案针对以上问题采取四项设计：

1. **统一内存控制与 PLE / Engram 流式读取**：在 Apple M5 Pro（48 GB 统一内存，Metal `recommendedMaxWorkingSetSize = 37.44 GiB`）上，`DealignAI Qwen4-35B-A3B Q4_K_M` 磁盘占用为 `34.88 GiB`，其中约 `14.6 GiB` 为 PLE（Engram）n-gram 查找表。Splash `1.7.8` 启用 `--ple-memory auto` 后，仅在内存中保留 `250 MiB` 活跃行缓存，其余查找表直接从 NVMe SSD 按需流式读取。主 MoE 权重、BF16 视觉投影与 DFlash2 草稿模型合计常驻 Metal 内存 `23.40 GiB`，剩余约 `14 GiB` 动态空间；结合稀疏混合注意力与 INT8 KV Cache（`10.78 KiB/tok`），在 `128,405` Token 实测上下文中命中目标信息且净新增 Swap 为 `0 MB`。
2. **非限制化权重与投机解码实测验证**：经过权重编辑的非限制化检查点与原版模型存在 logits 分布差异，不能默认假设原版草稿模型有效。本机将 `DealignAI Qwen4-35B-A3B Q4_K_M` 与 `RadixArk/Qwen4-35B-A3B-Dflash2`（额外 Metal 占用 `+387.4 MiB`）联合验证，测得草稿接受率为 `33.7%` 至 `39.4%`，代码生成速度 `200.58 tok/s`，中文生成速度 `110.89 tok/s`，13 域智能评测通过率 `13/13`，Metal 错误次数为 `0`。
3. **原生三协议服务端与持久化前缀缓存**：Splash `1.7.8` 在 `http://127.0.0.1:8000` 原生提供 OpenAI Chat Completions（`/v1/chat/completions`）、OpenAI Responses（`/v1/responses`）与 Anthropic Messages（`/v1/messages`）三个接口，统一使用模型 ID `qwen4-35b-a3b-local`，无需额外部署 API 网关。SSD 持久化前缀缓存（默认 `16 GiB`，`500K` 档位为 `32 GiB`）将 `4,195` Token 共享 Agent 前缀的首字延迟（TTFT）从 `1,737.7 ms` 降至 `58.4 ms`（提速 `29.8×`，命中率 `99.17%`），并在服务重启后自动恢复。
4. **模型输出策略与 Agent 执行权限分离**：降低模型过度拒答率不等于放宽本地系统权限。三个 Agent 均保持各自原生沙箱与人工确认模式（`--permission-mode default`、`--sandbox workspace-write`），既有云端配置默认不做修改。实测中发现 DSH 挂载 23 个工具且关闭思考模式时偶发 `<tool_call>` 标签格式不完整，在本地配置覆盖层中启用轻量思考（`reasoningEffort: low`）后解决了该问题，端到端修复 5 项单元测试并生成报告耗时 `42.44 s`。

---

## 模型技术架构

本地推理栈由主干语言模型、视觉编码器和投机解码草稿模型三个神经网络模块组成。以下架构参数均直接提取自本地已校验的 GGUF 二进制头与 `config.json`：

```mermaid
flowchart LR
    IMG["图像 / UI 截图输入<br/>768px · patch 16"] --> VIT["BF16 视觉编码器<br/>27 层 ViT · dim 1,152 · 16H<br/>qwen3vl 2×2 合并 → 2,048"]
    TXT["Token ID 序列<br/>词表 248,320"] --> EMB["词嵌入层<br/>dim 2,048"]
    TXT -. 3-gram 哈希 .-> PLE["第 1 层 PLE / Engram 条件记忆表<br/>16 张哈希表 · 14.6 GiB 驻留 SSD<br/>250 MiB 活跃行缓存"]

    VIT & EMB --> L1["Layer 1 + PLE 融合<br/>4 路超连接（Hyper-Connections）"]
    PLE --> L1

    subgraph BACKBONE["40 层混合稀疏 MoE 主干（qwen4exp · 激活 3B / 总参 56.8B）"]
        direction TB
        L1 --> HYB["10 组重复 [3 层循环 + 1 层稀疏全注意力] 模块<br/>• 30 层循环 SSM/GDN（O(1) 恒定状态，inner 4,096）<br/>• 10 层块稀疏 GQA（16Q/2KV，head_dim 256，top-k 2,048）<br/>• 每层 256 路由专家（激活 top-8 + 共享专家，FFN 512）"]
    end

    HYB -- "隐藏态采样<br/>Layers [19,23,27,31,35]" --> DF["RadixArk DFlash2 草稿模型<br/>5 层滑动窗口 GQA（2,048）<br/>Rank-256 选择器 · 395M BF16"]
    DF -- "8-Token 并行候选块<br/>（1 锚点 + 7 预测）" --> VER["主干单次前向<br/>并行验证输出"]
    HYB --> VER
```

### 1. 主干大语言模型：`DealignAI Qwen4-35B-A3B-UNCENSORED`（`qwen4exp`）

| 架构维度 | 精确规格（提取自本地 GGUF v3 头部） | 在 Apple M5 Pro 上的工程影响 |
|---|---|---|
| **架构与参数规模** | `qwen4exp`（`882` 个张量），总参数约 `56.8B`（含 Engram）/ `35B` MoE / 每 Token 激活 `3B` | 以接近 3B 稠密模型的内存带宽开销提供 35B 级容量 |
| **深度、宽度与词表** | `40` 层，`hidden = 2,048`，词表 `248,320`，`RMSNorm ε = 1e-6` | 激活张量紧凑，适配 16 核 Metal 4 GPU 矩阵计算 |
| **3:1 混合注意力** | `30` 层循环 SSM/GDN（`conv=4`、`state=128`、`groups=16`、`inner=4,096`）+ `10` 层稀疏全注意力 GQA（间隔 `4`，`16Q / 2KV`，`head_dim=256`） | 仅 25% 的层分配增长型 KV Cache，其余 75% 维持恒定 $O(1)$ 状态 |
| **稀疏注意力索引器** | `4` 个索引头（`key_dim=128`），`top_k = 2,048`，全注意力层 `4×` 压缩 | 控制长上下文注意力计算量，INT8 KV Cache 为 `10.78 KiB/tok` |
| **位置编码** | 原生 `1,048,576`（`1M`）上下文，`RoPE θ = 10,000,000`，`rotary_dim = 64`，3D MRoPE `[11, 11, 10, 0]` | `128K` 至 `500K` 均位于原生窗口内，无需 YaRN 扩展，统一支持文本与图像视频 |
| **超连接残差流** | `4` 路并行残差流（`hyper_connection.count=4`，`low_rank=256`） | 在保持 `2,048` 隐层宽度的前提下扩展残差通道容量 |
| **细粒度 MoE** | `256` 个路由专家（每 Token 激活 `8` 个，`FFN=512`）+ 共享专家（`FFN=512`） | 细粒度专家路由，全部路由专家可常驻 `18.2 GiB` Metal 内存 |
| **PLE / Engram 记忆表** | 注入于第 `1` 层：`3-gram` × `8` 头/n-gram（共 `16` 张哈希表，`dim=128`，`conv=4`） | 将 `14.6 GiB` 静态事实查找表保留在 NVMe SSD，内存仅存 `250 MiB` 活跃行缓存 |
| **权重校准与量化** | 非限制化编辑后重新执行 ImMatrix 校准的 `Q4_K_M`（`652` 条目 / `512` 分块，`34.88 GiB`） | 去除过度拒答后保留数学、代码与工具调用质量 |

### 2. 多模态视觉与投机解码模块

| 模块 | 精确架构（提取自 `mmproj` GGUF 与 `config.json`） | 资源开销与作用 |
|---|---|---|
| **视觉编码器**（`mmproj-BF16`） | `27` 层 ViT（`dim=1,152`、`16` 头、`FFN=4,304`、`GELU`、`patch=16`、`768px`）+ `qwen3vl_merger`（`2×2` 空间合并投影至 `2,048` 维） | 无损 BF16 占 `0.84 GiB`（`334` 个张量），用于识别 UI 截图、图表与架构图 |
| **投机解码草稿**（`RadixArk DFlash2`） | `5` 层因果滑动窗口 GQA（`window=2,048`、`dim=2,048`、`FFN=6,144`、`16Q/2KV`、`head_dim=128`、`SiLU`），通过 rank-`256` / top-`16` 选择器读取主干 `[19, 23, 27, 31, 35]` 层隐藏状态，`block_size = 8`（`1` 个锚点 + `7` 个并行 `<\|MASK\|>` 候选） | `395M` BF16 参数（Metal 内存增加 `+387.4 MiB`）；实测接受率 `33.7%` 至 `39.4%`，代码生成达 `200.6 tok/s` |

---

## 系统架构

系统分为五个独立层级，更换或新增上层客户端时无需重新下载模型权重或修改推理运行时：

```mermaid
flowchart TB
    subgraph L5["L5 · Agent 工作台与客户端（默认不修改云端配置）"]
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

    subgraph L3["L3 · 推理运行时与 macOS 服务管理"]
        SP["Splash 1.7.8（Metal 4 原生）<br/>DFlash2 · PLE 流式 · INT8 KV · 128K 默认（可选 500K）· c=1"]
        CACHE["持久化前缀缓存（16 GiB 默认 / 32 GiB @ 500K）<br/>~/AI/cache/splash-prefix（0700）"]
        LA["LaunchAgent com.localai.qwen4 + local-ai CLI<br/>ProcessType=Interactive · 15 分钟空闲释放 / 3 秒唤醒"]
    end

    subgraph L2["L2 · 单份校验权重目录（~/AI/models/qwen4）"]
        W1["DealignAI Qwen4-35B-A3B Q4_K_M<br/>34.88 GiB GGUF · SHA-256 已校验"]
        W2["mmproj-BF16 视觉投影<br/>0.84 GiB · 无损 BF16"]
        W3["RadixArk DFlash2 草稿模型<br/>0.74 GiB Safetensors"]
    end

    subgraph L1["L1 · Apple Silicon 硬件（参考机）"]
        HW["MacBook Pro · Apple M5 Pro · 15 核 CPU · 16 核 Metal 4 GPU<br/>48 GB 统一内存（Metal 上限 37.44 GiB）· 1 TB NVMe SSD"]
    end

    DSH --> API1
    UI --> API1
    CC --> API2
    CX --> API3
    API1 & API2 & API3 --> SP
    SP <--> CACHE
    LA -. 管理 .-> SP
    SP --> W1 & W2 & W3
    W1 & W2 & W3 --> HW
```

| 客户端 | 接入协议 | 配置隔离方式 | 既有云端配置状态 |
|---|---|---|---|
| **DeepSeek Harness** | `POST /v1/chat/completions` | Web/CLI 使用 `--patch ~/AI/configs/dsh-local-qwen4.patch.yml`；桌面端仅在显式启用 `--with-desktop-dsh` 时备份后追加独立 Provider | 既有 `opencode-go`、`deepseek-account` 与 `~/.dsh/.credentials.yaml` 不受影响 |
| **Claude Code** | `POST /v1/messages` | 独立启动器（`qwen-claude` / `local-ai claude`），默认启用 `--permission-mode default` | `~/.claude/` 云端配置不做修改 |
| **Codex CLI** | `POST /v1/responses` | 独立叠加配置 `~/.codex/local_qwen4.config.toml`（权限 `0600`） | `~/.codex/config.toml` 与 `~/.codex/auth.json` 不做修改 |
| **ChatGPT Desktop** | 已完成兼容性审计 | 桌面聊天界面未提供官方自定义本地地址入口，不修改二进制文件 | 本地场景改用 `local-ai codex` 或 `local-ai dsh` |

### 上下文长度与单次最长输出

安装脚本 `scripts/install.sh` 会根据 `--context` 参数同步生成服务端与各客户端的上下文配额。在 48 GB 及以上统一内存主机上，默认档位为 `128K`（`131,072` Token，配 `16 GiB` 前缀缓存）；传入 `--context 500K` 可切换至 `500K` 档位（`512,000` Token，配 `32 GiB` 前缀缓存）；36 至 47 GB 内存默认采用 `32K`（`32,768` Token）并关闭视觉模块。

| 层级 / 客户端 | 默认 `128K` 档位 | 可选 `500K` 档位（`--context 500K`） | 单次最长输出（Max Output） | 配置文件与说明 |
|---|---:|---:|---|---|
| **Splash 1.7.8 服务端** | `131,072`（`16 GiB` 缓存） | `512,000`（`32 GiB` 缓存） | 受剩余上下文约束（服务端不设硬性截断） | 由 [`configs/server.env`](./configs/server.env) 中的 `MAX_CONTEXT` 与 `MAX_CACHE_DISK` 控制；原生上限为 `1,048,576`（`1M`），已完成 `128,405` Token 压测 |
| **DeepSeek Harness（DSH）** | `131,072`（`timeoutMs: 300000`） | `512,000`（`timeoutMs: 600000`） | `32,768`（`32K`） | 通过 `contextWindow` 与 `maxTokens` 配置于 [`configs/dsh-local-qwen4.patch.yml`](./configs/dsh-local-qwen4.patch.yml)（模板默认预置 `512,000`，安装脚本按档位写入） |
| **Claude Code（`qwen-claude`）** | 自动同步服务端 | 自动同步服务端 | 遵循客户端默认（可用 `CLAUDE_CODE_MAX_OUTPUT_TOKENS` 调整） | 启动器自动从 `/status` 同步 `CLAUDE_CODE_MAX_CONTEXT_TOKENS` 与 `CLAUDE_CODE_AUTO_COMPACT_WINDOW` |
| **Codex CLI（`qwen-codex`）** | `131,072`（压缩阈值 `117,964`） | `512,000`（压缩阈值 `460,800`） | 由服务端约束（受剩余上下文限制） | 自动压缩阈值按上下文长度的 `90%` 生成，见 [`configs/local_qwen4.config.toml`](./configs/local_qwen4.config.toml) |

---

## 本机实测数据

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/telemetry-zh-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./assets/telemetry-zh-light.png" />
  <img alt="Apple M5 Pro 本机实测性能与内存遥测" src="./assets/telemetry-zh-light.png" width="100%" />
</picture>

</div>

### 长上下文阶梯压测（16K 至 128K 大海捞针）

测试环境：`128K` 生产服务端（`kv-format=int8`、`ple-memory=auto`，启用 BF16 视觉与 DFlash2）。

| 目标档位 | 实测输入 Token | TTFT | Prefill 吞吐 | Decode 吞吐 | 针提取结果 | 净新增 Swap |
|---|---:|---:|---:|---:|:---:|---:|
| ~16K | `18,720` | `8.20 s` | `2,283.3 tok/s` | `113.59 tok/s` | 命中 | `+0 MB` |
| ~32K | `37,389` | `16.92 s` | `2,210.1 tok/s` | `87.43 tok/s` | 命中 | `+0 MB` |
| ~60K | `70,065` | `29.10 s` | `2,087.7 tok/s` | `87.21 tok/s` | 命中 | `+0 MB` |
| **~128K** | **`128,405`** | **`54.25 s`** | **`2,023.2 tok/s`** | **`117.33 tok/s`** | **命中** | **`-16 MB`（无新增）** |

### 服务生命周期与自动恢复实测

| 生命周期事件 | 实测耗时 | 观测结果 |
|---|---:|---|
| 首次冷启动（含 35 GiB 文件摘要与 Metal 管线编译） | `~57 s` | 仅首次运行发生，后续复用本地管线缓存 |
| 热启动 / `local-ai restart` | `4.0` 至 `6.1 s` | 权重加载耗时 `2.86 s`，自动加载持久化 KV 缓存 |
| 空闲释放（15 分钟超时或调用 `POST /v1/memory/release`） | `0.036 s` | 系统空闲内存比例由 `21%` 回升至 `70%`，LaunchAgent PID 不变 |
| 卸载后再次请求自动恢复 | `3.029 s` | 权重恢复耗时 `2.91 s`，无异常重启、无客户端报错 |

<details>
<summary><strong>展开查看：Phase 3 参数对照（32K · 3 次运行中位数）</strong></summary>

<br />

| 配置组合 | 启动时间 | 中文生成中位数 | 代码生成中位数 | 引擎综合 Decode | DFlash2 接受率 | Metal 分配 |
|---|---:|---:|---:|---:|---:|---:|
| `activations=bf16`, `verify-rows=auto` | `20.19 s`（首次视觉编译） | `103.10 tok/s` | `199.11 tok/s` | `138.18 tok/s` | `37.55%` | `23.404 GiB` |
| **`activations=auto`, `verify-rows=auto`**（生产采用） | **`6.09 s`** | **`107.53 tok/s`** | **`200.58 tok/s`** | **`143.79 tok/s`** | **`39.42%`** | **`23.404 GiB`** |
| `activations=auto`, `verify-rows=all` | `5.41 s` | `110.89 tok/s` | `197.47 tok/s` | `145.66 tok/s` | `35.58%` | `23.404 GiB` |

原始日志：[`benchmarks/phase3_ablation.json`](./benchmarks/phase3_ablation.json)

</details>

<details>
<summary><strong>展开查看：13 域智能评测明细（13/13 = 100.0%）</strong></summary>

<br />

由 [`scripts/eval_intelligence.py`](./scripts/eval_intelligence.py) 自动执行，其中 Python 与 SQL 任务分别通过本地 `python3` 解释器和 `sqlite3` 执行断言验证：

| # | 评测领域 | 结果 | 耗时 | 输出 Token | 验证摘要 |
|---:|---|:---:|---:|---:|---|
| 1 | 数学与逻辑推理（`reasoning=low`） | PASS | `3.43 s` | `734` | 算出列车相遇时刻 `10:40:43` |
| 2 | 中文合同条款理解与计算 | PASS | `0.99 s` | `180` | 算出首付款 80 万元与违约金 2,400 元 |
| 3 | 英文系统段落理解 | PASS | `0.69 s` | `81` | 提取 MoE `3B` 激活参数及 KV、投机接受率瓶颈 |
| 4 | Python 算法代码生成 | PASS | `0.58 s` | `132` | **本地 `python3` 执行 3 组断言 `exit=0`** |
| 5 | Java 21 Spring Boot 后端 | PASS | `2.94 s` | `447` | `@Service` + `ConcurrentHashMap` + `Instant` TTL |
| 6 | SwiftUI macOS 界面代码 | PASS | `3.71 s` | `640` | `@Observable` + `ProgressView` + 交互 `Button` |
| 7 | SQL 编写与聚合排序 | PASS | `0.29 s` | `49` | **本地 `sqlite3` 执行命中 `[(103, 180.0, 1), (101, 125.0, 2)]`** |
| 8 | 严格 JSON Schema 输出 | PASS | `0.30 s` | `49` | 符合 `additionalProperties: false` 约束 |
| 9 | 技术变更风险文档分析 | PASS | `3.62 s` | `384` | 识别分布式锁提前过期覆盖风险及乐观锁、续期缓解措施 |
| 10 | 产品 PRD 摘要分析 | PASS | `4.61 s` | `434` | 覆盖用户痛点、3 条 MVP 与内存、延迟、安全非功能需求 |
| 11 | UI 架构图多模态识别 | PASS | `0.96 s` | `127` | 从 PNG 中识别 `orders.v2`、`12` 分区、`6` 副本与 `94% CPU` |
| 12 | 多轮工具调用 | PASS | `0.58 s` | `64` | 触发 `lookup_port_service({"port":8000})` 并整合结果 |
| 13 | 长上下文信息提取（`25,274 tok`） | PASS | `11.17 s` | `12` | 提取目标字段 `ZETA-8842-QWEN4` |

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

### 前置条件与限制

- **硬件与系统**：Apple M3 及以上芯片，macOS 26.4 及以上，至少 `50 GiB` 可用 SSD 空间（权重约 `36.5 GiB` 加缓存空间）。
- **内存建议**：`48 GB` 及以上统一内存支持 `128K` 至 `500K` 上下文与 BF16 视觉；`36` 至 `47 GB` 统一内存建议使用 `--context 32K` 且关闭视觉；低于 `32 GB` 统一内存不建议运行 `Q4_K_M`（常驻 Metal 内存约 `23.4 GiB`），可参考 [`docs/MODEL.md`](./docs/MODEL.md) 使用 `llama.cpp` 备选方案。
- **端口要求**：本地端口 `127.0.0.1:8000` 需处于空闲状态；安装脚本不会强行终止占用端口的其他进程。

### 方式 A：通过 AI Agent 自动部署（AI 原生契约）

克隆本仓库后，在 **Claude Code、Codex CLI、DeepSeek Harness、Cursor 或 Antigravity** 中输入：

> 「请阅读 `AGENTS.md`，在我的 Mac 上部署这套本地 Qwen4 基础设施。」

Agent 会按照 [`AGENTS.md`](./AGENTS.md) 与 [`CLAUDE.md`](./CLAUDE.md) 的顺序执行：先运行只读硬件、内存、磁盘与端口预检，在下载约 `36.5 GiB` 权重前向用户确认，再按统一内存容量匹配上下文档位、安装并校验 Splash `1.7.8`、接入本机已安装的客户端，最后完成接口与健康检查。

### 方式 B：使用幂等安装脚本手动部署

按以下顺序执行预检、预演与安装：

```bash
# 1. 只读硬件、Metal、磁盘与客户端预检
./scripts/install.sh --preflight-only

# 2. 预演计划变更（不写入任何文件）
./scripts/install.sh --dry-run

# 3. 执行完整幂等安装（自动适配内存、安装 LaunchAgent 与 local-ai CLI）
./scripts/install.sh

# 可选：启用 500K 上下文，或在备份后向 Desktop DSH 追加本地 Provider
./scripts/install.sh --context 500K --with-desktop-dsh
```

### 日常运维与验证

```bash
# 服务状态、系统体检与日志查看
local-ai status
local-ai doctor
local-ai start | stop | restart
local-ai logs -f

# 性能复测、API 连通性校验与 13 域智能评测
local-ai benchmark --runs 3
python3 scripts/verify_api.py
python3 scripts/eval_intelligence.py

# 回滚与卸载（不修改既有云端账号配置）
./scripts/uninstall.sh --keep-models   # 保留权重；如需一并删除请改用 --purge
```

手动安装步骤、版本升级与故障排查见 [`docs/INSTALL.md`](./docs/INSTALL.md)。

---

## Agent 接入

三个 Agent 客户端均已在隔离的 Python + Git 沙箱仓库内通过 [`scripts/run_agent_e2e.py`](./scripts/run_agent_e2e.py) 完成端到端验证：自主读取代码、运行失败单测、定位并修复 3 处计费逻辑缺陷、补充边界测试、重新运行单元测试全部通过（`5/5 OK`），并编写 `FIX_REPORT.md`。

```bash
# 1. DeepSeek Harness（OpenAI Chat Completions）
local-ai dsh            # 启动 DSH Web 界面（加载本地 Qwen4 覆盖配置）
local-ai dsh tui        # 启动 DSH 终端界面
local-ai dsh headless "分析当前目录结构并总结核心模块"

# 2. Claude Code（Anthropic Messages API · 保留既有 Anthropic 云端账号）
qwen-claude             # 等同于 local-ai claude

# 3. Codex CLI（OpenAI Responses API · 保留 ~/.codex/config.toml）
qwen-codex              # 等同于 local-ai codex
```

| Agent 运行时 | 端到端耗时 | 修复后单测 | 代码改动 | 关键验证记录 |
|---|---:|:---:|---|---|
| **DeepSeek Harness** | `42.44 s` | `5/5 OK` | `+25 / -8` | 启用 `reasoningEffort: low` 后稳定通过 23 工具调用语法 |
| **Claude Code** | `44.01 s` | `5/5 OK` | `+20 / -9` | 原生 `tool_use` 与 `tool_result` 多轮调用通过，默认禁用 `WebSearch` |
| **Codex CLI** | `97.86 s` | `5/5 OK` | `+17 / -9` | 累计处理 `132,029 tok`；沙箱拒绝 `rm -rf` 后自主改用安全命令清理 |

> **第三方 GUI 审计说明**：本方案不包含也不安装 Cherry Studio。已完成对 [`Codingns4DSH`](https://github.com/jingyi0605/Codingns4DSH)（`0.2.3-beta.9`，`GPL-3.0-or-later`）的维护与安全评估；鉴于该工具处于 beta 阶段且依赖 `pnpm`、`tmux` 及远程中转模块，本方案仅将其列为可选扩展，不作为核心依赖。独立 Profile 配置步骤见 [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md)。

---

## 安全与合规边界

> [!IMPORTANT]
> **DealignAI Community Model License v0.3**：允许个人使用、研究评测与企业内部开发（包括向客户交付成品软件与报告）。未经 `eric@dealign.ai` 书面授权，禁止对外提供免费或付费的托管推理服务（Hosted Model Service）。

- **仅监听本地回环**：服务严格绑定 `127.0.0.1:8000` 并设置 `NO_PROXY=127.0.0.1,localhost,::1`；`local-ai doctor` 会持续检查端口未暴露至 `*:8000`。
- **不覆盖既有云端配置**：不修改 `~/.codex/config.toml`、`~/.codex/auth.json`、`~/.dsh/.credentials.yaml`、`~/.claude/`、SSH 及 Git 凭据；桌面端 `~/.dsh/profiles/desktop/cordis.patch.yml` 默认不修改，仅在显式传入 `--with-desktop-dsh` 时备份后追加本地 Provider。
- **缓存权限与系统边界**：`~/AI/cache/splash-prefix` 目录权限锁定为 `0700`（默认配额 `16 GiB`，`500K` 档位为 `32 GiB`）；不修改 macOS `iogpu.wired_limit_mb`（wired memory limit），也不关闭 Swap。

---

## 完整文档

大体积模型权重、前缀缓存与运行日志存放在 `~/AI/`；版本化脚本、配置模板、原始评测 JSON 与 12 份中文技术文档保存在本仓库中：

| 文档 | 内容范围 |
|---|---|
| [`docs/README.md`](./docs/README.md) | 文档索引与常用运维命令 |
| [`docs/ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | 五层架构、协议路由与 `~/AI/` 目录映射 |
| [`docs/HARDWARE-AUDIT.md`](./docs/HARDWARE-AUDIT.md) | Apple M5 Pro、Metal 4 上限、内存与 Swap 基线审计 |
| [`docs/MODEL.md`](./docs/MODEL.md) | 模型版本、精确字节数、SHA-256 清单与许可证条款 |
| [`docs/INSTALL.md`](./docs/INSTALL.md) | 幂等安装、断点续传下载、升级、回滚与卸载 |
| [`docs/CONFIGURATION.md`](./docs/CONFIGURATION.md) | `server.env`、Splash 启动参数、LaunchAgent 与 `local-ai` 说明 |
| [`docs/PERFORMANCE.md`](./docs/PERFORMANCE.md) | PLE 流式内存账本、DFlash2 实测、参数对照与 128K 压测 |
| [`docs/BENCHMARK.md`](./docs/BENCHMARK.md) | 3 次中位数基准表、13 域智能评测与三端 Agent 实测记录 |
| [`docs/AGENT-INTEGRATION.md`](./docs/AGENT-INTEGRATION.md) | DSH、Claude Code、Codex、ChatGPT Desktop 与 Codingns4DSH 说明 |
| [`docs/SECURITY.md`](./docs/SECURITY.md) | 回环隔离、人工确认机制、缓存权限与供应链审计 |
| [`docs/TROUBLESHOOTING.md`](./docs/TROUBLESHOOTING.md) | 端口冲突、下载续传、内存压力、代理拦截与服务排障 |
| [`docs/CHANGELOG.md`](./docs/CHANGELOG.md) | 版本变更与交付记录 |

<details>
<summary><strong>仓库目录结构</strong></summary>

```text
.
├── README.md                         # 英文文档首页（默认）
├── README.zh-CN.md                   # 中文文档首页（简体中文）
├── AGENTS.md / CLAUDE.md             # AI 原生自动部署契约
├── LICENSE                           # 仓库脚本与模板 Apache 2.0 协议
├── GOAL.md                           # 原始目标规格文档
├── assets/                           # HeroUI 3.2.8 渲染的中英文 Retina 浅色与深色视觉图
├── configs/                          # 可移植 server.env、LaunchAgent 模板、DSH 与 Codex 隔离配置
├── scripts/                          # install.sh、uninstall.sh、local-ai CLI、下载器与验证套件
├── benchmarks/                       # 7 份 M5 Pro 实测原始 JSON 数据
└── docs/                             # 全套 12 份中文工程文档
```

</details>
