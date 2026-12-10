#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vllm_smoke_test.py — Batch 2 任务 1：vLLM 14B-AWQ 冒烟测试
测量：TTFT、总时延、输出吞吐（tok/s）、显存占用、JSON 有效率（流式）。
"""
import json
import subprocess
import sys
import time
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs" / "vllm_smoke_test.json"

PROMPT_SYS = "你是航天安全事件抽取助手。只输出 JSON，不要输出任何其他文字。"
PROMPT_USER = """从以下文本抽取空间事件，输出 JSON：{"events":[{"local_id":"e1","class":"事件类","slots":{...},"evidence_quote":"原文"}],"entities":[...],"causal_assertions":[...]}。

文本：2023年8月，国际空间站（ISS）为了规避一块来自 Cosmos 1408 反卫星试验产生的碎片，执行了预定碎片规避机动（PDAM）。该碎片预计在距空间站约 580 米处掠过，碰撞概率评估为 1.2e-4。NASA 与 Roscosmos 联合评估后决定抬升轨道。机动由 Progress 86 飞船发动机完成，持续约 6 分钟。"""


def gpu_mem():
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader,nounits"],
                       capture_output=True, text=True)
    used, free = (int(x) for x in r.stdout.strip().split(","))
    return {"used_mib": used, "free_mib": free}


def main():
    client = OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="EMPTY")
    models = [m.id for m in client.models.list().data]
    print("models:", models)

    results = {"model": models[0], "gpu_before": gpu_mem(), "runs": []}
    for i in range(3):
        t0 = time.perf_counter()
        ttft = None
        chunks = 0
        text_parts = []
        usage = None
        stream = client.chat.completions.create(
            model=models[0],
            messages=[{"role": "system", "content": PROMPT_SYS},
                      {"role": "user", "content": PROMPT_USER}],
            temperature=0.0, max_tokens=800, stream=True,
            stream_options={"include_usage": True},
        )
        for ch in stream:
            chunks += 1
            if ch.choices and ch.choices[0].delta.content:
                if ttft is None:
                    ttft = time.perf_counter() - t0
                text_parts.append(ch.choices[0].delta.content)
            if ch.usage:
                usage = ch.usage
        dt = time.perf_counter() - t0
        text = "".join(text_parts)
        # JSON 有效性
        raw = text.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1].lstrip("json").strip() if "```" in raw[3:] else raw.strip("`").lstrip("json").strip()
        i0, i1 = raw.find("{"), raw.rfind("}")
        json_ok, parsed = False, None
        if i0 >= 0 and i1 > i0:
            try:
                parsed = json.loads(raw[i0:i1 + 1])
                json_ok = True
            except json.JSONDecodeError:
                pass
        comp_tok = usage.completion_tokens if usage else None
        run = {
            "run": i + 1, "ttft_s": round(ttft, 3) if ttft else None,
            "total_s": round(dt, 3),
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "completion_tokens": comp_tok,
            "throughput_tok_s": round(comp_tok / dt, 2) if comp_tok else None,
            "decode_tok_s_after_ttft": round(comp_tok / (dt - ttft), 2) if (comp_tok and ttft) else None,
            "json_valid": json_ok,
            "n_events": len(parsed.get("events", [])) if json_ok and parsed else None,
            "gpu": gpu_mem(),
        }
        results["runs"].append(run)
        print(json.dumps(run, ensure_ascii=False))
        if i == 0:
            results["sample_output_head"] = text[:600]

    results["gpu_after"] = gpu_mem()
    results["json_valid_rate"] = sum(r["json_valid"] for r in results["runs"]) / len(results["runs"])
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"-> {OUT}")


if __name__ == "__main__":
    sys.exit(main())
