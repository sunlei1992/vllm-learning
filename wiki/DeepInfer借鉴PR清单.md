# DeepInfer 借鉴 PR 清单（vLLM / vllm-ascend）

> 记录 vLLM 主仓与 vllm-ascend 中**明确引用 DeepInfer（作为灵感/依据/算子来源）**的 PR 与 issue。
> 检索基准：2026-12-10，GitHub search API（`DeepInfer repo:...`），未认证限额内全量浏览。
> 数据可信度：⭐⭐⭐ = vLLM/ascend 官方已合并 + 数据来自 PR 实测；⭐⭐ = PR 作者自报实测数据；⭐ = 纯描述性引用，无数据。
> 本文所有"实测数据"均为 **PR 作者自报**，未经第三方复现；本机（Mac/CPU）无法验证任何 GPU/NPU 数据。

---

## 0. TL;DR

- 截至 2026-12-10，两个仓库**明确提及 DeepInfer** 的条目共 **~25 条**：vLLM 主仓 13 条（3 条已合并）、vllm-ascend 12 条（1 条已合并），其余为开放 PR / draft / issue / RFC。
- 借鉴方式分四类：
  1. **算子级移植/重写**（最普遍）：把 DeepInfer 的 TileLang / CUDA kernel 思路搬到 vLLM 或 NPU 上 —— outlier 检测、EPLB 更新、confidence head 融合、SWA index 展开、Engram gate、C1/C2 candidate blocks、sort-free top-p。
  2. **系统级机制移植**：`clip_prefix` 重放（#65524，已合并）、采样统计融合进词表扫描（#71124/#71126）、pinned buffer 复用、KV migrate pause mode。
  3. **部署经验引用**：直接引用 DeepInfer 官方《inference deployment Q&A》作为设计依据（DSpark draft 长度按硬件吞吐曲线调度、shutdown 优雅退出转发），而非抄代码。
  4. **算子库生态对接**：FlashMLA / DeepGEMM(-Ascend) / MegaMoE 生态 PR，DeepInfer 作为"已验证的算子源 commit"出现。
- **没有发现任何"代码直接拷贝"的指责或 revert**：引用方普遍声明 "reimplemented, no code copied" 或 "adapted from DeepInfer, called through vLLM Ascend wrapper"（后者为 #24482，明确说明复用方式）。
- 对 mxllm 的直接参考价值集中在 **vllm-ascend 板块**：#24599（已合并）定义了昇腾 950 上 DeepSeek-V4.1-Flash 的算子栈选型，#24482/#25399/#25211 提供了 TileLang 算子从 DeepInfer 移植到 CANN 的三个完整案例。
- **模型视角对照**：若服务的是 **GLM-5.3**——本地 config 实证其为 **MLA + DSA + sigmoid-MoE + MTP 的 DeepSeek 族架构**（`GlmMoeDsaForCausalLM`），DeepInfer 生态算子线（FlashMLA / DeepSelect / 投机采样 / far-chunk 重放）对 GLM 同样对口，仅 Engram / DSpark 等少数组件不适用，见第 6 节。

---

## 1. 背景与检索方法

### 1.1 DeepInfer 是什么

