#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t95_freeze_v11.py — Batch 9.5 任务 1：按最终裁定冻结 gold_v1_1 并重算全模型。

8 条裁定：Test 删 1（00999 c1）补 3（00519 Promoting e1→e2 / 00106 Inhibiting e2→e1 /
00201 Indirect e1→e3 仅连 e3）；Dev 补 2（00629 新增 e2 FragmentationEvent+Promoting e2→e1、
00263 新增 e3 CollisionRiskEvent+Inhibiting e1→e3）；00038/00797 入 uncertain 候选，
排除主评分集。
自检：Test 233 段/14 因果；Dev 116 段/14 因果。
重算：表 A 7 组 s2g；表 B 5 种子 7 档（双金标因果 + 时间列）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie_v2 import load_gold, eval_e2_subset  # noqa: E402
from replay_same_input import load_stage, causal_counts, prf  # noqa: E402
import time_stage_lib  # noqa: E402
from t1_time_plus import stage_row  # noqa: E402

B95 = ROOT / "outputs" / "b9_5"
G11 = ROOT / "outputs" / "gold_v1_1"
SEEDS = [42, 43, 44, 45, 46]

EV_519 = ("For example, following the anti-satellite (ASAT) test on Cosmos 1408 "
          "conducted by the Russian Federation in November 2021, the ODPO worked "
          "closely with the ISS Program to assess the immediate risk to the ISS")
EV_106 = "resulting in two collision avoidance maneuvers"
EV_201 = ("At the time of the second maneuver, flight controllers were tracking two "
          "potential conjunctions approximately 6 hours apart in time. Fig. 2 depicts "
          "the encounter geometry. Both objects were debris fragments. The first "
          "fragment (International Designator 1994-029AGH, USSTRATCOM SSN catalog "
          "number 40241) was created from the Hydrazine Auxiliary Propulsion System "
          "(HAPS) Pegasus fragmentation from June 1996")
EV_629_E2 = "Years Since Breakup 90% of cataloged Fengyun‐1C debris remain in orbit"
EV_263_E3 = ("Numerous spacecraft have already been forced to execute evasive "
             "maneuvers to avoid potentially catastrophic collisions with debris from "
             "Fengyun-1C. The International Space Station conducted such a maneuver "
             "in January 2012")


def slice_quote(text: str, quote: str) -> str:
    """核验证据句为原文逐字子串，并原样返回。"""
    assert quote in text, f"证据句非原文子串: {quote[:60]}"
    return quote


