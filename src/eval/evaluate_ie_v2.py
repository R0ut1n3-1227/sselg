#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""evaluate_ie_v2.py — Batch 8 诊断评测器（在 evaluate_ie 匹配原语之上落实 4 项口径升级）

1) RQ1 跨期拆解：全量 / In-Issue（已见期号）/ Cross-Issue（未见期号）分别报告
   事件实例 micro-F1、逐类 F1 与各类金标正例数；ApproachEvent 无正例显式标注；
   宏平均注明纳入类别集合。
2) 论元双口径：Matched-Event Arg-F1（仅已匹配事件）与 End-to-End Arg-F1
   （漏检事件的参考论元计 FN、误检事件的预测论元计 FP）；
   专项统计 OrbitManeuverEvent 的 affectsObject/involvesObject 出现次数（Gold vs 预测）。
3) 按期号（Issue-Level）聚类重采样 CI：1,000 次按期号有放回重采样，
   每次重新汇总全局 TP/FP/FN 得 micro-F1，报 95% CI 与逐种子差值 CI。
4) 因果精确计数：所有因果指标直接给出 TP/FP/FN 整数。
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import (  # noqa: E402
    ARG_SLOTS, EVENT_CLASSES_7, CAUSAL_CLASSES_5,
    match_events, obj_key_fair, event_time, prf, _as_list, _event_objs,
)

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
ISSUE_MAP = ROOT / "outputs" / "frozen_v1" / "ssee_id_to_issue.json"


def issue_groups():
    """ssee_id→issue；train 期号集合（已见）；test 期号列表。"""
    sid2issue = json.loads(ISSUE_MAP.read_text(encoding="utf-8"))
    train_iss = set()
    for l in open(CORPUS, encoding="utf-8"):
        r = json.loads(l)
        if r.get("split") == "train":
            train_iss.add(r["issue"])
    return sid2issue, train_iss


def subset_ids(gold_ids, sid2issue, train_iss):
    all_ids = sorted(gold_ids)
    in_issue = [s for s in all_ids if sid2issue.get(s) in train_iss]
    cross = [s for s in all_ids if sid2issue.get(s) not in train_iss]
    return {"all": all_ids, "in_issue": in_issue, "cross_issue": cross}


# ---------------- E1（含双口径论元） ----------------

