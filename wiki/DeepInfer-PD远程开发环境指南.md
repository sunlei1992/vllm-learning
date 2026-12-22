# DeepInfer PD 分离远程开发环境指南

> 适用：`vllm-learning` 的 8 节点 Ascend 950DT 环境  
> 本地工作区：`/Users/sunlei/code/dsh/vllm`  
> 更新：2026-12-22  
> ⚠️ 本文包含内网 IP、SSH 入口和内部服务信息。仓库 `sunlei1992/vllm-learning` 当前为公开仓库，**请勿直接提交本文**；确需入库请先脱敏，或迁移到私有仓库。

本文包含两部分：8 个远端节点清单，以及 PD 分离（Prefill + Decode + Mooncake + vllm-router）的完整拉起方法。节点上的角色和容器会变化，**执行前先以 `docker ps` / `npu-smi info` 为准**。

---

## 0. 本地与登录

- 本地仓库：`/Users/sunlei/code/dsh/vllm`
- Git remote：`git@github.com:sunlei1992/vllm-learning.git`
- 所有节点用户：`root`
- SSH 统一入口：`115.120.49.152`，端口 `60009` ~ `60016`
- 本机已配置密钥登录（`~/.ssh/id_rsa`），8 个 SSH 别名在 `~/.ssh/config` 中；**密码不要写进仓库**。

SSH 配置示意（其余节点按表复制，只改 Host/Port）：

```sshconfig
Host ser-60009
    HostName 115.120.49.152
    User root
    Port 60009
```

检查连通性：

```bash
ssh ser-60009 'hostname; hostname -I | head -c 200; echo'
```

> `hostname -I` 会显示多个 `49.120.*` 地址和 IPv6 地址；**PD 的 P/D 地址统一使用 `192.168.*` 内网 IP**，不要把 `49.120.*` 填进 `P_HOST` / `D_HOST`。

---

## 1. 8 个远端节点信息

所有节点硬件规格一致：**8 × Ascend 950DT（单卡 96GB HBM）**，主机内存约 **1502 GiB**，镜像内 CANN 9.3.0、Python venv 在 `/opt/deepinfer-venv`。

| SSH 别名 | SSH 端口 | 主机名 | 内网 IP | 当前用途（2026-12-22 20:15 快照） |
| :--- | ---: | :--- | :--- | :--- |
| `ser-60009` | 60009 | `hyperinstance-66675-k9vw9-002-00001` | `192.168.6.38` | P + Mooncake + Router（`20261222-154735_pd`） |
| `ser-60010` | 60010 | `hyperinstance-66675-k9vw9-002-00002` | `192.168.6.83` | D（`20261222-154735_pd`） |
| `ser-60011` | 60011 | `hyperinstance-66675-k9vw9-002-00003` | `192.168.1.77` | P + Mooncake（`20261222-200230_pd40`）；另有 bench、旧 router |
| `ser-60012` | 60012 | `hyperinstance-66675-k9vw9-002-00004` | `192.168.13.215` | D（`20261222-200230_pd40`） |
| `ser-60013` | 60013 | `hyperinstance-66675-k9vw9-002-00005` | `192.168.10.183` | mixed 实验（`ds41_mixed_897214e8_v2`） |
| `ser-60014` | 60014 | `hyperinstance-66675-k9vw9-002-00006` | `192.168.14.200` | P + Mooncake + Router（`20261222-165819_trace`，trace 实验） |
| `ser-60015` | 60015 | `hyperinstance-66675-k9vw9-002-00007` | `192.168.14.162` | redrsi P + Mooncake + controller（redrsi 定制镜像） |
| `ser-60016` | 60016 | `hyperinstance-66675-k9vw9-002-00008` | `192.168.8.20` | redrsi D（redrsi 定制镜像） |

**快照说明：**

- 8 个节点在快照时都有服务在运行，没有空节点对；
- 60015 / 60016 是 `redrsi` 体系，使用 redrsi 定制镜像，不是本文的标准 DeepInfer PD 镜像；
- 60009 / 60010 当前是本文之前按 PD 方式拉起的一套；
- 60011 / 60012 当前是更新的一组 `pd40` 部署；
- 如果要在同一对节点重拉，先停止/清理现有 run，或换一对空闲节点。