- **DeepInfer**（[deepseek-ai/DeepInfer](https://github.com/deepseek-ai/DeepInfer)）：DeepSeek 开源的推理框架，为其大规模生产服务（DeepSeek V4.1 Flash 背后）的框架。Apache-2.0。
- 定位：**高性能 kernel + 深度优化的推理引擎**；支持分布式推理、投机解码、SWA bounded replay、结构化输出；**同时运行在 NVIDIA 与华为昇腾平台**。
- 双平台：NVIDIA SM100（Blackwell）+ 华为昇腾 950（CANN 9.2 / torch-npu 2.13.0rc1）。
- 配套开源算子生态：FlashMLA、DeepGEMM（含 DeepGEMM-Ascend）、DeepEP（含 DeepEP-Ascend）、TileKernels、DeepSelect、MegaAttention、MegaMoE、Mega-mHC、Mega-Gate。
- 关键官方文档：[inference deployment Q&A](https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md)（下文多份 PR 引用它作为设计依据）。
- 基于 vLLM fork，模型仅支持 DeepSeek-V4.1-Flash；官方声明"未来 DeepSeek 模型的推理代码与性能优化将持续在 DeepInfer 开源"。

### 1.2 检索方法

- GitHub search API：`q=DeepInfer repo:vllm-project/vllm`（28 条原始结果，去重后 13 条有效）、`q=DeepInfer repo:vllm-project/vllm-ascend`（25 条原始结果，去重后 12 条有效）。
- 不带 `type:pr` 过滤，因此同时覆盖 PR / issue / RFC。
- 检索日期 2026-12-10；PR 状态（open/merged/draft）以当日 API 返回为准，**后续状态可能变化**，看板以 GitHub 为准。
- 未纳入：仅提到 "DeepSeek 模型" 而非 "DeepInfer 框架" 的常规 DeepSeek-V3/R1 支持类 PR（数量庞大且与本主题无关）；DeepGEMM / FlashMLA 自身的仓库活动。

### 1.3 阅读说明

- **引用源码路径**均指 DeepInfer 仓库内路径（PR 原文引用的 commit hash 一并列出）。
- `⭐` 等级见文首定义；带 `[自报]` 的性能数据都是 PR 作者在自己环境测的，机型已标注。

---

## 2. vLLM 主仓（vllm-project/vllm）

### 2.1 已合并（3 条）

#### #65524 — Replay one row for far prefill chunks ⭐⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | **MERGED**（2026-11-09），作者 Juntian777 |
| 链接 | https://github.com/vllm-project/vllm/pull/65524 |
| 借鉴点 | DeepInfer `csrc/engine/input_metadata/prepare_tensor_input_v4.cpp#L203-L231` 中的 **`clip_prefix`**：对超长 prefill chunk 重放一行以修正 far-chunk 的窗口语义 |
| 实现方式 | **重新实现，未拷贝代码**（PR 原文声明 reimplemented, no code copied）。K 值取 `max_cudagraph_capture_size + 2 * window`，而非 DeepInfer 的固定 140 |
| 实测 `[自报]` | GB300：−4.1% ~ −14.4%；GB200 DEP4：−2.1% ~ −16.1% |
| 备注 | 本清单中**唯一已合并且纯借鉴 DeepInfer 单个函数语义**的 vLLM 主仓 PR；说明 DeepInfer 的 prefill 截断窗口细节已被上游当成参考实现 |

#### #64061 — DeepGEMM Mega MoE on SM90 with MXFP4 experts ⭐⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | **MERGED**（2026-11-12），作者 simon-veitner-redhat |
| 链接 | https://github.com/vllm-project/vllm/pull/64061 |
| 借鉴点 | DeepInfer 生态（DeepGEMM v2 / MegaMoE）向 SM90 移植；关联 vllm-project/DeepGEMM#44 |
| 实测 `[自报]` | decode +17% ~ +26% |
| 备注 | 属于"算子库生态对接"类：DeepInfer 把 MegaMoE 跑通在 SM100，社区顺势把同套算子推回 SM90 老卡 |

#### #64289 — SM90 MXFP4 MegaMoE via FlashInfer MoE-EP ⭐⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | **MERGED**（2026-11-20），作者 qianlihuang |
| 链接 | https://github.com/vllm-project/vllm/pull/64289 |
| 借鉴点 | 同上，MegaMoE 生态；走 FlashInfer MoE-EP 路径 |
| 实测 `[自报]` | decode +8% ~ +18%、prefill +3.5% |
| 备注 | 与 #64061 互为补充（不同 EP 后端）；target 是 DeepSeek-V4.1-Flash MegaMoE 生态 |

### 2.2 开放 PR（6 条）

#### #71755 — Zero-D2H UVA NaN/Inf/Outlier detection（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-04，作者 qianlihuang |
| 链接 | https://github.com/vllm-project/vllm/pull/71755 |
| 借鉴点 | 明确 "inspired by DeepInfer's `detect_outlier_and_abort_tl`"（TileLang kernel） |
| 实现要点 | 环境变量 `VLLM_DETECT_LOGIT_OUTLIER_MAX_ABS`；新增 `vllm/v1/worker/gpu/metrics/outlier.py`，含 Triton kernel `_detect_outlier_2d_kernel`；`OutlierDetector` 用 HBM atomic lock + **32-byte UVA sticky record**，做到零 D2H 拷贝的越界检测与 abort |
| 实测 `[自报]` | H200 上 20 个测试通过 |

#### #71754 — EPLB single-CTA kernel（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-04（同日同作者），作者 qianlihuang |
| 链接 | https://github.com/vllm-project/vllm/pull/71754 |
| 借鉴点 | "inspired by DeepInfer's `update_eplb_step_tl`" |
| 实现要点 | `vllm/distributed/eplb/eplb_state.py` 中新增单 CTA kernel `_update_eplb_load_window_kernel`，把 EPLB 负载窗口更新收敛到单个 CTA，消除多 kernel launch 开销 |

#### #71752 — DSpark confidence head fusion（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-04（同日同作者），作者 qianlihuang |
| 链接 | https://github.com/vllm-project/vllm/pull/71752 |
| 借鉴点 | "inspired by DeepInfer's `confidence_head_fused_tl`" |
| 实现要点 | `vllm/model_executor/models/qwen3_dspark.py` 中新增 `_fused_confidence_head_kernel`，融合 DSpark（draft model）confidence head 计算 |
| 备注 | 与 #71754、#71755 构成 qianlihuang 的"DeepInfer 算子移植三连发"，全部 draft |

#### #71124 — Fuse sampled-token ranks into logprob normalization ⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open，作者 HaoyangPing0324；**Closes #71122** |
| 链接 | https://github.com/vllm-project/vllm/pull/71124 |
| 借鉴点 | 明确引用 DeepInfer commit `700814822b63fd04b73146b7deb346380cd90351`（fused sampling / statistics path） |
| 实现要点 | 把 sampled-token rank 的计算融进既有的 logprob 归一化词表扫描，避免二次扫词表 |
| 实测 `[自报]` | H20 + Qwen3.5-0.8B：TPOT −1.84%（logprobs=0）/ −2.47%（logprobs=5） |

#### #65588 — Dynamic SD table measure instead of write by hand（needs-rebase）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / needs-rebase，作者 asm582 |
| 链接 | https://github.com/vllm-project/vllm/pull/65588 |
| 借鉴点 | **引用 DeepInfer deployment Q&A 原文**："DeepSeek does the same in production… drafts 5 tokens per step with DSpark and schedules verification from a profiled hardware throughput curve"（投机 draft 长度按实测硬件吞吐曲线动态调度，而不是手写静态表） |
| 实现要点 | 新增 `vllm bench sweep tune` 子命令 + `VLLM_DSD_CONTROLLER` 控制器，动态测量并生成 spec-decode 的 SD 表 |

#### #63702 — KV Connector pause mode "migrate"（needs-rebase）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / needs-rebase，作者 qianlihuang |
| 链接 | https://github.com/vllm-project/vllm/pull/63702 |
| 借鉴点 | **引用 DeepInfer deployment Q&A 的 shutdown 路径**："decode engine (CE) enters a grace period (1 min) after receiving a shutdown notice…forwarded in one shot to other CEs"（PD 分离下 CE 优雅退出时把请求一次性转发给其他 CE） |
| 实现要点 | 给 KV Connector 增加 pause mode `migrate`，基于 NIXL pull mode 实现 KV 迁移 |
| 实测 `[自报]` | GLM-5.3-Flash-NVFP4 / DeepSeek-V4.1-Flash，16/16 migrate 成功 |

### 2.3 相关 issue / RFC（4 条，无代码）

| # | 类型 | 标题 | 与 DeepInfer 的关系 |
|---|---|---|---|
| #71126 | issue | Reuse pinned MRV2 sampling output buffers | 明确 "informed by DeepInfer commit `700814822b63`"（fixed host sampling-output buffers，固定 host 侧采样输出 buffer 复用）；`[自报]` H20 Qwen3.5-0.8B median TPOT −2.93%。#71124 的前置论证 |
| #71122 | issue | （logprob 融合的讨论帖） | "follows DeepInfer's practice of computing sampling statistics during an existing vocabulary scan"（利用既有词表扫描顺带算采样统计） |
| #65782 | RFC | SM90 DeepGEMM MegaMoE for DeepSeek V4 | 关联 DeepGEMM#360，DeepInfer 生态延伸讨论，尚未转 PR |
| — | — | （其余 9 条原始检索结果） | 仅正文顺带提到 "DeepSeek" 或 DeepInfer 算子库名词，无实质借鉴，未列入 |

---

## 3. vllm-ascend（vllm-project/vllm-ascend）

> vllm-ascend 与 DeepInfer 的关系最紧密：DeepInfer 本身支持昇腾 950（CANN 9.2），其 TileLang 算子（`tilelang_ops/asc/`）就是为 NPU 写的，移植摩擦最小。

### 3.1 已合并（1 条）

#### #24599 — DeepSeek V4.1 FlashMLA on Ascend 950 ⭐⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | **MERGED**（2026-12-09），作者 GDzhu01 |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/24599 |
| 借鉴点 | PR 明确列出**验证过的算子源**：FlashMLA `bfba1fd`、**DeepInfer KV helpers `d585e65`**、DeepGEMM-Ascend `fd5d22d` |
| 实现要点 | 新 attention backend `FLASHMLA_MEGA_ATTN_DSV41`（`--attention-backend FLASHMLA_MEGA_ATTN_DSV41`）；DeepSeek-V4.1-Flash 的 528-byte packed SWA pages + 288-byte C1/C2 pages |
| 备注 | **vllm-ascend 上 DeepInfer 借鉴的里程碑**：后续 #25405/#25404/#25399/#25211 全部建立在它之上 |

### 3.2 开放 PR（9 条）

#### #24482 — C1/C2 MQA decode indices ⭐⭐⭐（实现方式最明确）

| 字段 | 内容 |
|---|---|
| 状态 | open，2026-12-03，作者 dragondream-chen |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/24482 |
| 借鉴点 | 原文："The kernels were **adapted from DeepInfer** and are called through the vLLM Ascend wrapper"；引用 `deepinfer/model_executor/layers/tilelang_ops/asc/candidate_blocks.py`（commit `a679bb8`） |
| 实现要点 | DeepSeek indexer 的 C1/C2 MQA decode 候选块算子；开关 `--sparse-indexer-topk-backend deep_select`（对应 DeepSelect 生态） |
| 实测 `[自报]` | 8P+8D 吞吐 +6.2%；GPQA 双侧 91.92%（精度对齐） |

#### #25399 — Fuse paged SWA index expansion for DeepSeek vision prefill（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-09，作者 YujianGuo |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25399 |
| 借鉴点 | 明确引用 `deepinfer/model_executor/layers/tilelang_ops/asc/swa_index.py`（commit `68f0edbe`）：SWA 间隔展开融合 |
| 实测 `[自报]` | 4×2048 案例：median 12.031→2.280 ms；显存峰值 529.40→36.48 MiB |

#### #25211 — Fused rotated Engram gate on A2（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-08，作者 YujianGuo |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25211 |
| 借鉴点 | 引用 `deepinfer/model_executor/models/v4_modules/engram.py#L142-L166`（commit `68f0edbe`）的 **Engram 融合模式**；复用 #21442 的 Ascend 实现 |
| 实测 `[自报]` | ACLGraph latency −64.8% ~ −80.3%；132 tokens 259.02→78.86 µs |

#### #25007 — Fuse MRv2 target logits processing on Ascend ⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open，2026-12-07，作者 2052580 |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25007 |
| 借鉴点 | TileLang fused target-logits：温度缩放 + **sort-free top-p 单 kernel**（对应 DeepInfer 投机解码 target 采样路径） |
| 实现要点 | 开关 `rejection_sampler_config.enable_fused_target_sampling` |
| 实测 `[自报]` | 16×A5：`target_sampler` 5.29→0.53 ms（**−89.95%**） |

#### #25407 — Validate sort-free Top-P against CANN（draft）⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-09，作者 linfeng-yuan；跟踪 #25007 的验证型 PR |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25407 |
| 内容 | 把 #25007 的 sort-free TileLang nucleus transform 与 CANN 原生实现做逐行对拍 |
| 实测 `[自报]` | 950DT 9592：96/512/1024 rows 分别 1.453→0.311 ms、5.667→1.086 ms、10.726→2.103 ms |

#### #25405 — FlashMLA Prefill page plans on device（draft）⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-09，作者 linfeng-yuan；跟随已合并 #24599 |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25405 |
| 内容 | 把 FlashMLA prefill 的 page plan 下放到 device 计算 |
| 实测 `[自报]` | 950DT：TTFT P95 7.294→5.601 s |

#### #25404 — DSpark fuse context KV writes（draft）⭐

| 字段 | 内容 |
|---|---|
| 状态 | open / draft，2026-12-09，作者 linfeng-yuan |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/25404 |
| 内容 | DSpark（draft model）context KV 写入融合，基于 #24599 的 native FlashMLA 528-byte packed SWA pages |

#### #24686 — Parallelize A5 RecoverSSM Verify ⭐⭐

| 字段 | 内容 |
|---|---|
| 状态 | open，作者 MAyang38 |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/24686 |
| 内容 | Kimi K3/K3.1 的 RecoverSSM Verify 并行化（MTP 类路径的同类融合思路，与 DeepInfer 投机解码算子风格一致，PR 内引用 DeepInfer 实现） |
| 实测 `[自报]` | operator 46.903→21.566 µs（−54.02%） |

#### #24450 — DeepGEMM W8A8 MegaMoE via kernel_config.moe_backend ⭐

| 字段 | 内容 |
|---|---|
| 状态 | open，2026-12-03，作者 danziheng1024 |
| 链接 | https://github.com/vllm-project/vllm-ascend/pull/24450 |
| 内容 | 通过 `--kernel-config '{"moe_backend":"deep_gemm_mega_moe"}'` 接入 DeepGEMM(-Ascend) MegaMoE（DeepInfer 生态算子库在 NPU 的直接对接） |

### 3.3 相关 issue（2 条）

| # | 标题 | 与 DeepInfer 的关系 | 状态 |
|---|---|---|---|
| #25080 | ATB_OPSRUNNER_KERNEL_CACHE_GLOABL_COUNT=5 太小 | 用 ViT 多模态跑 DeepInfer `68f0edbe` 测试时发现 ATB kernel cache 命中不足，暴露 NPU 侧 kernel cache 配置问题 | issue |
| #24487 | QLI candidate source bug on 36-core 950DT | 关联 DeepInfer 使用的 DeepGEMM-Ascend `fd5d22d8`：scheduler 只扫 64 个 AIV ranges，而 36 AIC 需要 72 —— **算子库跨核型移植的典型坑**（950 系列 core 数不齐导致 range 计算错） | closed（2026-12-07） |

---

## 4. 借鉴机制分类总表

| 类别 | 机制 | vLLM 主仓 | vllm-ascend |
|---|---|---|---|
| **算子级移植** | outlier 检测（`detect_outlier_and_abort_tl`） | #71755 | — |
| | EPLB 单 CTA 更新（`update_eplb_step_tl`） | #71754 | — |
| | confidence head 融合（`confidence_head_fused_tl`） | #71752 | — |
| | SWA index 展开（`swa_index.py`） | — | #25399 |
| | Engram gate 融合（`engram.py`） | — | #25211 |
| | C1/C2 MQA candidate blocks（`candidate_blocks.py`） | — | #24482 |
| | sort-free top-p / fused target sampling | — | #25007 / #25407 |
| | RecoverSSM verify 并行化 | — | #24686 |
| **系统级机制** | `clip_prefix` far-chunk 重放 | #65524（已合并） | — |
| | 采样统计融进词表扫描（`700814822b63`） | #71124 / #71122 | — |
| | pinned sampling output buffers（`700814822b63`） | #71126 | — |
| | KV migrate / shutdown 优雅转发 | #63702 | — |
| **部署经验引用**（只引 Q&A 不抄码） | DSpark draft 长度按吞吐曲线调度 | #65588 | — |
| **算子库生态对接** | DeepGEMM MegaMoE（MXFP4 / W8A8） | #64061 / #64289 / RFC #65782 | #24450 |
| | FlashMLA + DeepInfer KV helpers | — | #24599（已合并）/ #25405 / #25404 |

### 时间线（ merge 视角）

```text
2026-11-09  vLLM #65524 clip_prefix 重放           ← 首个"纯借鉴 DeepInfer"合并
2026-11-12  vLLM #64061 MegaMoE SM90
2026-11-20  vLLM #64289 MegaMoE FlashInfer
2026-12-03  ascend #24482 candidate_blocks / #24450 MegaMoE W8A8
2026-12-07  ascend #25007 fused target sampling
2026-12-09  ascend #24599 FlashMLA on 950 合并      ← NPU 侧里程碑
2026-12-04~09  vLLM #71752/#71754/#71755 三连发（draft）、ascend #25211/#25399/#25404/#25405/#25407
```

趋势判断 `[推断]`：vLLM 主仓的借鉴集中在**采样/统计路径的系统优化**与 **MegaMoE 算子库回灌老卡**；vllm-ascend 的借鉴几乎全部围绕 **DeepSeek-V4.1-Flash 在昇腾 950 的端到端使能**，且 draft → merged 的节奏很快（#24599 从提出到合并约一周），说明两条线都在活跃期。

---

## 5. 对 mxllm / glm_poc_dev_sunlei 的参考价值 `[推断]`

1. **算子移植方法论已跑通**：#24482 / #25399 / #25211 是"DeepInfer TileLang 算子 → vllm-ascend NPU 实现"的三个完整案例，均注明 DeepInfer commit hash + 复用/重写方式。若 mxllm 需要在昇腾上引入 DeepInfer 生态算子（如 GLM 系模型的对应算子），照此格式：引用源 commit → 声明 adapt 方式 → 用边界注释标记（对应 `MXLLM-XXX-001` patch 规范）。
2. **#24599 是选型起点**：昇腾 950 上 DeepSeek-V4.1-Flash 的算子栈（FlashMLA `bfba1fd` + DeepInfer KV helpers `d585e65` + DeepGEMM-Ascend `fd5d22d`）已在上游验证，可直接作为内部环境验证清单的对照基线。
3. **跨核型移植的坑**：#24487（64 AIV vs 72 ranges）说明 DeepInfer/DeepGEMM-Ascend 的 kernel 默认假设 950 满配核数；内部 NPU 若核数不同，算子 range 计算是第一优先检查项 → 应加入 NPU 验证清单。
4. **系统级借鉴可脱离模型**：#65524（clip_prefix 重放）、#71124（采样统计融合）、#63702（shutdown 转发）与具体模型无关，属于引擎层机制，对 mxllm 的调度/统计路径改造有直接参考价值，且不需要 NPU 即可先做 CPU/空跑对照（对应本仓库 vLLM 学习工作区的实验路线）。
5. **验证分工**：以上所有性能数据均需在内部 NPU 环境复测；可把 #24599（DSV41 FlashMLA）、#25007（fused target sampling）列为待复测项，命令与开关已在各 PR 中给出。

---

## 6. GLM-5.3 使用者视角的收益对照

> 前文排序以"PR 自身收益"为准，隐含模型是 DeepSeek-V4.1-Flash。本节换 **GLM-5.3** 视角重排。
> **关键事实 `[已核验]`**：本地 config（`models/zai-org_GLM-5.3/config.json`）显示 GLM-5.3 架构为 `GlmMoeDsaForCausalLM`——**MLA + DSA 稀疏注意力 + sigmoid 路由 MoE + MTP**，与 DeepSeek-V3.2/V4.1 家族高度同构（**不是** GQA 系）。初版本节曾按"GQA 不适用"推断 vllm-ascend 算子线收益归零，已被 config 证伪并修正。

### 6.1 架构同源性证据（config 实证）

| 组件 | GLM-5.3 config 字段 → 值 | 与 DeepSeek 族的关系 |
|---|---|---|
| 注意力 | `kv_lora_rank: 512`、`q_lora_rank: 2048`、`qk_nope_head_dim: 192`、`qk_rope_head_dim: 64`、`v_head_dim: 256` | **MLA 同构**（字段名与 DeepSeek-V3 一致） |
| 稀疏注意力 | `index_topk: 2048`、`index_topk_freq: 4`、`index_skip_topk_offset: 3`、`indexer_rope_interleave: true`；层类型前 3 层 `full`、后续全 `sparse` | **DSA 同构**（DeepSeek-V3.2 indexer 机制，index_topk 同为 2048） |
| MoE | `n_routed_experts: 256`、`n_shared_experts: 1`、`num_experts_per_tok: 8`、`scoring_func: sigmoid`、`moe_intermediate_size: 2048`、`routed_scaling_factor: 2.5` | DeepSeek 风格路由 |
| 投机解码 | `num_nextn_predict_layers: 1` + `index_share_for_mtp_iteration: true` | **有 MTP**，indexer 与 MTP 迭代共享，DSA+MTP 组合与 DSV41 一致 |
| 词表 | `vocab_size: 154880` | 大词表，采样/词表扫描路径开销显著 |
| 规模 | `num_hidden_layers: 78`、`hidden_size: 6144` | 与 GLM-5.2 同规模级 |

### 6.2 重排榜单（修正版）

**A 档：架构同源，直接相关**

| 排名 | PR | 为什么对 GLM-5.3 适用 | 证据 / 待核验 |
|---|---|---|---|
| 1 | ascend #24482（C1/C2 MQA candidate blocks + `deep_select`） | GLM-5.3 的 `index_topk: 2048` 正是 DSA indexer 路径，PR 的 `--sparse-indexer-topk-backend deep_select` 机制直接对口 | 机制同源；GLM indexer 细节（`indexer_rope_interleave` 等）需适配 |
| 2 | vLLM #65524（far-chunk 重放，已合并） | 针对 DSA `index_topk` far-chunk 的窗口语义修正；GLM-5.3 同有 index_topk 机制 | 已合并；GLM 侧行为需空跑核验 |
| 3 | vLLM #65588（MTP 动态 SD 表） | GLM-5.3 有 `num_nextn_predict_layers: 1`，配 MTP 投机解码后直接可用 | 开放 PR |
| 4 | ascend #25007（fused target sampling） | MTP 验证路径的 target logits 融合，−89.95% `[自报]`；GLM-5.3 配 MTP 后走同路径 | 开放 PR |
| 5 | ascend #24599（FlashMLA on 950，已合并） | GLM-5.3 用 MLA，FlashMLA kernel 族直接对口 | 已合并；GLM 的 `qk_nope 192 / v_head 256` 与 DeepSeek（128/256）维度不同，kernel 是否覆盖需核验 |
| 6 | vLLM #71124 / #71126（采样统计融合 + pinned buffers） | `vocab_size: 154880` 大词表，词表扫描/采样路径开销占比大 | 模型无关；自报 TPOT −1.84~−2.93% 为小模型数据，GLM 上幅度需实测 |

**B 档：条件 / 部分适用**

| PR | 条件 |
|---|---|
| vLLM #71754（EPLB 单 CTA） | MoE 通用；GLM-5.3 EP 部署下适用（draft 无数据） |
| ascend #25399（SWA index 展开） | 需先核验 GLM-5.3 的 sparse 层是否含 SWA 窗口组件（config 未见 window 字段） |
| vLLM #64061 / #64289 / ascend #24450（MegaMoE） | MoE 结构相似（256 experts / sigmoid / top-8），但 kernel 绑 DeepSeek expert 形状，`moe_intermediate_size: 2048` 是否被覆盖需核验 |
| vLLM #63702（KV migrate） | 引擎层通用，PD 分离场景可用，与模型无关 |
| vLLM #71755（outlier 检测） | logits 检测模型无关，可选稳定性功能 |

**C 档：不适用**

- ascend #25211（Engram gate）：Engram 是 DSV41 `v4_modules` 特有组件，GLM 无对应结构
- vLLM #71752（DSpark confidence head）：写在 `qwen3_dspark.py`，Qwen/DSpark 专用（GLM MTP 若有类似小 draft head 可借鉴思路）
- ascend #24686：Kimi K3 RecoverSSM 专用
- issue #25080 / #24487：DSV41 测试暴露的 NPU 环境问题——但若 GLM-5.3 走 DSV41 同款算子栈，这两类坑（ATB cache、跨核型 range 计算）同样要查

### 6.3 结论

1. **"DeepInfer 对 GLM-5.3 启发不大"不成立**：GLM-5.3 是 MLA+DSA+sigmoid-MoE+MTP 的 DeepSeek 族架构，DeepInfer 生态（FlashMLA / DeepSelect / MegaMoE / 投机采样路径）恰恰是对口参考实现。
2. vllm-ascend 的 DSV41 使能线（#24599 / #24482 / #25007）**同时就是 GLM-5.3 在昇腾上的机会线**：GLM 形状适配核验（MLA 维度 192/256、indexer 细节、MoE expert 形状 2048）是 mxllm 的候选工作项。
3. 注意力/词表两大通用路径（#65524、#71124/#71126）与模型解耦，可直接跟进。
4. 核验清单 `[待办]`：① GLM-5.3 sparse 层有无 SWA 窗口（决定 #25399 适用性）；② FlashMLA/DeepGEMM kernel 对 192/256 MLA 维度与 2048 moe_intermediate 的覆盖（决定 #24599 / MegaMoE 线适用性）。

---

## 附录：检索式与原始链接

```text
GitHub search API（2026-12-10）：
  https://api.github.com/search/issues?q=DeepInfer+repo:vllm-project/vllm&sort=created&order=desc&per_page=30
  https://api.github.com/search/issues?q=DeepInfer+repo:vllm-project/vllm-ascend&sort=created&order=desc&per_page=30
```

- vLLM 主仓页面检索等价：https://github.com/search?q=DeepInfer+repo%3Avllm-project%2Fvllm&type=issues
- vllm-ascend 页面检索等价：https://github.com/search?q=DeepInfer+repo%3Avllm-project%2Fvllm-ascend&type=issues
- DeepInfer 仓库：https://github.com/deepseek-ai/DeepInfer
- DeepInfer deployment Q&A（多份 PR 的引用来源）：https://github.com/deepseek-ai/DeepInfer/blob/main/doc/inference_deployment_qa.md

> 局限性：GitHub search API 只能搜到**正文/标题明确包含 "DeepInfer" 字样**的条目。存在两类漏报：① PR 借鉴了 DeepInfer 思路但未署名出处（无法检索）；② 通过引用 FlashMLA/DeepGEMM 仓库间接借鉴而未提 DeepInfer 的 PR。因此本清单是**下界**。
