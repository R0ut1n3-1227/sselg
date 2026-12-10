#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_ab_extraction.py — Batch 2 任务 4：A/B 对照抽取（NL-Schema vs Compiled-Schema）

A 组：手写自然语言 Schema（散文式类描述，无基数/规则标记）——传统基线。
B 组：编译 Schema 精简渲染（[RULE-CRITICAL]/[REQUIRED]/[MAX 1]/[ENUM] 标记，
      渲染自 outputs/compiler/schema_summary.json 的规则/校验相关槽位）。
两组共享：同一文本集（pilot_30_texts.jsonl）、同一输出契约、temperature=0、seed=42。

输出：outputs/pilot_exp/extractions/{A,B}/<text_id>.json（含 meta：时延/token/JSON 有效性）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
SUMMARY = json.load(open(ROOT / "outputs" / "compiler" / "schema_summary.json"))

EVENT_CLASSES = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                 "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
CAUSAL_CLASSES = ["DirectCausalAssertion", "IndirectCausalAssertion", "PromotingCausalAssertion",
                  "InhibitingCausalAssertion", "MultiCauseAssertion"]
ENTITY_CLASSES = ["Satellite", "Payload", "RocketBody", "RocketDebris", "SpaceDebris", "Orbit"]
# 映射器自动铸造的溯源槽位，不要求 LLM 输出
AUTO_SLOTS = {"detectedFromData", "supportedByData"}
# Prompt 视图保留的 REQUIRED 槽位白名单（P 检查/SHACL 相关）；OWL 存在性但校验无关的
# 样板槽位（hasEventConfidence/hasEventLevel/hasEventDescription/hasDuration 等）不进入
# prompt 视图——compiled_schema.py 文件本身仍完整保留。
PROMPT_REQUIRED_WHITELIST = {
    "hasEventID", "hasOccurrenceTime", "hasStartTime", "hasEndTime",
    "affectsObject", "involvesObject", "occursInOrbit",
    "hasPrimaryObject", "hasSecondaryObject", "hasSpatialRelationship",
    "hasCollisionProbability", "hasPredictedMissDistance",
    "hasCombinedHardBodyRadius", "hasEncounterID",
    "changesOrbit", "hasManeuverType",
}

OUTPUT_CONTRACT = """只输出 JSON：
{"events":[{"local_id":"e1","class":"事件类","slots":{...},"evidence_quote":"原文句"}],
 "entities":[{"local_id":"o1","class":"实体类","slots":{"hasObjectName":"..."}}],
 "causal_assertions":[{"local_id":"c1","class":"因果类","cause":"e1","effect":"e2","slots":{...},"evidence_quote":"原文句"}]}
local_id 用短英文；时间用 ISO 8601；数值槽位输出数字；无因果则空列表。"""

# ---------------- A 组：手写自然语言 Schema ----------------
NL_SCHEMA = """你需要从航天安全文本中抽取以下类型的信息。

事件类型（7 类）：
- OrbitManeuverEvent：轨道机动事件，如规避机动、轨道抬升/下降。涉及执行机动的航天器、机动类型、影响的轨道。
- FragmentationEvent：碎裂事件，如卫星解体、爆炸、反卫星试验产生碎片。涉及解体物体、产生的碎片。
- DetectionEvent：探测事件，如雷达/光学设备发现目标。
- TrackingEvent：跟踪事件，如对目标进行持续观测定轨。
- ApproachEvent：接近事件，两个物体近距离交会。需要说明主目标、伴目标。
- CollisionRiskEvent：碰撞风险事件，交会带来的碰撞风险。涉及主目标、伴目标、碰撞概率、预计最近距离、组合硬体半径、交会编号、发生时间。
- DebrisRiskEvent：碎片风险事件，碎片环境带来的风险。

实体类型：Satellite（卫星）、Payload（有效载荷）、RocketBody（火箭体）、RocketDebris（火箭残骸）、SpaceDebris（空间碎片）、Orbit（轨道）。

因果断言类型：DirectCausalAssertion（直接因果，如机动导致接近）、IndirectCausalAssertion（间接因果）、PromotingCausalAssertion（促进）、InhibitingCausalAssertion（抑制）、MultiCauseAssertion（多因）。因果断言需要说明原因事件、结果事件、机理。

每个事件尽量给出：事件编号、发生时间、开始/结束时间、涉及对象、影响对象、所在轨道、证据原文。实体给出名称。各类型事件的字段用驼峰命名（如 hasOccurrenceTime、hasCollisionProbability、hasPrimaryObject）。"""

# ---------------- B 组：编译 Schema 精简渲染 ----------------
def _fmt_slot(f) -> str:
    typ = "IRI" if f["kind"] == "object" else (f["range"][0] if f["range"] else "?")
    tag = ""
    if f["rule_critical"]:
        tag += "[RC:" + "/".join(sorted(set(f["rule_critical"]), key=lambda x: (x[0], int(x[1:])))) + "]"
    if f["required"]:
        tag += "[REQ]"
    return f"{f['name']}:{typ}{tag}"


