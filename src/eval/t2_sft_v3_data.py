#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t2_sft_v3_data.py — Batch 9 任务 T2(a)(b)：SFT v3 (Condition C) 定向清洗。

(a) 时间去污染：训练目标中占位圆日期（兼容 T 后缀）且原文无日级证据 →
    按原文证据降级为 YYYY-MM / YYYY / null（degrade 语义，复用 temporal_audit）。
(b) 论元口径对齐：OrbitManeuverEvent 的 affectsObject 并入 involvesObject
    （编译 Schema 公共槽位与 Gold 冻结参考均为 involvesObject；RDF 映射层已加
    involvesObject→affectsObject 双属性兼容兜底，R3 输入不受影响）。

输出：data/sft_v3_clean/sft_ssee_v3_clean.json + 清洗统计 outputs/b9/t2_sft_v3_stats.json
另做 0 截断验证（Qwen2.5 tokenizer，cutoff 3072）。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
from temporal_audit import degrade, ROUND_DATE  # noqa: E402

SRC = ROOT / "data/llamafactory/sft_ssee_v2_final.json"
OUT_DIR = ROOT / "data/sft_v3_clean"
OUT = OUT_DIR / "sft_ssee_v3_clean.json"
B9 = ROOT / "outputs" / "b9"
TIME_KEYS = ("hasOccurrenceTime", "hasStartTime", "hasEndTime")
INSTR_PREFIX = "请从以下文本抽取："


def level_of(val: str, text: str):
    _iv, lvl = degrade(val, text)
    return lvl if lvl in ("day", "month", "year") else "unsupported"


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    stats = {"n_samples": len(data), "parse_fail": 0,
             "time_values_before": Counter(), "time_values_after": Counter(),
             "placeholder_before": 0, "placeholder_after": 0,
             "degraded_month": 0, "degraded_year": 0, "nulled": 0,
             "kept_supported_placeholder": 0,
             "maneuver_slot_renamed": 0, "maneuver_merged_extra": 0}
    out = []
    for r in data:
        nr = {"conversations": [], "_tag": r.get("_tag")}
        src_text = ""
        tgt = None
        for c in r["conversations"]:
            if c["from"] == "human":
                src_text = c["value"]
                if src_text.startswith(INSTR_PREFIX):
                    src_text = src_text[len(INSTR_PREFIX):]
            if c["from"] == "gpt":
                tgt = c["value"]
            nr["conversations"].append(dict(c))
        try:
            ex = json.loads(tgt)
        except Exception:  # noqa: BLE001
            stats["parse_fail"] += 1
            out.append(nr)
            continue
        # (a) 时间去污染
        for e in ex.get("events", []):
            slots = e.get("slots") or {}
            for k in TIME_KEYS:
                v = slots.get(k)
                if not v:
                    continue
                lvl = level_of(str(v), src_text)
                stats["time_values_before"][lvl] += 1
                is_ph = bool(ROUND_DATE.match(str(v).strip()))
                if is_ph:
                    stats["placeholder_before"] += 1
                if is_ph and lvl != "day":
                    iv, dlvl = degrade(str(v), src_text)
                    if dlvl == "month":
                        slots[k] = str(v)[:7]      # YYYY-MM
                        stats["degraded_month"] += 1
                        stats["time_values_after"]["month"] += 1
                    elif dlvl == "year":
                        slots[k] = str(v)[:4]      # YYYY
                        stats["degraded_year"] += 1
                        stats["time_values_after"]["year"] += 1
                    else:
                        slots[k] = None            # null
                        stats["nulled"] += 1
                        stats["time_values_after"]["null"] += 1
                    continue
                if is_ph and lvl == "day":
                    stats["kept_supported_placeholder"] += 1
                    stats["placeholder_after"] += 1
                stats["time_values_after"][lvl] += 1
        # (b) OrbitManeuverEvent 槽位对齐
        for e in ex.get("events", []):
            if e.get("class") != "OrbitManeuverEvent":
                continue
            slots = e.get("slots") or {}
            aff = slots.get("affectsObject")
            if not aff:
                continue
            inv = slots.get("involvesObject")
            aff_l = aff if isinstance(aff, list) else [aff]
            inv_l = list(inv) if isinstance(inv, list) else ([inv] if inv else [])
            merged = list(inv_l)
            extra = 0
            for a in aff_l:
                if a not in merged:
                    merged.append(a)
                    extra += 1
            slots["involvesObject"] = merged if len(merged) > 1 else merged[0]
            del slots["affectsObject"]
            stats["maneuver_slot_renamed"] += 1
            stats["maneuver_merged_extra"] += extra
        # 回写
        for c in nr["conversations"]:
            if c["from"] == "gpt":
                c["value"] = json.dumps(ex, ensure_ascii=False)
        out.append(nr)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    # 0 截断验证
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(str(ROOT / "models/Qwen2.5-7B-Instruct"))
    max_len = 0
    n_over = 0
    for r in out:
        ids = tok.apply_chat_template(
            [{"role": {"system": "system", "human": "user", "gpt": "assistant"}[c["from"]],
              "content": c["value"]} for c in r["conversations"]],
            tokenize=True, add_generation_prompt=False)
        max_len = max(max_len, len(ids))
        if len(ids) > 3072:
            n_over += 1
    stats["truncation_check"] = {"cutoff": 3072, "max_tokens": max_len,
                                 "n_over_cutoff": n_over}
    (B9 / "t2_sft_v3_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=1, default=dict),
        encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=1, default=dict))
    (B9 / "T2_SFTV3_DATA").touch()
    print(f"-> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
