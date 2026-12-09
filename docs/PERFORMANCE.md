# 性能优化与调参分析

本文档基于本机 Apple M5 Pro（16 核 Metal 4 GPU、48 GB 统一内存、`recommendedMaxWorkingSetSize = 37.44 GiB`）的实测对照数据，解释最终生产参数的选型依据与内存治理机制。

## 1. 统一内存账本与 PLE/Engram 按需流式加载

`DealignAI Qwen4-35B-A3B-Q4_K_M.gguf` 磁盘体积为 `34.877 GiB`，其中约 `11.5 GiB` 为 PLE（Engram）n-gram 查表权重。若全部常驻 RAM，叠加视觉投影、DFlash2 草稿与长上下文 KV Cache，将逼近 `37.44 GiB` Metal 工作集上限。

通过 Splash 1.7.8 默认启用的 `--ple-memory auto`，实际 Metal 内存账本如下（来自实测 `/status` 的 `memory_plan` 与 `memory_actual`）：

| 内存项 | 实测占用 | 备注 |
|---|---:|---|
| 主模型常驻权重（`target_weights_bytes`） | `20.59 GiB` | MoE 路由专家 + 稠密层常驻 Metal |
| PLE 流式行缓存（`streamed_table_bytes`） | `0.25 GiB` | 其余 `~11.5 GiB` Engram 表按需自 NVMe SSD 读取 |
| BF16 视觉投影（`vision_weights_bytes`） | `0.84 GiB` | `901,939,200` 字节 |
| DFlash2 草稿权重（`draft_weights_bytes`） | `0.38 GiB` | `406,208,512` 字节 |
| Prefill / Decode / Pipeline / 调度缓冲 | `~1.34 GiB` | 单并发（`--max-concurrent-requests 1`） |
| **常驻 Metal 总分配（含视觉 + 草稿）** | **`23.40 GiB`** | 距 `37.44 GiB` 上限仍有约 **`14.0 GiB` 动态余量** |

## 2. 投机解码实证：DFlash2 在 DealignAI 权重上的表现

本项目的核心验证问题之一是：经 DealignAI 非限制化权重修改后的主模型，搭配原版 `RadixArk/Qwen4-35B-A3B-Dflash2` 草稿模型时，是否因 logits 分布偏移导致接受率崩溃或产生错误输出。

本机实测结论（累计 `259,250` 输入 Token、`8,435` 输出 Token）：

- **输出正确性**：API 全协议 11/11 通过、13 域智能评测 **13/13（100%）** 通过、3 个 Agent 端到端修 Bug 全部通过，**`metal_failures = 0`，`capacity_failures = 0`**。
- **实测草稿接受率**：在 32K 参数对照中达 **`35.6%–39.4%`**，在含复杂推理/工具调用/代码的长跑累计中达 **`33.71%`**（`6,104 / 18,108` 草稿 Token 被接受），折合每 21–24 ms 验证周期产出约 **`3.3–3.8` 个有效 Token**。
- **额外内存代价**：仅 **`+387.4 MiB`**，却将代码生成速度推升至 **`187.8–200.6 tok/s`**、中文生成推升至 **`103.5–110.9 tok/s`**。
- **MTP / 普通解码评估结论**：Splash 1.7.8 采用原生编译期融合的 DFlash2 投机架构（不支持关闭草稿或切换 GGUF MTP 路径）；鉴于本机实测 DFlash2 在 DealignAI 权重上已获得稳定且显著的正向加速与零错误率，无需退回 `llama.cpp` 运行 MTP 或普通解码（`llama.cpp` 方案保留为回退备选）。

## 3. 参数对照实验：`activations` 与 `verify-rows`

在统一条件（`32K` 上下文 + BF16 视觉 + DFlash2 + `kv-format=int8`，每项 3 次取中位数）下实测对比：