def eval_e1_subset(preds: dict, golds: dict, ids: list) -> dict:
    lab_tp = lab_fp = lab_fn = 0
    ev_tp = ev_fp = ev_fn = 0
    per_class = {c: [0, 0, 0] for c in EVENT_CLASSES_7}      # tp/fp/fn 实例
    gold_pos = {c: 0 for c in EVENT_CLASSES_7}
    arg_m = [0, 0, 0]   # Matched-Event Arg（slot 级）
    # End-to-End：在 matched 基础上，漏检事件金标论元计 FN、误检事件预测论元计 FP
    e2e_tp = e2e_fp = e2e_fn = 0
    # OrbitManeuverEvent 角色出现统计
    orbit_slot = {("gold", "affectsObject"): 0, ("gold", "involvesObject"): 0,
                  ("pred", "affectsObject"): 0, ("pred", "involvesObject"): 0}

    for sid in ids:
        gold = golds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        pred = preds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        p_lab = {e.get("class") for e in pred.get("events", [])} & set(EVENT_CLASSES_7)
        g_lab = {e.get("class") for e in gold.get("events", [])} & set(EVENT_CLASSES_7)
        lab_tp += len(p_lab & g_lab); lab_fp += len(p_lab - g_lab); lab_fn += len(g_lab - p_lab)
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        p_ents.update({str(e.get("local_id")): e for e in pred.get("events", [])
                       if "Measure" in str(e.get("class"))})
        g_ents.update({str(e.get("local_id")): e for e in gold.get("events", [])
                       if "Measure" in str(e.get("class"))})
        p_evs, g_evs = pred.get("events", []), gold.get("events", [])
        for g in g_evs:
            c = g.get("class")
            if c in gold_pos:
                gold_pos[c] += 1
        pairs = match_events(p_evs, g_evs, p_ents, g_ents)
        matched_p = {i for i, _ in pairs}
        matched_g = {j for _, j in pairs}
        ev_tp += len(pairs)
        ev_fp += len(p_evs) - len(pairs)
        ev_fn += len(g_evs) - len(pairs)
        for i, p in enumerate(p_evs):
            c = p.get("class")
            if c in per_class:
                per_class[c][1 if i not in matched_p else 0] += 0  # tp 在下方统一计
        for i, j in pairs:
            c = g_evs[j].get("class")
            if c in per_class:
                per_class[c][0] += 1
        for i, p in enumerate(p_evs):
            c = p.get("class")
            if c in per_class and i not in matched_p:
                per_class[c][1] += 1
        for j, g in enumerate(g_evs):
            c = g.get("class")
            if c in per_class and j not in matched_g:
                per_class[c][2] += 1
        # 论元双口径
        for i, j in pairs:
            p_args = _slot_args(p_evs[i], p_ents)
            g_args = _slot_args(g_evs[j], g_ents)
            arg_m[0] += len(p_args & g_args)
            arg_m[1] += len(p_args - g_args)
            arg_m[2] += len(g_args - p_args)
            e2e_tp += len(p_args & g_args)
            e2e_fp += len(p_args - g_args)
            e2e_fn += len(g_args - p_args)
        for i, p in enumerate(p_evs):
            if i not in matched_p:
                e2e_fp += len(_slot_args(p, p_ents))
        for j, g in enumerate(g_evs):
            if j not in matched_g:
                e2e_fn += len(_slot_args(g, g_ents))
        # OrbitManeuverEvent 角色出现
        for src, evs, ents in (("gold", g_evs, g_ents), ("pred", p_evs, p_ents)):
            for e in evs:
                if e.get("class") != "OrbitManeuverEvent":
                    continue
                slots = e.get("slots") or {}
                for k in ("affectsObject", "involvesObject"):
                    for x in _as_list(slots.get(k)):
                        if str(x) in ents:
                            orbit_slot[(src, k)] += 1

    included = [c for c in EVENT_CLASSES_7 if gold_pos[c] > 0 or per_class[c][0] + per_class[c][1] > 0]
    per_cls_rep = {}
    for c in EVENT_CLASSES_7:
        rep = prf(*per_class[c])
        rep["gold_positives"] = gold_pos[c]
        if gold_pos[c] == 0 and per_class[c][0] + per_class[c][1] == 0:
            rep["note"] = "无正例"
        per_cls_rep[c] = rep
    macro = [prf(*per_class[c])["F1"] for c in included]
    return {
        "n_paragraphs": len(ids),
        "Event-Cls-para": prf(lab_tp, lab_fp, lab_fn),
        "Event-Cls-event": prf(ev_tp, ev_fp, ev_fn),
        "Event-Cls-per-class": per_cls_rep,
        "Event-Cls-macroF1": round(sum(macro) / len(macro), 4) if macro else 0.0,
        "macro_included_classes": included,
        "Arg-Matched": prf(*arg_m),
        "Arg-EndToEnd": prf(e2e_tp, e2e_fp, e2e_fn),
        "OrbitManeuver-slot-counts": {
            "gold": {k: orbit_slot[("gold", k)] for k in ("affectsObject", "involvesObject")},
            "pred": {k: orbit_slot[("pred", k)] for k in ("affectsObject", "involvesObject")},
        },
    }


def _slot_args(ev: dict, ents: dict) -> set:
    slots = ev.get("slots") or {}
    return {(k, obj_key_fair(ents[str(x)])) for k in ARG_SLOTS
            for x in _as_list(slots.get(k)) if str(x) in ents}


# ---------------- E2（精确整数） ----------------

