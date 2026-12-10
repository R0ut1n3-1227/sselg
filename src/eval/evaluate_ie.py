#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
evaluate_ie.py — Batch 6 任务 2：论文统一评测器（RQ1/RQ2/RQ3）

对齐蓝图 Section 6：
  E1 事件与论元：Event-Cls（段落级多标签 + 事件级 7 类分项 Micro/Macro P/R/F1）、
     Arg-I/Arg-C（SATCAT NORAD 归一化匹配 + 规范化字符串回退）、ResponseMeasure P/R/F1
  E2 时序因果：因果对二元 P/R/F1、5 类 CausalAssertion Macro-F1、时间倒置率（R9）
  E3 本体一致：JSON 有效率、SHR（杜撰槽位）、时间词法失败、preflight 通过率、
     违规数、VPD、VPT（复用映射器 + P1-P29 + 41 Shapes 正式入口）
  统计：Paired Bootstrap（1,000 次，双侧 p）与多种子 mean±std

用法：
  from evaluate_ie import evaluate_predictions, paired_bootstrap
  rep = evaluate_predictions(preds, golds, run_e3=True)
preds/golds: {ssee_id: extraction_dict}（extraction = events/entities/causal_assertions）
"""
from __future__ import annotations

import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))

EVENT_CLASSES_7 = ["OrbitManeuverEvent", "FragmentationEvent", "DetectionEvent",
                   "TrackingEvent", "ApproachEvent", "CollisionRiskEvent", "DebrisRiskEvent"]
CAUSAL_CLASSES_5 = ["DirectCausalAssertion", "IndirectCausalAssertion",
                    "PromotingCausalAssertion", "InhibitingCausalAssertion",
                    "MultiCauseAssertion"]
ARG_SLOTS = ["involvesObject", "affectsObject", "hasPrimaryObject", "hasSecondaryObject"]
ISO_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


# ---------------- 归一化 ----------------

def norm_name(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def obj_key(ent: dict) -> str:
    """实体归一化键：NORAD 优先（链接器写在 _linked.norad / local_id=obj_norad_*，
    hasObjectID 数字为兼容兜底），名称回退。"""
    linked = ent.get("_linked") or {}
    if linked.get("norad"):
        return f"norad:{linked['norad']}"
    lid = str(ent.get("local_id") or "")
    m = re.match(r"^(?:obj|orbit)_norad_(\d+)$", lid)
    if m:
        return f"norad:{m.group(1)}"
    slots = ent.get("slots") or {}
    oid = str(slots.get("hasObjectID") or "")
    if oid.isdigit():
        return f"norad:{oid}"
    name = norm_name(str(slots.get("hasObjectName") or oid or ent.get("local_id") or ""))
    return f"name:{name}" if name else f"id:{ent.get('local_id')}"


_SATCAT_IDX = None


def _satcat():
    """懒加载只读 SATCAT 索引（评测公平口径专用）。"""
    global _SATCAT_IDX
    if _SATCAT_IDX is None:
        try:
            sys.path.insert(0, str(ROOT / "src" / "linking"))
            from satcat_linker import SatcatIndex
            _SATCAT_IDX = SatcatIndex()
        except Exception:  # noqa: BLE001
            _SATCAT_IDX = False
    return _SATCAT_IDX or None


def obj_key_fair(ent: dict) -> str:
    """公平口径实体归一化键（Batch 6.5 任务 1.1）：对所有模型（raw/闭环/外部基线）
    一致适用——先取显式 NORAD，未命中则用**同一 SATCAT 索引**对名称做归一化
    （name/alias/内嵌 COSPAR 全路径），最后才回退规范化名称串。
    消除 raw 预测（无 _linked）与闭环/银标（已链接）之间的口径伪影。"""
    k = obj_key(ent)
    if k.startswith("norad:"):
        return k
    idx = _satcat()
    if idx:
        slots = ent.get("slots") or {}
        mention = str(slots.get("hasObjectName") or slots.get("hasObjectID") or "")
        if mention:
            row, _ = idx.lookup(mention)
            if row:
                return f"norad:{row['NORAD_CAT_ID']}"
    return k


def event_time(e: dict) -> str | None:
    slots = e.get("slots") or {}
    for k in ("hasOccurrenceTime", "hasStartTime", "hasEndTime"):
        v = slots.get(k)
        if isinstance(v, str):
            m = ISO_RE.search(v)
            if m:
                return m.group(0)
    return None


def quote_tokens(e: dict) -> set:
    return set(norm_name(e.get("evidence_quote") or "").split())


def event_signature(e: dict, ent_by_id: dict) -> tuple:
    """无 gold 对齐时的确定性事件签名（用于因果对比较）。"""
    slots = e.get("slots") or {}
    objs = set()
    for k in ARG_SLOTS:
        v = slots.get(k)
        for x in (v if isinstance(v, list) else [v] if v else []):
            if str(x) in ent_by_id:
                objs.add(obj_key_fair(ent_by_id[str(x)]))
    return (e.get("class"), event_time(e), tuple(sorted(objs)))


# ---------------- 事件匹配 ----------------

def match_events(pred_evs: list, gold_evs: list,
                 pred_ents: dict, gold_ents: dict) -> list[tuple[int, int]]:
    """贪心匹配：同类别 ∧（时间同 ∨ 对象交集非空 ∨ 证据词重叠≥0.5），
    按证据重叠度降序配对，一对一。"""
    cands = []
    for i, p in enumerate(pred_evs):
        pt, pq = event_time(p), quote_tokens(p)
        p_objs = _event_objs(p, pred_ents)
        for j, g in enumerate(gold_evs):
            if p.get("class") != g.get("class"):
                continue
            gt, gq = event_time(g), quote_tokens(g)
            g_objs = _event_objs(g, gold_ents)
            sim = len(pq & gq) / max(len(pq | gq), 1)
            if (pt and gt and pt == gt) or (p_objs & g_objs) or sim >= 0.5:
                cands.append((-sim, i, j))
    cands.sort()
    used_p, used_g, pairs = set(), set(), []
    for _, i, j in cands:
        if i not in used_p and j not in used_g:
            pairs.append((i, j))
            used_p.add(i)
            used_g.add(j)
    return pairs


def _event_objs(e: dict, ent_by_id: dict) -> set:
    slots = e.get("slots") or {}
    out = set()
    for k in ARG_SLOTS:
        v = slots.get(k)
        for x in (v if isinstance(v, list) else [v] if v else []):
            if str(x) in ent_by_id:
                out.add(obj_key_fair(ent_by_id[str(x)]))
    return out


# ---------------- 指标原语 ----------------

def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"P": round(p, 4), "R": round(r, 4), "F1": round(f, 4),
            "tp": tp, "fp": fp, "fn": fn}


# ---------------- E1 ----------------

def eval_e1(preds: dict, golds: dict) -> dict:
    # 段落级多标签
    lab_tp = lab_fp = lab_fn = 0
    per_class = {c: [0, 0, 0] for c in EVENT_CLASSES_7}
    ev_tp = ev_fp = ev_fn = 0
    per_class_ev = {c: [0, 0, 0] for c in EVENT_CLASSES_7}
    arg_i = [0, 0, 0]
    arg_c = [0, 0, 0]
    rm = [0, 0, 0]
    for sid, gold in golds.items():
        pred = preds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        p_lab = {e.get("class") for e in pred.get("events", [])} & set(EVENT_CLASSES_7)
        g_lab = {e.get("class") for e in gold.get("events", [])} & set(EVENT_CLASSES_7)
        lab_tp += len(p_lab & g_lab)
        lab_fp += len(p_lab - g_lab)
        lab_fn += len(g_lab - p_lab)
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        # 实体也在 events 里找（措施/共指）
        p_ents.update({str(e.get("local_id")): e for e in pred.get("events", [])
                       if "Measure" in str(e.get("class"))})
        g_ents.update({str(e.get("local_id")): e for e in gold.get("events", [])
                       if "Measure" in str(e.get("class"))})
        pairs = match_events(pred.get("events", []), gold.get("events", []), p_ents, g_ents)
        matched_p = {i for i, _ in pairs}
        matched_g = {j for _, j in pairs}
        for i, j in pairs:
            c = gold["events"][j].get("class")
            if c in per_class_ev:
                per_class_ev[c][0] += 1
        for i, p in enumerate(pred.get("events", [])):
            c = p.get("class")
            if c in per_class_ev and i not in matched_p:
                per_class_ev[c][1] += 1
        for j, g in enumerate(gold.get("events", [])):
            c = g.get("class")
            if c in per_class_ev and j not in matched_g:
                per_class_ev[c][2] += 1
        ev_tp += len(pairs)
        ev_fp += len(pred.get("events", [])) - len(pairs)
        ev_fn += len(gold.get("events", [])) - len(pairs)
        # Arg-I / Arg-C（仅对已匹配事件对）
        for i, j in pairs:
            p_slots = pred["events"][i].get("slots") or {}
            g_slots = gold["events"][j].get("slots") or {}
            p_args = {(k, obj_key_fair(p_ents[str(x)])) for k in ARG_SLOTS
                      for x in _as_list(p_slots.get(k)) if str(x) in p_ents}
            g_args = {(k, obj_key_fair(g_ents[str(x)])) for k in ARG_SLOTS
                      for x in _as_list(g_slots.get(k)) if str(x) in g_ents}
            p_vals = {v for _, v in p_args}
            g_vals = {v for _, v in g_args}
            arg_i[0] += len(p_vals & g_vals)
            arg_i[1] += len(p_vals - g_vals)
            arg_i[2] += len(g_vals - p_vals)
            arg_c[0] += len(p_args & g_args)
            arg_c[1] += len(p_args - g_args)
            arg_c[2] += len(g_args - p_args)
        # ResponseMeasure
        p_rm = {norm_name(str((e.get("slots") or {}).get("hasMeasureType")
                              or e.get("local_id")))
                for e in list(pred.get("events", [])) + list(pred.get("entities", []))
                if "Measure" in str(e.get("class"))}
        g_rm = {norm_name(str((e.get("slots") or {}).get("hasMeasureType")
                              or e.get("local_id")))
                for e in list(gold.get("events", [])) + list(gold.get("entities", []))
                if "Measure" in str(e.get("class"))}
        rm[0] += len(p_rm & g_rm)
        rm[1] += len(p_rm - g_rm)
        rm[2] += len(g_rm - p_rm)
    macro_f1 = [prf(*per_class_ev[c])["F1"] for c in EVENT_CLASSES_7]
    return {
        "Event-Cls-para": prf(lab_tp, lab_fp, lab_fn),
        "Event-Cls-event": prf(ev_tp, ev_fp, ev_fn),
        "Event-Cls-per-class": {c: prf(*per_class_ev[c]) for c in EVENT_CLASSES_7},
        "Event-Cls-macroF1": round(sum(macro_f1) / len(macro_f1), 4),
        "Arg-I": prf(*arg_i),
        "Arg-C": prf(*arg_c),
        "ResponseMeasure": prf(*rm),
    }


def _as_list(v):
    return v if isinstance(v, list) else [v] if v not in (None, "") else []


# ---------------- E2 ----------------

def eval_e2(preds: dict, golds: dict) -> dict:
    pair_tp = pair_fp = pair_fn = 0
    cls_stats = {c: [0, 0, 0] for c in CAUSAL_CLASSES_5}
    n_pred_causal = n_inverted = 0
    for sid, gold in golds.items():
        pred = preds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        p_evs = {str(e.get("local_id")): e for e in pred.get("events", [])}
        g_evs = {str(e.get("local_id")): e for e in gold.get("events", [])}
        pairs = match_events(pred.get("events", []), gold.get("events", []), p_ents, g_ents)
        p2g = {str(pred["events"][i].get("local_id")): str(gold["events"][j].get("local_id"))
               for i, j in pairs}
        gold_pairs = {}
        for c in gold.get("causal_assertions", []):
            key = (str(c.get("cause")), str(c.get("effect")))
            gold_pairs[key] = c.get("class")
        matched_gold_keys = set()
        for c in pred.get("causal_assertions", []):
            n_pred_causal += 1
            ct = event_time(p_evs.get(str(c.get("cause")), {}))
            et = event_time(p_evs.get(str(c.get("effect")), {}))
            if ct and et and ct > et:
                n_inverted += 1
            g_cause = p2g.get(str(c.get("cause")))
            g_effect = p2g.get(str(c.get("effect")))
            if g_cause and g_effect and (g_cause, g_effect) in gold_pairs:
                pair_tp += 1
                matched_gold_keys.add((g_cause, g_effect))
                gcls = gold_pairs[(g_cause, g_effect)]
                pcl = c.get("class")
                if pcl == gcls and gcls in cls_stats:
                    cls_stats[gcls][0] += 1
                else:
                    if pcl in cls_stats:
                        cls_stats[pcl][1] += 1
                    if gcls in cls_stats:
                        cls_stats[gcls][2] += 1
            else:
                if c.get("class") in cls_stats:
                    cls_stats[c.get("class")][1] += 1
        for key, gcls in gold_pairs.items():
            if key not in matched_gold_keys:
                pair_fn += 1
                if gcls in cls_stats:
                    cls_stats[gcls][2] += 1
    pair_fp = sum(1 for sid, gold in golds.items()
                  for c in (preds.get(sid) or {}).get("causal_assertions", [])) - pair_tp
    per_cls = {c: prf(*cls_stats[c]) for c in CAUSAL_CLASSES_5}
    macro = sum(v["F1"] for v in per_cls.values()) / len(per_cls)
    return {
        "CausalPair": prf(pair_tp, pair_fp, pair_fn),
        "Causal-5cls-per-class": per_cls,
        "Causal-5cls-macroF1": round(macro, 4),
        "TemporalInversionRate": round(n_inverted / n_pred_causal, 4) if n_pred_causal else 0.0,
        "n_pred_causals": n_pred_causal,
    }


# ---------------- E3 ----------------

def _e3_one(job):
    """Pool worker（须模块级，闭包不可 pickle）。"""
    sid, ex = job
    from repair_pipeline import map_and_validate
    try:
        return map_and_validate(json.loads(json.dumps(ex)), sid)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}", "triples": 0,
                "formal_ran": False, "n_violations": 0, "map_stats": {}}


def eval_e3(preds: dict, run_formal: bool = True, workers: int = 5) -> dict:
    """对预测抽取跑映射 + P1-P29 preflight + 41 Shapes（复用 repair_pipeline）。"""
    from multiprocessing import Pool
    stats = {"n": len(preds), "json_valid": 0, "fabricated_slots": 0,
             "temporal_lexical_fail": 0, "formal_pass": 0, "violations": 0,
             "triples": 0}
    jobs = [(sid, ex) for sid, ex in preds.items()]

    one = _e3_one

    if workers > 1:
        with Pool(workers) as pool:
            results = pool.map(one, jobs)
    else:
        results = [one(j) for j in jobs]
    for (sid, ex), res in zip(jobs, results):
        if ex is not None:
            stats["json_valid"] += 1
        ms = res.get("map_stats", {})
        stats["fabricated_slots"] += sum(v for k, v in ms.items() if k.startswith("unknown_slot"))
        stats["temporal_lexical_fail"] += sum(v for k, v in ms.items()
                                              if k.startswith("coercion_failure"))
        stats["formal_pass"] += bool(res.get("formal_ran")) and res.get("n_violations", 1) == 0
        stats["violations"] += res.get("n_violations", 0)
        stats["triples"] += res.get("triples", 0)
    n = max(stats["n"], 1)
    stats["json_valid_rate"] = round(stats["json_valid"] / n, 4)
    stats["SHR_per_para"] = round(stats["fabricated_slots"] / n, 4)
    stats["formal_pass_rate"] = round(stats["formal_pass"] / n, 4)
    stats["VPD"] = round(stats["violations"] / n, 4)
    stats["VPT"] = round(100 * stats["violations"] / stats["triples"], 4) if stats["triples"] else 0.0
    return stats


# ---------------- 汇总入口 ----------------

def evaluate_predictions(preds: dict, golds: dict, run_e3: bool = True,
                         e3_workers: int = 5) -> dict:
    rep = {"n_gold": len(golds), "n_pred": len(preds),
           "E1": eval_e1(preds, golds), "E2": eval_e2(preds, golds)}
    if run_e3:
        rep["E3"] = eval_e3(preds, workers=e3_workers)
    return rep


# ---------------- 统计显著性 ----------------

def per_para_f1(preds: dict, golds: dict) -> dict[str, float]:
    """逐段事件级 F1（bootstrap 的重采样单元）。"""
    out = {}
    for sid, gold in golds.items():
        pred = preds.get(sid) or {"events": [], "entities": []}
        p_ents = {str(e.get("local_id")): e for e in pred.get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in gold.get("entities", [])}
        pairs = match_events(pred.get("events", []), gold.get("events", []), p_ents, g_ents)
        tp = len(pairs)
        fp = len(pred.get("events", [])) - tp
        fn = len(gold.get("events", [])) - tp
        out[sid] = prf(tp, fp, fn)["F1"]
    return out


def paired_bootstrap(scores_a: dict, scores_b: dict, n_boot: int = 1000,
                     seed: int = 42) -> dict:
    """双侧配对 bootstrap：H0 = 两系统逐段 F1 均值无差异。"""
    keys = sorted(set(scores_a) & set(scores_b))
    diffs = [scores_a[k] - scores_b[k] for k in keys]
    if not diffs:
        return {"p": 1.0, "mean_diff": 0.0, "n": 0}
    rng = random.Random(seed)
    n = len(diffs)
    observed = sum(diffs) / n
    cnt = 0
    for _ in range(n_boot):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        m = sum(sample) / n
        if abs(m) >= abs(observed):
            cnt += 1
    # 以 0 为中心的双侧经验 p（对称化）
    cnt2 = 0
    for _ in range(n_boot):
        sample = [diffs[rng.randrange(n)] * rng.choice((1, -1)) for _ in range(n)]
        if abs(sum(sample) / n) >= abs(observed):
            cnt2 += 1
    return {"p": round(min(cnt2 / n_boot, 1.0), 4),
            "mean_diff": round(observed, 4), "n_paragraphs": n,
            "n_boot": n_boot}


def multi_seed_summary(seed_reports: list[dict], metric_path: str) -> dict:
    """多种子 mean±std。metric_path 例：'E1.Event-Cls-event.F1'。"""
    vals = []
    for rep in seed_reports:
        cur = rep
        for part in metric_path.split("."):
            cur = cur[part]
        vals.append(float(cur))
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / max(len(vals) - 1, 1)
    return {"mean": round(mean, 4), "std": round(math.sqrt(var), 4),
            "n_seeds": len(vals), "values": vals}


# ---------------- CLI ----------------

def load_dir(d: Path, key: str = "final") -> dict:
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if key == "final":
            out[r.get("text_id", p.stem)] = r["repair"]["final_extraction"]
        else:  # raw：兼容 {extraction:...} 包装与裸抽取两种落盘形态
            out[r.get("text_id", p.stem)] = r.get("extraction") or r
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True, help="预测目录（逐段 JSON）")
    ap.add_argument("--gold", required=True, help="参照目录（预标注/Gold）")
    ap.add_argument("--pred-key", default="final", choices=["final", "raw"])
    ap.add_argument("--no-e3", action="store_true")
    ap.add_argument("--tag", default="",
                    help="报告标签（如 E2a-oracle / E2b-e2e），写入报告 JSON")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    preds = load_dir(Path(args.pred), args.pred_key)
    golds = load_dir(Path(args.gold), "final")
    golds = {k: v for k, v in golds.items() if k in preds or True}
    rep = evaluate_predictions(preds, {k: golds[k] for k in preds if k in golds},
                               run_e3=not args.no_e3)
    if args.tag:
        rep["tag"] = args.tag
    print(json.dumps(rep, ensure_ascii=False, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps(rep, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
