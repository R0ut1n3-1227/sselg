#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t0_build_v11.py — Batch 9 任务 T0：人工复核入库 v1.1 + frozen_v1/v1.1 双口径重算。

1) 解析 review_causal_audit_done_ai.xlsx（人工复核完成版）：
   - 参考因果 24 条（Test 12 + Dev 12）复核动作统计
   - 无因果段 30 条（Test 15 + Dev 15）漏标检查统计
2) 生成 outputs/gold_v1_1/{gold_test_v1_1,gold_dev_v1_1}.jsonl + changelog_v1_to_v1_1.json
   - 事件标注不变；仅按复核表更新因果字段
   - 2 条补标因果需补事件端点（单独标注 needs_new_event 并披露）
   - 3 条待仲裁不入库（changelog 记 pending）
3) 物化 E-Time/F-Time（5 种子），在 frozen_v1 与 v1.1 上重算：
   - 7 组 s2g（s42-46 / 14B / Llama）pair TP/FP/FN/P/R/F1 + 端点命中类型准确率
   - 5 种子 A/B/C/D/E/F + E-Time/F-Time pair/typed TP/FP/F1
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie_v2 import load_gold, eval_e2_subset  # noqa: E402
from replay_same_input import causal_counts, load_stage  # noqa: E402
import time_stage_lib  # noqa: E402

B9 = ROOT / "outputs" / "b9"
G11 = ROOT / "outputs" / "gold_v1_1"
REVIEW = ROOT / "outputs/ssee_v1_0_annotation_pack/review_causal_audit_done_ai.xlsx"
SEEDS = [42, 43, 44, 45, 46]


# ---------------- T0.1 复核表解析 ----------------

def parse_review():
    from openpyxl import load_workbook
    from collections import Counter
    wb = load_workbook(REVIEW, read_only=True)
    ws = wb["参考因果明细"]
    ref_rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        num, split, sid = r[0], r[1], r[2]
        if num is None:
            continue
        ref_rows.append({"num": num, "split": split, "ssee_id": sid,
                         "etype": str(r[5] or "").split(":")[0],
                         "class": r[6], "action": (r[10] or "").strip(),
                         "note": (r[11] or "").strip()})
    ws2 = wb["无因果段抽样30"]
    samp_rows = []
    for r in ws2.iter_rows(min_row=2, values_only=True):
        num, split, sid = r[0], r[1], r[2]
        if num is None:
            continue
        samp_rows.append({"num": num, "split": split, "ssee_id": sid,
                          "verdict": (r[7] or "").strip(),
                          "note": (r[8] or "").strip()})
    ref_stat = Counter((x["split"], x["action"]) for x in ref_rows)
    samp_stat = Counter((x["split"], x["verdict"]) for x in samp_rows)
    return ref_rows, samp_rows, ref_stat, samp_stat


# ---------------- T0.2 gold_v1_1 构建 ----------------

def find_quote(text: str, needle: str, width: int = 160) -> str:
    """在原文中定位关键句并截取为证据引文（逐字子串）。"""
    i = text.find(needle)
    if i < 0:
        return needle[:width]
    j = text.find(". ", i)
    end = (j + 1) if 0 <= j - i <= width else min(i + width, len(text))
    return text[i:end].strip()


