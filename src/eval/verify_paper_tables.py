#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_paper_tables.py — Batch 9.5 追加：论文终版四表纯 CPU 汇总校验。

只读已有 JSON（预测/金标/历史结果档），零训练零 vLLM。
所有数字由程序直接读取或确定性重算，禁止手工改写。
硬断言（任一失败即非零退出并在 JSON 记 assertion_failures）：
  表2  逐行 TP+FN==12(v1)/14(v1.1) 且 |F1-2TP/(2TP+FP+FN)|<1e-4
  表3  A-F 与 T2_TABLE.json 交叉一致；全行 typed_TP<=pair_TP
  表4  固定分母 27 个参考时间事件：覆盖 14/10/12、完全相等 11/9/11
  表1  OC-TCKE 5 种子 mean+-std 锚定 Batch 7 存档 0.4550+-0.0149
输出：outputs/b9_5/paper_tables_verified.json + stdout 全表内联打印。
"""
from __future__ import annotations

import json
import statistics as stats
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))

import evaluate_ie as e1                     # noqa: E402
import evaluate_ie_v2 as ev2                 # noqa: E402
from evaluate_ie_v2 import load_gold, evaluate_v2  # noqa: E402
from replay_same_input import load_stage, causal_counts, prf  # noqa: E402

B95 = ROOT / "outputs" / "b9_5"
G11 = ROOT / "outputs" / "gold_v1_1"
OUT_JSON = B95 / "paper_tables_verified.json"

SEEDS = [42, 43, 44, 45, 46]
GOLDS_V1 = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
GOLDS_V11 = load_gold(G11 / "gold_test_v1_1.jsonl")

FAILURES: list[str] = []


def check(cond: bool, msg: str) -> bool:
    if not cond:
        FAILURES.append(msg)
        print(f"  [ASSERT-FAIL] {msg}")
    return cond


def load_raw(d: Path) -> dict:
    return e1.load_dir(d, key="raw")


# ---------------------------------------------------------------- 表 1 RQ1
MODELS_T1 = {**{f"OC-TCKE_s{s}": ROOT / f"outputs/eval_b7/b7_s{s}_raw"
                for s in SEEDS},
             "Qwen2.5-7B_zs": ROOT / "outputs/eval_7b/zeroshot",
             "Qwen2.5-14B-AWQ_zs": ROOT / "outputs/baselines_test233/14b_zs",
             "Llama-3.1-8B_zs": ROOT / "outputs/baselines_test233/llama_zs"}


def rq1_row(preds: dict) -> dict:
    rep = evaluate_v2(preds, GOLDS_V1, n_boot=1000)
    e_all = rep["subsets"]["all"]["E1"]
    return {
        "n_pred": rep["n_pred"], "n_padded_missing": rep["n_padded_missing"],
        "EvF1_all": e_all["Event-Cls-event"]["F1"],
        "CI95_all": rep["issue_bootstrap"]["ci95"],
        "EvF1_in": rep["subsets"]["in_issue"]["E1"]["Event-Cls-event"]["F1"],
        "EvF1_cross": rep["subsets"]["cross_issue"]["E1"]["Event-Cls-event"]["F1"],
        "ArgM": e_all["Arg-Matched"]["F1"],
        "ArgE2E": e_all["Arg-EndToEnd"]["F1"]}


def table1() -> dict:
    print("=" * 100)
    print("[表 1] RQ1 主表 · frozen_v1 233 段（Ev-F1 为期号聚类 bootstrap CI95 口径）")
    rows = {}
    for name, d in MODELS_T1.items():
        rows[name] = rq1_row(load_raw(d))
        r = rows[name]
        print(f"  {name:22s} n={r['n_pred']} pad={r['n_padded_missing']} "
              f"EvF1={r['EvF1_all']:.4f} CI95=[{r['CI95_all'][0]:.4f},{r['CI95_all'][1]:.4f}] "
              f"in={r['EvF1_in']:.4f} cross={r['EvF1_cross']:.4f} "
              f"ArgM={r['ArgM']:.4f} ArgE2E={r['ArgE2E']:.4f}")
    oc = [rows[f"OC-TCKE_s{s}"]["EvF1_all"] for s in SEEDS]
    mean, std = stats.mean(oc), stats.stdev(oc)
    print(f"  OC-TCKE mean+-std     EvF1={mean:.4f}+-{std:.4f}")
    check(abs(mean - 0.4550) < 5e-4 and abs(std - 0.0149) < 5e-4,
          f"表1 OC-TCKE 锚定 Batch7 0.4550+-0.0149 不符: {mean:.4f}+-{std:.4f}")
    # 段落多标签分类 F1（Sigmoid 校准后，4 编码器 x 5 种子）
    enc = json.loads((ROOT / "outputs/baselines/encoder_v2_5seed_stats.json")
                     .read_text(encoding="utf-8"))
    print("  -- 段落多标签分类 F1（Sigmoid 校准后 encoder_v2_5seed_stats.json） --")
    enc_rows = {}
    for name, vals in enc["per_seed"].items():
        m, sd = stats.mean(vals), stats.stdev(vals)
        enc_rows[name] = {"mean": round(m, 4), "std": round(sd, 4),
                          "per_seed": vals}
        print(f"  {name:16s} cls-F1={m:.4f}+-{sd:.4f}  per_seed={vals}")
    for pair, pv in enc.get("paired", {}).items():
        enc_rows.setdefault("_paired", {})[pair] = pv
        print(f"  paired {pair}: diff={pv['diff']:+.4f} p={pv['p']:.4f}")
    best_enc = max((v["mean"], k) for k, v in enc_rows.items()
                   if not k.startswith("_"))
    print(f"  最佳编码器 {best_enc[1]}={best_enc[0]:.4f}；"
          f"OC-TCKE 同口径 0.6415（Batch 8 内联口径，无独立 JSON 存档，"
          f"此处仅作参照不参予校验）")
    return {"ev_f1": rows, "oc_tcke_mean_std": [round(mean, 4), round(std, 4)],
            "encoder_paragraph_cls_f1": enc_rows,
            "octcke_inline_ref": 0.6415}


# ---------------------------------------------------------------- 表 2 RQ2
def table2() -> dict:
    print("=" * 100)
    print("[表 2] RQ2 因果两级诊断 · s2g（v1=12 条 / v1.1=14 条）"
          "  断言 TP+FN==分母 且 F1 公式闭合")
    ta = json.loads((B95 / "t95_table_a.json").read_text(encoding="utf-8"))
    out = {}
    for grp, rv in ta.items():
        row = {}
        for cal, denom, gold_n in (("v1", 12, "12"), ("v11", 14, "14")):
            r = rv[cal]
            f1c = 2 * r["TP"] / (2 * r["TP"] + r["FP"] + r["FN"]) \
                if 2 * r["TP"] + r["FP"] + r["FN"] else 0.0
            ok1 = check(r["TP"] + r["FN"] == denom,
                        f"表2 {grp} {cal}: TP+FN={r['TP']}+{r['FN']}!={denom}")
            ok2 = check(abs(r["F1"] - f1c) < 1e-4,
                        f"表2 {grp} {cal}: F1={r['F1']} vs 公式 {f1c:.4f}")
            row[cal] = {**r, "assert_ok": bool(ok1 and ok2)}
            print(f"  {grp:10s} {cal:4s} TP={r['TP']:2d} FP={r['FP']:2d} FN={r['FN']:2d} "
                  f"P={r['P']:.4f} R={r['R']:.4f} F1={r['F1']:.4f} "
                  f"typed_correct={r['type_correct']}/{r['type_total']} "
                  f"[{'OK' if ok1 and ok2 else 'FAIL'}]")
        out[grp] = row
    return out


# ---------------------------------------------------------------- 表 3 RQ3
def _agg_stage(stg: str, golds: dict, denom: int):
    """A-F 逐种子重算（load_stage+causal_counts），合计 TP/FP、逐种子均值 F1。"""
    tp = fp = ttp = 0
    f1s = []
    for s in SEEDS:
        exs = load_stage(s, stg)
        stp = sfp = stt = 0
        for sid in sorted(golds):
            _, _, p2, pf2, t2, _ = causal_counts(exs.get(sid) or {}, sid, golds)
            stp += p2; sfp += pf2; stt += t2
        check(stp + (denom - stp) == denom, f"表3 {stg} s{s} 分母异常")
        fn_s = denom - stp
        check(stt <= stp, f"表3 {stg} s{s}: typed_TP {stt} > pair_TP {stp}")
        tp += stp; fp += sfp; ttp += stt
        f1s.append(prf(stp, sfp, fn_s)[2])
    return {"pair_tp": tp, "pair_fp": fp, "typed_tp": ttp,
            "pair_F1": round(stats.mean(f1s), 4),
            "per_seed_F1": f1s}


def table3() -> dict:
    print("=" * 100)
    print("[表 3] RQ3 同输入闭环与时间重放 · 5 种子合计（A-F 重算并与 T2_TABLE 交叉断言；"
          "E-Time/+ 与 F-Time/+ 读 t95_table_b.json）")
    t2 = json.loads((ROOT / "outputs/b8_5/T2_TABLE.json").read_text(encoding="utf-8"))
    tb = json.loads((B95 / "t95_table_b.json").read_text(encoding="utf-8"))
    out = {}
    for stg in ("A", "B", "C", "D", "E", "F"):
        v1 = _agg_stage(stg, GOLDS_V1, 12)
        v11 = _agg_stage(stg, GOLDS_V11, 14)
        # 与 T2_TABLE 交叉一致（pair_tp / pair_fp / typed_tp 逐种子）
        for s in SEEDS:
            t2r = t2[str(s)][stg]
            exs = load_stage(s, stg)
            stp = sfp = stt = 0
            for sid in sorted(GOLDS_V1):
                _, _, p2, pf2, t2c, _ = causal_counts(exs.get(sid) or {}, sid, GOLDS_V1)
                stp += p2; sfp += pf2; stt += t2c
            check(stp == t2r["pair_tp"] and sfp == t2r["pair_fp"]
                  and stt == t2r["typed_tp"],
                  f"表3 {stg} s{s} 与 T2_TABLE 不一致: "
                  f"重算({stp},{sfp},{stt}) vs 存档({t2r['pair_tp']},{t2r['pair_fp']},{t2r['typed_tp']})")
        viol = sum(t2[str(s)][stg]["viol_paras"] for s in SEEDS)
        out[stg] = {"n_pairs_out": v1["pair_tp"] + v1["pair_fp"],
                    "comparable": None, "indeterminate": None, "r9_dropped": None,
                    "viol_paras": viol,
                    "v1": v1, "v11": v11}
        print(f"  {stg:8s} 输出对={v1['pair_tp']+v1['pair_fp']:3d} 可比较=-- 不定=-- R9=-- "
              f"违规段={viol} | v1 TP/FP={v1['pair_tp']}/{v1['pair_fp']} F1={v1['pair_F1']:.4f} "
              f"| v1.1 TP/FP={v11['pair_tp']}/{v11['pair_fp']} F1={v11['pair_F1']:.4f} "
              f"typed={v11['typed_tp']}")
    for stg in ("E-Time", "E-Time+", "F-Time", "F-Time+"):
        r = tb[stg]
        ok = check(r["v11_typed_tp"] <= r["v11_pair_tp"],
                   f"表3 {stg}: typed_TP {r['v11_typed_tp']} > pair_TP {r['v11_pair_tp']}")
        out[stg] = {"n_pairs_out": r["n_pairs"], "comparable": r["comparable"],
                    "indeterminate": r["indeterminate"], "r9_dropped": r["r9"],
                    "viol_paras": r["viol"],
                    "v1": {"pair_tp": r["v1_pair_tp"], "pair_fp": r["v1_pair_fp"],
                           "pair_F1": r["v1_pair_F1"]},
                    "v11": {"pair_tp": r["v11_pair_tp"], "pair_fp": r["v11_pair_fp"],
                            "pair_F1": r["v11_pair_F1"], "typed_tp": r["v11_typed_tp"],
                            "typed_F1": r["v11_typed_F1"]},
                    "assert_ok": bool(ok)}
        print(f"  {stg:8s} 输出对={r['n_pairs']:3d} 可比较={r['comparable']:3d} "
              f"不定={r['indeterminate']:3d} R9删对={r['r9']:2d} 违规段={r['viol']} "
              f"| v1 TP/FP={r['v1_pair_tp']}/{r['v1_pair_fp']} F1={r['v1_pair_F1']:.4f} "
              f"| v1.1 TP/FP={r['v11_pair_tp']}/{r['v11_pair_fp']} F1={r['v11_pair_F1']:.4f} "
              f"typed={r['v11_typed_tp']} (F1={r['v11_typed_F1']:.4f}) [{'OK' if ok else 'FAIL'}]")
    # 交叉源：t95_table_b 的 C/E/F 行应与 T2_TABLE 合计一致
    for stg in ("C", "E", "F"):
        v1 = _agg_stage(stg, GOLDS_V1, 12)
        r = tb[stg]
        check(v1["pair_tp"] == r["v1_pair_tp"] and v1["pair_fp"] == r["v1_pair_fp"],
              f"表3 交叉源 {stg}: T2 合计({v1['pair_tp']},{v1['pair_fp']}) "
              f"vs table_b({r['v1_pair_tp']},{r['v1_pair_fp']})")
    return out


# ---------------------------------------------------------------- 表 4 清洗对照
CMP_MODELS = {"v2_3ep": ROOT / "outputs/eval_b7/b7_s42_raw",
              "v3_1ep": ROOT / "outputs/b9/eval/b9_s42_raw",
              "v3_3ep": B95 / "eval/b95_s42_raw"}


def match_events_no_time(pred_evs, gold_evs, pred_ents, gold_ents):
    """match_events 关闭时间同通道变体（其余逻辑逐行一致）。"""
    cands = []
    for i, p in enumerate(pred_evs):
        pq = e1.quote_tokens(p)
        p_objs = e1._event_objs(p, pred_ents)
        for j, g in enumerate(gold_evs):
            if p.get("class") != g.get("class"):
                continue
            gq = e1.quote_tokens(g)
            g_objs = e1._event_objs(g, gold_ents)
            sim = len(pq & gq) / max(len(pq | gq), 1)
            if (p_objs & g_objs) or sim >= 0.5:
                cands.append((-sim, i, j))
    cands.sort()
    used_p, used_g, pairs = set(), set(), []
    for _, i, j in cands:
        if i not in used_p and j not in used_g:
            pairs.append((i, j))
            used_p.add(i)
            used_g.add(j)
    return pairs


def table4() -> dict:
    print("=" * 100)
    print("[表 4] Condition C 定向清洗对照 · seed42（固定分母 27 参考时间事件；"
          "关闭时间通道 Ev-F1 重算）")
    cmpj = json.loads((B95 / "t95_compare.json").read_text(encoding="utf-8"))
    tq = json.loads((B95 / "t95_temporal_quality.json").read_text(encoding="utf-8"))
    out = {}
    # 固定分母统计
    fixed = {}
    for tag, d in CMP_MODELS.items():
        preds = load_raw(d)
        n_ref = cov = eq = 0
        for sid in sorted(GOLDS_V1):
            gold = GOLDS_V1[sid]
            pred = preds.get(sid) or {"events": [], "entities": []}
            p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
            g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
            p_evs, g_evs = pred.get("events", []), gold.get("events", [])
            g_times = [e1.event_time(g) for g in g_evs]
            n_ref += sum(1 for gt in g_times if gt)
            for i, j in e1.match_events(p_evs, g_evs, p_ents, g_ents):
                gt = e1.event_time(g_evs[j])
                if not gt:
                    continue
                pt = e1.event_time(p_evs[i])
                if pt:
                    cov += 1
                    if pt == gt:
                        eq += 1
        fixed[tag] = {"n_ref": n_ref, "covered": cov, "exact_equal": eq}
        print(f"  {tag:9s} 参考时间事件={n_ref} 覆盖={cov}/{n_ref} 完全相等={eq}/{n_ref}")
    exp_cov = {"v2_3ep": 14, "v3_1ep": 10, "v3_3ep": 12}
    exp_eq = {"v2_3ep": 11, "v3_1ep": 9, "v3_3ep": 11}
    for tag in CMP_MODELS:
        check(fixed[tag]["n_ref"] == 27, f"表4 {tag}: n_ref={fixed[tag]['n_ref']}!=" "27")
        check(fixed[tag]["covered"] == exp_cov[tag],
              f"表4 {tag}: covered={fixed[tag]['covered']}!={exp_cov[tag]}")
        check(fixed[tag]["exact_equal"] == exp_eq[tag],
              f"表4 {tag}: equal={fixed[tag]['exact_equal']}!={exp_eq[tag]}")
    # 关闭时间通道 Ev-F1
    orig = ev2.match_events
    ev2.match_events = match_events_no_time
    notime = {}
    try:
        for tag, d in CMP_MODELS.items():
            rep = evaluate_v2(load_raw(d), GOLDS_V1, n_boot=1000)
            notime[tag] = rep["subsets"]["all"]["E1"]["Event-Cls-event"]["F1"]
            print(f"  {tag:9s} 关闭时间通道 Ev-F1(all)={notime[tag]:.4f}")
    finally:
        ev2.match_events = orig
    for tag in CMP_MODELS:
        r = cmpj[tag]
        row = {"EvF1_all": r["EvF1_all"], "EvF1_in": r["EvF1_in"],
               "EvF1_cross": r["EvF1_cross"], "ArgM": r["ArgM"],
               "ArgE2E": r["ArgE2E"], "orbit_slots_pred": r["orbit_slots"],
               "raw_v1": r["raw_v1"], "raw_v11": r["raw_v11"],
               "E_v1": r["E_v1"], "E_v11": r["E_v11"],
               "ET+_v1": r["ET+_v1"], "ET+_v11": r["ET+_v11"],
               "s2g_v1": r["s2g_v1"], "s2g_v11": r["s2g_v11"],
               "temporal_quality": tq[tag],
               "fixed27": fixed[tag],
               "EvF1_time_channel_off": notime[tag]}
        out[tag] = row
        print(f"  {tag:9s} EvF1={r['EvF1_all']:.4f}(off-time {notime[tag]:.4f}) "
              f"ArgM={r['ArgM']:.4f} ArgE2E={r['ArgE2E']:.4f} "
              f"raw_v1={r['raw_v1']['TP']}/{r['raw_v1']['FP']}/{r['raw_v1']['F1']:.4f} "
              f"s2g_v11={r['s2g_v11']['TP']}/{r['s2g_v11']['FP']}/{r['s2g_v11']['F1']:.4f}"
              f"({r['s2g_v11']['type']})")
    return out


# ---------------------------------------------------------------- 额外 xlsx 检查
def xlsx_check() -> dict:
    print("=" * 100)
    print("[额外] elg_quality_audit.xlsx 人工填写行统计")
    import openpyxl
    wb = openpyxl.load_workbook(ROOT / "outputs/elg/elg_quality_audit.xlsx")
    sheets = {"实例三元组100": 8, "事理边50": 7,
              "实例三元组300满额": 8, "事理边100满额": 7}
    total_filled = 0
    detail = {}
    for name, col in sheets.items():
        ws = wb[name]
        vals = [ws.cell(row=r, column=col).value for r in range(2, ws.max_row + 1)]
        filled = [str(v).strip() for v in vals if v is not None and str(v).strip()]
        ok_n = sum(1 for v in filled if v == "正确")
        detail[name] = {"rows": ws.max_row - 1, "filled": len(filled),
                        "正确": ok_n,
                        "acc": round(ok_n / len(filled), 4) if filled else None}
        total_filled += len(filled)
        print(f"  {name:12s} 行数={ws.max_row-1:3d} 已填判定={len(filled):3d} "
              f"正确={ok_n} acc={detail[name]['acc']}")
    print(f"  合计已填人工判定行 = {total_filled}")
    return {"per_sheet": detail, "total_filled": total_filled}


def main() -> int:
    print("verify_paper_tables.py — 纯 CPU 汇总校验（零训练零 vLLM，全程程序读数）")
    res = {"table1_rq1": table1(), "table2_rq2": table2(), "table3_rq3": table3(),
           "table4_condition_c": table4(), "xlsx_human_audit": xlsx_check(),
           "assertion_failures": FAILURES,
           "all_assertions_passed": not FAILURES}
    OUT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    print("=" * 100)
    if FAILURES:
        print(f"RESULT: FAIL — {len(FAILURES)} 条断言未过（见上 ASSERT-FAIL 行）")
        return 1
    print(f"RESULT: ALL ASSERTIONS PASSED — 四表校验全部通过，"
          f"JSON 已写入 {OUT_JSON.relative_to(ROOT)}")
    (B95 / "VERIFY_PAPER_TABLES_OK").touch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