快速检查节点状态（在本地 Mac 执行）：

```bash
for h in ser-60009 ser-60010 ser-60011 ser-60012 \
         ser-60013 ser-60014 ser-60015 ser-60016; do
  echo "==== $h ===="
  ssh "$h" 'hostname; npu-smi info | grep -c "No running processes found"; docker ps --format "{{.Names}}\t{{.Status}}"'
done
```

`npu-smi info | grep -c "No running processes found"` 为 8 表示 8 张卡都空闲。

### 1.1 标准镜像

当前标准 DeepInfer 镜像：

```text
swr.cn-north-4.myhuaweicloud.com/deepinfer-turbo/deepinfer-turbo:main-20261221200654-897214e8  # 最新，60011/60012/60013 有
swr.cn-north-4.myhuaweicloud.com/deepinfer-turbo/deepinfer-turbo:main-20261221182742-aae6d1f6  # 本次 60009/60010/60014 使用
```

- **P 和 D 必须使用同一个镜像 tag**；router 使用相同镜像即可（镜像里带 `/opt/dtvenv/bin/vllm-router`）。
- 镜像约 32GB；如果目标节点缺少，可以用 `docker save` / `docker load` 同步：

```bash
# 示例：60011 已有，60009 缺失时
ssh ser-60011 "docker save swr.cn-north-4.myhuaweicloud.com/deepinfer-turbo/deepinfer-turbo:main-20261221200654-897214e8" \
  | ssh ser-60009 "docker load"
```

- 60015 / 60016 当前是 redrsi 镜像；如果要用标准 PD，需要先确认/加载上面的标准镜像与模型。

---

## 2. PD 分离部署拓扑

```text
客户端
  │
  ▼
vllm-router  :19800  （部署在 P 节点或第三节点）
  ├─ P 腿：tokenize → P API :8666–8673
  └─ D 腿：携带 kv_transfer_params → D API :8666–8673

P 节点（8 卡）: P 8 个 rank + Mooncake master :50151
D 节点（8 卡）: D 8 个 rank（纯 P2P，不需要 Mooncake master）

P ──Mooncake P2P(KV)──► D
P ──Mooncake Store(metadata/L2)──► Mooncake master :50151
```

几个关键点：

- **这里说的 `vllm-route` 实际是 `vllm-router`**：二进制 `/opt/dtvenv/bin/vllm-router`，启动脚本 `scripts/pd/start_router_pd.sh`，不存在单独的 `vllm-route` 二进制。
- P 和 D 都是 8 卡、8 个 rank，各自监听 `8666–8673`；P/D 的 HTTP 端口是内部 token-wire 接口，标准文本请求走 Router。
- P 开启 L2 KV pool 时，需要 Mooncake master（本文用 `:50151`）；D 只做 P2P，没有 `ENABLE_KV_POOL`，也不连 Mooncake master。
- 默认 `start_p.sh` / `start_d.sh` 关闭文本通道（`ENABLE_TEXT_CHANNEL=0`），由 Router 做 tokenize，再以 token-wire 发给 P/D。
- Router 是 `P` 与 `D` 的统一入口，端口 `19800`；健康检查返回 `All servers healthy` 表示 8 个 P + 8 个 D worker 都健康。
- 默认策略：prefill `kv_aware`，decode `round_robin`；**不要用 `cache_aware`**（共享前缀场景会把请求压到少数副本，导致吞吐腰斩）。

---

## 3. 启动前检查

下面示例使用 **P = ser-60009（192.168.6.38）**、**D = ser-60010（192.168.6.83）**。  
注意：快照时这两个节点正在运行 `20261222-154735_pd`，**不要直接重复拉起**；应换一对空闲节点，或先停掉现有服务。换成别的节点时，替换 `P_IP` / `D_IP`。

在 P 和 D 上分别确认：

