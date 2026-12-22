#!/usr/bin/env bash
set -euo pipefail
: "${URL:?请先设置 URL}"
: "${MODEL:?请先设置 MODEL}"
: "${TOKENIZER:?请先设置 TOKENIZER}"
[[ -r "$TOKENIZER/tokenizer.json" ]] || { echo "找不到 $TOKENIZER/tokenizer.json"; exit 1; }
command -v agentx >/dev/null || { echo "请先激活 AgentX 环境"; exit 1; }
case "${1:-}" in
  smoke) c=1; duration=300 ;;
  formal)
    c=${2:-}
    case "$c" in
      1|2|4|8|16|32|64|128) ;;
      *) echo "请指定并发数 1、2、4、8、16、32、64 或 128"; exit 2 ;;
    esac
    duration=3600 ;;
  *) echo "用法：bash run-one.sh smoke 或 bash run-one.sh formal 16"; exit 2 ;;
esac
mkdir -p results
out=$(mktemp -d "$PWD/results/$1-c$c-XXXXXXXX")
echo "本次结果目录 $out"
python -c 'from importlib.metadata import version; print(version("agentx-harness"))' > "$out/version.txt"
agentx profile --url "${URL%/}" --endpoint /v1/chat/completions \
  --model "$MODEL" --tokenizer "$TOKENIZER" --tokenizer-trust-remote-code \
  --public-dataset semianalysis_cc_traces_weka_062126 \
  --random-seed 42 --max-context-length 1048576 \
  --warmup-requests-per-lane 10 --concurrency "$c" \
  --benchmark-duration "$duration" --output-artifact-dir "$out/artifacts" \
  2>&1 | tee "$out/run.log"
test -s "$out/artifacts/profile_export_aiperf.json"
test -s "$out/artifacts/profile_export.jsonl"
echo "请检查完成数和错误数，然后执行以下命令"
printf 'python read-result.py %q\n' "$out/artifacts"