def eval_e2_subset(preds: dict, golds: dict, ids: list) -> dict:
    pair_tp = pair_fp = pair_fn = 0
    cls_stats = {c: [0, 0, 0] for c in CAUSAL_CLASSES_5}
    type_correct = type_total = 0   # 双端点正确时的类型判定
    n_pred_causal = n_inverted = 0
    for sid in ids:
        gold = golds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        pred = preds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        p_evs = pred.get("events", [])
        g_evs = gold.get("events", [])
        pairs = match_events(p_evs, g_evs, p_ents, g_ents)
        p2g = {str(p_evs[i].get("local_id")): str(g_evs[j].get("local_id"))
               for i, j in pairs}
        gold_pairs = {}
        for c in gold.get("causal_assertions", []):
            gold_pairs[(str(c.get("cause")), str(c.get("effect")))] = c.get("class")
        matched = set()
        used_pairs = set()   # 严格 1-to-1：每条参考因果最多计 1 次 TP
        for c in pred.get("causal_assertions", []):
            n_pred_causal += 1
            pe = next((e for e in p_evs if str(e.get("local_id")) == str(c.get("cause"))), {})
            ee = next((e for e in p_evs if str(e.get("local_id")) == str(c.get("effect"))), {})
            ct, et = event_time(pe), event_time(ee)
            if ct and et and ct > et:
                n_inverted += 1
            gc, ge = p2g.get(str(c.get("cause"))), p2g.get(str(c.get("effect")))
            pcl = c.get("class")
            gkey = (gc, ge)
            if gc and ge and gkey in gold_pairs and gkey not in used_pairs:
                pair_tp += 1
                used_pairs.add(gkey)
                matched.add(gkey)
                gcls = gold_pairs[(gc, ge)]
                type_total += 1
                if pcl == gcls:
                    type_correct += 1
                    if gcls in cls_stats:
                        cls_stats[gcls][0] += 1
                else:
                    if pcl in cls_stats:
                        cls_stats[pcl][1] += 1
                    if gcls in cls_stats:
                        cls_stats[gcls][2] += 1
            else:
                pair_fp += 1
                if pcl in cls_stats:
                    cls_stats[pcl][1] += 1
        for key, gcls in gold_pairs.items():
            if key not in matched:
                pair_fn += 1
                if gcls in cls_stats:
                    cls_stats[gcls][2] += 1
    per_cls = {c: prf(*cls_stats[c]) for c in CAUSAL_CLASSES_5}
    macro = sum(v["F1"] for v in per_cls.values()) / len(per_cls)
    return {
        "CausalPair": prf(pair_tp, pair_fp, pair_fn),
        "Causal-5cls-per-class": per_cls,
        "Causal-5cls-macroF1": round(macro, 4),
        "TypeAccuracy-when-endpoints-correct": {
            "correct": type_correct, "total": type_total,
            "acc": round(type_correct / type_total, 4) if type_total else None},
        "TemporalInversionRate": round(n_inverted / n_pred_causal, 4) if n_pred_causal else 0.0,
        "n_pred_causals": n_pred_causal,
    }


# ---------------- Issue-Level Bootstrap CI ----------------

def per_para_counts(preds: dict, golds: dict, ids: list) -> dict:
    """逐段 (tp,fp,fn) 事件实例计数（重采样时按 issue 聚合）。"""
    out = {}
    for sid in ids:
        gold = golds.get(sid) or {"events": [], "entities": []}
        pred = preds.get(sid) or {"events": [], "entities": []}
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        pairs = match_events(pred.get("events", []), gold.get("events", []), p_ents, g_ents)
        tp = len(pairs)
        fp = len(pred.get("events", [])) - tp
        fn = len(gold.get("events", [])) - tp
        out[sid] = (tp, fp, fn)
    return out