```bash
# 1) 8 张 NPU 都空闲
npu-smi info | grep -c "No running processes found"      # 期望 8

# 2) 关键端口空闲
ss -lnt | grep -E ':(50151|8666|8667|8668|8669|8670|8671|8672|8673|29550|19800) ' || echo "ports free"

# 3) 模型完整
test -s /mnt/paas/model/DeepSeek-V4.1-Flash-1017/tokenizer.json && echo "model ok"

# 4) 镜像存在
docker image inspect swr.cn-north-4.myhuaweicloud.com/deepinfer-turbo/deepinfer-turbo:main-20261221182742-aae6d1f6 >/dev/null && echo "image ok"
```

P 节点额外需要 `50151` 和 `19800` 空闲；D 节点需要 `8666–8673` 和 `29550` 空闲。启动前确认没有同名容器：

```bash
docker ps -a --format '{{.Names}}' | grep -E '^turbo_(p|d|mc|r)_' || true
```

---

## 4. 启动 P 节点（Mooncake + P）

在 **P 节点**执行。

### 4.1 变量与公共参数

```bash
RUN=20261222-210000_pd          # 每次部署用新的唯一 ID
IMAGE=swr.cn-north-4.myhuaweicloud.com/deepinfer-turbo/deepinfer-turbo:main-20261221182742-aae6d1f6
MODEL=/mnt/paas/model/DeepSeek-V4.1-Flash-1017
WORK=/mnt/paas/x00500051/deepinfer_turbo
P_IP=192.168.6.38                # 改成实际 P 内网 IP
LOG=$WORK/logs/$RUN/p

mkdir -p "$LOG/mooncake"

# 8 张 NPU + 运行时设备
DEV_ARGS=(
  --device=/dev/davinci0 --device=/dev/davinci1 --device=/dev/davinci2 --device=/dev/davinci3
  --device=/dev/davinci4 --device=/dev/davinci5 --device=/dev/davinci6 --device=/dev/davinci7
  --device=/dev/davinci_manager --device=/dev/hisi_hdc
)

# Ascend/CANN 运行时需要的宿主挂载
MOUNT_ARGS=(
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver:ro
  -v /usr/local/dcmi:/usr/local/dcmi:ro
  -v /usr/local/bin/npu-smi:/usr/local/bin/npu-smi:ro
  -v /usr/local/sbin/npu-smi:/usr/local/sbin/npu-smi:ro
  -v /etc/ascend_install.info:/etc/ascend_install.info:ro
  -v /etc/hccn.conf:/etc/hccn.conf:ro
  -v /usr/bin/hccn_tool:/usr/bin/hccn_tool:ro
  -v /etc/hccl_rootinfo.json:/etc/hccl_rootinfo.json:ro
  -v /etc/hixlep:/etc/hixlep:ro
  -v /etc/cloud/topo/950:/etc/cloud/topo/950:ro
)
```

> 模型路径是 `models` 还是 `model` 以实际挂载为准；本环境是 `/mnt/paas/model/...`（单数 `model`）。`start_p.sh` / `start_d.sh` 默认路径可能写成 `/mnt/paas/models/...`，所以下面的 `MODEL` 必须显式传入。

### 4.2 启动 Mooncake master

P 节点开启 L2 KV pool（`ENABLE_KV_POOL=1`）时需要 Mooncake master。**端口是 50151，不是二进制默认的 50051**。

```bash
docker run -d --network host \
  --name "turbo_mc_$RUN" --label "run=$RUN" \
  --entrypoint /opt/deepinfer-venv/bin/mooncake_master \
  -v "$LOG/mooncake:/tmp/mooncake_master_glog" "$IMAGE" \
  --port 50151 \
  --eviction_high_watermark_ratio 0.8 \
  --eviction_ratio 0.2 \
  --default_kv_lease_ttl 12000 \
  -log_dir=/tmp/mooncake_master_glog \
  -max_log_size=1800 \
  -stderrthreshold=4 \
  -stop_logging_if_full_disk=true

for i in $(seq 1 60); do
  ss -H -lnt | grep -q ':50151 ' && break
  sleep 1
done
ss -H -lnt | grep -q ':50151 ' || { echo "Mooncake 未监听 50151"; exit 1; }
```

