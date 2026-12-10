#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_sft_dataset.py — SFT 数据构造（v2，Batch 6.5 任务 1.2 升级）

升级点：
  1) 零目标截断：所有样本用 Qwen 分词器实测 ≤ cutoff；超长样本降级链：
     Task-2 丢原文仅留事件列表（与推理端 user2 回退路径同分布）；
     Task-1 按段落边界切块（事件按 evidence_quote 归属分块），仍超则句界硬切；
     最终断言 100% assistant 目标 JSON 完整可解析。
  2) 稀缺类均衡：Task-2 因果样本（含并列负例）3× 过采样；
     含 Tracking/DebrisRisk/CollisionRisk 段落的 Task-1 样本 2× 过采样。
  3) --use-fewshot：bge-m3 top-3（仅 train、排除自身）示例块注入 human 前缀，
     与推理端 two_stage_extractor --use-fewshot 共用 retrieve_fewshot.format_shots；
     为兼顾无示例推理（raw 模式），按 ssee_id 哈希 50% 样本带示例、50% 不带。

输出：data/processed/sft_ssee_v2_train.json (+ _stats.json)
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
from two_stage_extractor import SYS1, SYS2, split_chunks  # noqa: E402  与推理同源
from retrieve_fewshot import FewshotIndex, format_shots  # noqa: E402

PRE = ROOT / "outputs" / "ssee_v1_0_preannotated"
OUT_DEFAULT = ROOT / "data" / "processed" / "sft_ssee_v2_train.json"
RARE_CLASSES = {"TrackingEvent", "DebrisRiskEvent", "CollisionRiskEvent"}


def clean_events(events):
    return [{"local_id": e.get("local_id"), "class": e.get("class"),
             "slots": {k: v for k, v in (e.get("slots") or {}).items()
                       if v not in (None, "", [])},
             "evidence_quote": e.get("evidence_quote") or ""} for e in events]


