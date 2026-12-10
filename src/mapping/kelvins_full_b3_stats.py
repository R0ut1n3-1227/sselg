#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kelvins_full_b3_stats.py — Batch 3 任务 3：全量 Kelvins B3 批处理与阈值扫描

R5-R8 态势分类（与 tc_sssao_rules.ttl 语义逐条对应）：
  Normal:    pc ≤ θA            且 miss ≥ hbr
  Attention: θA < pc ≤ θM       且 miss ≥ hbr
  Warning:   (pc > θM 且 miss ≥ hbr) 或 (pc ≤ θM 且 miss < hbr)
  Dangerous: pc > θM            且 miss < hbr
B3 相邻快照联边（相同 event_key，按 time_to_tca 降序 = 发生时间升序；时间并列组
之间全连接交叉对，与 SPARQL 的严格 t1<t2 + NOT EXISTS 中间快照语义一致）：
  r1<r2 → transitsTo（且 r1=2,r2=3 时 +degradesTo）；r1>r2 → transitsTo + recoversTo。

步骤：① 在 Batch 2 的 100 个分层事件上与 pySHACL 正式入口结果逐事件核对；
② 全量 13,154 事件基线统计（含 4×4 转移计数/条件概率矩阵）；
③ θM ∈ {1e-4,1e-5,1e-6} 敏感性扫描；
④ 若出现真实 Dangerous→degradesTo，抽 ≤5 个真实事件按对应 θM 配置跑
   pySHACL 正式入口验证（内存中改配置，不动 TC-SSSAO 文件）。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CSV = ROOT / "data" / "raw" / "tcsssao_esa_cdm" / "processed" / "esa_train_normalized.csv.gz"
OUT = ROOT / "outputs" / "kelvins_full"
STATES = ["Normal", "Attention", "Warning", "Dangerous"]
RANK = {s: i for i, s in enumerate(STATES)}


def classify(pc, miss, hbr, th_a, th_m):
    """向量化 R5-R8。"""
    cond_danger = (pc > th_m) & (miss < hbr)
    cond_warn = ((pc > th_m) & (miss >= hbr)) | ((pc <= th_m) & (miss < hbr))
    cond_att = (pc > th_a) & (pc <= th_m) & (miss >= hbr)
    out = np.select([cond_danger, cond_warn, cond_att],
                    ["Dangerous", "Warning", "Attention"], default="Normal")
    return out


def b3_stats(df: pd.DataFrame, state_col: str):
    """每事件 B3 边计数 + 4×4 相邻转移计数矩阵（并列时间组交叉对）。"""
    n_trans = n_degr = n_recov = 0
    mat = np.zeros((4, 4), dtype=np.int64)
    per_event = {}
    for ek, sub in df.groupby("event_key", sort=False):
        sub = sub.sort_values("time_to_tca", ascending=False)
        ranks = sub[state_col].map(RANK).to_numpy()
        times = sub["time_to_tca"].to_numpy()
        t_count = d_count = r_count = 0
        # 按并列时间分组（time_to_tca 相等 → t_occ 相等）
        i = 0
        n = len(sub)
        prev_group = None  # list of ranks
        while i < n:
            j = i
            while j + 1 < n and times[j + 1] == times[i]:
                j += 1
            cur_group = ranks[i:j + 1]
            if prev_group is not None:
                for r1 in prev_group:
                    for r2 in cur_group:
                        mat[r1, r2] += 1
                        if r1 < r2:
                            t_count += 1
                            if r1 == 2 and r2 == 3:
                                d_count += 1
                        elif r1 > r2:
                            t_count += 1
                            r_count += 1
            prev_group = cur_group
            i = j + 1
        n_trans += t_count
        n_degr += d_count
        n_recov += r_count
        per_event[int(ek)] = {"transitsTo": t_count, "degradesTo": d_count,
                              "recoversTo": r_count,
                              "state_counts": dict(Counter(sub[state_col]))}
    return {"transitsTo": n_trans, "degradesTo": n_degr, "recoversTo": n_recov,
            "matrix": mat, "per_event": per_event}


def state_distribution(df, col):
    c = Counter(df[col])
    return {s: int(c.get(s, 0)) for s in STATES}


