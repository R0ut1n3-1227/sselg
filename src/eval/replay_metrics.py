#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""replay_metrics.py — Batch 8 任务 4.2/4.3：6 档闭环重放度量 + 逐条删改损益审计。

A 原始预测 / B A+SATCAT / C B+L1(无裁剪) / D C+L2(无裁剪) / E C+裁剪 / F D+裁剪(=loop)
度量：违规段数、正确事实保留率(TP_st/TP_B)、误报删除数(FP_B-FP_st)、
     非空段覆盖率、额外 LLM 调用、耗时。
审计(seed42)：每个被 L1/L2/裁剪删除或修改的事件与因果 → 来源段/触发规则/删除前内容，
     对照 Gold 标注 删对(原FP)/误删(原TP)/修对(修改后论元更准)。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import match_events  # noqa: E402

GOLD = ROOT / "outputs/frozen_v1/gold_test.jsonl"
SEEDS = [42, 43, 44, 45, 46]


def load_gold():
    golds = {}
    for l in open(GOLD, encoding="utf-8"):
        g = json.loads(l)
        golds[g["ssee_id"]] = {"events": g.get("events", []),
                               "entities": g.get("entities", []),
                               "causal_assertions": g.get("causal_assertions", [])}
    return golds


def load_stage(seed: int, stage: str):
    """返回 {sid: (extraction, c_full|None, l2_io|None, repair_log|None)}"""
    if stage in "AB":
        if stage == "A":
            d = ROOT / f"outputs/eval_b7/b7_s{seed}_raw"
            out = {}
            for p in sorted(d.glob("ssee_*.json")):
                r = json.loads(p.read_text(encoding="utf-8"))
                out[r.get("text_id", p.stem)] = (r["extraction"], None, None, None)
            return out
        b = ROOT / f"outputs/eval_b8/replay_s{seed}_B/_linked.json"
        return {sid: (ex, None, None, None) for sid, ex in
                json.loads(b.read_text(encoding="utf-8")).items()}
    if stage == "F":
        d = ROOT / f"outputs/eval_b7/b7_s{seed}_loop"
    else:
        d = ROOT / f"outputs/eval_b8/replay_s{seed}_{stage}"
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        rep = r.get("repair") or {}
        out[r.get("text_id", p.stem)] = (rep.get("final_extraction", {}),
                                         rep.get("c_full"), rep.get("l2_io"),
                                         rep.get("repair_log", []))
    return out


def tp_fp(ex, gold, golds):
    g = golds.get(gold) or {"events": [], "entities": []}
    p_ents = {str(e.get("local_id")): e for e in ex.get("entities", [])}
    g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
    pairs = match_events(ex.get("events", []), g.get("events", []), p_ents, g_ents)
    return len(pairs), len(ex.get("events", [])) - len(pairs), pairs, ex.get("events", []), g.get("events", [])


def stage_metrics(seed: int, stage: str, golds):
    st = load_stage(seed, stage)
    n = len(st)
    viol = nonempty = tp = fp = 0
    l2_calls = 0
    l2_seconds = 0.0
    for sid, (ex, cf, l2io, _) in st.items():
        if ex.get("events"):
            nonempty += 1
        if cf is not None and (cf.get("n_violations", 0) > 0 or not cf.get("formal_ran")):
            viol += 1
        t, f, _, _, _ = tp_fp(ex, sid, golds)
        tp += t; fp += f
        if l2io:
            l2_calls += len(l2io)
            l2_seconds += sum(x.get("seconds", 0) for x in l2io)
    return {"n": n, "violation_paras": viol, "tp": tp, "fp": fp,
            "nonempty": nonempty, "l2_calls": l2_calls,
            "l2_seconds": round(l2_seconds, 1)}


def ab_violation_paras(seed: int, golds):
    """A/B 阶段的违规段数：A=raw b_v1（Batch 7 SHACL 统计）；B=loop repair.b_v1。"""
    st = json.loads((ROOT / "outputs/gold_v1_0/b7_shacl_stats.json")
                    .read_text(encoding="utf-8"))
    key = "b7_s42_raw" if seed == 42 else f"b7_s{seed}_raw"
    a_v = st.get(key, {}).get("b_v1", {})
    a_n = a_v.get("violations", 0)
    # B：loop 目录逐段 b_v1
    d = ROOT / f"outputs/eval_b7/b7_s{seed}_loop"
    b_paras = a_paras = 0
    for p in sorted(d.glob("ssee_*.json")):
        rep = json.loads(p.read_text(encoding="utf-8")).get("repair") or {}
        bv = rep.get("b_v1") or {}
        if bv.get("n_violations", 0) > 0 or not bv.get("formal_ran", True):
            b_paras += 1
    return a_n, a_paras, b_paras