def build_gold_v11():
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(ROOT / "data/processed/ssee_v1_0_corpus.jsonl",
                            encoding="utf-8")}
    changelog = {"final_rulings": [], "verdict_source":
                 "Batch 9.5 最终裁定（人工拍板 8 条）"}
    checks = []

    def load(split):
        p = ROOT / f"outputs/frozen_v1/gold_{split}.jsonl"
        recs, order = {}, []
        for l in open(p, encoding="utf-8"):
            g = json.loads(l)
            recs[g["ssee_id"]] = g
            order.append(g["ssee_id"])
        return recs, order

    # ---- test ----
    recs, order = load("test")
    g = recs["ssee_00999"]
    before = len(g["causal_assertions"])
    g["causal_assertions"] = [c for c in g["causal_assertions"]
                              if c.get("local_id") != "c1"]
    changelog["final_rulings"].append({
        "op": "delete", "split": "test", "ssee_id": "ssee_00999",
        "causal_id": "c1", "detail": "Inhibiting e2->e1",
        "ruling": "删除：机动前概率已越线，抑制时序不成立"})
    checks.append(("test ssee_00999 删 c1", before == 1 and len(g["causal_assertions"]) == 0))

    g = recs["ssee_00519"]
    q = slice_quote(corpus["ssee_00519"]["text"], EV_519)
    g["causal_assertions"].append({
        "local_id": "c1", "cause": "e1", "effect": "e2",
        "class": "PromotingCausalAssertion", "evidence_quote": q,
        "review_source": "Batch9.5 最终裁定（证据扩至 Cosmos 1408 解体+碎片全上下文）"})
    changelog["final_rulings"].append({
        "op": "add", "split": "test", "ssee_id": "ssee_00519",
        "causal_id": "c1", "detail": "Promoting e1->e2",
        "evidence_quote": q,
        "ruling": "补入：证据含 Cosmos 1408 解体与碎片及对 ISS immediate risk，两端点均有依据"})
    checks.append(("test ssee_00519 补 c1 Promoting e1->e2", len(g["causal_assertions"]) == 1))

    g = recs["ssee_00106"]
    q = slice_quote(corpus["ssee_00106"]["text"], EV_106)
    g["causal_assertions"].append({
        "local_id": "c1", "cause": "e2", "effect": "e1",
        "class": "InhibitingCausalAssertion", "evidence_quote": q,
        "review_source": "Batch9.5 最终裁定（证据严格限于两次实际规避机动）"})
    changelog["final_rulings"].append({
        "op": "add", "split": "test", "ssee_id": "ssee_00106",
        "causal_id": "c1", "detail": "Inhibiting e2->e1",
        "evidence_quote": q,
        "ruling": "补入：证据仅覆盖两次已实施 CAM，乘员撤离不并入"})
    checks.append(("test ssee_00106 补 c1 Inhibiting e2->e1", len(g["causal_assertions"]) == 1))

    g = recs["ssee_00201"]
    e3 = next(e for e in g["events"] if e["local_id"] == "e3")
    assert (e3.get("slots") or {}).get("hasSecondaryObject") == "o4", "e3.hasSecondaryObject!=o4"
    q = slice_quote(corpus["ssee_00201"]["text"], EV_201)
    g["causal_assertions"].append({
        "local_id": "c1", "cause": "e1", "effect": "e3",
        "class": "IndirectCausalAssertion", "evidence_quote": q,
        "review_source": "Batch9.5 最终裁定（仅连 e3 不连 e4；e3.hasSecondaryObject=o4=first fragment）"})
    changelog["final_rulings"].append({
        "op": "add", "split": "test", "ssee_id": "ssee_00201",
        "causal_id": "c1", "detail": "Indirect e1->e3",
        "evidence_quote": q,
        "ruling": "补入：1996 HAPS 解体产生第一块碎片（o4/SSN 40241）并参与潜在交会；不连 e4"})
    checks.append(("test ssee_00201 补 c1 Indirect e1->e3（核验 o4）",
                   len(g["causal_assertions"]) == 1
                   and g["causal_assertions"][0]["effect"] == "e3"))

    n_test = len(order)
    n_test_ca = sum(len(recs[s].get("causal_assertions", [])) for s in order)
    with open(G11 / "gold_test_v1_1.jsonl", "w", encoding="utf-8") as f:
        for s in order:
            f.write(json.dumps(recs[s], ensure_ascii=False) + "\n")

    # ---- dev ----
    recs, order = load("dev")
    g = recs["ssee_00629"]
    q2 = slice_quote(corpus["ssee_00629"]["text"], EV_629_E2)
    assert "continue to pose threats" not in q2, "e2 证据违规复用"
    g["events"].append({
        "local_id": "e2", "class": "FragmentationEvent",
        "evidence_quote": q2, "slots": {},
        "review_source": "v1.1 新增事件端点（FY-1C 解体，含 FY-1C+breakup 图注证据）"})
    g["causal_assertions"].append({
        "local_id": "c1", "cause": "e2", "effect": "e1",
        "class": "PromotingCausalAssertion",
        "evidence_quote": slice_quote(corpus["ssee_00629"]["text"],
                                      "More than 3000 cataloged debris from Fengyun-1C continue to pose threats to space operations"),
        "review_source": "Batch9.5 最终裁定"})
    changelog["final_rulings"].append({
        "op": "add_event+add_causal", "split": "dev", "ssee_id": "ssee_00629",
        "new_event": {"local_id": "e2", "class": "FragmentationEvent",
                      "evidence_quote": q2},
        "causal_id": "c1", "detail": "Promoting e2->e1",
        "ruling": "补入：e2 证据含 FY-1C 与 breakup（禁复用 pose threats 句）"})
    checks.append(("dev ssee_00629 新增 e2(Fragmentation)+c1 Promoting",
                   any(e["local_id"] == "e2" and e["class"] == "FragmentationEvent"
                       for e in g["events"]) and len(g["causal_assertions"]) == 1))

    g = recs["ssee_00263"]
    q3 = slice_quote(corpus["ssee_00263"]["text"], EV_263_E3)
    g["events"].append({
        "local_id": "e3", "class": "CollisionRiskEvent",
        "evidence_quote": q3, "slots": {},
        "review_source": "v1.1 新增事件端点（FY-1C 碎片碰撞风险）"})
    g["causal_assertions"].append({
        "local_id": "c1", "cause": "e1", "effect": "e3",
        "class": "InhibitingCausalAssertion", "evidence_quote": q3,
        "review_source": "Batch9.5 最终裁定（证据含避开 FY-1C 碰撞机动+2012-01 ISS 机动两句）"})
    changelog["final_rulings"].append({
        "op": "add_event+add_causal", "split": "dev", "ssee_id": "ssee_00263",
        "new_event": {"local_id": "e3", "class": "CollisionRiskEvent",
                      "evidence_quote": q3},
        "causal_id": "c1", "detail": "Inhibiting e1->e3",
        "ruling": "补入：证据同时含避开 FY-1C 碎片碰撞与 2012-01 ISS 实施机动两句"})
    checks.append(("dev ssee_00263 新增 e3(CollisionRisk)+c1 Inhibiting",
                   any(e["local_id"] == "e3" and e["class"] == "CollisionRiskEvent"
                       for e in g["events"]) and len(g["causal_assertions"]) == 1))

    n_dev = len(order)
    n_dev_ca = sum(len(recs[s].get("causal_assertions", [])) for s in order)
    with open(G11 / "gold_dev_v1_1.jsonl", "w", encoding="utf-8") as f:
        for s in order:
            f.write(json.dumps(recs[s], ensure_ascii=False) + "\n")

    # ---- uncertain candidates ----
    uncertain = {
        "policy": "保留归因来源与不确定性，排除于主评分集（不计入 v1.1 gold）",
        "candidates": [
            {"split": "dev", "ssee_id": "ssee_00038",
             "claim": "2009 通量跃升 likely a result of 双星碰撞（Iridium 33/Cosmos 2251）",
             "attribution_source": "原文 likely a result of 措辞（带置信度）",
             "uncertainty": "是否接纳带置信度的环境变化事件待仲裁"},
            {"split": "dev", "ssee_id": "ssee_00797",
             "claim": "Cosmos 1275 碎裂归因电池碎裂，原因端→e1 Direct",
             "attribution_source": "报告措辞 is assessed ... to have been caused by（带来源归因）",
             "uncertainty": "是否接纳带来源的归因待仲裁"}]}
    (G11 / "uncertain_candidates_v1_1.json").write_text(
        json.dumps(uncertain, ensure_ascii=False, indent=1), encoding="utf-8")
    changelog["uncertain_candidates"] = "uncertain_candidates_v1_1.json（2 条，排除主集）"
    (G11 / "changelog_v1_to_v1_1.json").write_text(
        json.dumps(changelog, ensure_ascii=False, indent=1), encoding="utf-8")

    checks.append((f"Test 段数 {n_test} == 233", n_test == 233))
    checks.append((f"Test 因果 {n_test_ca} == 14", n_test_ca == 14))
    checks.append((f"Dev 段数 {n_dev} == 116", n_dev == 116))
    checks.append((f"Dev 因果 {n_dev_ca} == 14", n_dev_ca == 14))
    return checks