def apply_changes():
    """基于 frozen gold 生成 v1.1；返回 changelog dict。"""
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(ROOT / "data/processed/ssee_v1_0_corpus.jsonl",
                            encoding="utf-8")}
    changelog = {"deletions": [], "additions": [], "pending_arbitration": [],
                 "policy": "事件标注不变，仅按复核表更新因果字段；"
                           "待仲裁不入库；补标涉及新事件端点的单独标注 needs_new_event"}

    def edit_all(edits_by_split):
        for split, edits in edits_by_split.items():
            p = ROOT / f"outputs/frozen_v1/gold_{split}.jsonl"
            recs = {}
            order = []
            for l in open(p, encoding="utf-8"):
                g = json.loads(l)
                recs[g["ssee_id"]] = g
                order.append(g["ssee_id"])
            for sid, fn in edits:
                fn(recs[sid])
            out = G11 / f"gold_{split}_v1_1.jsonl"
            with open(out, "w", encoding="utf-8") as f:
                for s in order:
                    f.write(json.dumps(recs[s], ensure_ascii=False) + "\n")

    def del_00999(g):
        before = list(g["causal_assertions"])
        g["causal_assertions"] = [c for c in before if c.get("local_id") != "c1"]
        changelog["deletions"].append({
            "split": "test", "ssee_id": "ssee_00999", "causal_id": "c1",
            "class": "InhibitingCausalAssertion", "cause": "e2", "effect": "e1",
            "reason": "复核删除：端点描述机动前概率已越线，抑制关系时序不成立"})

    t519 = corpus["ssee_00519"]["text"]
    t106 = corpus["ssee_00106"]["text"]
    t629 = corpus["ssee_00629"]["text"]
    t263 = corpus["ssee_00263"]["text"]

    def add_519(g):
        q = find_quote(t519, "immediate risk")
        g["causal_assertions"].append({
            "local_id": "c1", "cause": "e1", "effect": "e2",
            "class": "PromotingCausalAssertion", "evidence_quote": q,
            "review_source": "review_causal_audit_done_ai 无因果段抽样30 #4"})
        changelog["additions"].append({
            "split": "test", "ssee_id": "ssee_00519", "causal_id": "c1",
            "class": "PromotingCausalAssertion", "cause": "e1", "effect": "e2",
            "evidence_quote": q, "needs_new_event": False,
            "review_note": "e1 碎裂→e2 碎片风险，正文明确评估 immediate risk to the ISS"})

    def add_106(g):
        q = find_quote(t106, "resulting in two collision avoidance maneuvers")
        g["causal_assertions"].append({
            "local_id": "c1", "cause": "e2", "effect": "e1",
            "class": "InhibitingCausalAssertion", "evidence_quote": q,
            "review_source": "review_causal_audit_done_ai 无因果段抽样30 #8"})
        changelog["additions"].append({
            "split": "test", "ssee_id": "ssee_00106", "causal_id": "c1",
            "class": "InhibitingCausalAssertion", "cause": "e2", "effect": "e1",
            "evidence_quote": q, "needs_new_event": False,
            "review_note": "e2 规避机动→e1 交会风险，仅覆盖两次已实施规避"})

    def add_629(g):
        q_ev = find_quote(t629, "continue to pose threats")
        g["events"].append({
            "local_id": "e2", "class": "FragmentationEvent",
            "evidence_quote": q_ev, "slots": {},
            "review_source": "v1.1 新增事件端点（复核要求补原因事件）"})
        g["causal_assertions"].append({
            "local_id": "c1", "cause": "e2", "effect": "e1",
            "class": "PromotingCausalAssertion", "evidence_quote": q_ev,
            "review_source": "review_causal_audit_done_ai 无因果段抽样30 #19"})
        changelog["additions"].append({
            "split": "dev", "ssee_id": "ssee_00629", "causal_id": "c1",
            "class": "PromotingCausalAssertion", "cause": "e2", "effect": "e1",
            "evidence_quote": q_ev, "needs_new_event": True,
            "new_event": {"local_id": "e2", "class": "FragmentationEvent"},
            "review_note": "FY-1C 解体→持续碎片威胁；需补原因事件再连至现有风险"})

    def add_263(g):
        q_ev = find_quote(t263, "potentially catastrophic collisions with debris")
        q_ca = find_quote(t263, "conducted such a maneuver in January 2012")
        g["events"].append({
            "local_id": "e3", "class": "CollisionRiskEvent",
            "evidence_quote": q_ev, "slots": {},
            "review_source": "v1.1 新增事件端点（复核要求补结果端）"})
        g["causal_assertions"].append({
            "local_id": "c1", "cause": "e1", "effect": "e3",
            "class": "InhibitingCausalAssertion", "evidence_quote": q_ca,
            "review_source": "review_causal_audit_done_ai 无因果段抽样30 #20"})
        changelog["additions"].append({
            "split": "dev", "ssee_id": "ssee_00263", "causal_id": "c1",
            "class": "InhibitingCausalAssertion", "cause": "e1", "effect": "e3",
            "evidence_quote": q_ca, "needs_new_event": True,
            "new_event": {"local_id": "e3", "class": "CollisionRiskEvent"},
            "review_note": "ISS 2012-01 规避机动→FY-1C 碎片碰撞风险；需补结果端"})
    edit_all({"test": [("ssee_00999", del_00999), ("ssee_00519", add_519),
                       ("ssee_00106", add_106)],
              "dev": [("ssee_00629", add_629), ("ssee_00263", add_263)]})
    for split, sid, why in (
            ("test", "ssee_00201", "HAPS 解体→e3 间接关系待核实 e3/e4 碎片映射"),
            ("dev", "ssee_00038", "2009 通量跃升 likely a result of 双星碰撞，"
                                  "带置信度环境事件是否接纳待仲裁"),
            ("dev", "ssee_00797", "Cosmos 1275 电池归因 is assessed to have been "
                                  "caused by，带来源归因是否接纳待仲裁")):
        changelog["pending_arbitration"].append(
            {"split": split, "ssee_id": sid, "reason": why, "status": "未入库"})

    (G11 / "changelog_v1_to_v1_1.json").write_text(
        json.dumps(changelog, ensure_ascii=False, indent=1), encoding="utf-8")
    return changelog


# ---------------- T0.3 双口径重算 ----------------

def prf(t, f, n):
    p = t / (t + f) if t + f else 0.0
    r = t / (t + n) if t + n else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 4), round(r, 4), round(f1, 4)