def cross_check_100(per_event: dict) -> dict:
    """与 Batch 2 pySHACL 正式入口结果逐事件核对。"""
    ref = json.load(open(ROOT / "outputs" / "kelvins_b3" / "kelvins_b3_results.json"))
    ok_state = ok_b3 = 0
    mismatches = []
    for r in ref:
        ek = r["event_key"]
        mine = per_event.get(ek)
        if mine is None:
            mismatches.append({"event_key": ek, "error": "missing"})
            continue
        der = r["derived_state_instances"]
        ref_states = {"Normal": der.get("NormalSituationState", 0),
                      "Attention": der.get("AttentionSituationState", 0),
                      "Warning": der.get("WarningSituationState", 0),
                      "Dangerous": der.get("DangerousSituationState", 0)}
        mine_states = {s: mine["state_counts"].get(s, 0) for s in STATES}
        s_ok = ref_states == mine_states
        b_ok = (r["b3_transitsTo"] == mine["transitsTo"]
                and r["b3_degradesTo"] == mine["degradesTo"]
                and r["b3_recoversTo"] == mine["recoversTo"])
        ok_state += s_ok
        ok_b3 += b_ok
        if not (s_ok and b_ok):
            mismatches.append({"event_key": ek, "ref_states": ref_states,
                               "mine_states": mine_states,
                               "ref_b3": [r["b3_transitsTo"], r["b3_degradesTo"], r["b3_recoversTo"]],
                               "mine_b3": [mine["transitsTo"], mine["degradesTo"], mine["recoversTo"]]})
    return {"n_events": len(ref), "state_match": ok_state, "b3_match": ok_b3,
            "mismatches": mismatches[:10],
            "total_snapshots_ref": sum(sum({"Normal": r["derived_state_instances"].get("NormalSituationState", 0),
                                            "Attention": r["derived_state_instances"].get("AttentionSituationState", 0),
                                            "Warning": r["derived_state_instances"].get("WarningSituationState", 0),
                                            "Dangerous": r["derived_state_instances"].get("DangerousSituationState", 0)}.values())
                                       for r in ref)}


