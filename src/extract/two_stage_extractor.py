#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
two_stage_extractor.py — Batch 3 任务 2.1：分视图两阶段抽取（B-v1）

Stage 1（View-1）：事件中心原则——仅抽取参与了已识别 SpaceEvent 的实体/轨道/
    观测系统/响应措施；无事件页面输出空。超长页面按段落分块抽取后合并
    （确定性去重：实体按规范化名称、事件按块前缀重编号）。
Stage 2（View-2）：仅对 Stage 1 抽到 ≥2 个事件的页面执行；输入原文 + 带 ID
    事件列表 + 因果视图；引导显式/隐式因果（含抑制/规避）均实例化并摘录证据句；
    hasCausalEvidence 由映射层自动挂载，不要求 LLM 输出。

输出：outputs/pilot_exp_v1/extractions/<text_id>.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from openai import OpenAI

ROOT = Path(__file__).resolve().parents[2]
VIEW1 = (ROOT / "outputs" / "compiler" / "view1_schema.txt").read_text(encoding="utf-8")
VIEW2 = (ROOT / "outputs" / "compiler" / "view2_schema.txt").read_text(encoding="utf-8")

CONTRACT1 = """只输出 JSON：
{"events":[{"local_id":"e1","class":"事件类","slots":{...},"evidence_quote":"原文句"}],
 "entities":[{"local_id":"o1","class":"实体类","slots":{...}}]}
local_id 用短英文；时间一律 ISO 8601；数值槽位输出数字；IRI 槽位填 local_id。"""

CONTRACT2 = """只输出 JSON：
{"causal_assertions":[{"local_id":"c1","class":"因果类","cause":"e1","effect":"e2",
  "slots":{"hasCausalMechanism":"...","hasCausalConfidence":0.9},"evidence_quote":"原文句"}]}
cause/effect 必须引用给定事件列表的 local_id；无因果则空列表。"""

SYS1 = ("你是航天安全事件抽取助手。严格遵守以下编译 Schema。\n\n" + VIEW1 + "\n\n"
        "事件中心原则：仅抽取参与了已识别 SpaceEvent 的空间目标、轨道、观测系统与响应措施。"
        "本刊物页面通常报道空间事件，请仔细通读全文再判断；仅当页面确实不含任何"
        "空间事件时才输出空列表（此时 entities 也必须为空，禁止抽孤立实体）。"
        "注意：统计图表说明、回顾性/盘点性段落中提及的具体历史事件（有明确主体与时间的"
        "碰撞、解体/碎裂、反卫试验、机动、再入等，如“X 与 Y 于 2009 年相撞”“2007 年反卫试验”）"
        "同样是空间事件，必须抽取，不得因行文是统计口吻而漏抽。"
        "对特定目标/碎片云的持续性跟踪监视（如“initiated a 25-day study to monitor the "
        "debris cloud”“the object has been tracked by the SSN since…”“remained in custody”）"
        "是独立的 TrackingEvent，须与所跟踪对象本身的事件分开抽取，不要并入其证据句。"
        "原文没有信息的 [REQ] 数值槽位宁可省略也不得编造。"
        "数值溯源硬规则：仅当原文明确写出对应数值时才可填写 hasCollisionProbability / "
        "hasPredictedMissDistance / hasCombinedHardBodyRadius——文本说“发生碰撞/相接”"
        "不等于概率 1.0、距离 0；无原文数值出处一律省略这三个槽位。"
        "实体若可知轨道，创建 Orbit 个体并用 hasOrbit 指向它（Orbit 只需 local_id，"
        "hasOrbitType 可填 LEO/SSO/GEO/MEO/HEO，未知则省略该槽位）。\n\n" + CONTRACT1)

