#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ssee_corpus_builder.py — Batch 4 任务 3：32 期 ODQN 段落池与 SSEE-Corpus v1.0 候选集

流程：
  1. 32 期 PDF（5 原有 + 27 新下载）pdftotext -raw → 段落重建 → 去噪 → 去重
     → data/processed/odqn_all_paragraphs.jsonl；
  2. TC-SSSAO 7 类事件 + 响应措施多标签弱信号打标；
  3. 均衡选取 1,000–1,200 段候选（含 10–15% 无事件高难负例）
     → data/processed/ssee_v1_candidates.jsonl；
  4. 期号 + 重大事件簇防泄露 7:1:2 预划分（同簇段落绑定同划分）。
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "extract"))
from odqn_paragraph_census import reconstruct_paragraphs, clean_paragraphs  # noqa: E402

PDF_DIRS = [ROOT / "data" / "raw" / "orbital-debris-news", ROOT / "data" / "raw" / "odqn_extra"]
OUT_ALL = ROOT / "data" / "processed" / "odqn_all_paragraphs.jsonl"
OUT_CAND = ROOT / "data" / "processed" / "ssee_v1_0_corpus.jsonl"

EVENT_KEYWORDS_7 = {
    "OrbitManeuverEvent": re.compile(
        r"\b(maneuver(?:ing|s|ed)?|avoidance|avoided|orbit raising|reboost|"
        r"station-?keep(?:ing)?|evasive|raised (?:its|the) orbit|lowered (?:its|the) orbit|"
        r"collision avoidance|deorbit(?:ed|ing)?|dodged)\b", re.I),
    "FragmentationEvent": re.compile(
        r"\b(break-?ups?|broke up|fragmentation|fragment(?:s|ed)?|explosion|exploded|"
        r"disintegrat(?:ed|ion)|shatter(?:ed)?|intercept(?:ed|ion)?|"
        r"anti-?satellite|asat)\b", re.I),
    "DetectionEvent": re.compile(
        r"\b(detect(?:ed|ion)|discover(?:ed|y)|first observed|newly (?:identified|cataloged)|"
        r"added to the (?:U\.S\. )?(?:Satellite )?Catalog|newly tracked|"
        r"launch(?:ed|es)?|deploy(?:ed|ment)?|separation|separated|"
        r"payload release)\b", re.I),
    "TrackingEvent": re.compile(
        r"\b(track(?:ed|ing)|monitor(?:ed|ing)?|surveillance|in custody|"
        r"optical observations?|radar observations?|followed by)\b", re.I),
    "ApproachEvent": re.compile(
        r"\b(close approach|conjunction|near-?miss|closest approach|flyby|"
        r"rendezvous|proximity operations?|miss distance)\b", re.I),
    "CollisionRiskEvent": re.compile(
        r"\b(collision risk|risk of collision|collision probability|"
        r"potentially (?:hazardous|threatening)|conjunction assessment|"
        r"elevated (?:collision )?risk|threaten(?:ed|ing)? (?:the )?(?:ISS|station|"
        r"spacecraft|satellite))\b", re.I),
    "DebrisRiskEvent": re.compile(
        r"\b(debris (?:cloud|risk|environment|population)|re-?entr(?:y|ies|ed)|"
        r"risk to (?:the )?(?:ISS|station)|long-?lived debris|debris-?generating|"
        r"debris hazard|hazard(?:ous)? to (?:other|operational)|"
        r"anomal(?:y|ies)|malfunction(?:ed)?|inoperable|defunct|uncontrolled|"
        r"decommission(?:ed)?)\b", re.I),
}
RESPONSE_RE = re.compile(
    r"\b(avoidance maneuver|mitigation|mitigate(?:d|s)?|guidelines?|"
    r"post-?mission disposal|PMD|passivat(?:ion|ed)|compliance|"
    r"debris remediation|active debris removal|ADR)\b", re.I)
SPACE_VOCAB = re.compile(
    r"\b(satellite|orbit(?:al)?|spacecraft|debris|launch(?:ed)?|NASA|station|"
    r"payload|rocket|space)\b", re.I)

# 重大事件簇（防泄露：同簇段落强制同划分）
EVENT_CLUSTERS = {
    "FY1C_ASAT_2007": r"fengyun[- ]?1c|fy-1c|2007.{0,60}anti-?satellite|anti-?satellite.{0,60}2007",
    "COSMOS1408_ASAT_2021": r"cosmos[- ]?1408|\bc1408\b|november 2021|2021.{0,50}anti-?satellite|anti-?satellite.{0,50}2021",
    "IRIDIUM33_COSMOS2251_2009": r"iridium 33|cosmos[- ]?2251|\bc2251\b|february 2009|2009.{0,50}collision|collision.{0,50}2009",
    "CZ6A_BREAKUPS": r"cz-?6a|long march 6a|2022-151|2024-140",
    "RESURS_P1_2024": r"resurs[- ]?p1|2013-030a",
    "DMSP_F8_2024": r"dmsp.{0,25}f8|1987-053a",
    "DMSP_F13_2015": r"dmsp.{0,25}f13|1995-015",
    "INTELSAT33E_2024": r"intelsat.{0,12}33e|is-33e",
    "MICROSATR_2019": r"microsat-?r|mission shakti|india.{0,50}anti-?satellite|anti-?satellite.{0,50}india",
    "NOAA19_2025": r"noaa[- ]?19",
    "COSMOS2499_2022": r"cosmos[- ]?2499|kosmos[- ]?2499",
    "DEBRISAT": r"debrisat",
}
CLUSTER_RES = {k: re.compile(v, re.I) for k, v in EVENT_CLUSTERS.items()}