### 4.3 启动 P 容器并拉 8 个 P rank

```bash
docker run -d --name "turbo_p_$RUN" --label "run=$RUN" \
  --shm-size=500g --network host --privileged \
  --ulimit memlock=-1 --cap-add SYS_PTRACE \
  "${DEV_ARGS[@]}" "${MOUNT_ARGS[@]}" \
  -v "$LOG:/pdlogs" \
  -v "$MODEL:$MODEL:ro" \
  -v /usr/share/zoneinfo/Asia/Shanghai:/etc/localtime:ro \
  -w /opt/DeepInfer-turbo --entrypoint bash \
  -e MODEL="$MODEL" \
  -e PYTHON=/opt/deepinfer-venv/bin/python \
  -e GPU_MEM=0.85 \
  -e MAX_MODEL_LEN=1048576 \
  -e MAX_BATCHED_TOKENS=16384 \
  -e MAX_SEQS=64 \
  -e BASE_PORT=8666 \
  -e DEEPINFER_APC_TAIL_MIN=32 \
  -e DEEPINFER_KV_P2P_HOST_IP="$P_IP" \
  -e LOG_DIR=/pdlogs \
  -e ENABLE_KV_POOL=1 \
  -e KV_POOL_MASTER_ADDRESS="$P_IP:50151" \
  -e KV_POOL_LOCAL_HOSTNAME="$P_IP" \
  -e KV_POOL_GLOBAL_SEGMENT_SIZE=68719476736 \
  -e LD_PRELOAD=/opt/deepinfer-gcc/lib64/libstdc++.so.6:/usr/local/lib/evp_md2_stub.so \
  "$IMAGE" -c 'exec sleep infinity'

docker exec "turbo_p_$RUN" bash scripts/pd/start_p.sh \
  > "$LOG/p_start.log" 2>&1
```

等待 8 个 P rank 健康（启动约 2.5～3 分钟）：

```bash
for i in $(seq 1 120); do
  ok=0
  for p in $(seq 8666 8673); do
    code=$(curl -s -m 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$p/health" || true)
    [ "$code" = 200 ] && ok=$((ok+1))
  done
  echo "$(date +%H:%M:%S) P health $ok/8"
  [ "$ok" -eq 8 ] && break
  sleep 5
done
```

P 的日志：

```text
$LOG/p_start.log
$LOG/serve-p-8666.log ... $LOG/serve-p-8673.log
$LOG/mooncake/mooncake_master.INFO
```

### 4.4 P 节点可选：请求级 trace

要抓请求级延迟分解，在 P 容器的 `docker run` 参数中追加一个环境变量（或在直接使用 `deepinfer` CLI 时传 `--request-trace-dir`）：

```bash
-e DEEPINFER_TRACE_DIR=/pdlogs/trace
```

需要提前创建 `$LOG/trace`；分析命令（在 P 容器内执行）：

```bash
python -m deepinfer_turbo.trace.analyze /pdlogs/trace
```

用 trace 做 TTFT 对比时，建议每次重启使用独立的 trace 目录，避免容器 PID 复用导致旧 trace 文件名被新进程续写。

---

## 5. 启动 D 节点

在 **D 节点**执行。先把第 4.1 节的变量和 `DEV_ARGS` / `MOUNT_ARGS` 复制过来，然后改成：

```bash
RUN=<同一个 RUN>
D_IP=192.168.6.83                # 改成实际 D 内网 IP
LOG=$WORK/logs/$RUN/d
mkdir -p "$LOG"
```

D 节点**不需要**启动 Mooncake master，也**不需要**设置 `ENABLE_KV_POOL` / `KV_POOL_*`：