SYS2 = ("你是航天安全因果分析助手。严格遵守以下编译 Schema。\n\n" + VIEW2 + "\n\n"
        "5 类因果判别标准（每条断言必须能归入其一，并摘录原文证据句）：\n"
        "- DirectCausalAssertion：A 在物理机制上直接引发 B（例：卫星解体→产生碎片云；"
        "两星碰撞→产生大量碎片）。微例：“the collision created a debris cloud”→Direct(碰撞→碎片云)。\n"
        "- IndirectCausalAssertion：A 经中间环节间接引发 B（例：上级火箭未钝化→残留燃料爆炸→碎裂；"
        "A 导致中间状态 M，M 再导致 B）。\n"
        "- PromotingCausalAssertion：A 加剧/提高 B 的风险或规模，但非唯一成因"
        "（例：碎片云扩散提高后续交会风险；高太阳活动加剧轨道衰减）。\n"
        "- InhibitingCausalAssertion：A 抑制/缓解/消除了 B（例：规避机动降低了碰撞风险；"
        "钝化处置消除了爆炸隐患）。\n"
        "- MultiCauseAssertion：≥2 个已识别事件共同导致同一结果（cause 填主要者，"
        "hasCausalMechanism 中说明其余共因）。\n"
        "正向微例（真实因果必须敢于输出，勿过度保守）：\n"
        "① Direct——原文“the collision created a debris cloud of hundreds of fragments”"
        "→Direct（碰撞→碎片云/碎片风险，物理直接致因）；\n"
        "② Promoting——原文“the growing debris population increases the risk of future "
        "conjunctions”→Promoting（碎片密度上升→加剧后续交会风险）。\n"
        "方向判别：先探测到碰撞风险、随后触发规避机动 → Direct/Promoting"
        "（CollisionRiskEvent→OrbitManeuverEvent）；提前执行规避机动、消除/降低后续交会"
        "碰撞风险 → Inhibiting（OrbitManeuverEvent→CollisionRiskEvent，且机动时间须"
        "≤交会时间）。\n"
        "证据句硬要求：evidence_quote 必须摘自**包含因果机制表述的原句**（含 created/"
        "caused/produced/increased/mitigated 等机制词的句子），不得只摘仅提及事件本身"
        "而不含机制表述的句子——无机制词的证据无法支撑因果断言，将被确定性删除。\n\n"
        "非因果排斥规则（违反即为幻觉断言，严禁输出）：同一报道中按时间顺序并列列举的"
        "不同空间目标的独立事件（如季度碎裂盘点中多颗卫星的先后解体）、以及不同事件间"
        "的轨道参数/规模对比说明，仅存在时序或对比关系，不构成因果！只有当事件 A 在"
        "物理机制、轨道演化或运行决策上真实引发、加剧或抑制了事件 B，且原文有明确依据"
        "（evidence_quote 必须摘自原文并体现该因果链）时，才输出 CausalAssertion。"
        "拿不准就不输出——空列表远好于虚假因果。\n"
        "反例（严禁输出因果）：原文“The first breakup was associated with spacecraft X on "
        "26 June. The second breakup was associated with spacecraft Y on 19 July.”——两起"
        "不同目标的独立解体事件并列盘点，仅时序关系，无因果 → causal_assertions 输出 []。\n\n" + CONTRACT2)

MAX_INPUT_TOK = 4050  # 4096 留安全边
OUT_TOK = 1500


def est_tokens(text: str) -> int:
    """英散文 ~3.6 字符/token；密集排版页（多数字/缩写）实测可达 ~2.9，保守取 2.6。"""
    return int(len(text) / 2.6) + 1


_SYS_TOK_CACHE: dict[str, int] = {}


def prompt_tokens(text: str, base_url: str = "http://127.0.0.1:8000/v1") -> int:
    """精确测量 prompt token 数（中文密集，字符估算会严重低估）；服务不可达时按 1.6 字符/token 保守估。"""
    if text in _SYS_TOK_CACHE:
        return _SYS_TOK_CACHE[text]
    try:
        import urllib.request
        req = urllib.request.Request(
            base_url + "/tokenize",
            data=json.dumps({"model": "qwen14b", "prompt": text}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:
            n = len(json.load(r)["tokens"])
    except Exception:
        n = int(len(text) / 1.6) + 1
    _SYS_TOK_CACHE[text] = n
    return n


def split_chunks(text: str, budget_tokens: int) -> list[str]:
    """按段落（空行）边界分块；段落超预算时按句子硬切。budget 为文本 token 预算。"""
    if est_tokens(text) <= budget_tokens:
        return [text]
    paras = re.split(r"\n\s*\n|\r\n\r\n", text)
    chunks, cur = [], ""
    for p in paras:
        if est_tokens(cur + "\n\n" + p) <= budget_tokens:
            cur = (cur + "\n\n" + p) if cur else p
        else:
            if cur:
                chunks.append(cur)
            # 单段超预算：按句子切
            while est_tokens(p) > budget_tokens:
                cut = int(budget_tokens * 3.2)
                seg = p[:cut]
                m = seg.rfind(". ")
                if m > budget_tokens * 1.5:
                    seg = seg[:m + 1]
                chunks.append(seg)
                p = p[len(seg):]
            cur = p
    if cur:
        chunks.append(cur)
    return chunks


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


def call_llm(client, model, sys_prompt, user_prompt, seed, max_tokens=OUT_TOK):
    t0 = time.perf_counter()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": sys_prompt},
                      {"role": "user", "content": user_prompt}],
            temperature=0.0, seed=seed, max_tokens=max_tokens)
        return (resp.choices[0].message.content or "", resp.choices[0].finish_reason,
                resp.usage, time.perf_counter() - t0, None)
    except Exception as e:  # noqa: BLE001
        return "", "error", None, time.perf_counter() - t0, f"{type(e).__name__}: {e}"


