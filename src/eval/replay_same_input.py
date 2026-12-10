#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""replay_same_input.py — Batch 8.5 任务 2：真正同输入 6 档（A→F）重放与双口径删除审计。

同输入链：A(各种子存档原始预测) → B(A+SATCAT，本批重建) → C(B+L1 无裁剪) → D(C+L2 无裁剪)
          → E(C+裁剪) / F(D+裁剪，由本批 D 产物现算，不读 Batch 7 loop)。
A/B 违规段用统一正式验证器实算；F 由 D 执行 prune_unrepairable + 复验生成。
每档产出：违规(种子×段)数、事件 TP/FP、因果 pair(端点+方向) TP/FP/F1、
          因果 typed(端点+方向+类型) TP/FP/F1、额外 LLM 调用。
审计：每个被删因果拆 pair_impact / typed_impact 双口径（对 Gold 逐条判定）。
"""
from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
from evaluate_ie import match_events  # noqa: E402

SEEDS = [42, 43, 44, 45, 46]
B85 = ROOT / "outputs" / "b8_5"
GOLD = ROOT / "outputs" / "frozen_v1" / "gold_test.jsonl"


def load_gold():
    golds = {}
    for l in open(GOLD, encoding="utf-8"):
        g = json.loads(l)
        golds[g["ssee_id"]] = {"events": g.get("events", []),
                               "entities": g.get("entities", []),
                               "causal_assertions": g.get("causal_assertions", [])}
    return golds


# ---------- A/B 正式验证 ----------

def _validate_one(job):
    sid, ex = job
    try:
        from repair_pipeline import map_and_validate
        v = map_and_validate(ex, sid)
        return sid, (1 if (v["n_violations"] > 0 or not v["formal_ran"]) else 0), v["n_violations"]
    except Exception:  # noqa: BLE001
        return sid, 1, -1


def validate_extraction_set(extractions: dict, workers=8):
    jobs = [(sid, ex) for sid, ex in sorted(extractions.items())]
    t0 = time.perf_counter()
    with Pool(workers) as pool:
        res = pool.map(_validate_one, jobs)
    dt = time.perf_counter() - t0
    return {sid: {"viol_para": vp, "violations": nv} for sid, vp, nv in res}, round(dt, 1)


# ---------- 阶段装载（同输入链） ----------

def load_stage(seed: int, stage: str):
    """返回 {sid: extraction}；F 由本批 D 现算（见 build_F）。"""
    if stage == "A":
        d = ROOT / f"outputs/eval_b7/b7_s{seed}_raw"
        return {json.loads(p.read_text(encoding="utf-8")).get("text_id", p.stem):
                json.loads(p.read_text(encoding="utf-8"))["extraction"]
                for p in sorted(d.glob("ssee_*.json"))}
    if stage == "B":
        b = ROOT / f"outputs/eval_b8/replay_s{seed}_B/_linked.json"
        return {k: v for k, v in json.loads(b.read_text(encoding="utf-8")).items()}
    d = ROOT / f"outputs/eval_b8/replay_s{seed}_{stage}"
    if stage == "F":
        d = B85 / f"replay_s{seed}_F"
    out = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if stage == "F":
            out[r.get("text_id", p.stem)] = r["extraction"]
        else:
            out[r.get("text_id", p.stem)] = r["repair"]["final_extraction"]
    return out


def load_stage_meta(seed: int, stage: str):
    """repair 记录（C/D/E 用 eval_b8 本批产物；F 用 b8_5 生成记录）。"""
    d = ROOT / f"outputs/eval_b8/replay_s{seed}_{stage}"
    if stage == "F":
        d = B85 / f"replay_s{seed}_F"
    recs = {}
    for p in sorted(d.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        sid = r.get("text_id", p.stem)
        if stage == "F":
            recs[sid] = r
        else:
            recs[sid] = {"c_full": r["repair"]["c_full"], "l2_io": r["repair"].get("l2_io", []),
                         "repair_log": r["repair"].get("repair_log", [])}
    return recs


def _build_f_one(job):
    """单段 F 生成：D 产物 + prune_unrepairable + 复验（worker 进程内执行）。"""
    seed, sid, op_str = job
    try:
        from repair_pipeline import prune_unrepairable, map_and_validate
        d_path = ROOT / f"outputs/eval_b8/replay_s{seed}_D/{sid}.json"
        r = json.loads(d_path.read_text(encoding="utf-8"))
        rep = r["repair"]
        ex = json.loads(json.dumps(rep["final_extraction"]))
        cf = rep["c_full"]
        log = list(rep.get("repair_log", []))
        n0 = len(ex.get("causal_assertions", [])) + len(ex.get("events", []))
        ex2 = prune_unrepairable(ex, cf, log)
        n1 = len(ex2.get("causal_assertions", [])) + len(ex2.get("events", []))
        cur = map_and_validate(ex2, sid)
        Path(op_str).write_text(json.dumps({
            "text_id": sid, "extraction": ex2, "_pruned": n0 - n1,
            "c_full": cur, "repair_log": log}, ensure_ascii=False), encoding="utf-8")
        return sid, n0 - n1
    except Exception:  # noqa: BLE001
        return sid, -1


def build_F(seed: int, golds):
    """F = 本批 D 产物 + 末端确定性裁剪 + 复验（同输入，不读 Batch 7 loop）。
    Pool(8) 并行；已存在且可解析的文件直接跳过（断点续跑）。"""
    out_dir = B85 / f"replay_s{seed}_F"
    out_dir.mkdir(parents=True, exist_ok=True)
    d_dir = ROOT / f"outputs/eval_b8/replay_s{seed}_D"
    t0 = time.perf_counter()
    jobs = []
    for p in sorted(d_dir.glob("ssee_*.json")):
        sid = p.stem
        op = out_dir / f"{sid}.json"
        if op.exists():
            try:
                json.loads(op.read_text(encoding="utf-8"))
                continue
            except Exception:  # noqa: BLE001
                pass  # 截断文件重写
        jobs.append((seed, sid, str(op)))
    with Pool(8) as pool:
        res = pool.map(_build_f_one, jobs)
    n_fail = sum(1 for _, n in res if n < 0)
    n_pruned = sum(json.loads(p.read_text(encoding="utf-8")).get("_pruned", 0)
                   for p in out_dir.glob("ssee_*.json"))
    dt = round(time.perf_counter() - t0, 1)
    print(f"[F s{seed}] prune 完成 {dt}s 待生成 {len(jobs)} 净删节点 {n_pruned} "
          f"失败 {n_fail}", flush=True)
    return dt, n_pruned


# ---------- 双口径因果匹配 ----------

def causal_counts(ex, gold, golds):
    """返回 (ev_tp, ev_fp, pair_tp, pair_fp, typed_tp, typed_fp) 严格 1-to-1。"""
    g = golds.get(gold) or {"events": [], "entities": [], "causal_assertions": []}
    p_ents = {str(e.get("local_id")): e for e in ex.get("entities", [])}
    g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
    p_evs = ex.get("events", [])
    g_evs = g.get("events", [])
    pairs = match_events(p_evs, g_evs, p_ents, g_ents)
    ev_tp = len(pairs)
    ev_fp = len(p_evs) - ev_tp
    p2g = {str(p_evs[i].get("local_id")): str(g_evs[j].get("local_id")) for i, j in pairs}
    gold_pairs = {}
    for c in g.get("causal_assertions", []):
        gold_pairs[(str(c.get("cause")), str(c.get("effect")))] = c.get("class")
    pair_tp = typed_tp = 0
    used = set()
    for c in ex.get("causal_assertions", []):
        gc = p2g.get(str(c.get("cause")))
        ge = p2g.get(str(c.get("effect")))
        key = (gc, ge)
        if gc and ge and key in gold_pairs and key not in used:
            used.add(key)
            pair_tp += 1
            if c.get("class") == gold_pairs[key]:
                typed_tp += 1
    n_ca = len(ex.get("causal_assertions", []))
    pair_fp = n_ca - pair_tp
    typed_fp = n_ca - typed_tp
    return ev_tp, ev_fp, pair_tp, pair_fp, typed_tp, typed_fp


def prf(t, f, fn):
    p = t / (t + f) if t + f else 0.0
    r = t / (t + fn) if t + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 4), round(r, 4), round(f1, 4)


# ---------- 审计：双口径删除影响 ----------

def audit_causal_deletions(seed: int, golds):
    """C→E 与 D→F 被删因果逐条：pair_impact / typed_impact。"""
    out = []
    for stage_pair, s_stage, d_stage in (("C→E", "C", "E"), ("D→F", "D", "F")):
        src = load_stage(seed, s_stage)
        dst = load_stage(seed, d_stage)
        dst_meta = load_stage_meta(seed, d_stage)
        for sid in sorted(src):
            if sid not in dst:
                continue
            g = golds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
            g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
            g_evs = g.get("events", [])
            sc = {str(c.get("local_id")): c for c in src[sid].get("causal_assertions", [])}
            dc = {str(c.get("local_id")): c for c in dst[sid].get("causal_assertions", [])}
            p_evs = src[sid].get("events", [])
            p_ents = {str(e.get("local_id")): e for e in src[sid].get("entities", [])}
            pairs = match_events(p_evs, g_evs, p_ents, g_ents)
            p2g = {str(p_evs[i].get("local_id")): str(g_evs[j].get("local_id")) for i, j in pairs}
            gold_pairs = {(str(c.get("cause")), str(c.get("effect"))): c.get("class")
                          for c in g.get("causal_assertions", [])}
            logs = dst_meta.get(sid, {}).get("repair_log", [])
            for cid, cv in sc.items():
                if cid in dc:
                    continue
                gc = p2g.get(str(cv.get("cause")))
                ge = p2g.get(str(cv.get("effect")))
                key = (gc, ge)
                rule = next((lg for lg in logs if cid in lg), "")
                rule = rule or next((lg for lg in logs if "因果" in lg), "")
                is_pair = bool(gc and ge and key in gold_pairs)
                is_typed = is_pair and gold_pairs.get(key) == cv.get("class")
                out.append({
                    "transition": stage_pair, "sid": sid, "causal_id": cid,
                    "class": cv.get("class"),
                    "cause_gold": gc, "effect_gold": ge,
                    "pair_impact": "误删 TP_pair" if is_pair else "删对 FP_pair",
                    "typed_impact": ("删掉类型也对的 TP_typed" if is_typed
                                     else ("删掉端点对但类型错的预测" if is_pair
                                           else "删掉 FP_typed")),
                    "rule": rule[:140],
                    "evidence": str((cv.get("evidence") or cv.get("slots", {}).get("hasEvidence") or ""))[:160],
                })
    return out


def main():
    golds = load_gold()
    table = {}
    audit_all = {}
    # 1) A/B 正式验证
    ab_v = {}
    ab_t = {}
    for s in SEEDS:
        for stg in ("A", "B"):
            exs = load_stage(s, stg)
            assert len(exs) == 233, f"s{s}{stg} 段数 {len(exs)} != 233"
            cache = B85 / f"ab_v_s{s}{stg}.json"
            if cache.exists():  # 断点续跑：A/B 实算结果落盘复用
                v = {k: {"viol_para": vv[0], "violations": vv[1]}
                     for k, vv in json.loads(cache.read_text(encoding="utf-8")).items()}
                dt = 0.0
            else:
                v, dt = validate_extraction_set(exs)
                cache.write_text(json.dumps(
                    {k: [vv["viol_para"], vv["violations"]] for k, vv in v.items()}),
                    encoding="utf-8")
            ab_v[(s, stg)] = v
            ab_t[(s, stg)] = dt
            n_paras = sum(r["viol_para"] for r in v.values())
            print(f"[AB s{s}{stg}] 违规段 {n_paras} 耗时 {dt}s", flush=True)
    (B85 / "T2_AB_VALIDATION_DONE").touch()

    # 2) F 现算
    f_time = {}
    for s in SEEDS:
        dt, _ = build_F(s, golds)
        f_time[s] = dt
    (B85 / "T2_F_DONE").touch()

    # 3) 六档双口径总表
    for s in SEEDS:
        row = {}
        for stg in "ABCDEF":
            exs = load_stage(s, stg)
            meta = load_stage_meta(s, stg) if stg in "CDEF" else {}
            if stg in "AB":
                viol = sum(r["viol_para"] for r in ab_v[(s, stg)].values())
            else:
                viol = sum(1 for m in meta.values()
                           if (m.get("c_full", {}).get("n_violations", 0) > 0
                               or not m.get("c_full", {}).get("formal_ran", True)))
            ev_tp = ev_fp = pair_tp = pair_fp = typed_tp = typed_fp = 0
            fn_pair_total = 0
            for sid, ex in exs.items():
                t, f, pt, pf, tt, tf = causal_counts(ex, sid, golds)
                ev_tp += t; ev_fp += f
                pair_tp += pt; pair_fp += pf
                typed_tp += tt; typed_fp += tf
                fn_pair_total += len((golds.get(sid) or {}).get("causal_assertions", []))
            n_gold_pairs = sum(len((golds.get(sid) or {}).get("causal_assertions", []))
                               for sid in exs)
            l2_calls = sum(len(m.get("l2_io", [])) for m in meta.values()) if stg in "DEF" else 0
            l2_sec = round(sum(x.get("seconds", 0) for m in meta.values()
                               for x in m.get("l2_io", [])), 1) if stg in "DEF" else 0.0
            row[stg] = {"viol_paras": viol, "ev_tp": ev_tp, "ev_fp": ev_fp,
                        "pair_tp": pair_tp, "pair_fp": pair_fp,
                        "pair_fn": n_gold_pairs - pair_tp,
                        "typed_tp": typed_tp, "typed_fp": typed_fp,
                        "pair_P": prf(pair_tp, pair_fp, n_gold_pairs - pair_tp)[0],
                        "pair_R": prf(pair_tp, pair_fp, n_gold_pairs - pair_tp)[1],
                        "pair_F1": prf(pair_tp, pair_fp, n_gold_pairs - pair_tp)[2],
                        "typed_F1": prf(typed_tp, typed_fp, n_gold_pairs - typed_tp)[2],
                        "l2_calls": l2_calls, "l2_seconds": l2_sec}
        table[s] = row
        print(f"[table s{s}] " + " ".join(f"{k}:p{v['pair_tp']}/f{v['pair_fp']} 违{v['viol_paras']}"
                                           for k, v in row.items()), flush=True)
    (B85 / "T2_TABLE.json").write_text(json.dumps(table, ensure_ascii=False, indent=1),
                                       encoding="utf-8")

    # 4) 审计
    for s in SEEDS:
        items = audit_causal_deletions(s, golds)
        audit_all[s] = items
        (B85 / f"audit_causal_s{s}.json").write_text(
            json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[audit s{s}] {len(items)} 条被删因果", flush=True)
    (B85 / "T2_AUDIT_DONE").touch()
    print("-> outputs/b8_5/ (T2 完成)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