```bash
docker run -d --name "turbo_d_$RUN" --label "run=$RUN" \
  --shm-size=500g --network host --privileged \
  --ulimit memlock=-1 --cap-add SYS_PTRACE \
  "${DEV_ARGS[@]}" "${MOUNT_ARGS[@]}" \
  -v "$LOG:/pdlogs" \
  -v "$MODEL:$MODEL:ro" \
  -v /usr/share/zoneinfo/Asia/Shanghai:/etc/localtime:ro \
  -w /opt/DeepInfer-turbo --entrypoint bash \
  -e MODEL="$MODEL" \
  -e PYTHON=/opt/deepinfer-venv/bin/python \
  -e GPU_MEM=0.85 \
  -e MAX_MODEL_LEN=1048576 \
  -e MAX_BATCHED_TOKENS=16384 \
  -e MAX_SEQS=64 \
  -e BASE_PORT=8666 \
  -e DEEPINFER_APC_TAIL_MIN=32 \
  -e DEEPINFER_KV_P2P_HOST_IP="$D_IP" \
  -e LOG_DIR=/pdlogs \
  -e LD_PRELOAD=/opt/deepinfer-gcc/lib64/libstdc++.so.6:/usr/local/lib/evp_md2_stub.so \
  "$IMAGE" -c 'exec sleep infinity'

docker exec "turbo_d_$RUN" bash scripts/pd/start_d.sh \
  > "$LOG/d_start.log" 2>&1
```

等待 D 的 8 个 rank 健康（判断方式同 P；日志名换成 `serve-d-*.log`）：

```bash
for i in $(seq 1 120); do
  ok=0
  for p in $(seq 8666 8673); do
    code=$(curl -s -m 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$p/health" || true)
    [ "$code" = 200 ] && ok=$((ok+1))
  done
  echo "$(date +%H:%M:%S) D health $ok/8"
  [ "$ok" -eq 8 ] && break
  sleep 5
done
```

D 的日志：

```text
$LOG/d_start.log
$LOG/serve-d-8666.log ... $LOG/serve-d-8673.log
```

---

## 6. 启动 vllm-router

Router 可以部署在 P 节点，也可以单独节点。下面在 **P 节点**上以独立容器启动（推荐，便于独立重启）。

先确认 `P_IP` / `D_IP`：

```bash
P_IP=192.168.6.38
D_IP=192.168.6.83
```

```bash
docker run -d --network host \
  --name "turbo_r_$RUN" --label "run=$RUN" \
  --entrypoint bash \
  -v "$MODEL:$MODEL:ro" \
  -v "$LOG:/pdlogs" \
  -e P_HOST="$P_IP" \
  -e D_HOST="$D_IP" \
  -e BASE_PORT=8666 \
  -e PORT=19800 \
  -e P_PER_HOST=8 \
  -e D_PER_HOST=8 \
  -e MAX_MODEL_LEN=1048576 \
  -e MODEL_DIR="$MODEL" \
  -e TOKENIZER="$MODEL/tokenizer.json" \
  -e PREFILL_POLICY=kv_aware \
  -e DECODE_POLICY=round_robin \
  -e LOG=/pdlogs/router.log \
  "$IMAGE" -c 'bash scripts/pd/start_router_pd.sh && exec sleep infinity'
```

等待 Router 健康：

```bash
for i in $(seq 1 90); do
  out=$(curl -s -m 3 http://127.0.0.1:19800/health || true)
  echo "$out"
  printf '%s' "$out" | grep -q 'All servers healthy' && break
  sleep 2
done
```

Router 关键点：

- `P_HOST` / `D_HOST` 必须用 `192.168.*` 内网 IP，不能用 `ser-60009` 这种 SSH 别名；
- `start_router_pd.sh` 脚本内置的默认 P/D IP（`172.18.*`）不适合本环境，必须覆盖；
- 默认 `MODEL_DIR` 是 `/mnt/paas/models/...`（复数），本环境模型是 `/mnt/paas/model/...`（单数），必须同时覆盖 `MODEL_DIR` / `TOKENIZER`；
- Router 二进制是 `/opt/dtvenv/bin/vllm-router`；如果换镜像后不存在，设置 `ROUTER_BIN`（镜像内也有构建树路径）；
- **不要设置 `POLICY=cache_aware`**；使用 `PREFILL_POLICY=kv_aware` + `DECODE_POLICY=round_robin`。