def merge_chunk_extractions(parts: list[dict]) -> dict:
    """合并分块抽取：实体按 (类, 规范化名称) 去重（重映射 local_id），事件加块前缀保留。
    v1.1 修复：id 重映射按块隔离（各块独立编号空间，跨块同号实体不再互相覆盖）；
    Orbit 等无名称实体不跨块去重（避免所有 LEO 轨道塌缩成同一个）。"""
    if len(parts) == 1:
        return parts[0]
    ent_by_name: dict[str, dict] = {}
    ent_origin: dict[str, int] = {}             # 保留实体 new_id -> 首次出现块号
    id_remap: dict[tuple[int, str], str] = {}   # (chunk, old_id) -> new_id
    events = []
    for ci, part in enumerate(parts):
        for ent in part.get("entities", []) or []:
            slots = ent.get("slots") or {}
            name = (slots.get("hasObjectName") or slots.get("hasObjectID")
                    or ent.get("local_id") or "").strip().lower()
            # 无名称实体（Orbit/未命名）不跨块去重：键含块号
            dedup_key = (f"{ent.get('class')}::{name}"
                         if slots.get("hasObjectName") or slots.get("hasObjectID")
                         else f"{ent.get('class')}::chunk{ci}::{ent.get('local_id')}")
            old_id = str(ent.get("local_id"))
            if dedup_key in ent_by_name:
                id_remap[(ci, old_id)] = ent_by_name[dedup_key]["local_id"]
            else:
                new_id = f"c{ci}_{old_id}"
                ent = {**ent, "local_id": new_id}
                ent_by_name[dedup_key] = ent
                ent_origin[new_id] = ci
                id_remap[(ci, old_id)] = new_id
    for ci, part in enumerate(parts):
        for ev in part.get("events", []) or []:
            old_id = str(ev.get("local_id"))
            new_id = f"c{ci}_{old_id}"
            id_remap[(ci, old_id)] = new_id
            slots = {}
            for k, v in (ev.get("slots") or {}).items():
                if isinstance(v, str):
                    v = id_remap.get((ci, v), v)
                elif isinstance(v, list):
                    v = [id_remap.get((ci, str(x)), x) for x in v]
                slots[k] = v
            events.append({**ev, "local_id": new_id, "slots": slots})
    # 事件跨块去重：同 (class, 规范化 hasEventID) 视为同一事件，保留首现（其块上下文
    # 最贴近事件报道），其余作为别名重映射引用。
    seen_ev: dict[tuple, str] = {}
    kept_events, alias = [], {}
    for ev in events:
        eid = str((ev.get("slots") or {}).get("hasEventID") or "").strip().lower()
        key = (ev.get("class"), eid) if eid else ("__noid__", ev["local_id"])
        if key in seen_ev:
            alias[ev["local_id"]] = seen_ev[key]
        else:
            seen_ev[key] = ev["local_id"]
            kept_events.append(ev)
    if alias:
        for ev in kept_events:
            slots = ev.get("slots") or {}
            ev["slots"] = {k: (alias.get(str(v), v) if isinstance(v, str)
                               else [alias.get(str(x), x) for x in v] if isinstance(v, list) else v)
                           for k, v in slots.items()}
        events = kept_events
    # 实体槽位内的引用重映射（按该实体首次出现块的编号空间）
    for ent in ent_by_name.values():
        ci = ent_origin[ent["local_id"]]
        slots = ent.get("slots") or {}
        ent["slots"] = {k: (id_remap.get((ci, str(v)), v) if isinstance(v, str)
                            else [id_remap.get((ci, str(x)), x) for x in v] if isinstance(v, list) else v)
                        for k, v in slots.items()}
    return {"events": events, "entities": list(ent_by_name.values())}


