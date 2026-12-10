#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""time_replay.py — Batch 8.5 任务 3：时间接入实际重放（E-Time / F-Time）。

同输入链：E-Time = C 档产物 + 条件 B 证据降级 + 区间偏序 R9 时间违规裁剪（跳过 L2）
          F-Time = D 档产物 + 条件 B 证据降级 + 区间偏序 R9 时间违规裁剪（含 L2：
                   L2 修复响应直接复用本批 D 档现成产物，零 LLM，透明声明）。
R9 区间偏序：仅当两区间可严格定序（cause 区间整体早于 effect 区间）才可比较；
             重叠/含空 → indeterminate，不算违规、不裁剪。
对比档位：C / E / E-Time / F / F-Time（5 种子）。
对比指标：违规段次、可比较关系数、indeterminate 数、倒置数、
          实际端到端保留正确因果对（TP_pair / TP_typed）、错误因果对（FP_pair）、事件 TP/FP。
另：修正 ROUND_DATE 正则（支持 T 后缀）后重审计 5 种子 test 占位圆日期 + SFT 训练集。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import ISO_RE  # noqa: E402
from temporal_audit import degrade, strict_before, sft_placeholder_stats  # noqa: E402
from replay_same_input import (SEEDS, B85, GOLD, load_gold, load_stage,  # noqa: E402
                               load_stage_meta, causal_counts)

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
TIME_SHAPE = "CauseBeforeEffectShape"


def load_texts():
    return {json.loads(l)["ssee_id"]: json.loads(l).get("text", "")
            for l in open(CORPUS, encoding="utf-8")}


def apply_condition_b(ex: dict, text: str):
    """条件 B：逐事件证据降级并【真实改写导出 JSON 的时间槽位】。

    规则（P0-3b 修复：不再只改比较表而保留旧日期）：
      day    → 保留原值（日级证据充分）
      month  → 槽位置为 "YYYY-MM"（显式降精度）
      year   → 槽位置为 "YYYY"
      无支持 → 槽位移除（export JSON 中不再有该时间）
    返回 (new_ex, tmap, level_counts)；tmap 供 R9 区间比较用（不受槽位改写影响）。
    """
    ex2 = json.loads(json.dumps(ex))
    tmap = {}
    lvl_cnt = {"day": 0, "month": 0, "year": 0, "unsupported": 0}
    for e in ex2.get("events", []):
        slots = e.setdefault("slots", {})
        v = slots.get("hasOccurrenceTime")
        iv, lvl = degrade(v, text)
        tmap[str(e.get("local_id"))] = iv
        lvl_cnt[lvl if lvl in lvl_cnt else "unsupported"] += 1
        if lvl == "day":
            pass                                    # 原样保留
        elif lvl == "month":
            slots["hasOccurrenceTime"] = str(v)[:7]   # YYYY-MM
        elif lvl == "year":
            slots["hasOccurrenceTime"] = str(v)[:4]   # YYYY
        else:
            slots.pop("hasOccurrenceTime", None)      # 无支持：移除
    return ex2, tmap, lvl_cnt


def r9_prune(ex: dict, tmap: dict, log: list):
    """区间偏序 R9 确定性裁剪：严格倒置（cause 区间整体晚于 effect）的因果断言删除。"""
    ex2 = json.loads(json.dumps(ex))
    kept = []
    n_drop = 0
    for c in ex2.get("causal_assertions", []):
        o = strict_before(tmap.get(str(c.get("cause"))), tmap.get(str(c.get("effect"))))
        if o == "after":
            n_drop += 1
            log.append(f"R9-time-prune: 删除因果 {c.get('local_id')} "
                       f"({c.get('cause')}->{c.get('effect')}) 区间严格倒置")
            continue
        kept.append(c)
    ex2["causal_assertions"] = kept
    return ex2, n_drop


def temporal_metrics(ex: dict, tmap: dict):
    """区间口径可比性统计。"""
    n_pairs = comp = inv = ind = 0
    for c in ex.get("causal_assertions", []):
        n_pairs += 1
        o = strict_before(tmap.get(str(c.get("cause"))), tmap.get(str(c.get("effect"))))
        if o in ("before", "after"):
            comp += 1
            if o == "after":
                inv += 1
        else:
            ind += 1
    return {"n_pairs": n_pairs, "comparable": comp, "inverted": inv, "indeterminate": ind}


def build_time_stage(seed: int, base_stage: str, texts: dict, golds: dict):
    """E-Time(基座 C) / F-Time(基座 D)：同输入派生 + 条件 B + R9 裁剪。"""
    exs = load_stage(seed, base_stage)
    meta = load_stage_meta(seed, base_stage)
    out = {}
    for sid, ex in sorted(exs.items()):
        text = texts.get(sid, "")
        ex_b, tmap, lvls = apply_condition_b(ex, text)
        log = []
        ex_p, n_drop = r9_prune(ex_b, tmap, log)
        # 违规段：基座非时间结构违规（violations_by_shape 去掉时间 shape）
        base_cf = (meta.get(sid) or {}).get("c_full", {})
        vbs = base_cf.get("violations_by_shape", {}) or {}
        struct_bad = any(v > 0 for k, v in vbs.items() if k != TIME_SHAPE)
        formal_fail = not base_cf.get("formal_ran", True)
        time_bad = n_drop > 0
        viol = 1 if (struct_bad or formal_fail or time_bad) else 0
        tm = temporal_metrics(ex_p, tmap)
        ev_tp, ev_fp, pt, pf, tt, tf = causal_counts(ex_p, sid, golds)
        out[sid] = {"viol": viol, "struct_bad": struct_bad, "formal_fail": formal_fail,
                    "time_bad": time_bad, "n_time_drop": n_drop, "levels": lvls,
                    **tm, "ev_tp": ev_tp, "ev_fp": ev_fp,
                    "pair_tp": pt, "pair_fp": pf, "typed_tp": tt, "typed_fp": tf}
    return out