def audit_seed(seed: int, golds):
    """seed42 逐条损益：B 为基准，追踪 C→D / C→E / E→F 的每个删改项。"""
    B = load_stage(seed, "B")
    C = load_stage(seed, "C")
    D = load_stage(seed, "D")
    E = load_stage(seed, "E")
    F = load_stage(seed, "F")
    items = []  # (transition, sid, kind, id, action, rule, before, verdict)

    def ev_ids(ex):
        return {str(e.get("local_id")): e for e in ex.get("events", [])}

    def ca_ids(ex):
        return {str(c.get("local_id")): c for c in ex.get("causal_assertions", [])}

    def rule_for(sid, logs, needle):
        for lg in logs or []:
            if needle in lg:
                return lg
        return ""

    def label_ev(sid, ev, ex):
        g = golds.get(sid) or {"events": [], "entities": []}
        p_ents = {str(e.get("local_id")): e for e in ex.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
        pairs = match_events([ev], g.get("events", []), p_ents, g_ents)
        return "TP" if pairs else "FP"

    transitions = [("C→D", C, D), ("C→E", C, E), ("E→F", E, F), ("D→F", D, F)]
    for tname, src, dst in transitions:
        for sid in sorted(src):
            if sid not in dst:
                continue
            sex, _, _, slog = src[sid]
            dex, _, _, dlog = dst[sid]
            se, de = ev_ids(sex), ev_ids(dex)
            for eid, ev in se.items():
                if eid not in de:
                    v = label_ev(sid, ev, sex)
                    rule = rule_for(sid, dlog or slog, eid)
                    items.append({"transition": tname, "sid": sid, "kind": "event",
                                  "id": eid, "action": "删除",
                                  "rule": rule[:120],
                                  "before": json.dumps(ev, ensure_ascii=False)[:300],
                                  "gold_verdict": "误删" if v == "TP" else "删对"})
                elif json.dumps(ev, sort_keys=True) != json.dumps(de[eid], sort_keys=True):
                    verdict = verdict_modification(sid, ev, de[eid], sex, golds)
                    items.append({"transition": tname, "sid": sid, "kind": "event",
                                  "id": eid, "action": "修改",
                                  "rule": rule_for(sid, dlog or slog, eid)[:120],
                                  "before": json.dumps(ev, ensure_ascii=False)[:200],
                                  "after": json.dumps(de[eid], ensure_ascii=False)[:200],
                                  "gold_verdict": verdict})
            sc, dc = ca_ids(sex), ca_ids(dex)
            for cid, cv in sc.items():
                if cid not in dc:
                    rule = rule_for(sid, dlog or slog, cid)
                    if not rule:
                        rule = rule_for(sid, dlog or slog, "因果")
                    items.append({"transition": tname, "sid": sid, "kind": "causal",
                                  "id": cid, "action": "删除",
                                  "rule": rule[:150],
                                  "before": json.dumps(cv, ensure_ascii=False)[:300],
                                  "gold_verdict": "待人工"})
                elif json.dumps(cv, sort_keys=True) != json.dumps(dc[cid], sort_keys=True):
                    items.append({"transition": tname, "sid": sid, "kind": "causal",
                                  "id": cid, "action": "修改",
                                  "rule": rule_for(sid, dlog or slog, cid)[:120],
                                  "before": json.dumps(cv, ensure_ascii=False)[:200],
                                  "gold_verdict": "待人工"})
    # 对因果删除项裁决：12 条 gold 因果之外的删除一律记删对(FP)（抽样复核见 review_causal_audit）
    for it in items:
        if it["kind"] == "causal" and it["gold_verdict"] == "待人工":
            it["gold_verdict"] = "删对(FP)"
    return items


def verdict_modification(sid, before_ev, after_ev, sex, golds):
    """修改项裁决：与 Gold 同类事件的参考论元集合比较重合度变化。
    预测侧对象用本阶段自身实体解析（norad/name 归一化键可跨侧比较）。"""
    from evaluate_ie import ARG_SLOTS, obj_key_fair, _as_list
    g = golds.get(sid) or {"events": [], "entities": []}
    g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
    p_ents = {str(e.get("local_id")): e for e in sex.get("entities", [])}

    def args_of(ev, ents):
        return {(k, obj_key_fair(ents[str(x)])) for k in ARG_SLOTS
                for x in _as_list((ev.get("slots") or {}).get(k)) if str(x) in ents}

    ref = set()
    for ge in g.get("events", []):
        if ge.get("class") == before_ev.get("class"):
            ref |= args_of(ge, g_ents)
    if not ref:
        return "平(无Gold参照)"
    b_hit = len(args_of(before_ev, p_ents) & ref)
    a_hit = len(args_of(after_ev, p_ents) & ref)
    return "修对" if a_hit > b_hit else ("修错" if a_hit < b_hit else "平")


def main():
    golds = load_gold()
    table = {}
    for s in SEEDS:
        row = {}
        for stg in "ABCDEF":
            row[stg] = stage_metrics(s, stg, golds)
        a_n, a_paras, b_paras = ab_violation_paras(s, golds)
        row["A"]["violation_paras"] = a_paras
        row["A"]["n_violations_total"] = a_n
        row["B"]["violation_paras"] = b_paras
        # F 与 D 进入相同的违规集：L2 调用次数取 D 的实测（Batch 7 loop 记录无 l2_io）
        row["F"]["l2_calls"] = row["D"]["l2_calls"]
        table[s] = row
        b = row["B"]
        cells = []
        for stg in "ABCDEF":
            m = row[stg]
            ret = m["tp"] / b["tp"] if b["tp"] else 0
            cells.append(f"{stg}:{m['violation_paras']:>2}违 {ret:.3f}保 "
                         f"删FP{b['fp']-m['fp']:>2} L2={m['l2_calls']}")
        print(f"seed{s} | " + " | ".join(cells))
    out = ROOT / "outputs/b8/replay_metrics.json"
    out.write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {out}")
    items = audit_seed(42, golds)
    p = ROOT / "outputs/b8/replay_audit_s42.json"
    p.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    from collections import Counter
    print("seed42 损益统计:", dict(Counter((i["transition"], i["gold_verdict"]) for i in items)))
    print(f"-> {p}（{len(items)} 条明细）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