def render_compiled_view() -> str:
    lines = ["Schema 由 TC-SSSAO 本体+SHACL 规则编译。[RC:Rx/By]=规则关键输入,缺失则规则不触发;"
             "[REQ]=必需。IRI 槽位填实体 local_id。", "事件类槽位:"]
    for cls in EVENT_CLASSES:
        info = SUMMARY["classes"][cls]
        slots = [f for f in info["fields"]
                 if (f["rule_critical"] or (f["required"] and f["name"] in PROMPT_REQUIRED_WHITELIST))
                 and f["name"] not in AUTO_SLOTS]
        lines.append(f"■ {cls}: " + "; ".join(_fmt_slot(f) for f in slots))
    ca_slots = [f for f in SUMMARY["classes"]["DirectCausalAssertion"]["fields"]
                if f["name"] not in AUTO_SLOTS]
    lines.append("因果断言类(均需 cause/effect 引用事件 local_id): "
                 + ", ".join(CAUSAL_CLASSES)
                 + "。5 类公共槽位: " + "; ".join(_fmt_slot(f) for f in ca_slots))
    lines.append("实体类: " + ", ".join(ENTITY_CLASSES) + "(槽位: hasObjectName,hasObjectID,hasOperatorName)")
    lines.append("硬约束: primary≠secondary; CollisionRiskEvent 必给 hasEncounterID/hasCollisionProbability(0-1)/"
                 "hasPredictedMissDistance(≥0)/hasCombinedHardBodyRadius(>0)")
    return "\n".join(lines)


def build_prompts(group: str, text: str):
    if group == "A":
        sys_prompt = "你是航天安全事件抽取助手。\n\n" + NL_SCHEMA + "\n\n" + OUTPUT_CONTRACT
    else:
        sys_prompt = "你是航天安全事件抽取助手。严格遵守以下编译 Schema 的槽位约束。\n\n" + render_compiled_view() + "\n\n" + OUTPUT_CONTRACT
    return sys_prompt, f"请从以下文本抽取：\n\n{text}"


def extract_json(text: str):
    raw = text.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        if len(parts) >= 2:
            raw = parts[1]
            if raw.startswith("json"):
                raw = raw[4:]
    i0, i1 = raw.find("{"), raw.rfind("}")
    if i0 < 0 or i1 <= i0:
        return None
    try:
        return json.loads(raw[i0:i1 + 1])
    except json.JSONDecodeError:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--texts", default=str(ROOT / "data" / "processed" / "pilot_30_texts.jsonl"))
    ap.add_argument("--out-root", default=str(ROOT / "outputs" / "pilot_exp" / "extractions"))
    ap.add_argument("--model", default="qwen14b")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--groups", default="A,B")
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--limit", type=int, default=0, help="仅跑前 N 条（调试用）")
    args = ap.parse_args()

    texts = [json.loads(l) for l in open(args.texts)]
    if args.limit:
        texts = texts[:args.limit]
    client = OpenAI(base_url=args.base_url, api_key="EMPTY")

    for group in [g.strip() for g in args.groups.split(",")]:
        out_dir = Path(args.out_root) / group
        out_dir.mkdir(parents=True, exist_ok=True)
        meta_all = []
        for i, rec in enumerate(texts):
            tid = rec["text_id"]
            out_path = out_dir / f"{tid}.json"
            if out_path.exists():
                print(f"[{group}] {tid} 已存在，跳过")
                continue
            sys_prompt, user_prompt = build_prompts(group, rec["text"])
            t0 = time.perf_counter()
            err = None
            try:
                resp = client.chat.completions.create(
                    model=args.model,
                    messages=[{"role": "system", "content": sys_prompt},
                              {"role": "user", "content": user_prompt}],
                    temperature=0.0, seed=args.seed, max_tokens=args.max_tokens,
                )
                content = resp.choices[0].message.content or ""
                finish = resp.choices[0].finish_reason
                usage = resp.usage
            except Exception as e:  # noqa: BLE001
                content, finish, usage, err = "", "error", None, f"{type(e).__name__}: {e}"
            dt = time.perf_counter() - t0
            parsed = extract_json(content)
            payload = {
                "text_id": tid, "group": group,
                "extraction": parsed,
                "meta": {
                    "json_valid": parsed is not None,
                    "finish_reason": finish, "error": err,
                    "latency_s": round(dt, 3),
                    "prompt_tokens": usage.prompt_tokens if usage else None,
                    "completion_tokens": usage.completion_tokens if usage else None,
                },
                "raw_output": content,
            }
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            meta_all.append(payload["meta"])
            n_ev = len(parsed.get("events", [])) if parsed else 0
            print(f"[{group}] {tid} ({i+1}/{len(texts)}): json={'OK' if parsed else 'FAIL'} "
                  f"events={n_ev} tok={payload['meta']['completion_tokens']} {dt:.1f}s {finish}")
        n_ok = sum(1 for m in meta_all if m["json_valid"])
        print(f"[{group}] 完成 {len(meta_all)} 条，JSON 有效 {n_ok}，"
              f"有效率 {n_ok/len(meta_all)*100:.1f}%" if meta_all else f"[{group}] 无新任务")
    return 0


if __name__ == "__main__":
    sys.exit(main())