# ---------------- 重算 ----------------

def load_pred_dir(d: Path):
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        out[r.get("text_id", p.stem)] = r.get("extraction") or r
    return out


def table_a(golds_v1, golds_v11):
    rows = {}
    for name in (["s2g_s%d" % s for s in SEEDS] + ["s2g_14b", "s2g_llama"]):
        d = ROOT / f"outputs/eval_b8/{name}"
        preds = load_pred_dir(d)
        r1 = eval_e2_subset(preds, golds_v1, sorted(golds_v1))
        r2 = eval_e2_subset(preds, golds_v11, sorted(golds_v11))
        rows[name] = {"v1": _e2row(r1), "v11": _e2row(r2)}
    return rows


def _e2row(r):
    cp = r["CausalPair"]
    ta = r["TypeAccuracy-when-endpoints-correct"]
    return {"TP": cp["tp"], "FP": cp["fp"], "FN": cp["fn"],
            "P": cp["P"], "R": cp["R"], "F1": cp["F1"],
            "type_correct": ta["correct"], "type_total": ta["total"],
            "type_acc": ta["acc"]}


def table_b(golds_v1, golds_v11):
    import time_stage_lib as tsl
    texts = tsl.load_texts()
    stages = ["C", "E", "E-Time", "E-Time+", "F", "F-Time", "F-Time+"]
    rows = {}
    for stg in stages:
        agg = {"n_pairs": 0, "comparable": 0, "indeterminate": 0,
               "r9": 0, "viol": 0}
        m1 = {"pt": 0, "pf": 0, "f1": []}
        m2 = {"pt": 0, "pf": 0, "f1": [], "tt": 0, "tf1": []}
        for s in SEEDS:
            r = stage_row(s, stg, golds_v1)
            agg["n_pairs"] += r["n_pairs"]
            agg["comparable"] += r["comparable"]
            agg["indeterminate"] += r["indeterminate"]
            agg["r9"] += (r["r9_dropped"] or 0)
            agg["viol"] += r["viol"]
            m1["pt"] += r["pair_tp"]; m1["pf"] += r["pair_fp"]
            m1["f1"].append(r["pair_F1"])
            r2 = stage_row(s, stg, golds_v11)
            m2["pt"] += r2["pair_tp"]; m2["pf"] += r2["pair_fp"]
            m2["f1"].append(r2["pair_F1"])
            m2["tt"] += r2["typed_tp"]; m2["tf1"].append(r2["typed_F1"])
        import statistics as st
        rows[stg] = {
            **agg,
            "v1_pair_tp": m1["pt"], "v1_pair_fp": m1["pf"],
            "v1_pair_F1": round(st.mean(m1["f1"]), 4),
            "v11_pair_tp": m2["pt"], "v11_pair_fp": m2["pf"],
            "v11_pair_F1": round(st.mean(m2["f1"]), 4),
            "v11_typed_tp": m2["tt"],
            "v11_typed_F1": round(st.mean(m2["tf1"]), 4)}
    return rows