def clean_causals(causals):
    return [{"local_id": c.get("local_id"), "class": c.get("class"),
             "cause": c.get("cause"), "effect": c.get("effect"),
             "slots": {k: v for k, v in (c.get("slots") or {}).items()
                       if v not in (None, "", [])},
             "evidence_quote": c.get("evidence_quote") or ""} for c in causals]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    ap.add_argument("--cutoff", type=int, default=3072)
    ap.add_argument("--use-fewshot", action="store_true")
    ap.add_argument("--fewshot-k", type=int, default=3)
    ap.add_argument("--fewshot-ratio", type=float, default=0.5,
                    help="带示例样本比例（其余不带，兼顾 raw 推理）")
    ap.add_argument("--reinject", default="",
                    help="人工复核救回因果 JSON（rescued_causals.json），注入 train 目标")
    args = ap.parse_args()

    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(str(ROOT / "models" / "Qwen2.5-7B-Instruct"),
                                        trust_remote_code=True)

    def ntok(s: str) -> int:
        return len(tok(s).input_ids)

    # 预载全部 train 段落终态
    rows = []
    for p in sorted(PRE.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if r["split"] == "train":
            rows.append({"sid": r["text_id"], "text": r["text"],
                         "fx": r["repair"]["final_extraction"]})
    # Batch 7：人工复核救回因果回灌（不改预标注源文件，仅注入 SFT 目标）
    if args.reinject:
        rescued = json.loads(Path(args.reinject).read_text(encoding="utf-8"))
        by_sid = {}
        for rc in rescued:
            by_sid.setdefault(rc["ssee_id"], []).append(rc)
        n_inj = 0
        for row in rows:
            for rc in by_sid.get(row["sid"], []):
                fx = row["fx"]
                ev_ids = {str(e.get("local_id")) for e in fx.get("events", [])}
                if str(rc["cause"]) not in ev_ids or str(rc["effect"]) not in ev_ids:
                    print(f"⚠️ 回灌端点不闭合，跳过: {rc['ssee_id']}:{rc['local_id']}")
                    continue
                if any(str(c.get("local_id")) == str(rc["local_id"])
                       for c in fx.get("causal_assertions", [])):
                    continue
                fx.setdefault("causal_assertions", []).append(
                    {"local_id": rc["local_id"], "class": rc["class"],
                     "cause": rc["cause"], "effect": rc["effect"],
                     "evidence_quote": rc["evidence_quote"]})
                n_inj += 1
        print(f"[reinject] 回灌人工复核真因果 {n_inj} 条 -> "
              f"{sorted(by_sid)}", flush=True)
    fx_by_id = {r["sid"]: r["fx"] for r in rows}

    fi = causal_ids = None
    if args.use_fewshot:
        fi = FewshotIndex()
        causal_ids = {r["sid"] for r in rows if r["fx"].get("causal_assertions")}

    def use_shots(sid: str) -> bool:
        if not args.use_fewshot:
            return False
        h = int(hashlib.md5(sid.encode()).hexdigest(), 16) % 100
        return h < args.fewshot_ratio * 100

    def shots_for(sid: str, text: str, task: int) -> str:
        if not use_shots(sid):
            return ""
        hits = fi.search(text, k=args.fewshot_k, exclude_id=sid,
                         restrict_ids=causal_ids if task == 2 else None)
        return format_shots(hits, fx_by_id, task)

    # 系统提示 token 预算
    sys1_tok, sys2_tok = ntok(SYS1), ntok(SYS2)
    budget1 = args.cutoff - sys1_tok - 96
    budget2 = args.cutoff - sys2_tok - 96

    samples = []
    n_t1 = n_t1_chunked = n_t2 = n_t2_neg = n_t2_trimmed = n_shots = 0

    def add(system, human, gpt, tag):
        nonlocal n_shots
        total = ntok(system) + ntok(human) + ntok(gpt) + 32
        if total > args.cutoff:
            return False
        json.loads(gpt)  # 目标必须完整合法
        if "【相似示例" in human:
            n_shots += 1
        samples.append({"conversations": [
            {"from": "system", "value": system},
            {"from": "human", "value": human},
            {"from": "gpt", "value": gpt}], "_tag": tag})
        return True

    for r in rows:
        sid, text, fx = r["sid"], r["text"], r["fx"]
        evs, ents = fx.get("events", []), fx.get("entities", [])
        rare = bool({e.get("class") for e in evs} & RARE_CLASSES)

        # ---- Task-1（超长切块：事件按 evidence_quote 归属）----
        t1_shots = shots_for(sid, text, 1)
        head1 = f"{t1_shots}请从以下文本抽取：\n\n"
        full_human = head1 + text
        gpt_full = json.dumps({"events": clean_events(evs),
                               "entities": clean_events(ents)}, ensure_ascii=False)
        exact_total = sys1_tok + ntok(full_human) + ntok(gpt_full) + 32
        if exact_total <= args.cutoff:
            ok = add(SYS1, full_human, gpt_full, f"t1:{sid}")
            assert ok, f"t1 {sid} 超限未切块"
            if rare:  # 稀缺类 2× 过采样
                add(SYS1, full_human, gpt_full, f"t1x2:{sid}")
            n_t1 += 1
        else:
            plain_human = f"请从以下文本抽取：\n\n{text}"
            if sys1_tok + ntok(plain_human) + ntok(gpt_full) + 32 <= args.cutoff:
                # 无示例重试一次（示例块可能恰好吃掉余量）
                assert add(SYS1, plain_human, gpt_full, f"t1ns:{sid}")
                if rare:
                    add(SYS1, plain_human, gpt_full, f"t1x2:{sid}")
                n_t1 += 1
            else:
                # 递归切块：事件按 evidence_quote 归属；装不下则文本对半再分；
                # 深度兜底＝仅截断文本背景（目标 JSON 永不截断）
                ent_by_id = {str(e.get("local_id")): e for e in ents}

                def emit_piece(pc: str, evlist: list, depth: int = 0):
                    used = set()
                    for e in evlist:
                        for v in (e.get("slots") or {}).values():
                            for x in (v if isinstance(v, list) else [v]):
                                if str(x) in ent_by_id:
                                    used.add(str(x))
                    elist = [ent_by_id[i] for i in sorted(used)]
                    g = json.dumps({"events": clean_events(evlist),
                                    "entities": clean_events(elist)},
                                   ensure_ascii=False)
                    for head in (head1, "请从以下文本抽取：\n\n"):
                        if add(SYS1, head + pc, g, f"t1c:{sid}:{depth}"):
                            return True
                    if depth < 5 and len(pc) > 400:
                        mid = len(pc) // 2
                        cut = pc.rfind(". ", 0, mid)
                        if cut < len(pc) // 4:
                            cut = mid
                        left, right = pc[:cut + 1], pc[cut + 1:]
                        lq, rq = [], []
                        for e in evlist:
                            q = (e.get("evidence_quote") or "")[:60]
                            (lq if (q and q in left) or not q else rq).append(e)
                        emit_piece(left, lq, depth + 1)
                        emit_piece(right, rq, depth + 1)
                        return True
                    # 兜底：二分截断文本背景至装下（目标完整）
                    lo, hi = 200, len(pc)
                    best = None
                    while lo <= hi:
                        mid = (lo + hi) // 2
                        h = "请从以下文本抽取：\n\n" + pc[:mid] + " …"
                        if sys1_tok + ntok(h) + ntok(g) + 32 <= args.cutoff:
                            best = h
                            lo = mid + 1
                        else:
                            hi = mid - 1
                    assert best is not None or add(
                        SYS1, "请从以下文本抽取：\n\n" + pc[:200] + " …", g,
                        f"t1cT:{sid}:{depth}"), f"t1 {sid} 兜底失败"
                    if best is not None:
                        assert add(SYS1, best, g, f"t1cT:{sid}:{depth}")
                    return True

                est_out_tok = ntok(gpt_full)
                pieces = split_chunks(text, max(400, (budget1 - est_out_tok) // 2))
                assigned = [[] for _ in pieces]
                for e in evs:
                    q = (e.get("evidence_quote") or "")[:60]
                    ci = next((i for i, pc in enumerate(pieces) if q and q in pc), 0)
                    assigned[ci].append(e)
                for ci, pc in enumerate(pieces):
                    emit_piece(pc, assigned[ci])
                n_t1 += 1
                n_t1_chunked += 1
                if rare:
                    dups = [s for s in samples
                            if s["_tag"].startswith(f"t1c:{sid}:")
                            or s["_tag"].startswith(f"t1cT:{sid}:")]
                    for d in dups:
                        samples.append({**d, "_tag": d["_tag"] + ":x2"})

        # ---- Task-2（终态 ≥2 事件；3× 过采样）----
        if len(evs) >= 2:
            ev_brief = [{"local_id": e.get("local_id"), "class": e.get("class"),
                         "time": (e.get("slots") or {}).get("hasOccurrenceTime"),
                         "quote": (e.get("evidence_quote") or "")[:160]} for e in evs]
            ev_json = json.dumps(ev_brief, ensure_ascii=False, indent=1)
            t2_shots = shots_for(sid, text, 2)
            gpt2 = json.dumps({"causal_assertions": clean_causals(
                fx.get("causal_assertions", []))}, ensure_ascii=False)
            full2 = f"{t2_shots}原文：\n{text}\n\n已识别事件列表：\n{ev_json}"
            if ntok(full2) > budget2 - ntok(gpt2):
                # 降级：丢原文仅事件列表（与推理端 user2 回退同构）
                full2 = f"{t2_shots}已识别事件列表（含原文证据句）：\n{ev_json}"
                n_t2_trimmed += 1
            ok = add(SYS2, full2, gpt2, f"t2:{sid}")
            if not ok:  # 再去示例块
                full2b = ("已识别事件列表（含原文证据句）：\n" + ev_json)
                assert add(SYS2, full2b, gpt2, f"t2ns:{sid}"), f"t2 {sid} 无法装入"
            n_t2 += 1
            if not fx.get("causal_assertions"):
                n_t2_neg += 1
            # 3× 过采样（正例与高难并列负例同为因果判别样本）
            for dup in (2, 3):
                add(SYS2, full2, gpt2, f"t2x{dup}:{sid}")

    out = Path(args.out)
    out.write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")

    # 终检：0 截断（全部 ≤ cutoff 且 gpt 合法 JSON，add() 已断言；此处复核）
    over = 0
    for s in samples:
        c = s["conversations"]
        if ntok(c[0]["value"]) + ntok(c[1]["value"]) + ntok(c[2]["value"]) + 32 > args.cutoff:
            over += 1
        json.loads(c[2]["value"])
    stats = {"total": len(samples),
             "task1_paragraphs": n_t1, "task1_chunked_paragraphs": n_t1_chunked,
             "task2_base": n_t2, "task2_oversample_factor": 3,
             "task2_no_causal_negatives": n_t2_neg,
             "task2_with_causal": n_t2 - n_t2_neg,
             "task2_text_trimmed_to_eventlist": n_t2_trimmed,
             "fewshot_enabled": bool(args.use_fewshot),
             "samples_with_shots": n_shots,
             "truncated_targets": over, "cutoff": args.cutoff}
    (out.parent / (out.stem + "_stats.json")).write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print(f"-> {out}")
    return 0 if over == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
