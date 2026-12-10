#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
odqn_paragraph_census.py — Batch 3 任务 4：ODQN 文本段落规模盘点

对 pilot 58 页文本做段落重建（pdftotext -raw 硬换行 → 段落：
换行宽度 ~65 字符，短行(<55)视为段尾），过滤页眉/页脚/目录/图表标题，
统计有效段落与含空间安全事件关键词的候选段落；再用新下载的 ODQN 期刊
实测 2 期验证外推系数，估算构建 1,000–1,500 段 SSEE-Corpus 所需期数。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PILOT_TEXT = ROOT / "data" / "raw" / "pilot" / "text"
EXTRA = ROOT / "data" / "raw" / "odqn_extra"

HEADER_FOOTER = re.compile(
    r"^(Orbital Debris Quarterly News|Volume \d+|Issue \d+|\d{1,3}|"
    r"(January|April|July|October|February|March|May|June|August|September|"
    r"November|December) \d{4}|National Aeronautics|NASA|JSC|"
    r"In this issue|www\.|https?://)\s*$", re.I)
CAPTION = re.compile(r"^(Figure|Table|Credit|Photo|Image|Source)[:s]?\b", re.I)
TOC_LINE = re.compile(r"\.{6,}|\d+\s*$")

EVENT_KEYWORDS = re.compile(
    r"\b(breakup|break-up|fragmentation|fragments?|collision|conjunction|"
    r"close approach|near-miss|maneuver(?:ing|s)?|avoidance|avoided|re-?entr(?:y|ies)|"
    r"re-?entered|explosion|exploded|debris|ASAT|anti-satellite|intercept(?:ed|ion)?|"
    r"anomal(?:y|ies)|malfunction(?:ed)?|anomalous|launch(?:ed|es)?|deploy(?:ed|ment)?|"
    r"separation|separated|defunct|decommission(?:ed)?|docking|undocking|"
    r"collision avoidance|conjunction assessment|catalog(?:ed|ued)?|"
    r"payload release|upper stage|rocket body|inoperable|uncontrolled)\b", re.I)


def reconstruct_paragraphs(page_text: str) -> list[str]:
    """硬换行文本 → 段落：短行（<55 字符）视为段尾；合并同段各行。"""
    paras, cur = [], []
    for raw_line in page_text.split("\n"):
        line = raw_line.rstrip()
        if not line.strip():
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(line.strip())
        if len(line) < 55:  # 段尾短行
            paras.append(" ".join(cur))
            cur = []
    if cur:
        paras.append(" ".join(cur))
    return paras


def clean_paragraphs(paras: list[str]) -> list[str]:
    out = []
    for p in paras:
        p = re.sub(r"-\s+", "", p)  # 断词修复（remote- sensing → remotesensing 保守：仅去连字符空格）
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) < 120:  # 过短（标题/署名/孤立句）
            continue
        if HEADER_FOOTER.match(p) or CAPTION.match(p):
            continue
        if TOC_LINE.search(p) and len(p) < 200:
            continue
        if p.count("http") or p.count("@nasa"):
            continue
        out.append(p)
    return out


def census_pages() -> dict:
    per_issue = Counter()
    per_issue_cand = Counter()
    n_pages = 0
    total, cand = 0, 0
    cand_lens = []
    for jf in sorted(PILOT_TEXT.glob("*.jsonl")):
        issue = jf.stem
        for line in open(jf):
            rec = json.loads(line)
            n_pages += 1
            paras = clean_paragraphs(reconstruct_paragraphs(rec["text"]))
            total += len(paras)
            per_issue[issue] += len(paras)
            hits = [p for p in paras if EVENT_KEYWORDS.search(p)]
            cand += len(hits)
            per_issue_cand[issue] += len(hits)
            cand_lens += [len(p) for p in hits]
    return {"n_pages": n_pages, "total_paragraphs": total,
            "candidate_paragraphs": cand,
            "per_issue": {k: {"paragraphs": per_issue[k], "candidates": per_issue_cand[k]}
                          for k in sorted(per_issue)},
            "mean_cand_chars": round(sum(cand_lens) / len(cand_lens), 1) if cand_lens else 0}


def measure_new_issues(n: int = 3) -> dict:
    """对新下载期刊实测（pdftotext -raw），验证外推。"""
    pdfs = sorted(EXTRA.glob("ODQNv2[4-9]*.pdf"))[:n] or sorted(EXTRA.glob("*.pdf"))[:n]
    out = {}
    for pdf in pdfs:
        try:
            txt = subprocess.run(["pdftotext", "-raw", pdf.as_posix(), "-"],
                                 capture_output=True, text=True, timeout=60).stdout
        except Exception as e:  # noqa: BLE001
            out[pdf.stem] = {"error": str(e)}
            continue
        paras = clean_paragraphs(reconstruct_paragraphs(txt))
        hits = [p for p in paras if EVENT_KEYWORDS.search(p)]
        out[pdf.stem] = {"paragraphs": len(paras), "candidates": len(hits)}
    return out


def main() -> int:
    res = census_pages()
    n_issues = len(res["per_issue"])
    cand_per_issue = res["candidate_paragraphs"] / n_issues
    para_per_issue = res["total_paragraphs"] / n_issues
    res["extrapolation"] = {
        "n_existing_issues": n_issues,
        "mean_candidates_per_issue": round(cand_per_issue, 1),
        "mean_paragraphs_per_issue": round(para_per_issue, 1),
        "issues_needed_for_1000": int(1000 / cand_per_issue + 0.999),
        "issues_needed_for_1500": int(1500 / cand_per_issue + 0.999),
        "issues_to_download_for_1000_1500": [
            max(0, int(1000 / cand_per_issue + 0.999) - n_issues),
            max(0, int(1500 / cand_per_issue + 0.999) - n_issues)],
        "new_issues_already_downloaded": len(list(EXTRA.glob("*.pdf"))),
    }
    res["new_issue_spot_check"] = measure_new_issues(3)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    (ROOT / "outputs" / "odqn_paragraph_census.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
