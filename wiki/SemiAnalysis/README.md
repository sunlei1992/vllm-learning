# 第一次用 SemiAnalysis AgentX 测 950DT

第一次练习只做三件事。让 DeepSeek V4.1 Flash 回一句话，用并发 1 跑 5 分钟，再从结果里找出首字延迟和输出速度。**拿到成功请求、能读懂报告，就可以停下来。**

- 还没有空闲机器？先读[第 5 步](#step5)，有历史结果就能练习，全程不用发请求。
- 已有专用推理服务？从第 1 步开始。本文假定服务已经启动，支持 OpenAI 兼容的流式聊天、免鉴权和 1M 上下文。服务没启动时，先请部署同学提供可用入口。
- 要对照 [InferenceX 的 H200 曲线](https://inferencex.semianalysis.com/infx/inference/deepseek-v41-flash)？第一次短测成功后再读[正式测试](#formal)。

**先分清两台机器的角色。** 950DT 上的推理服务负责生成回答。运行 AgentX 的 Linux 客户端负责按真实多轮会话轨迹发请求、计时和保存结果。两者可以在同一台机器上。客户端只需安装 AgentX，无需下载整个 InferenceX 或加载模型权重。

## 1. 拿到三个值，打开客户端终端

请部署同学确认机器空闲、允许发请求，并给你下表三项。共享服务上即使并发 1 也可能占用大量缓存。

| 要问什么 | 本文示例，执行前换成自己的值 |
|---|---|
| 从客户端访问哪个路由地址？ | `http://127.0.0.1:18400`，不带 `/v1`。只有同一网络环境下才可用本机地址 |
| 接口接受哪个模型名？ | `deepseek-v4.1-flash`，大小写要一致 |
| 客户端能读到的分词器目录在哪里？ | `/models/DeepSeek-V4.1-Flash-1214`，内含与服务匹配的 tokenizer.json 和配置文件 |

把本目录中的 [run-one.sh](run-one.sh) 和 [read-result.py](read-result.py) 放在同一目录。若客户端已有本仓库，从仓库根目录执行 `cd wiki/SemiAnalysis`。否则在**本地电脑的仓库根目录**执行下面两行，把 `my-client` 换成实际 SSH 别名。

```bash
scp -r wiki/SemiAnalysis my-client:~/
ssh my-client
```

通过 scp 复制的同学登录后执行 `cd ~/SemiAnalysis`。**后面的命令都在客户端同一个 Bash 终端里逐段执行。** 如果需要断开 SSH，建议先在该目录用 `tmux new -s agentx` 开会话，按 Ctrl+B 再按 D 离开，重连后用 `tmux attach -t agentx` 返回。

```bash
pwd
ls run-one.sh read-result.py
df -h .
export URL='http://127.0.0.1:18400'
export MODEL='deepseek-v4.1-flash'
export TOKENIZER='/models/DeepSeek-V4.1-Flash-1214'
ls -lh "$TOKENIZER/tokenizer.json"
```

最后一行应显示文件大小。找不到文件就先核对挂载目录。容器里的路径可能在宿主机上不存在。新开终端需重新设置这三个变量并激活环境。

## 2. 准备 AgentX，已有环境和新环境二选一

**已有环境**优先复用。请维护者给出激活命令和数据集缓存位置。示例里的路径需要替换。

```bash
source /path/to/axenv/bin/activate
export HF_HOME=/path/to/hfcache
```

**新环境**使用 Python 3.11 至 3.13，以下以 3.11 为例。创建独立环境，避免影响推理服务。

```bash
python3.11 --version
python3.11 -m venv .venv-agentx
source .venv-agentx/bin/activate
python -m pip install 'agentx-harness==1.0.15'
```

**两条路径都要检查。**

```bash
command -v agentx
python -c 'from importlib.metadata import version; print(version("agentx-harness"))'
agentx profile --help
```

能看到可执行文件路径、版本和帮助信息再继续。当前教程使用 1.0.15。首次运行会准备公开数据集，需能访问数据源或已有完整缓存。离线机器请复用已验证的环境和缓存。不要在空目录上强开离线模式。

## 3. 发一条聊天请求

**从这一步起会占用服务。** 先核对地址，确认测试窗口已经开始。以下命令只发一个请求，开启流式输出，最多生成 64 个 token。token 是模型处理文本的单位，一个汉字可能对应一个或多个 token。

```bash
echo "$URL $MODEL"
curl -sS -N -i --max-time 120 "${URL%/}/v1/chat/completions" \
  -H 'Content-Type: application/json' \
  -d "$(python -c 'import json,os; print(json.dumps(dict(model=os.environ["MODEL"], messages=[dict(role="user",content="请回复你好")], stream=True, max_tokens=64)))')"
```

检查是否返回 HTTP 200、连续的 `data:` 数据和最后的 `[DONE]`。开启推理时可能先看到思考内容。只有 200 但流中出现 error 也要停下。部分路由不提供 `/v1/models`，可以直接用上面这条聊天请求检查。

## 4. 跑一次 5 分钟短测

确认分词器目录来源可信。脚本启用 `--tokenizer-trust-remote-code`，允许加载该目录中的自定义代码。

```bash
bash run-one.sh smoke
```

脚本会打印本次目录，如 `results/smoke-c1-Ab12Cd34`。每次新建目录，保留上次数据。**300 秒只包括正式采样**，下载、每通道预热 10 个请求、等待在途请求结束都会额外耗时。若要中止，在当前终端按一次 Ctrl+C，等待退出，标记本轮为中断。

正常时能看到数据准备、warmup（预热）、profiling（正式计时）、完成和导出。最后会打印一行 `python read-result.py ...`，直接复制执行。若没有打印，先检查 run.log 的最后几行。

<a id="step5"></a>
## 5. 读结果，判断是否跑通

已有结果可跳过安装 AgentX，只需 Python 3 和 [read-result.py](read-result.py)。把下面的路径换成实际目录。旧测试的两个文件可能直接在 c16 等目录内。

```bash
ls "$PWD/results"
DIR="$PWD/results/smoke-c1-Ab12Cd34"
tail -n 25 "$DIR/run.log"
grep 'Phase profiling .*complete' "$DIR/run.log" | tail -1
python3 read-result.py "$DIR/artifacts"
```

| 文件 | 用途 |
|---|---|
| run.log | 查看 completed、errors、cancelled 和是否超时 |
| artifacts/profile_export_aiperf.json | 查看版本、开始时间、输入配置和错误摘要 |
| artifacts/profile_export.jsonl | 每行一条记录，供读数脚本重新计算 |

**过关标准**是正式阶段完成数大于 0、错误和取消均为 0、整机输出大于 0，且无超时或中断。日志与文件都要检查，有些取消请求不会写入逐请求文件。短测成功只说明流程可用。若预热完成但 300 秒内未完成有效请求，先检查服务日志和长度限制。

举例，假设 100 秒内成功请求合计输入 90,000、输出 10,000 个 token，P90 TTFT 为 2 秒、P90 ITL 为 20 毫秒。

| 指标 | 读法 |
|---|---|
| P90 TTFT | 约 90% 的有效请求在 2 秒内收到第一个 token，越低越好 |
| P90 ITL | 对每条请求的平均输出 token 间隔取第 90 百分位，越低越好 |
| 交互速度 | 1000 ÷ 20 = 50 tok/s，反映流式输出体验 |
| 整机输出吞吐 | 10,000 ÷ 100 = 100 tok/s，只统计生成部分 |
| 每设备总吞吐 | (90,000 + 10,000) ÷ 100 ÷ 8 = 125 tok/s/设备，假设共用 8 个设备 |

脚本过滤预热、错误、取消及超长跳过记录，以成功请求最早开始到最晚结束为时间窗。缺失 ITL 的请求不参与该分位数。历史输入即使命中缓存也计入总吞吐，比较时应同时看输出速度和首字延迟。

<a id="formal"></a>
## 6. 正式测试，每次只跑一个并发点

AgentX 使用全量多轮轨迹 `semianalysis_cc_traces_weka_062126`，随机种子 42，最大上下文 1,048,576。并发是同时回放的通道数，子任务和等待会使实际在途请求数变化。输入长度随会话增长，1M 是上限。

1. 记录服务版本、权重精度、设备数、路由策略、缓存与投机参数。确认没有其他流量。
2. 按[上游独立测试指南](https://github.com/SemiAnalysisAI/InferenceX/blob/77dc220a123e0d7b45b85caf0212b3f8335283c7/inferencex-e2e/docs/agentx-standalone.md)，请部署同学在**每个并发点前重新启动专用服务**，包括短测后的第一个点。等待就绪，避免额外请求污染缓存。脚本不会重启服务。
3. 先执行下面的一条命令。正式采样 3600 秒，另留预热和收尾时间。

```bash
bash run-one.sh formal 1
```

4. 按第 5 步检查结果，保存目录。确认正常后重复第 2、3 步，把末尾的 1 依次换为 2、4、8、16、32、64、128。不要对同一个持续运行的服务直接循环加压。遇到错误、内存不足或大量超时，先停止增加并发。
5. 记录每个点。若使用 PD 分离，Prefill 处理输入、Decode 生成输出，设备数按两端合计。混部时同一设备只计一次。

| 服务版本和配置 | 设备数 | 并发 | 成功/错误/取消 | P90 TTFT 秒 | P90 ITL 毫秒 | 整机输出 tok/s | 每设备总 tok/s | 结果目录 |
|---|---:|---:|---|---:|---:|---:|---:|---|
| | | | | | | | | |

[H200 测试配方](https://github.com/SemiAnalysisAI/InferenceX/blob/cdd63b045eb25f28a7842b6fb1493955cb551dad/inferencex-e2e/benchmarks/single_node/srt-slurm-recipes/dsv41flash/vllm/h200-fp4-mtp/agentic.yaml) 分 TP4 和 TP8 两组。选定一组再按相同并发比较。该历史版本的客户端指南使用 1.0.14，严格复现时应在独立环境对齐版本。服务端精度、推测解码接受方式、缓存与路由差异都要注明。本地汇总用于排查与横向参考，未覆盖官方发布校验。

## 遇到问题先查这里

| 现象 | 下一步 |
|---|---|
| agentx 找不到 | 在当前终端重新激活第 2 步的环境，检查 command -v agentx |
| Connection refused | 核对服务是否就绪、端口和客户端所在容器。127.0.0.1 只指向当前网络环境 |
| HTTP 401、403 | 此服务需要鉴权，请向维护者确认测试入口和认证方式，避免把密钥写进脚本或日志 |
| HTTP 404、模型不存在 | 检查 URL 是否多写了 /v1、MODEL 是否与服务登记名一致 |
| 下载超时或找不到数据集 | 检查 HF_HOME、网络和缓存权限，确认没有误开离线模式 |
| context length exceeded | 确认路由和后端均支持 1M。若改用短数据集，单独标注，不能混入全量曲线 |
| 502、流中断、取消或卡住 | 保存时间、并发和 run.log，核对路由及后端日志，先别增加并发 |
| 结果文件不存在 | 检查脚本打印的目录和剩余空间，确认进程已完成导出，区分结果根目录与 artifacts 子目录 |