| 配置组合 | 启动时间 | 中文生成中位数 | 代码生成中位数 | 引擎综合 Decode | DFlash2 接受率 | Metal 分配 |
|---|---:|---:|---:|---:|---:|---:|
| `activations=bf16`, `verify-rows=auto` | `20.19 s` *(首次视觉编译)* | `103.10 tok/s` | `199.11 tok/s` | `138.18 tok/s` | `37.55%` | `23.404 GiB` |
| **`activations=auto`, `verify-rows=auto`** | **`6.09 s`** | **`107.53 tok/s`** | **`200.58 tok/s`** | **`143.79 tok/s`** | **`39.42%`** | **`23.404 GiB`** |
| `activations=auto`, `verify-rows=all` | `5.41 s` | `110.89 tok/s` | `197.47 tok/s` | `145.66 tok/s` | `35.58%` | `23.404 GiB` |

关键技术发现：

1. Splash 启动日志明确显示：对于 M5 Pro（GPU Family 10）上的 `Qwen4-35B-A3B Q4_K_M` GGUF，`--activations auto` 仍保持全链路 BF16 激活计算以保证精度；同时 `auto` 保持与引擎未来优化的向前兼容。
2. `verify-rows=auto` 在代码负载上达到最高的 **`200.58 tok/s`** 与 **`39.42%`** 接受率，并可根据上下文长度动态调整每轮验证行数，适合日常长上下文 Agent 工作流；仅在需要严格可复现贪婪输出时改用 `verify-rows=all`。

## 4. 上下文窗口阶梯压测（16K → 128K）

在 `max-context=128K`、`kv-format=int8` 配置下，向服务端发送真实大海捞针长提示词：

| 目标档位 | 实测输入 Token | TTFT | Prefill 吞吐 | Decode 吞吐 | 针提取命中 | 系统空闲内存 | Swap 使用量（增量） |
|---|---:|---:|---:|---:|:---:|---:|---:|
| ~16K | `18,720` | `8.20 s` | `2,283.3 tok/s` | `113.59 tok/s` | 命中 | `23%` | `1055.81 MB` (`+0 MB`) |
| ~32K | `37,389` | `16.92 s` | `2,210.1 tok/s` | `87.43 tok/s` | 命中 | `23%` | `1055.81 MB` (`+0 MB`) |
| ~60K | `70,065` | `29.10 s` | `2,087.7 tok/s` | `87.21 tok/s` | 命中 | `22%` | `1055.81 MB` (`+0 MB`) |
| **~128K** | **`128,405`** | **`54.25 s`** | **`2,023.2 tok/s`** | **`117.33 tok/s`** | **命中** | **`21%`** | **`1039.81 MB` (`-16 MB`)** |

**生产选型结论**：受益于 Qwen4 混合稀疏注意力（仅 10 层全注意力，2 KV 头）+ INT8 KV 量化（每 Token 约 `20 KiB`），即使打满 **`128,405` Token**，Prefill 仍保持 `2,023 tok/s`、Decode 保持 `117 tok/s`、且**零新增 Swap**。因此直接将生产 `MAX_CONTEXT` 设为 **`131072`（128K）**，无需保守限制在 32K。

## 5. 持久化 Prefix Cache 与空闲释放实测

- **Prefix Cache 加速**：针对 `4,195` Token 共享系统前缀，冷启动 TTFT 为 `1,737.7 ms`（`cached=0`），热缓存连续 3 次均命中 `4,160 / 4,195` Token（**命中率 `99.17%`**），中位 TTFT 降至 **`58.4 ms`**，**提速 `29.8×`**。这正是多轮 Agent（DSH、Claude Code、Codex）能够流畅交互的关键。
- **空闲释放与无感恢复**：
  - 触发释放（`POST /v1/memory/release` 或 15 分钟无请求）：耗时 **`0.036 s`**，系统空闲内存比例立即由 `21%` 跃升至 **`70%`**（归还约 23 GiB 统一内存给 macOS）。
  - 再次收到请求自动恢复：从卸载态恢复至产出首字仅耗时 **`3.03 s`**，Swap 零新增，且 LaunchAgent 进程 PID 保持不变（零误重启）。