def summarize(stage_rows: dict):
    keys = ["viol", "n_pairs", "comparable", "inverted", "indeterminate",
            "ev_tp", "ev_fp", "pair_tp", "pair_fp", "typed_tp", "typed_fp",
            "n_time_drop"]
    agg = {k: sum(r[k] for r in stage_rows.values()) for k in keys}
    agg["n_paras"] = len(stage_rows)
    return agg


def placeholder_audit_all_seeds(texts: dict):
    """修正正则后：5 种子 test 预测占位圆日期 + 各支持粒度分布。"""
    from temporal_audit import ROUND_DATE
    res = {}
    for s in SEEDS:
        d = ROOT / f"outputs/eval_b7/b7_s{s}_raw"
        ph = 0
        lvls = {"day": 0, "month": 0, "year": 0, "unsupported": 0}
        n_time = 0
        for p in sorted(d.glob("ssee_*.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            sid = r.get("text_id", p.stem)
            text = texts.get(sid, "")
            for e in (r.get("extraction") or {}).get("events", []):
                v = (e.get("slots") or {}).get("hasOccurrenceTime")
                if not v:
                    continue
                n_time += 1
                _iv, lvl = degrade(str(v), text)
                lvls[lvl if lvl in lvls else "unsupported"] += 1
                if ROUND_DATE.match(str(v).strip()):
                    ph += 1
        res[f"s{s}"] = {"n_pred_times": n_time, "placeholder_round": ph,
                        "placeholder_ratio": round(ph / max(n_time, 1), 4),
                        "support_levels": lvls}
    return res


def main():
    texts = load_texts()
    golds = load_gold()

    # ---- 占位日期重审计（修正 T 后缀正则）----
    ph = {"test_pred_5seeds": placeholder_audit_all_seeds(texts),
          "sft_train": sft_placeholder_stats(),
          "note": "year 级支持=段落级时间证据命中（年份出现于段落某处，未与事件绑定），"
                  "非事件级时间证据"}
    (B85 / "T3_PLACEHOLDER.json").write_text(json.dumps(ph, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    print("[T3] 占位重审计:", {k: v["placeholder_round"] for k, v in
                                ph["test_pred_5seeds"].items()}, flush=True)
    print("[T3] SFT 训练集:", ph["sft_train"], flush=True)

    # ---- 5 档时间重放 ----
    table = {}
    for s in SEEDS:
        rows = {}
        # C / E / F：原生点时间口径的可比性（E、F 复用 T2 违规段计数）
        for stg in ("C", "E", "F"):
            exs = load_stage(s, stg)
            meta = load_stage_meta(s, stg)
            viol = sum(1 for m in meta.values()
                       if (m.get("c_full", {}).get("n_violations", 0) > 0
                           or not m.get("c_full", {}).get("formal_ran", True)))
            agg = {"viol": viol, "n_paras": len(exs)}
            np_ = comp = inv = 0
            ev_tp = ev_fp = pt = pf = tt = tf = 0
            for sid, ex in exs.items():
                tmap = {}
                for e in ex.get("events", []):
                    v = (e.get("slots") or {}).get("hasOccurrenceTime")
                    m = ISO_RE.search(str(v)) if v else None
                    tmap[str(e.get("local_id"))] = [m.group(0), m.group(0)] if m else None
                tm = temporal_metrics(ex, tmap)
                np_ += tm["n_pairs"]; comp += tm["comparable"]; inv += tm["inverted"]
                t, f, p2, pf2, t2, tf2 = causal_counts(ex, sid, golds)
                ev_tp += t; ev_fp += f; pt += p2; pf += pf2; tt += t2; tf += tf2
            agg.update({"n_pairs": np_, "comparable": comp, "inverted": inv,
                        "indeterminate": np_ - comp,  # P0-3a：按输出总数-可比较实算
                        "ev_tp": ev_tp, "ev_fp": ev_fp,
                        "pair_tp": pt, "pair_fp": pf, "typed_tp": tt, "typed_fp": tf,
                        "n_time_drop": None})
            rows[stg] = agg
        # E-Time / F-Time
        rows["E-Time"] = summarize(build_time_stage(s, "C", texts, golds))
        rows["F-Time"] = summarize(build_time_stage(s, "D", texts, golds))
        table[s] = rows
        print(f"[T3 s{s}] " + " ".join(
            f"{k}:TPpair={v['pair_tp']}/FP={v['pair_fp']}/违{v['viol']}/倒{v['inverted']}"
            for k, v in rows.items()), flush=True)
    note = ("口径说明：C/E/F 可比较数与倒置数按原生点时间（点区间）计；"
            "E-Time/F-Time 按条件 B 证据降级区间 + R9 偏序计（indeterminate 单列，"
            "F-Time 的 L2 响应复用本批 D 档产物，零 LLM）。"
            "违规段：C/E/F=SHACL 正式验证（含点时间检查）；"
            "E-Time/F-Time=基座非时间结构违规∪形式校验失败∪R9 严格倒置。")
    (B85 / "T3_TIME_REPLAY.json").write_text(
        json.dumps({"table": table, "note": note}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("-> outputs/b8_5/ (T3 完成)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