def process_page(client, model, rec, seed, sys1: str | None = None,
                 sys2: str | None = None, shots1: str = "", shots2: str = ""):
    """sys1/sys2 可替换（NL-Schema 基线）；shots1/shots2 为 bge-m3 检索示例块
    （训练/推理共用 retrieve_fewshot.format_shots 格式）。"""
    sys1 = sys1 if sys1 is not None else SYS1
    sys2 = sys2 if sys2 is not None else SYS2
    text = rec["text"]
    sys_tok = prompt_tokens(sys1)
    budget = MAX_INPUT_TOK - sys_tok - OUT_TOK
    chunks = split_chunks(text, max(300, budget))
    # 精确复核：字符估算对密集排版页（表格/缩写，实测 ~2.1 字符/tok）不可靠，
    # 用 /tokenize 实测每个块的完整 prompt，超重块二分重切。
    verified: list[str] = []
    queue = list(chunks)
    while queue:
        c = queue.pop(0)
        if prompt_tokens(sys1 + "\n" + shots1 + c) + OUT_TOK + 40 <= MAX_INPUT_TOK or len(c) < 200:
            verified.append(c)
        else:
            mid = len(c) // 2
            cut = c.rfind(". ", 0, mid)
            if cut < len(c) // 4:
                cut = mid
            queue = [c[:cut + 1], c[cut + 1:]] + queue
    chunks = verified
    meta = {"n_chunks": len(chunks), "stage1": [], "stage2": None}
    parts = []
    for ci, chunk in enumerate(chunks):
        content, finish, usage, dt, err = call_llm(
            client, model, sys1, f"{shots1}请从以下文本抽取：\n\n{chunk}", seed)
        parsed = extract_json(content)
        retried = False
        if parsed is None and err is None:
            # v1.2 兜底：解析失败自动降 max_tokens=1200 重试 1 次
            retried = True
            content, finish, usage, dt, err = call_llm(
                client, model, sys1, f"{shots1}请从以下文本抽取：\n\n{chunk}", seed,
                max_tokens=1200)
            parsed = extract_json(content)
        parts.append(parsed or {"events": [], "entities": []})
        meta["stage1"].append({"chunk": ci, "json_valid": parsed is not None,
                               "finish": finish, "err": err, "retried": retried,
                               "tok": usage.completion_tokens if usage else None,
                               "latency_s": round(dt, 2)})
    extraction = merge_chunk_extractions(parts)

    # Stage 2：≥2 事件才做因果抽取
    n_ev = len(extraction.get("events", []))
    if n_ev >= 2:
        ev_brief = [{"local_id": e.get("local_id"), "class": e.get("class"),
                     "time": (e.get("slots") or {}).get("hasOccurrenceTime"),
                     "quote": (e.get("evidence_quote") or "")[:160]}
                    for e in extraction["events"]]
        user2 = (shots2 + "原文：\n" + text + "\n\n已识别事件列表：\n"
                 + json.dumps(ev_brief, ensure_ascii=False, indent=1))
        if prompt_tokens(sys2) + est_tokens(user2) + 1000 > MAX_INPUT_TOK:
            # 原文太长时仅给事件列表+证据句（因果判定主要依赖事件上下文）
            user2 = (shots2 + "已识别事件列表（含原文证据句）：\n"
                     + json.dumps(ev_brief, ensure_ascii=False, indent=1))
        content, finish, usage, dt, err = call_llm(
            client, model, sys2, user2, seed, max_tokens=1000)
        parsed = extract_json(content)
        causals = (parsed or {}).get("causal_assertions", []) or []
        extraction["causal_assertions"] = causals
        meta["stage2"] = {"json_valid": parsed is not None, "finish": finish, "err": err,
                          "n_causals": len(causals),
                          "tok": usage.completion_tokens if usage else None,
                          "latency_s": round(dt, 2)}
    else:
        extraction["causal_assertions"] = []
        meta["stage2"] = {"skipped": f"仅 {n_ev} 个事件(<2)"}
    return extraction, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--texts", default=str(ROOT / "data" / "processed" / "pilot_30_texts.jsonl"))
    ap.add_argument("--out-dir", default=str(ROOT / "outputs" / "pilot_exp_v1" / "extractions"))
    ap.add_argument("--model", default="qwen14b")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    texts = [json.loads(l) for l in open(args.texts)]
    if args.limit:
        texts = texts[:args.limit]
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    client = OpenAI(base_url=args.base_url, api_key="EMPTY")

    n_ok = 0
    for i, rec in enumerate(texts):
        tid = rec["text_id"]
        out_path = out_dir / f"{tid}.json"
        if out_path.exists():
            print(f"[v1] {tid} 已存在，跳过", flush=True)
            continue
        extraction, meta = process_page(client, args.model, rec, args.seed)
        s1_ok = all(s["json_valid"] for s in meta["stage1"])
        n_ok += s1_ok
        payload = {"text_id": tid, "extraction": extraction, "meta": meta}
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[v1] {tid} ({i+1}/{len(texts)}): chunks={meta['n_chunks']} "
              f"events={len(extraction['events'])} ents={len(extraction['entities'])} "
              f"causals={len(extraction['causal_assertions'])} s1_json={'OK' if s1_ok else 'FAIL'}",
              flush=True)
    print(f"[v1] 完成 {len(texts)} 页", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
