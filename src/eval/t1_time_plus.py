#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t1_time_plus.py — 修正版 Batch 9 任务 T1：E-Time+ / F-Time+ 导出图正式 pySHACL 验证。

子命令：
  build --seed S      物化 E-Time/F-Time/E-Time+/F-Time+（修正后口径，断点续跑）
  revalidate --seed S 对 4 个时间档最终导出 JSON 全量正式 pySHACL 复验（Pool16，写回 c_full）
  table               5 种子合计七档总表 + C→E-Time+ 双口径审计

总表列：输出因果对 / 时间可比较 / indeterminate / 本轮时间删对数 / 正式pySHACL违规段数
       / pair TP/FP/F1 / typed TP/F1（frozen_v1 口径；时间伪违规单列披露）
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
from evaluate_ie_v2 import load_gold  # noqa: E402
from replay_same_input import causal_counts, load_stage, load_stage_meta  # noqa: E402
import time_stage_lib  # noqa: E402
from time_replay import strict_before  # noqa: E402

B9 = ROOT / "outputs" / "b9"
SEEDS = [42, 43, 44, 45, 46]
TIME_SHAPE = "CauseBeforeEffectShape"
TIME_STAGES = ("E-Time", "F-Time", "E-Time+", "F-Time+")


def prf(t, f, n):
    p = t / (t + f) if t + f else 0.0
    r = t / (t + n) if t + n else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return round(p, 4), round(r, 4), round(f1, 4)


# ---------------- build ----------------

def build_one(seed: int):
    texts = time_stage_lib.load_texts()
    for stg in TIME_STAGES:
        recs = time_stage_lib.build_stage(seed, stg, texts, revalidate_plus=False)
        n_r9 = sum(r["r9_dropped"] for r in recs.values())
        n_st = sum(r["struct_dropped"] for r in recs.values())
        print(f"[build s{seed} {stg}] {len(recs)} 段 R9删 {n_r9} 结构删 {n_st}",
              flush=True)
    (B9 / f"T1_BUILT_S{seed}").touch()


# ---------------- revalidate ----------------

def _val_one(job):
    stage_dir, sid = job
    try:
        from repair_pipeline import map_and_validate
        p = Path(stage_dir) / f"{sid}.json"
        rec = json.loads(p.read_text(encoding="utf-8"))
        cf = map_and_validate(rec["extraction"], sid)
        rec["c_full"] = cf
        p.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        vbs = cf.get("violations_by_shape", {}) or {}
        nt = sum(v for k, v in vbs.items() if k != TIME_SHAPE)
        return sid, nt, vbs.get(TIME_SHAPE, 0), 1 if not cf.get("formal_ran") else 0
    except Exception:  # noqa: BLE001
        return sid, -1, -1, -1


def revalidate_one(seed: int, workers: int = 8):
    t0 = time.perf_counter()
    for stg in TIME_STAGES:
        d = time_stage_lib.OUT_ROOT / f"{stg}_s{seed}"
        jobs = [(str(d), p.stem) for p in sorted(d.glob("ssee_*.json"))]
        with Pool(workers) as pool:
            res = pool.map(_val_one, jobs)
        n_nt = sum(1 for _, nt, _ta, ff in res if nt > 0 or ff > 0)
        n_ta = sum(ta for _, _nt, ta, _ff in res if ta > 0)
        n_ff = sum(ff for _, _nt, _ta, ff in res if ff > 0)
        print(f"[reval s{seed} {stg}] 非时间违规段 {n_nt} 时间伪违规 {n_ta} "
              f"formal失败 {n_ff} ({time.perf_counter()-t0:.0f}s)", flush=True)
    (B9 / f"T1_REVAL_S{seed}").touch()


# ---------------- table ----------------

def time_comparability(ex: dict, tmap: dict):
    comp = inv = n = 0
    for c in ex.get("causal_assertions", []):
        n += 1
        o = strict_before(tmap.get(str(c.get("cause"))),
                          tmap.get(str(c.get("effect"))))
        if o in ("before", "after"):
            comp += 1
            if o == "after":
                inv += 1
    return n, comp, inv