---

## 7. 验证整套服务

### 7.1 端口和健康检查

在 P 节点：

```bash
for p in $(seq 8666 8673); do
  printf '%s=' "$p"
  curl -s -m 2 -o /dev/null -w '%{http_code}\n' "http://127.0.0.1:$p/health"
done
curl -s -m 3 http://127.0.0.1:19800/health; echo
ss -lnt | grep -E ':(50151|8666|8667|8668|8669|8670|8671|8672|8673|19800) '
```

在 D 节点同样检查 `8666–8673`。

P/D 进程检查：

```bash
docker exec "turbo_p_$RUN" sh -c "ps -ef | grep '[e]ntrypoints.cli.main serve' | wc -l"   # 期望 8
docker exec "turbo_d_$RUN" sh -c "ps -ef | grep '[e]ntrypoints.cli.main serve' | wc -l"   # 期望 8
```

P2P connector 就绪（P/D 日志）：

```bash
grep -h 'MooncakeP2PConnector ready' "$LOG"/serve-p-*.log | wc -l   # 期望 8
# D 节点把 serve-p 换成 serve-d
```

> 启动日志里会看到 `role=P starts WITHOUT KV transfer ...` / `role=D ...` 的 WARNING；这是代码里的通用告警，后续如果 `MooncakeP2PConnector ready` 出现且 `/health` 正常，不代表服务失败。判断以 P2P connector ready、8×health 和 Router 的 `All servers healthy` 为准。

### 7.2 端到端请求

在 P 节点：

```bash
curl --noproxy '*' -sS -m 300 \
  http://127.0.0.1:19800/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "deepseek-v4.1-flash",
    "messages": [{"role": "user", "content": "1+1=?"}],
    "max_tokens": 128,
    "temperature": 0
  }'
```

从本地 Mac 访问时，可以建立 SSH 隧道：

```bash
ssh -N -L 19800:127.0.0.1:19800 ser-60009
# 另开终端
curl --noproxy '*' -sS http://127.0.0.1:19800/health
```

---

## 8. 停止、重启与重建

### 8.1 停止本次 run

建议停止顺序：**Router → D → P → Mooncake**。下面按节点分组给出命令，实际执行时按此顺序：

```bash
# P 节点
docker stop -t 60 "turbo_r_$RUN" 2>/dev/null || true
docker stop -t 60 "turbo_p_$RUN" 2>/dev/null || true
docker stop -t 60 "turbo_mc_$RUN" 2>/dev/null || true

# D 节点
docker stop -t 60 "turbo_d_$RUN" 2>/dev/null || true
```

确认端口释放后再重建：

```bash
ss -lnt | grep -E ':(50151|8666|8667|8668|8669|8670|8671|8672|8673|29550|19800) '
```

### 8.2 重启注意事项

- 当前这些容器的 PID 1 是 `sleep infinity`，**`docker restart turbo_p_$RUN` 本身不会重新拉起 P 引擎**；容器起来后还要再执行：

```bash
docker exec "turbo_p_$RUN" bash scripts/pd/start_p.sh \
  > "$LOG/p_start.log" 2>&1
```

- D 同理，`docker restart` 后需要重新 `start_d.sh`；Router restart 会执行它的启动脚本。
- `docker stop`/`docker restart` **保留容器可写层**，包括 `/opt/deepinfer-jit` 中的 JIT 缓存；`docker rm` 后重建会丢失这部分缓存。
- **不要用 `pkill -f deepinfer` 或 `pkill -f engine_core` 做宽匹配**，会误杀同机其它 run；只操作本次 `RUN` 的容器。

---

## 9. 常见故障排查