def e2_report(preds: dict, golds: dict):
    rep = eval_e2_subset(preds, golds, sorted(golds))
    cp = rep["CausalPair"]
    ta = rep["TypeAccuracy-when-endpoints-correct"]
    return {"TP": cp["tp"], "FP": cp["fp"], "FN": cp["fn"],
            "P": cp["P"], "R": cp["R"], "F1": cp["F1"],
            "type_acc": ta["acc"], "type_correct": ta["correct"],
            "type_total": ta["total"]}


def load_pred_dir(d: Path, key="extraction"):
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = r.get(key) or r
    return out


def rescore_all(gold_path, golds):
    out = {"s2g": {}, "replay": {}}
    for name in (["s2g_s%d" % s for s in SEEDS]
                 + ["s2g_14b", "s2g_llama"]):
        d = ROOT / f"outputs/eval_b8/{name}"
        out["s2g"][name] = e2_report(load_pred_dir(d), golds)
    for s in SEEDS:
        row = {}
        for stg in "ABCDEF":
            exs = load_stage(s, stg)
            pt = pf = tt = tf = 0
            ng = 0
            for sid, ex in exs.items():
                t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
                pt += p2; pf += pf2; tt += t2; tf += tf2
                ng += len(golds.get(sid, {}).get("causal_assertions", []))
            row[stg] = {"pair_tp": pt, "pair_fp": pf, "pair_fn": ng - pt,
                        "typed_tp": tt, "typed_fp": tf,
                        "pair_P": prf(pt, pf, ng - pt)[0],
                        "pair_R": prf(pt, pf, ng - pt)[1],
                        "pair_F1": prf(pt, pf, ng - pt)[2],
                        "typed_F1": prf(tt, tf, ng - tt)[2]}
        for stg in ("E-Time", "F-Time"):
            exs = time_stage_lib.load_time_stage(s, stg)
            pt = pf = tt = tf = 0
            ng = 0
            for sid, ex in exs.items():
                t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
                pt += p2; pf += pf2; tt += t2; tf += tf2
                ng += len(golds.get(sid, {}).get("causal_assertions", []))
            row[stg] = {"pair_tp": pt, "pair_fp": pf, "pair_fn": ng - pt,
                        "typed_tp": tt, "typed_fp": tf,
                        "pair_P": prf(pt, pf, ng - pt)[0],
                        "pair_R": prf(pt, pf, ng - pt)[1],
                        "pair_F1": prf(pt, pf, ng - pt)[2],
                        "typed_F1": prf(tt, tf, ng - tt)[2]}
        out["replay"][f"s{s}"] = row
    out["gold_path"] = str(gold_path)
    return out


def main():
    B9.mkdir(parents=True, exist_ok=True)
    G11.mkdir(parents=True, exist_ok=True)
    ref_rows, samp_rows, ref_stat, samp_stat = parse_review()
    print("== 复核表统计 ==", flush=True)
    for k in sorted(ref_stat):
        print(f"  参考因果 {k}: {ref_stat[k]}")
    for k in sorted(samp_stat):
        print(f"  无因果段 {k}: {samp_stat[k]}")
    new_found = [x for x in samp_rows if x["verdict"] == "建议补标"]
    print(f"  建议补标 {len(new_found)} 条：")
    for x in new_found:
        print(f"    [{x['num']}] {x['split']} {x['ssee_id']}: {x['note'][:70]}")
    (B9 / "T0_REVIEW_PARSED").touch()

    changelog = apply_changes()
    print(f"== gold_v1_1 构建完成：删 {len(changelog['deletions'])}、"
          f"增 {len(changelog['additions'])}（其中需补事件 "
          f"{sum(1 for a in changelog['additions'] if a['needs_new_event'])}）、"
          f"待仲裁 {len(changelog['pending_arbitration'])} ==", flush=True)

    # 物化 E-Time / F-Time
    texts = time_stage_lib.load_texts()
    for s in SEEDS:
        for stg in ("E-Time", "F-Time"):
            recs = time_stage_lib.build_stage(s, stg, texts)
            print(f"[materialize] s{s} {stg} 完成 {len(recs)} 段", flush=True)

    # 双口径重算
    golds_v1 = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    golds_v11 = load_gold(G11 / "gold_test_v1_1.jsonl")
    rep_v1 = rescore_all("frozen_v1", golds_v1)
    (B9 / "t0_rescore_v1.json").write_text(
        json.dumps(rep_v1, ensure_ascii=False, indent=1), encoding="utf-8")
    (B9 / "T0_RESCORE_V1").touch()
    print("== v1 重算完成（应 reproduce Batch 8.5 表）==", flush=True)
    rep_v11 = rescore_all("gold_v1_1", golds_v11)
    (B9 / "t0_rescore_v1_1.json").write_text(
        json.dumps(rep_v11, ensure_ascii=False, indent=1), encoding="utf-8")
    (B9 / "T0_RESCORE_V1_1").touch()
    print("== v1.1 重算完成 ==", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