def reconstruct_page(page: str) -> list[str]:
    """版式自适应段落重建。
    新版双栏（v25+，行长达 70+，有空行）：沿用 census 的短行收尾规则。
    旧版窄栏（v18-v24，行宽 ~45、无空行）：短行规则会把每行碎成独立段，
    改用"欠满行（<40 字符）且以句末标点结尾"作段界，♦ 必为段界；
    超 1800 字符块按句子边界二次切分。"""
    lines = [l.rstrip() for l in page.split("\n")]
    body = [l for l in lines if l.strip()]
    if not body:
        return []
    median_len = sorted(len(l) for l in body)[len(body) // 2]
    n_blank = sum(1 for l in lines if not l.strip())
    old_layout = median_len < 52 and n_blank <= max(1, len(body) // 20)
    if not old_layout:
        return reconstruct_paragraphs(page)
    paras, cur = [], []
    for line in body:
        s = line.strip()
        cur.append(s)
        if (s.endswith("♦") or
                (len(s) < 40 and s.endswith((".", "!", "?", ":")))):
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    # 超长块按句子切到 ~1200 字符
    out = []
    for p in paras:
        while len(p) > 1800:
            cut = p.rfind(". ", 0, 1200)
            if cut < 400:
                cut = 1200
            out.append(p[:cut + 1])
            p = p[cut + 1:].strip()
        out.append(p)
    return out


def build_paragraph_pool() -> list[dict]:
    seen_hash = set()
    records = []
    n_raw = n_dup = 0
    pdfs = sorted({p.name: p for d in PDF_DIRS for p in d.glob("ODQNv*.pdf")}.values(),
                  key=lambda p: p.name)
    for pdf in pdfs:
        issue = pdf.stem
        txt = subprocess.run(["pdftotext", "-raw", pdf.as_posix(), "-"],
                             capture_output=True, text=True, timeout=120).stdout
        pages = txt.split("\f")
        for pi, page in enumerate(pages, start=1):
            for para in clean_paragraphs(reconstruct_page(page)):
                n_raw += 1
                h = hashlib.md5(re.sub(r"\W+", "", para.lower()).encode()).hexdigest()
                if h in seen_hash:
                    n_dup += 1
                    continue
                seen_hash.add(h)
                tags = [c for c, rex in EVENT_KEYWORDS_7.items() if rex.search(para)]
                if RESPONSE_RE.search(para):
                    tags.append("ResponseMeasure")
                records.append({
                    "para_id": f"{issue}_pg{pi:02d}_p{len(records):05d}",
                    "issue": issue, "page": pi, "text": para,
                    "n_chars": len(para), "tags": tags,
                    "space_vocab": bool(SPACE_VOCAB.search(para)),
                })
    print(f"[corpus] {len(pdfs)} 期 PDF → 原始段 {n_raw}，去重 -{n_dup}，保留 {len(records)}")
    return records


def tag_stats(records: list[dict]) -> Counter:
    c = Counter()
    for r in records:
        for t in r["tags"]:
            c[t] += 1
    return c


def select_candidates(records: list[dict], target: int = 1100,
                      neg_frac: float = 0.12, seed: int = 42) -> list[dict]:
    """均衡选取：长尾类全收（主标签分层），Fragmentation 主导类限量，负例按比例。"""
    rng = random.Random(seed)
    tagged = [r for r in records if r["tags"]]
    negatives = [r for r in records if not r["tags"] and r["space_vocab"]]
    # 主标签 = 该段命中的全局最稀有类
    global_counts = tag_stats(records)
    def primary(r):
        return min(r["tags"], key=lambda t: global_counts[t])
    by_primary = defaultdict(list)
    for r in tagged:
        by_primary[primary(r)].append(r)
    n_neg_target = int(target * neg_frac)
    n_pos = target - n_neg_target
    selected = []
    # 长尾类全收
    rare_classes = [c for c in by_primary if c != "FragmentationEvent"]
    for c in rare_classes:
        selected += by_primary[c]
    n_rare = len(selected)
    # Fragmentation 补足剩余
    frag = by_primary.get("FragmentationEvent", [])
    rng.shuffle(frag)
    selected += frag[:max(0, n_pos - n_rare)]
    # 负例：按实际正例数维持 neg_frac 比例
    n_neg = min(len(negatives), round(len(selected) * neg_frac / (1 - neg_frac)))
    rng.shuffle(negatives)
    selected += negatives[:n_neg]
    rng.shuffle(selected)
    for i, r in enumerate(selected):
        r["ssee_id"] = f"ssee_{i:05d}"
        r["is_negative"] = not r["tags"]
    print(f"[corpus] 候选集 {len(selected)} 段（正例 {len(selected)-n_neg_actual(selected)}"
          f" / 负例 {n_neg_actual(selected)}）；长尾类 {n_rare} 段全收")
    return selected


def n_neg_actual(sel):
    return sum(1 for r in sel if not r["tags"])


def cluster_of(text: str) -> str | None:
    for name, rex in CLUSTER_RES.items():
        if rex.search(text):
            return name
    return None


def leakproof_split(selected: list[dict], ratios=(0.7, 0.1, 0.2), seed: int = 42):
    """事件簇 + 期号绑定划分：单元 = 事件簇（跨期绑定）或 期号（未命中簇的段落）。
    v1.2：贪心分配后做覆盖修复——保证 train/dev/test 三划分均覆盖全部 7 类事件。"""
    units = defaultdict(list)
    for r in selected:
        cl = cluster_of(r["text"])
        r["event_cluster"] = cl
        units[cl if cl else f"issue:{r['issue']}"].append(r)
    rng = random.Random(seed)
    unit_list = sorted(units.items(), key=lambda kv: -len(kv[1]))
    total = sum(len(v) for _, v in unit_list)
    targets = {"train": total * ratios[0], "dev": total * ratios[1], "test": total * ratios[2]}
    splits = {"train": [], "dev": [], "test": []}
    unit_split = {}
    for name, members in unit_list:
        best = min(splits, key=lambda s: (len(splits[s]) + len(members)) / max(targets[s], 1)
                   if len(splits[s]) < targets[s] else 1e9 + len(splits[s]))
        splits[best] += members
        unit_split[name] = best

    # ---- 覆盖修复：每个划分须含全部 7 类事件 ----
    def split_classes(s):
        return {t for r in splits[s] for t in r["tags"]}
    for cls in EVENT_KEYWORDS_7:
        for s in ("dev", "test", "train"):
            if cls in split_classes(s):
                continue
            # 找一个含该类的小单元，从其他划分移入（不使供体失去该类）
            cands = sorted(((n, m) for n, m in unit_list
                            if unit_split[n] != s and any(cls in r["tags"] for r in m)),
                           key=lambda kv: len(kv[1]))
            for n, m in cands:
                donor = unit_split[n]
                donor_cls = {t for r in splits[donor] for t in r["tags"]}
                donor_after = {t for r in splits[donor] if r not in m for t in r["tags"]}
                if cls in donor_cls and cls not in donor_after:
                    continue  # 供体会失去该类，换下一个单元
                splits[donor] = [r for r in splits[donor] if r not in m]
                splits[s] += m
                unit_split[n] = s
                break
    for s, members in splits.items():
        for r in members:
            r["split"] = s
    return splits, {name: len(m) for name, m in units.items()}


def main() -> int:
    records = build_paragraph_pool()
    OUT_ALL.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records),
                       encoding="utf-8")
    print(f"[corpus] -> {OUT_ALL}")

    stats = tag_stats(records)
    n_tagged = sum(1 for r in records if r["tags"])
    print(f"[corpus] 多标签统计（总段 {len(records)}，含标签段 {n_tagged}，"
          f"无事件高难负例候选 {sum(1 for r in records if not r['tags'] and r['space_vocab'])}）:")
    for c in list(EVENT_KEYWORDS_7) + ["ResponseMeasure"]:
        print(f"  {c}: {stats.get(c, 0)}")

    selected = select_candidates(records)
    splits, unit_sizes = leakproof_split(selected)
    OUT_CAND.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in selected),
                        encoding="utf-8")
    print(f"[corpus] -> {OUT_CAND}")

    print("\n[split] 单元规模（事件簇/期号 → 段数）:")
    for name, n in sorted(unit_sizes.items(), key=lambda kv: -kv[1]):
        print(f"  {name}: {n}")
    print("\n[split] 划分结果:")
    for s in ("train", "dev", "test"):
        members = splits[s]
        dist = Counter()
        for r in members:
            for t in r["tags"] or ["(负例)"]:
                dist[t] += 1
        print(f"  {s}: {len(members)} 段 | 类别分布: {dict(dist)}")

    summary = {
        "n_issues": len({r['issue'] for r in records}),
        "n_paragraphs_total": len(records),
        "tag_counts": dict(stats),
        "n_tagged": n_tagged,
        "n_candidates": len(selected),
        "n_negatives": n_neg_actual(selected),
        "splits": {s: len(splits[s]) for s in splits},
        "split_class_dist": {s: dict(Counter(t for r in splits[s] for t in (r["tags"] or ["(负例)"])))
                             for s in splits},
        "units": unit_sizes,
    }
    (ROOT / "outputs" / "ssee_corpus_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