| 现象 | 排查/修正 |
| :--- | :--- |
| `docker: Error ... port is already allocated` 或 NPU 被占用 | 该节点还跑着其它 run；`docker ps` / `ss -lnt` / `npu-smi info` 确认，换节点或先停旧 run |
| Router 不是 `All servers healthy` | 先看 P/D 的 8 个 `/health`，再看 `$LOG/router.log`；检查 `P_HOST`/`D_HOST`、端口、`P_PER_HOST`/`D_PER_HOST` |
| `vllm-router` 找不到 | 确认镜像内有 `/opt/dtvenv/bin/vllm-router`；否则设置 `ROUTER_BIN` 或换带 router 的镜像 |
| tokenizer / 模型路径报错 | 本环境是 `/mnt/paas/model/DeepSeek-V4.1-Flash-1017`；设置 `MODEL`、`MODEL_DIR`、`TOKENIZER` |
| Mooncake 未监听 50151 | 检查 `--port 50151` 与 `KV_POOL_MASTER_ADDRESS` 一致；master 默认端口是 50051 |
| P/D 使用不同镜像 | 两端必须同一个 tag；缺镜像用 `docker save/load` 同步 |
| 启动慢/卡在初始化 | P 约 3 分钟；D 可能需要更久（JIT/编译）；看 `serve-p-*.log` / `serve-d-*.log` |
| 日志有 `role=P starts WITHOUT KV transfer` | 继续等 `MooncakeP2PConnector ready`；以 health 和 Router 结果为准 |
| 用 curl 访问异常 | 使用 `--noproxy '*'`；检查是否走错到 `49.120.*` 地址；确认端口和隧道 |
| 首个长请求 TTFT 很慢 | 见下一节：服务启动后的首个长 shape 请求有额外的一次性首步开销 |

---

## 10. 性能测量注意事项

1. **不要用带 msprof 的 TTFT 作为服务基线。**  
   `/start_profile` 会采集 CPU+NPU，实测会让同一条 98k 请求的 P 端 TTFT 多出约 1s（本次环境中 profiled 约 4.14s，unprofiled 稳态约 3.14s）。看 TTFT 时用 request trace，msprof 只在需要 kernel 分解时开。

2. **服务启动后首个长请求会额外慢。**  
   本次 98k、cache-miss、`max_tokens=1` 的实测：
   - 每次 P 进程启动后的第一个长请求：约 **4.28s**，其中第一个 `execute_model` step 约 **910ms**；
   - 之后的稳态长请求：约 **3.14～3.29s**；
   - 重启容器后这个首请求开销会复现，不会被“重启服务”消除。做基准/压测前先用一条长请求预热，或把这个首步初始化移到启动阶段。

3. **P 阶段 profiler 解析**：  
   `op_statistic.csv` 中当前大项为 `mega_moe_impl`（约 43% kernel 时间）、`sparse_attn_fwd_kernel`（约 16%）和 FP8 GEMM 组；稳态 prefill 以 kernel compute 为主。

4. **Request trace**：  
   可以用 `DEEPINFER_TRACE_DIR=/pdlogs/trace`（容器环境）或 `--request-trace-dir` 开启；分析 `python -m deepinfer_turbo.trace.analyze /pdlogs/trace`。每次重启建议换独立 trace 目录，避免容器 PID 复用。

5. **已调好的参数**：  
   本环境的 P/D 启动参数中 `MAX_BATCHED_TOKENS=16384`、`GPU_MEM=0.85` 不要随意改；`GPU_MEM=0.90` 有真实环境卡死风险。

---

## 11. 最小启动 Checklist

```text
[ ] 选 P/D 两个节点，确认各 8 张 NPU 空闲
[ ] 确认 8666–8673、29550 空闲；P 额外确认 50151、19800
[ ] 确认 P/D 同一镜像、模型和 tokenizer 完整
[ ] P 节点启动 Mooncake master（:50151）
[ ] P 节点启动 P 容器 + start_p.sh，等 8/8 health
[ ] D 节点启动 D 容器 + start_d.sh，等 8/8 health
[ ] P 节点启动 Router 容器，等 All servers healthy
[ ] 用 /v1/chat/completions 做端到端 smoke
[ ] 需要长上下文性能数据时先做一条长请求预热，再用稳态请求测量
```

---

*本文为本地内部环境指南。由于包含节点 IP 和 SSH 入口，默认不提交到公开 GitHub 仓库。*
