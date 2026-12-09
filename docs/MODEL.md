# 模型选型、文件清单与校验信息

本文档记录本地部署所使用的主模型、多模态视觉模块、投机解码草稿模型的来源仓库、Git revision、精确字节数、SHA-256 校验值、架构兼容性验证结论及许可证条款。

## 1. 主模型：DealignAI Qwen4-35B-A3B-UNCENSORED-GGUF

- **官方仓库**：`https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`
- **基础模型**：`Qwen/Qwen4-35B-A3B`（MoE + Engram 混合架构，总参数约 `56.8B` 含 Engram 表，每 Token 激活 `3B` 参数，原生支持最高 `1,048,576` 上下文、视觉/视频输入、工具调用与思考开关）
- **锁定 Git Revision**：`0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a`（最后更新 `2026-12-06T00:50:35.000Z`）
- **选用量化**：`Q4_K_M`（权重修改后重新进行 ImMatrix 量化校准）
- **ModelScope 核实结果**：已核查 `modelscope.cn`，不存在可靠的 DealignAI 官方对应仓库，按规范使用 Hugging Face 官方源，不擅自替换为 Unsloth 版本。
- **官方采样建议**：思考/推理模式下遵循 Qwen4 官方默认采样参数 `temperature=1.0`、`top_p=0.95`、`top_k=20`，避免在思考模式下强制贪婪解码 `temperature=0.0`。

### 1.1 本机 GGUF 头部实测架构规格（`qwen4exp`）

| 架构项 | 精确值（直接读取自落盘 GGUF v3） |
|---|---|
| 架构类型与张量数 | `qwen4exp`（`882` 个张量），`quantize.imatrix` `652` 条目 / `512` 分块 |
| 层数 / 隐层宽度 / 词表 | `40` 层 / `embedding_length = 2,048` / `vocab_size = 248,320` |
| 混合注意力比例（3:1） | `30` 层循环 SSM/GDN（`conv=4`, `state=128`, `groups=16`, `time_step_rank=32`, `inner=4,096`）+ `10` 层稀疏全注意力 GQA（间隔 `4`, `16Q / 2KV`, `head_dim=256`） |
| 稀疏注意力索引器 | `4` 头（`key_length=128`），`top_k = 2,048`，全注意力层 `4×` 压缩 |
| 位置编码 | 原生 `1,048,576` 上下文，`RoPE freq_base = 10,000,000`，`rotary_dim = 64`，3D MRoPE `[11, 11, 10, 0]` |
| 超连接残差流 | `hyper_connection.count = 4`，`low_rank = 256` |
| 细粒度 MoE | `256` 路由专家（每 Token 激活 `8` 个，`FFN=512`）+ 共享专家（`FFN=512`） |
| PLE / Engram 记忆表 | 位于 Layer `1`：`3-gram` × `8` 头/n-gram（`16` 张哈希表，`dim=128`，`conv=4`，约 `14.6 GiB` 由 Splash 按需自 SSD 流式读取） |

## 2. 多模态视觉模块

- **来源仓库**：同主模型仓库 `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF`（Revision `0f8c3565aecedec3d233f20a5bd5ffb1f7b4fa1a`）
- **权重文件**：`mmproj-Qwen4-35B-A3B-BF16.gguf`（无损 BF16 视觉投影器，`334` 张量，严格匹配主模型）
- **视觉编码器规格**：`27` 层 ViT（`embedding_length=1,152`，`16` 头，`FFN=4,304`，`GELU`，`patch_size=16`，基准 `image_size=768`）+ `qwen3vl_merger`（`2×2` 空间合并投影至 `2,048` 维）
- **用途**：支持静态图像、软件 UI 截图、图表与技术架构图输入理解。

## 3. 投机解码模块：RadixArk DFlash2

- **官方仓库**：`https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2`
- **锁定 Git Revision**：`162f0a55c9d0649a91eaf7d4514df15f6c5c95c8`（最后更新 `2026-12-07T14:26:09.000Z`）
- **架构规格**：`DFlash2DraftModel`，5 层因果 GQA，参数量 `395,158,784`（81 个 BF16 张量），隐藏维度 `2,048`，验证块宽 `8` Token（1 个锚点 + 7 个候选），读取目标模型 `[19, 23, 27, 31, 35]` 层的隐藏状态。
- **与 DealignAI 仓库内 `dflash2/` 的关系**：核对 `dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/dflash2/README.md` 确认，DealignAI 仓库内的 `dflash2/*.gguf` 是为 `llama.cpp` 转换的同源 RadixArk DFlash2 权重；而 Splash 1.7.8 原生直接加载 Safetensors 格式的 `RadixArk/Qwen4-35B-A3B-Dflash2` 目录。
- **分布偏移验证原则**：由于主模型权重经过 DealignAI 非限制化编辑，不得假设其接受率与原版 Qwen4 完全一致，必须在本机实测验证输出正确性、接受率、速度收益与内存增量（详见 [PERFORMANCE.md](PERFORMANCE.md) 与 [BENCHMARK.md](BENCHMARK.md)）。