def main():
    B95.mkdir(parents=True, exist_ok=True)
    G11.mkdir(parents=True, exist_ok=True)
    checks = build_gold_v11()
    print("== 入库自检 ==", flush=True)
    all_ok = True
    for name, ok in checks:
        print(f"  [{'OK' if ok else 'FAIL'}] {name}")
        all_ok &= ok
    assert all_ok, "自检未通过"
    (B95 / "T1_FROZEN").touch()

    golds_v1 = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    golds_v11 = load_gold(G11 / "gold_test_v1_1.jsonl")
    ta = table_a(golds_v1, golds_v11)
    tb = table_b(golds_v1, golds_v11)
    (B95 / "t95_table_a.json").write_text(
        json.dumps(ta, ensure_ascii=False, indent=1), encoding="utf-8")
    (B95 / "t95_table_b.json").write_text(
        json.dumps(tb, ensure_ascii=False, indent=1), encoding="utf-8")
    (B95 / "T1_RESCORE_DONE").touch()
    print("== 表 A ==", flush=True)
    for k, v in ta.items():
        print(f"  {k}: v1 {v['v1']['TP']}/{v['v1']['FP']}/{v['v1']['F1']:.4f}"
              f" | v1.1 {v['v11']['TP']}/{v['v11']['FP']}/{v['v11']['F1']:.4f}"
              f" 类型 {v['v1']['type_correct']}/{v['v1']['type_total']}"
              f"→{v['v11']['type_correct']}/{v['v11']['type_total']}")
    print("== 表 B ==", flush=True)
    for k, v in tb.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