def issue_bootstrap_ci(preds: dict, golds: dict, ids: list, sid2issue: dict,
                       n_boot: int = 1000, seed: int = 42):
    """按期号聚类重采样 micro-F1 的 95% CI；返回 1000 次 F1 序列（供逐种子差值复用同一随机流）。"""
    issue2ids = {}
    for s in ids:
        issue2ids.setdefault(sid2issue.get(s, "?"), []).append(s)
    issues = sorted(issue2ids)
    counts = per_para_counts(preds, golds, ids)
    rng = random.Random(seed)

    def f1_of(sample_issues):
        tp = fp = fn = 0
        for iss in sample_issues:
            for s in issue2ids[iss]:
                t, f, n = counts[s]
                tp += t; fp += f; fn += n
        return prf(tp, fp, fn)["F1"]

    f1s = [f1_of([issues[rng.randrange(len(issues))] for _ in issues])
           for _ in range(n_boot)]
    lo = sorted(f1s)[int(0.025 * n_boot)]
    hi = sorted(f1s)[int(0.975 * n_boot) - 1]
    return {"ci95": [lo, hi], "f1_samples": f1s}


# ---------------- 总入口 ----------------

def evaluate_v2(preds: dict, golds: dict, n_boot: int = 1000) -> dict:
    sid2issue, train_iss = issue_groups()
    ids_all = sorted(golds)
    # 口径保护：预测 ID 与冻结参考集严格一致——缺段按空预测补齐（其金标全部计 FN），多段显式报错
    missing = [s for s in ids_all if s not in preds]
    extra = [s for s in preds if s not in golds]
    if extra:
        raise ValueError(f"预测含参考集外段落 {len(extra)} 段（示例 {extra[:5]}），拒绝评分")
    padded = dict(preds)
    for s in missing:
        padded[s] = {"events": [], "entities": [], "causal_assertions": []}
    n_missing = len(missing)
    subs = subset_ids(ids_all, sid2issue, train_iss)
    rep = {"n_pred": len(preds), "n_gold_scored": len(ids_all),
           "n_padded_missing": n_missing, "missing_ids": missing,
           "subsets": {k: {"n": len(v)} for k, v in subs.items()}}
    for name, ids in subs.items():
        rep["subsets"][name]["E1"] = eval_e1_subset(padded, golds, ids)
        rep["subsets"][name]["E2"] = eval_e2_subset(padded, golds, ids)
    rep["issue_bootstrap"] = issue_bootstrap_ci(padded, golds, ids_all, sid2issue, n_boot)
    return rep


def load_gold(path: Path) -> dict:
    golds = {}
    for l in open(path, encoding="utf-8"):
        g = json.loads(l)
        if g.get("split") != "test":
            continue
        if g.get("deleted"):
            golds[g["ssee_id"]] = {"events": [], "entities": [], "causal_assertions": []}
        else:
            golds[g["ssee_id"]] = {k: g.get(k, []) for k in
                                   ("events", "entities", "causal_assertions")}
    return golds


def load_preds_dir(d: Path) -> dict:
    from evaluate_ie import load_dir
    f = next(iter(sorted(d.glob("ssee_*.json"))), None)
    key = "final" if f and "repair" in json.loads(f.read_text(encoding="utf-8")) else "raw"
    return load_dir(d, key)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--dirs", nargs="+", required=True)
    ap.add_argument("--gold", default=str(ROOT / "outputs" / "frozen_v1" / "gold_test.jsonl"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--n-boot", type=int, default=1000)
    a = ap.parse_args()
    golds = load_gold(Path(a.gold))
    table = {}
    for ds in a.dirs:
        d = Path(ds)
        if not d.is_dir():
            print(f"[skip] {ds}")
            continue
        preds = load_preds_dir(d)
        rep = evaluate_v2(preds, golds, a.n_boot)
        table[d.name] = rep
        ev = rep["subsets"]["all"]["E1"]["Event-Cls-event"]
        ci = rep["issue_bootstrap"]["ci95"]
        print(f"[{d.name}] all EvF1={ev['F1']:.4f} CI95=[{ci[0]:.4f},{ci[1]:.4f}] "
              f"in={rep['subsets']['in_issue']['E1']['Event-Cls-event']['F1']:.4f} "
              f"cross={rep['subsets']['cross_issue']['E1']['Event-Cls-event']['F1']:.4f} "
              f"E2E-Arg={rep['subsets']['all']['E1']['Arg-EndToEnd']['F1']:.4f}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {a.out}")