def pyshacl_verify_dangerous(df: pd.DataFrame, theta_m: float, max_events: int = 5) -> list[dict]:
    """对含 Warning→Dangerous 相邻转移的真实事件按 θM 配置跑正式入口。"""
    sys.path.insert(0, str(ROOT / "TC-SSSAO"))
    sys.path.insert(0, str(ROOT / "src" / "mapping"))
    from scripts.utils import shacl_utils
    from scripts.validate.check_rule_input_preflight import require_formal_input
    from kelvins_sample_to_rdf import event_to_graph
    from rdflib import Literal
    from rdflib.namespace import XSD

    # 找候选事件
    cands = []
    for ek, sub in df.groupby("event_key", sort=False):
        sub = sub.sort_values("time_to_tca", ascending=False)
        st = sub["state_sweep"].tolist()
        for a, b in zip(st, st[1:]):
            if a == "Warning" and b == "Dangerous":
                cands.append(int(ek))
                break
        if len(cands) >= max_events:
            break
    # 修改配置（内存中）
    onto = shacl_utils.load_ontology()
    config = shacl_utils.load_rule_config()
    for s in list(config.subjects(shacl_utils.URIRef("https://w3id.org/tc-sssao#mitigationPcThreshold"), None)):
        config.remove((s, shacl_utils.URIRef("https://w3id.org/tc-sssao#mitigationPcThreshold"), None))
        config.add((s, shacl_utils.URIRef("https://w3id.org/tc-sssao#mitigationPcThreshold"),
                    Literal(theta_m, datatype=XSD.float)))
    results = []
    for ek in cands:
        g = event_to_graph(ek, df[df.event_key == ek])
        try:
            require_formal_input(g, config, onto)
            conforms, report, _t, final, iters, adds = shacl_utils._fixed_point(
                g, max_iter=6, extra_shacl_graphs=None, onto=onto, config=config)
            TCNS = "https://w3id.org/tc-sssao#"
            n_degr = len(list(final.triples((None, shacl_utils.URIRef(TCNS + "degradesTo"), None))))
            n_state = {s: len(list(final.triples(
                (None, shacl_utils.RDF_TYPE, shacl_utils.URIRef(TCNS + s + "SituationState")))))
                for s in STATES}
            results.append({"event_key": ek, "preflight": "PASS",
                            "conforms": bool(conforms), "iterations": iters,
                            "degradesTo": n_degr, "state_instances": n_state})
        except Exception as e:  # noqa: BLE001
            results.append({"event_key": ek, "preflight": f"REFUSED: {str(e)[:200]}"})
    return results


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(CSV)
    print(f"[full] {len(df)} 快照, {df.event_key.nunique()} 交会")

    # ---------- ① 100 事件一致性核对（基线 θ） ----------
    df["state_base"] = classify(df.pc, df.miss_distance_km, df.hbr_km, 1e-7, 1e-4)
    base = b3_stats(df, "state_base")
    check = cross_check_100(base["per_event"])
    print(f"[full] 100 事件核对: state {check['state_match']}/{check['n_events']}, "
          f"B3 {check['b3_match']}/{check['n_events']}")
    # 全库快照级：与 normalized state 列一致率
    agree = float((df["state_base"] == df["state"]).mean())
    print(f"[full] 全库快照级 state 复算一致率: {agree*100:.4f}%")

    # 单/多快照交会的 B3 分解
    snap_counts = df.groupby("event_key").size()
    multi = set(snap_counts[snap_counts >= 2].index)
    t_multi = sum(v["transitsTo"] for k, v in base["per_event"].items() if k in multi)
    r_multi = sum(v["recoversTo"] for k, v in base["per_event"].items() if k in multi)
    d_multi = sum(v["degradesTo"] for k, v in base["per_event"].items() if k in multi)

    mat = base["matrix"]
    row_sums = mat.sum(axis=1, keepdims=True)
    prob = np.divide(mat, row_sums, out=np.zeros_like(mat, dtype=float), where=row_sums > 0)

    baseline = {
        "theta_A": 1e-7, "theta_M": 1e-4,
        "n_events": int(df.event_key.nunique()), "n_snapshots": len(df),
        "state_distribution_snapshots": state_distribution(df, "state_base"),
        "b3_totals": {"transitsTo": base["transitsTo"], "degradesTo": base["degradesTo"],
                      "recoversTo": base["recoversTo"]},
        "b3_multi_snapshot_events_only": {"transitsTo": t_multi, "degradesTo": d_multi,
                                          "recoversTo": r_multi,
                                          "n_multi_events": len(multi),
                                          "n_single_events": int((snap_counts == 1).sum())},
        "transition_count_matrix": {"states_order": STATES, "matrix": mat.tolist()},
        "transition_prob_matrix": {"states_order": STATES,
                                   "matrix": [[round(float(p), 4) for p in row] for row in prob]},
        "cross_check_100_vs_pyshacl": check,
        "full_snapshot_state_agreement": agree,
    }

    # ---------- ② θM 扫描 ----------
    sweep = []
    sweep_dfs = {}
    for th_m in (1e-4, 1e-5, 1e-6):
        df["state_sweep"] = classify(df.pc, df.miss_distance_km, df.hbr_km, 1e-7, th_m)
        st = b3_stats(df, "state_sweep")
        sweep.append({
            "theta_M": th_m,
            "state_distribution": state_distribution(df, "state_sweep"),
            "n_miss_lt_hbr": int((df.miss_distance_km < df.hbr_km).sum()),
            "b3": {"transitsTo": st["transitsTo"], "degradesTo": st["degradesTo"],
                   "recoversTo": st["recoversTo"]},
        })
        sweep_dfs[th_m] = df["state_sweep"].copy()
        print(f"[full] θM={th_m:g}: {sweep[-1]['state_distribution']} "
              f"B3={sweep[-1]['b3']} miss<hbr={sweep[-1]['n_miss_lt_hbr']}")

    # ---------- ③ 真实 Dangerous 验证 ----------
    ratio_min = float((df.miss_distance_km / df.hbr_km).min())
    dangerous_verify = {"min_miss_over_hbr": ratio_min, "runs": []}
    for row in sweep:
        if row["b3"]["degradesTo"] > 0:
            th_m = row["theta_M"]
            df["state_sweep"] = sweep_dfs[th_m]
            print(f"[full] θM={th_m:g} 出现真实 Dangerous→degradesTo，抽 ≤5 事件跑正式入口……")
            dangerous_verify["runs"].append(
                {"theta_M": th_m, "events": pyshacl_verify_dangerous(df, th_m)})
            break
    if not dangerous_verify["runs"]:
        print(f"[full] 全库无 miss<hbr（min ratio={ratio_min:.4f}），degradesTo 边界另行标注")

    result = {"baseline": baseline, "theta_M_sweep": sweep,
              "dangerous_verification": dangerous_verify}
    (OUT / "kelvins_full_b3_stats.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[full] -> {OUT}/kelvins_full_b3_stats.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
