"""只读 AgentX 输出，在本地按请求统计。"""
import json
import sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit("用法：python read-result.py 包含profile_export.jsonl的目录")

folder = Path(sys.argv[1])
summary = folder / "profile_export_aiperf.json"
records = folder / "profile_export.jsonl"
if not (summary.is_file() and records.is_file()):
    sys.exit("请确认测试已结束，并指定同时含 JSON 和 JSONL 的目录")
data = json.loads(summary.read_text())
print("版本", data.get("aiperf_version"), "开始时间", data.get("start_time"))
if data.get("was_cancelled") or data.get("error_summary"):
    print("注意：汇总报告有取消或报错，请检查日志。")

start = end = None
success = errors = skipped = inputs = outputs = 0
ttft, itl = [], []
with records.open() as stream:
    for line in stream:
        r = json.loads(line)
        m = r["metadata"]
        if m["phase_kind"] != "profiling":
            continue
        if m.get("was_cancelled") or m.get("context_overflow_skip"):
            skipped += 1
            continue
        if r.get("error"):
            errors += 1
            continue
        begin, finish = m["request_start_ns"], m["request_end_ns"]
        start = begin if start is None else min(start, begin)
        end = finish if end is None else max(end, finish)
        metrics = r["metrics"]
        inputs += metrics["input_sequence_length"]["value"]
        outputs += metrics["output_sequence_length"]["value"]
        success += 1
        for key, target in [("time_to_first_token", ttft), ("inter_token_latency", itl)]:
            value = metrics.get(key, {}).get("value")
            if value is not None:
                target.append(value)

print(f"正式记录中成功 {success}，错误 {errors}，取消或跳过 {skipped}。另查日志中的取消数。")
if not success or end <= start:
    sys.exit("没有有效的成功请求时间窗，请检查 run.log")
seconds = (end - start) / 1e9
print(f"有效时间 {seconds:.2f} 秒，整机输出 {outputs/seconds:.2f} tok/s，"
      f"整机总吞吐 {(inputs+outputs)/seconds:.2f} tok/s")


def p90(values):
    values.sort()
    pos = (len(values) - 1) * 0.9
    i = int(pos)
    return values[i] + (values[min(i+1, len(values)-1)] - values[i]) * (pos-i)


if ttft:
    print(f"P90 TTFT {p90(ttft)/1000:.3f} 秒")
if itl and p90(itl) > 0:
    print(f"P90 ITL {p90(itl):.3f} 毫秒，交互速度 {1000/p90(itl):.2f} tok/s")
else:
    print("缺少有效 ITL，无法计算交互速度")