def stage_row(seed: int, stg: str, golds: dict):
    if stg in TIME_STAGES:
        d = time_stage_lib.OUT_ROOT / f"{stg}_s{seed}"
        recs = {json.loads(p.read_text(encoding="utf-8"))["text_id"]:
                json.loads(p.read_text(encoding="utf-8"))
                for p in sorted(d.glob("ssee_*.json"))}
        exs = {k: v["extraction"] for k, v in recs.items()}
        n_pairs = comp = inv = 0
        for sid, ex in exs.items():
            tmap = {k: (tuple(v) if v else None) for k, v in
                    (recs[sid].get("tmap") or {}).items()}
            n_, c_, i_ = time_comparability(ex, tmap)
            n_pairs += n_; comp += c_; inv += i_
        n_r9 = sum(r["r9_dropped"] for r in recs.values())
        n_struct = sum(r["struct_dropped"] for r in recs.values())
        viol = time_art = 0
        for r in recs.values():
            cf = r.get("c_full", {})
            vbs = cf.get("violations_by_shape", {}) or {}
            if any(v > 0 for k, v in vbs.items() if k != TIME_SHAPE) \
                    or not cf.get("formal_ran", True):
                viol += 1
            time_art += vbs.get(TIME_SHAPE, 0)
    else:
        exs = load_stage(seed, stg)
        meta = load_stage_meta(seed, stg)
        viol = sum(1 for m in meta.values()
                   if (m.get("c_full", {}).get("n_violations", 0) > 0
                       or not m.get("c_full", {}).get("formal_ran", True)))
        n_pairs = comp = inv = 0
        for sid, ex in exs.items():
            tm = {}
            from evaluate_ie import ISO_RE
            for e in ex.get("events", []):
                v = (e.get("slots") or {}).get("hasOccurrenceTime")
                m = ISO_RE.search(str(v)) if v else None
                tm[str(e.get("local_id"))] = [m.group(0), m.group(0)] if m else None
            n_, c_, i_ = time_comparability(ex, tm)
            n_pairs += n_; comp += c_; inv += i_
        n_r9 = n_struct = time_art = None
    pt = pf = tt = tf = ng = ev_tp = ev_fp = 0
    for sid, ex in exs.items():
        t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
        ev_tp += t; ev_fp += f
        pt += p2; pf += pf2; tt += t2; tf += tf2
        ng += len(golds.get(sid, {}).get("causal_assertions", []))
    return {"n_pairs": n_pairs, "comparable": comp, "inverted": inv,
            "indeterminate": n_pairs - comp, "r9_dropped": n_r9,
            "struct_dropped": n_struct, "viol": viol, "time_artifact": time_art,
            "ev_tp": ev_tp, "ev_fp": ev_fp,
            "pair_tp": pt, "pair_fp": pf, "pair_fn": ng - pt,
            "pair_P": prf(pt, pf, ng - pt)[0], "pair_R": prf(pt, pf, ng - pt)[1],
            "pair_F1": prf(pt, pf, ng - pt)[2],
            "typed_tp": tt, "typed_F1": prf(tt, tf, ng - tt)[2]}


def audit_c_to_eplus(seed: int, golds: dict):
    from replay_same_input import match_events
    src = load_stage(seed, "C")
    dst = time_stage_lib.load_time_stage(seed, "E-Time+")
    items = []
    for sid in sorted(src):
        if sid not in dst:
            continue
        g = golds.get(sid) or {"events": [], "entities": [], "causal_assertions": []}
        sc = {str(c.get("local_id")): c for c in src[sid].get("causal_assertions", [])}
        dc = {str(c.get("local_id")): c for c in dst[sid].get("causal_assertions", [])}
        p_evs = src[sid].get("events", [])
        p_ents = {str(e.get("local_id")): e for e in src[sid].get("entities", [])}
        g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
        pairs = match_events(p_evs, g.get("events", []), p_ents, g_ents)
        p2g = {str(p_evs[i].get("local_id")): str(g["events"][j].get("local_id"))
               for i, j in pairs}
        gold_pairs = {(str(c.get("cause")), str(c.get("effect"))): c.get("class")
                      for c in g.get("causal_assertions", [])}
        for cid, cv in sc.items():
            if cid in dc:
                continue
            gc = p2g.get(str(cv.get("cause")))
            ge = p2g.get(str(cv.get("effect")))
            is_pair = bool(gc and ge and (gc, ge) in gold_pairs)
            is_typed = is_pair and gold_pairs.get((gc, ge)) == cv.get("class")
            items.append({"sid": sid, "causal_id": cid, "class": cv.get("class"),
                          "pair_impact": "误删 TP_pair" if is_pair else "删对 FP_pair",
                          "typed_impact": ("删掉 TP_typed" if is_typed
                                           else ("删掉端点对但类型错" if is_pair
                                                 else "删掉 FP_typed"))})
    return items


def table():
    golds = load_gold(ROOT / "outputs/frozen_v1/gold_test.jsonl")
    stages = ["C", "E", "E-Time", "E-Time+", "F", "F-Time", "F-Time+"]
    tab = {}
    for s in SEEDS:
        tab[s] = {stg: stage_row(s, stg, golds) for stg in stages}
        print(f"[T1 s{s}] " + " ".join(
            f"{k}:TP={v['pair_tp']}/FP={v['pair_fp']}/违{v['viol']}"
            for k, v in tab[s].items()), flush=True)
    audit = []
    for s in SEEDS:
        for it in audit_c_to_eplus(s, golds):
            it["seed"] = s
            audit.append(it)
    (B9 / "t1_audit_c_to_eplus.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")
    (B9 / "T1_TABLE.json").write_text(
        json.dumps({"table": tab, "audit_file": "t1_audit_c_to_eplus.json"},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[T1] 审计 {len(audit)} 条 -> outputs/b9/")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "revalidate", "table"])
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    if a.cmd == "build":
        build_one(a.seed)
    elif a.cmd == "revalidate":
        revalidate_one(a.seed)
    else:
        table()
    return 0


if __name__ == "__main__":
    sys.exit(main())