## 4. 精确文件清单与 SHA-256 校验值

以下全部文件均已锁定精确字节数与 Hugging Face LFS SHA-256 摘要，并仅下载所需文件（不拉取整仓或其他量化版本）：

| 组件 | 本地路径 | 字节数（大小） | 官方 SHA-256（LFS OID） |
|---|---|---|---|
| 主模型 `Q4_K_M` | `~/AI/models/qwen4/dealignai-q4-k-m/Qwen4-35B-A3B-Q4_K_M.gguf` | `37,449,203,072` B (`34.877 GiB`) | `a7254fdeb94baa5f4f89c28f4c818b27c8042d0fde027da1795ff01ed7f2b42a` |
| 视觉 `mmproj` | `~/AI/models/qwen4/vision/mmproj-Qwen4-35B-A3B-BF16.gguf` | `902,822,208` B (`0.841 GiB`) | `3b6819118ca85176938c9ef68422de0018379ba24db240fc05e6c36989742cbe` |
| DFlash2 权重 | `~/AI/models/qwen4/draft/RadixArk-Qwen4-35B-A3B-Dflash2/model.safetensors` | `790,326,352` B (`0.736 GiB`) | `50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d` |
| DFlash2 配置 | `~/AI/models/qwen4/draft/RadixArk-Qwen4-35B-A3B-Dflash2/config.json` | `2,072` B | Git blob `b2daeb1fd1a7ba4cd3949be7a999338747fe97ee` |
| 许可与说明 | `~/AI/models/qwen4/dealignai-q4-k-m/{LICENSE,LICENSE.upstream,README.md}` | 53,280 B | 随主模型留存以履行署名与许可义务 |

## 5. 引擎架构预检结论

使用 Splash 1.7.8 原生引擎对远程 GGUF 头部执行 `inspect_target` / `engine/splash model-check` 验证，实测结果如下：

- **识别家族**：`Qwen4-35B-A3B`（`experts=true`, `recurrent_state=true`, `ple_table=true`, `sparse_kv=true`, `max_context_tokens=1048576`）
- **视觉投影识别**：`vision=True`，原生支持 `BF16` 投影器（`mmproj-Qwen4-35B-A3B-BF16.gguf`）
- **工具调用格式**：原生内置 Qwen4 工具标签语法（`<tool_call>` / `<function=...>` / `<parameter=...>`）与 `<think>`/`</think>` 思考开关解析
- **默认草稿映射**：`RadixArk/Qwen4-35B-A3B-Dflash2`

结论：Splash 1.7.8 与 `DealignAI Qwen4-35B-A3B-Q4_K_M` 架构完全兼容，无需降级替换主模型。

## 6. 许可证与合规边界

| 模块 | 许可证 | 允许范围 | 明确限制 |
|---|---|---|---|
| DealignAI Qwen4-35B-A3B GGUF | **DealignAI Community Model License v0.3** + 上游 **Apache 2.0** | 个人使用、科研评测、企业内部开发与专业工作、产出物商业交付、按第 5 条要求保留声明的再分发 | **禁止对外提供托管推理服务（Hosted Model Service）**（无论免费或付费，包括对外 API、公网聊天机器人或客户侧推理入口），如需对外托管须另行与 `eric@dealign.ai` 签署书面协议 |
| RadixArk DFlash2 | **Apache License 2.0** | 个人、研究及商业使用 | 遵循 Apache 2.0 版权与声明要求 |
| Splash 1.7.8 | **Apache License 2.0**（GGUF 内核含 MIT 组件） | 个人、内部与商业本地部署 | 遵循 Apache 2.0 与 `THIRD_PARTY_NOTICES` |

本项目仅在本机回环地址 `127.0.0.1:8000` 运行，严格用于个人本地开发与知识工作，完全符合上述全部许可证条款。
