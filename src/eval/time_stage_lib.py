#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""time_stage_lib.py — Batch 9 共享库：物化 E-Time / F-Time / E-Time+ / F-Time+ 抽取产物。

E-Time  = C 档产物 + 条件 B 证据降级 + R9 区间偏序时间裁剪（同 Batch 8.5 口径）
F-Time  = D 档产物 + 条件 B 证据降级 + R9 区间偏序时间裁剪（L2 响应复用 D，零 LLM）
E-Time+ = E-Time + 非时间结构违规确定性裁剪（prune_unrepairable 只吃非时间 shape 的
          violation_details——不对区间不可定序因果做点日期误杀）
F-Time+ = F-Time + 同上（基座 D）

产物：outputs/b9/time_stages/{stage}_s{seed}/ssee_*.json
  {text_id, extraction, base_stage, r9_dropped, struct_dropped, levels,
   c_full(仅 + 档：裁剪后正式复验结果)}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
sys.path.insert(0, str(ROOT / "src" / "shacl_loop"))
from replay_same_input import load_stage, load_stage_meta  # noqa: E402
from time_replay import apply_condition_b, r9_prune  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
TIME_SHAPES = {"CauseBeforeEffectShape"}
STAGE_BASE = {"E-Time": "C", "F-Time": "D", "E-Time+": "C", "F-Time+": "D"}
OUT_ROOT = ROOT / "outputs" / "b9" / "time_stages"


def load_texts():
    return {json.loads(l)["ssee_id"]: json.loads(l).get("text", "")
            for l in open(CORPUS, encoding="utf-8")}


def struct_only_vres(c_full: dict) -> dict:
    """基座复验结果 → 仅非时间结构违规版（保 formal_ran / formal_error / map_stats）。"""
    vres = dict(c_full)
    details = [d for d in (c_full.get("violation_details") or [])
               if d.get("shape") not in TIME_SHAPES]
    vres["violation_details"] = details
    vbs = {k: v for k, v in (c_full.get("violations_by_shape") or {}).items()
           if k not in TIME_SHAPES}
    vres["violations_by_shape"] = vbs
    vres["n_violations"] = sum(vbs.values())
    return vres


def build_stage(seed: int, stage: str, texts: dict, revalidate_plus: bool = True,
                base_c_dir: str = "", out_dir_override: str = ""):
    """生成（或断点续读）某种子某档全部 233 段产物，返回 {sid: record}。
    base_c_dir/out_dir_override：Batch 9 T2 用于任意模型 C 档（默认旧 eval_b8 布局）。"""
    base = STAGE_BASE[stage]
    out_dir = Path(out_dir_override) if out_dir_override else OUT_ROOT / f"{stage}_s{seed}"
    out_dir.mkdir(parents=True, exist_ok=True)
    if base_c_dir:
        exs = {}
        metas = {}
        for p in sorted(Path(base_c_dir).glob("ssee_*.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            sid = r.get("text_id", p.stem)
            exs[sid] = r["repair"]["final_extraction"]
            metas[sid] = {"c_full": r["repair"]["c_full"],
                          "l2_io": r["repair"].get("l2_io", []),
                          "repair_log": r["repair"].get("repair_log", [])}
    else:
        exs = load_stage(seed, base)
        metas = load_stage_meta(seed, base)
    from repair_pipeline import prune_unrepairable
    recs = {}
    for sid, ex in sorted(exs.items()):
        op = out_dir / f"{sid}.json"
        if op.exists():
            recs[sid] = json.loads(op.read_text(encoding="utf-8"))
            continue
        text = texts.get(sid, "")
        ex_b, tmap, lvls = apply_condition_b(ex, text)
        log = []
        ex_t, n_r9 = r9_prune(ex_b, tmap, log)
        n_struct = 0
        cf = None
        if stage.endswith("+"):
            base_cf = (metas.get(sid) or {}).get("c_full", {})
            vres_s = struct_only_vres(base_cf)
            n0 = len(ex_t.get("causal_assertions", [])) + len(ex_t.get("events", []))
            ex_t = prune_unrepairable(ex_t, vres_s, log)
            n_struct = n0 - (len(ex_t.get("causal_assertions", []))
                             + len(ex_t.get("events", [])))
            if revalidate_plus:
                from repair_pipeline import map_and_validate
                cf = map_and_validate(ex_t, sid)
        rec = {"text_id": sid, "extraction": ex_t, "base_stage": base,
               "r9_dropped": n_r9, "struct_dropped": n_struct, "levels": lvls,
               "tmap": {k: v for k, v in tmap.items()}}
        if cf is not None:
            rec["c_full"] = cf
        op.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        recs[sid] = rec
    return recs


def load_time_stage(seed: int, stage: str):
    """读取物化产物 → {sid: extraction}。"""
    d = OUT_ROOT / f"{stage}_s{seed}"
    return {json.loads(p.read_text(encoding="utf-8"))["text_id"]:
            json.loads(p.read_text(encoding="utf-8"))["extraction"]
            for p in sorted(d.glob("ssee_*.json"))}
