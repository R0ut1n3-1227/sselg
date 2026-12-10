#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""temporal_audit.py — Batch 8 任务 3：时间污染审计 + 证据约束后处理（条件 B）。

条件 A = 现有预测时间原样使用（现状基线）。
条件 B = 证据约束降级：逐条核查预测时间在原文的支持粒度——
  全文日期命中 → 日精度保留；年-月命中 → 月精度区间；仅年份命中 → 年精度区间；
  无任何依据 → 置空。时序检查改为区间偏序：仅当两区间可严格定序才算可比较，
  否则记 indeterminate。

输出（条件 A vs B，Dev-116 / Frozen Test-233，5 种子）：
  ① 预测时间有原文支持的比例  ② 可比较时间对覆盖率
  ③ 可比较关系中的倒置率      ④ 正确（Gold 参考）因果对保留率
另单列 ssee_00220 的 A→B 变化详情，并统计 SFT 训练集占位日期占比。

用法：
  python src/eval/temporal_audit.py --pred-dir outputs/eval_b7/b7_s42_raw \
      --split test --gold outputs/frozen_v1/gold_test.jsonl --out /tmp/ta_s42.json
"""
from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from evaluate_ie import match_events, ISO_RE  # noqa: E402

CORPUS = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"
MONTH_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})")
# P0 修复：英文日级日期（Batch 8.5 复核发现漏配，真实日级证据被误判 day=0）
DAY_MDY = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
                     r"[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,\s*(\d{4})")
DAY_DMY = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
                     r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
                     r"[a-z]*\.?,?\s+(\d{4})")
MON_ABBR = "JanFebMarAprMayJunJulAugSepOctNovDec"


def _mon_num(abbr: str) -> int:
    return MON_ABBR.index(abbr[:3]) // 3 + 1


# 占位圆日期：匹配 YYYY-MM-DD 与 YYYY-MM-DDT..（T 后缀时间戳，如 2022-01-01T00:00:00Z）
ROUND_DATE = re.compile(r"^(\d{4})-(01-01|06-01|07-01|12-31|01-31|03-01)(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$")


def degrade(val: str, text: str):
    """返回 (interval|None, support_level)。interval=[start,end] 或 None。

    support_level 语义：
      day    = 全文完整日期命中 —— 事件级证据（日期串与预测值完全一致）
      month  = 年-月（数字或英文月名+年）命中 —— 事件级弱证据（月区间内某日）
      year   = 仅年份命中 —— 【段落级】时间证据命中：年份只说明该年出现在段落某处，
               并未与事件绑定，不能视为事件级时间证据
      none/unsupported = 无任何依据
    """
    if not isinstance(val, str):
        return None, "none"
    m = ISO_RE.search(val)
    if not m:
        return None, "none"
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    full = f"{y:04d}-{mo:02d}-{d:02d}"
    quote_probe = text
    if full in quote_probe:
        return [full, full], "day"
    # P0 修复：英文日-月-年 / 月-日-年 全写（如 7 March 2022 / March 7, 2022）
    for dm in DAY_DMY.finditer(quote_probe):
        if int(dm.group(3)) == y and _mon_num(dm.group(2)) == mo \
                and int(dm.group(1)) == d:
            return [full, full], "day"
    for md in DAY_MDY.finditer(quote_probe):
        if int(md.group(3)) == y and _mon_num(md.group(1)) == mo \
                and int(md.group(2)) == d:
            return [full, full], "day"
    ym = f"{y:04d}-{mo:02d}"
    if ym in quote_probe:
        last = calendar.monthrange(y, mo)[1]
        return [f"{ym}-01", f"{ym}-{last:02d}"], "month"
    for mm in MONTH_RE.finditer(quote_probe):  # "March 2022" 形式
        if int(mm.group(2)) == y:
            mon = "JanFebMarAprMayJunJulAugSepOctNovDec".index(mm.group(1)[:3]) // 3 + 1
            if mon == mo:
                last = calendar.monthrange(y, mo)[1]
                return [f"{y:04d}-{mo:02d}-01", f"{y:04d}-{mo:02d}-{last:02d}"], "month"
    if str(y) in quote_probe:
        return [f"{y:04d}-01-01", f"{y:04d}-12-31"], "year"
    return None, "unsupported"


def strict_before(a: list, b: list):
    """区间严格先于？返回 'before'/'after'/'indeterminate'。"""
    if a is None or b is None:
        return "indeterminate"
    if a[1] < b[0]:
        return "before"
    if a[0] > b[1]:
        return "after"
    return "indeterminate"


def audit_dir(pred_dir: Path, split: str, gold_path: Path | None):
    corpus = {json.loads(l)["ssee_id"]: json.loads(l)
              for l in open(CORPUS, encoding="utf-8")}
    golds = {}
    if gold_path and Path(gold_path).exists():
        for l in open(gold_path, encoding="utf-8"):
            g = json.loads(l)
            golds[g["ssee_id"]] = g
    preds = {}
    for p in sorted(pred_dir.glob("ssee_*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        ex = r.get("extraction") or (r.get("repair") or {}).get("final_extraction") or {}
        preds[r.get("text_id", p.stem)] = ex

    out = {"A": {"n_time": 0, "supported": 0, "n_pairs": 0, "comparable": 0,
                 "inverted": 0, "gold_total": 0, "gold_kept": 0},
           "B": {"n_time": 0, "supported": 0, "n_pairs": 0, "comparable": 0,
                 "inverted": 0, "indeterminate": 0, "gold_total": 0, "gold_kept": 0},
           "ssee_00220": None}
    placeholder_pred = 0
    for sid, ex in preds.items():
        text = (corpus.get(sid) or {}).get("text", "")
        evs = ex.get("events", [])
        # 条件 A：现状时间
        tA = {}
        for e in evs:
            v = (e.get("slots") or {}).get("hasOccurrenceTime")
            m = ISO_RE.search(str(v)) if v else None
            tA[str(e.get("local_id"))] = ([m.group(0), m.group(0)] if m else None)
            if v:
                out["A"]["n_time"] += 1
                _iv, lvl = degrade(v, text)   # 语义支持：日/月/年任一命中即算
                if lvl != "unsupported":
                    out["A"]["supported"] += 1
                if v and ROUND_DATE.match(str(v).strip()):
                    placeholder_pred += 1
        # 条件 B：证据约束降级
        tB = {}
        for e in evs:
            v = (e.get("slots") or {}).get("hasOccurrenceTime")
            iv, lvl = degrade(v, text)
            tB[str(e.get("local_id"))] = iv
            if iv is not None:
                out["B"]["n_time"] += 1
                out["B"]["supported"] += 1  # B 构造上 100% 支持
        # 因果对
        for c in ex.get("causal_assertions", []):
            for cond, tmap in (("A", tA), ("B", tB)):
                out[cond]["n_pairs"] += 1
                o = strict_before(tmap.get(str(c.get("cause"))),
                                  tmap.get(str(c.get("effect"))))
                if o in ("before", "after"):
                    out[cond]["comparable"] += 1
                    if o == "after":
                        out[cond]["inverted"] += 1
                elif cond == "B":
                    out["B"]["indeterminate"] += 1
        # Gold 因果对保留率（端点匹配 + 顺序不倒置）
        g = golds.get(sid)
        if g:
            g_evs = g.get("events", [])
            p_ents = {str(e.get("local_id")): e for e in ex.get("entities", [])}
            g_ents = {str(e.get("local_id")): e for e in g.get("entities", [])}
            pairs = match_events(evs, g_evs, p_ents, g_ents)
            g2p = {str(g_evs[j].get("local_id")): str(evs[i].get("local_id"))
                   for i, j in pairs}
            for c in g.get("causal_assertions", []):
                pc, pe = g2p.get(str(c.get("cause"))), g2p.get(str(c.get("effect")))
                if not pc or not pe:
                    continue  # 端点未匹配：Stage-1 问题，不计入时间保留率
                for cond, tmap in (("A", tA), ("B", tB)):
                    out[cond]["gold_total"] += 1
                    o = strict_before(tmap.get(pc), tmap.get(pe))
                    if o != "after":
                        out[cond]["gold_kept"] += 1
        if sid == "ssee_00220":
            out["ssee_00220"] = {
                "A_times": tA, "B_times": tB,
                "gold_events": [{"id": e.get("local_id"),
                                 "time": (e.get("slots") or {}).get("hasOccurrenceTime")}
                                for e in (golds.get(sid) or {}).get("events", [])],
                "pred_causals": [{"cause": c.get("cause"), "effect": c.get("effect"),
                                  "class": c.get("class")}
                                 for c in ex.get("causal_assertions", [])]}
    out["placeholder_round_dates_in_pred"] = placeholder_pred
    return out


def sft_placeholder_stats():
    """SFT 训练集中无原文依据的占位日期占比（对训练目标 JSON 粗查）。"""
    p = ROOT / "data" / "llamafactory" / "sft_ssee_v2_final.json"
    data = json.loads(p.read_text(encoding="utf-8"))
    n_samples_with_target_dates = 0
    placeholder = 0
    total_dates = 0
    for r in data:
        tgt = "".join(c.get("value", "") for c in r.get("conversations", [])
                      if c.get("from") == "gpt")
        dates = ISO_RE.findall(tgt)
        if not dates:
            continue
        n_samples_with_target_dates += 1
        for (y, mo, d) in dates:
            total_dates += 1
            if ROUND_DATE.match(f"{y}-{mo}-{d}"):
                placeholder += 1
    return {"n_samples": len(data),
            "samples_with_dates": n_samples_with_target_dates,
            "total_iso_dates": total_dates,
            "round_placeholder_dates": placeholder,
            "placeholder_ratio": round(placeholder / max(total_dates, 1), 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred-dirs", nargs="+", required=True)
    ap.add_argument("--split", default="test")
    ap.add_argument("--gold", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sft-audit", action="store_true")
    a = ap.parse_args()
    res = {"split": a.split}
    if a.sft_audit:
        res["sft"] = sft_placeholder_stats()
        print(f"[sft] {res['sft']}")
    for d in a.pred_dirs:
        r = audit_dir(Path(d), a.split, a.gold or None)
        res[Path(d).name] = r
        for cond in ("A", "B"):
            v = r[cond]
            sup = v["supported"] / v["n_time"] if v["n_time"] else 0
            cov = v["comparable"] / v["n_pairs"] if v["n_pairs"] else 0
            inv = v["inverted"] / v["comparable"] if v["comparable"] else 0
            keep = v["gold_kept"] / v["gold_total"] if v["gold_total"] else None
            print(f"[{Path(d).name}|{cond}] 时间支持 {v['supported']}/{v['n_time']} "
                  f"({sup:.3f})  可比覆盖 {v['comparable']}/{v['n_pairs']} ({cov:.3f})"
                  f"  倒置 {v['inverted']}/{v['comparable']} ({inv:.3f})"
                  f"  Gold保留 {v['gold_kept']}/{v['gold_total']} ({keep if keep is None else round(keep,3)})"
                  + (f"  indeterminate {v.get('indeterminate', 0)}" if cond == "B" else ""))
        print(f"  占位圆日期(预测): {r['placeholder_round_dates_in_pred']}")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
