#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
data_inventory.py — 数据资产全景盘点（Batch 1 / 任务 4）

只读扫描 $PROJ_ROOT/data/raw/（软链接指向的已有原始数据）及 notes/found_assets.txt
中记录的其他数据目录，生成：
  $PROJ_ROOT/notes/data_inventory.md
  $PROJ_ROOT/notes/data_inventory.xlsx

盘点内容：
  1. 文本语料：来源/文件数/段落数/语言/时间跨度/2 条样例/关键词粗统计
     （解体 fragmentation、接近 approach/conjunction、碰撞风险 collision risk、机动 maneuver）
  2. 交会数据集（TraCSS / 多历元 CDM / ESA Kelvins）：
     行数/列名/缺失率/时间跨度；event_id 核查；≥2/≥5/≥10 快照交会数；Pc/距离/HBR/半径字段
  3. TLE 历史：NORAD 数、典型目标（ISS/天宫/CZ-6A/Starlink）、时间跨度、平均历元间隔
  4. 编目数据（SATCAT/DISCOS）：条目数/版本日期/字段
  5. SpaceTransformers：路径/底座类型/可否加载

用法：  python data_inventory.py [--proj-root PATH] [--max-rows-per-file 2000000]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

KEYWORDS = {
    "解体/fragmentation": re.compile(r"解体|碎裂|fragment", re.I),
    "接近/approach/conjunction": re.compile(r"接近|交会|approach|conjunction", re.I),
    "碰撞风险/collision risk": re.compile(r"碰撞|collision", re.I),
    "机动/maneuver": re.compile(r"机动|变轨|maneuver|manoeuvre", re.I),
}

EVENT_ID_CANDIDATES = [
    "event_id", "EVENT_ID", "conjunction_id", "CONJUNCTION_ID", "cdm_id", "CDM_ID",
    "eventid", "conj_id", "screening_id",
]
PC_CANDIDATES = ["pc", "PC", "collision_probability", "COLLISION_PROBABILITY", "prob", "P_c"]
MISS_CANDIDATES = [
    "miss_distance", "MISS_DISTANCE", "min_range", "MIN_RANGE", "distance",
    "range", "miss_distance_m", "MISS_DISTANCE_M",
]
HBR_CANDIDATES = [
    "hbr", "HBR", "hard_body_radius", "HARD_BODY_RADIUS", "combined_radius",
    "radius", "RADIUS", "object_radius", "dia", "diameter", "length", "size",
]
TIME_CANDIDATES = [
    "tca", "TCA", "epoch", "EPOCH", "time", "TIME", "date", "DATE",
    "creation_date", "CREATION_DATE", "epoch_utc",
]

TEXT_EXT = {".txt", ".md", ".json", ".jsonl", ".xml", ".html", ".htm"}
TABLE_EXT = {".csv", ".tsv", ".parquet", ".xlsx", ".xls"}
TABLE_GZ_EXT = (".csv.gz", ".tsv.gz")
TLE_EXT = {".tle", ".txt", ".2le"}


def is_table(path: Path) -> bool:
    n = path.name.lower()
    return path.suffix.lower() in TABLE_EXT or n.endswith(TABLE_GZ_EXT)


def log(msg: str) -> None:
    print(f"[inventory] {msg}", flush=True)


def read_table(path: Path, max_rows: int):
    import pandas as pd
    name = path.name.lower()
    try:
        if name.endswith(".csv") or name.endswith(".csv.gz"):
            return pd.read_csv(path, nrows=max_rows, low_memory=False)
        if name.endswith(".tsv") or name.endswith(".tsv.gz"):
            return pd.read_csv(path, sep="\t", nrows=max_rows, low_memory=False)
        ext = path.suffix.lower()
        if ext == ".parquet":
            return pd.read_parquet(path)
        if ext in (".xlsx", ".xls"):
            return pd.read_excel(path, nrows=max_rows)
    except Exception as e:  # noqa: BLE001
        log(f"  读取失败 {path}: {e}")
    return None


def find_time_span(df):
    for col in df.columns:
        if col.lower() in [c.lower() for c in TIME_CANDIDATES]:
            try:
                ts = __import__("pandas").to_datetime(df[col], errors="coerce", utc=True)
                if ts.notna().sum() > 0:
                    return col, str(ts.min()), str(ts.max())
            except Exception:  # noqa: BLE001
                continue
    return None, None, None


def inventory_tables(files, max_rows, section_rows):
    import pandas as pd
    results = []
    for f in files:
        df = read_table(f, max_rows)
        if df is None:
            continue
        row = {
            "file": str(f),
            "rows": len(df),
            "cols": len(df.columns),
            "columns": ", ".join(map(str, df.columns[:40])),
            "missing_rate": round(float(df.isna().mean().mean()), 4),
        }
        tcol, tmin, tmax = find_time_span(df)
        row["time_col"], row["time_min"], row["time_max"] = tcol, tmin, tmax
        lower = {str(c).lower(): c for c in df.columns}
        row["event_id_col"] = next((lower[c.lower()] for c in EVENT_ID_CANDIDATES if c.lower() in lower), None)
        row["pc_col"] = next((lower[c.lower()] for c in PC_CANDIDATES if c.lower() in lower), None)
        row["miss_col"] = next((lower[c.lower()] for c in MISS_CANDIDATES if c.lower() in lower), None)
        row["hbr_col"] = next((lower[c.lower()] for c in HBR_CANDIDATES if c.lower() in lower), None)
        # 多历元核查：按 event_id 分组的快照数分布
        if row["event_id_col"]:
            vc = df[row["event_id_col"]].value_counts()
            row["events_total"] = int(vc.size)
            row["events_ge2"] = int((vc >= 2).sum())
            row["events_ge5"] = int((vc >= 5).sum())
            row["events_ge10"] = int((vc >= 10).sum())
            row["snapshots_max"] = int(vc.max())
        results.append(row)
        log(f"  表格 {f.name}: {len(df)} 行 × {len(df.columns)} 列, event_id={row['event_id_col']}, "
            f"Pc={row['pc_col']}, miss={row['miss_col']}, HBR={row['hbr_col']}")
        section_rows.append(row)
    return results


def inventory_texts(files, section_rows, samples_out):
    rows = []
    for f in files:
        try:
            text = f.read_text(errors="ignore")
        except Exception as e:  # noqa: BLE001
            log(f"  读取失败 {f}: {e}")
            continue
        # jsonl 按行、其余按空行分段
        if f.suffix.lower() == ".jsonl":
            docs = [ln for ln in text.splitlines() if ln.strip()]
        else:
            docs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        kw = {name: len(pat.findall(text)) for name, pat in KEYWORDS.items()}
        dates = re.findall(r"20[0-2]\d[-/年][01]?\d[-/月][0-3]?\d", text)
        langs = "zh" if re.search(r"[一-鿿]", text) else "en"
        row = {
            "file": str(f), "docs": len(docs), "lang_guess": langs,
            "time_mentions_min": min(dates) if dates else None,
            "time_mentions_max": max(dates) if dates else None,
            **{f"kw:{k}": v for k, v in kw.items()},
        }
        rows.append(row)
        section_rows.append(row)
        for d in docs[:2]:
            samples_out.append({"file": str(f), "sample": d[:500]})
    return rows


def inventory_tle(files, section_rows):
    import datetime as dt
    norads = Counter()
    epochs = defaultdict(list)
    name_hints = Counter()
    for f in files:
        try:
            lines = f.read_text(errors="ignore").splitlines()
        except Exception:  # noqa: BLE001
            continue
        for i, ln in enumerate(lines):
            if ln.startswith("1 ") and len(ln) >= 32:
                norad = ln[2:7].strip()
                norads[norad] += 1
                try:
                    yy = int(ln[18:20])
                    year = 2000 + yy if yy < 57 else 1900 + yy
                    day = float(ln[20:32])
                    epochs[norad].append(year + day / 366.0)
                except ValueError:
                    pass
            elif ln.startswith("0 "):
                name_hints[ln[2:].strip().upper()] += 1
    typical = {}
    for key, pat in {"ISS": r"ISS|ZARYA", "Tiangong/天宫": r"TIANHE|TIANGONG|CSS|WENTIAN|MENGTIAN",
                     "CZ-6A": r"CZ-6A|LONG MARCH 6A", "Starlink": r"STARLINK"}.items():
        typical[key] = sum(c for n, c in name_hints.items() if re.search(pat, n))
    intervals = []
    spans = []
    for norad, eps in epochs.items():
        if len(eps) >= 2:
            eps.sort()
            spans.append(eps[-1] - eps[0])
            intervals.extend((eps[i + 1] - eps[i]) * 24 for i in range(len(eps) - 1))
    row = {
        "files": len(files),
        "norad_count": len(norads),
        "tle_records": sum(norads.values()),
        "typical_targets": typical,
        "span_years_max": round(max(spans), 2) if spans else None,
        "mean_epoch_interval_hours": round(sum(intervals) / len(intervals), 2) if intervals else None,
    }
    section_rows.append(row)
    log(f"  TLE: {len(norads)} 个 NORAD 目标, 典型目标 {typical}")
    return row


def try_load_spacetransformers(paths, section_rows):
    for p in paths:
        row = {"path": str(p), "base": None, "loadable": None}
        name = p.name.lower()
        for base in ("spaceroberta", "spacescibert", "spacebert"):
            if base in name:
                row["base"] = base
        try:
            from transformers import AutoModel, AutoTokenizer
            AutoTokenizer.from_pretrained(p.as_posix())
            AutoModel.from_pretrained(p.as_posix())
            row["loadable"] = True
        except Exception as e:  # noqa: BLE001
            row["loadable"] = f"False: {e}"
        section_rows.append(row)
        log(f"  SpaceTransformers {p}: base={row['base']}, loadable={row['loadable']}")


def main() -> int:
    ap = argparse.ArgumentParser(description="数据资产全景盘点（只读）")
    ap.add_argument("--proj-root", default=os.environ.get("PROJ_ROOT", str(Path(__file__).resolve().parents[1])))
    ap.add_argument("--max-rows-per-file", type=int, default=2_000_000)
    args = ap.parse_args()

    proj_root = Path(args.proj_root).resolve()
    raw = proj_root / "data" / "raw"
    notes = proj_root / "notes"
    notes.mkdir(parents=True, exist_ok=True)

    # 扫描根：data/raw 下的软链接目标 + found_assets.txt 里的数据目录
    scan_roots = []
    if raw.exists():
        for entry in sorted(raw.iterdir()):
            target = entry.resolve() if entry.is_symlink() else entry
            if target.exists():
                scan_roots.append((entry.name, target))
    found_file = notes / "found_assets.txt"
    if found_file.exists():
        for ln in found_file.read_text().splitlines():
            p = Path(ln.strip())
            if p.is_dir() and re.search(r"TraCSS|kelvins|esa-collision|debris|SATCAT|DISCOS|TLE|SpaceTransformer|SpaceRoBERTa|SpaceSciBERT|SpaceBERT", ln, re.I):
                scan_roots.append((p.name, p))
    # 去重
    seen, uniq = set(), []
    for name, p in scan_roots:
        if p.as_posix() not in seen:
            seen.add(p.as_posix())
            uniq.append((name, p))
    scan_roots = uniq

    if not scan_roots:
        log("未发现任何数据目录（data/raw 为空且 found_assets.txt 无记录）。请先运行 batch1_bootstrap.sh。")
        return 2

    log(f"扫描根：{[n for n, _ in scan_roots]}")

    md = ["# 数据资产盘点（data_inventory）", ""]
    xlsx_sheets: dict[str, list[dict]] = defaultdict(list)
    samples: list[dict] = []
    b3_rows: list[dict] = []

    for name, root in scan_roots:
        md.append(f"\n## 来源：{name}（`{root}`）\n")
        files = [f for f in root.rglob("*") if f.is_file() or f.is_symlink()]
        tables = [f for f in files if is_table(f)]
        texts = [f for f in files if f.suffix.lower() in TEXT_EXT and f.stat().st_size < 200 * 1024 * 1024]
        tles = [f for f in files if f.suffix.lower() in TLE_EXT and re.search(r"tle|satcat|tle", f.as_posix(), re.I)]
        st_dirs = [d for d in {f.parent for f in files} if re.search(r"SpaceRoBERTa|SpaceSciBERT|SpaceBERT|SpaceTransformers", d.as_posix(), re.I)]

        md.append(f"- 文件总数：{len(files)}（表格 {len(tables)}，文本 {len(texts)}，TLE 候选 {len(tles)}）")

        if tables:
            md.append("\n### 表格数据\n")
            md.append("| 文件 | 行数 | 列数 | 缺失率 | 时间列 | 时间跨度 | event_id | Pc | miss | HBR |")
            md.append("|---|---|---|---|---|---|---|---|---|---|")
            rows = []
            inventory_tables(tables, args.max_rows_per_file, rows)
            for r in rows:
                span = f"{r.get('time_min')} ~ {r.get('time_max')}" if r.get("time_min") else "-"
                md.append(f"| {Path(r['file']).name} | {r['rows']} | {r['cols']} | {r['missing_rate']} | "
                          f"{r.get('time_col') or '-'} | {span} | {r.get('event_id_col') or '-'} | "
                          f"{r.get('pc_col') or '-'} | {r.get('miss_col') or '-'} | {r.get('hbr_col') or '-'} |")
                if r.get("event_id_col"):
                    md.append(f"\n  - 多历元核查 `{Path(r['file']).name}`：交会总数 {r['events_total']}，"
                              f"≥2 快照 {r['events_ge2']}，≥5 快照 {r['events_ge5']}，≥10 快照 {r['events_ge10']}，"
                              f"单交会最多快照 {r['snapshots_max']}")
                    b3_rows.append(r)
            xlsx_sheets["tables"].extend(rows)

        if texts and not tables:
            md.append("\n### 文本语料\n")
            md.append("| 文件 | 段落/文档数 | 语言 | 时间跨度(提及) | 关键词统计 |")
            md.append("|---|---|---|---|---|")
            rows = []
            inventory_texts(texts[:200], rows, samples)  # 每来源最多 200 个文本，防扫描过久
            for r in rows[:50]:
                kw = {k[3:]: v for k, v in r.items() if k.startswith("kw:")}
                md.append(f"| {Path(r['file']).name} | {r['docs']} | {r['lang_guess']} | "
                          f"{r.get('time_mentions_min') or '-'} ~ {r.get('time_mentions_max') or '-'} | {kw} |")
            xlsx_sheets["texts"].extend(rows)

        if tles:
            md.append("\n### TLE 历史\n")
            row = inventory_tle(tles, [])
            md.append(f"- NORAD 目标数：{row['norad_count']}；TLE 记录数：{row['tle_records']}")
            md.append(f"- 典型目标：{row['typical_targets']}")
            md.append(f"- 最大时间跨度：{row['span_years_max']} 年；平均历元间隔：{row['mean_epoch_interval_hours']} 小时")
            xlsx_sheets["tle"].append(row)

        if st_dirs:
            md.append("\n### SpaceTransformers\n")
            rows = []
            try_load_spacetransformers(sorted(st_dirs), rows)
            for r in rows:
                md.append(f"- `{r['path']}`：底座 {r['base'] or '未识别'}，可加载：{r['loadable']}")
            xlsx_sheets["spacetransformers"].extend(rows)

    # ---- 样例 ----
    if samples:
        md.append("\n## 文本样例（每来源 ≤2 条）\n")
        for s in samples[:20]:
            md.append(f"### {s['file']}\n```\n{s['sample']}\n```\n")

    # ---- B3 可行性结论 ----
    md.append("\n## 多历元 CDM / B3 可行性结论\n")
    if b3_rows:
        for r in b3_rows:
            md.append(f"- `{r['file']}`：event_id=`{r['event_id_col']}`，≥2/≥5/≥10 快照交会数 = "
                      f"{r['events_ge2']}/{r['events_ge5']}/{r['events_ge10']}，"
                      f"Pc 字段=`{r.get('pc_col')}`，距离字段=`{r.get('miss_col')}`，HBR/尺寸字段=`{r.get('hbr_col')}`")
    else:
        md.append("- 未发现带 event_id 的交会表格，B3 状态演化实验数据可行性 **待确认**。")

    (notes / "data_inventory.md").write_text("\n".join(md), encoding="utf-8")
    log(f"已写入 {notes / 'data_inventory.md'}")

    try:
        import pandas as pd
        with pd.ExcelWriter(notes / "data_inventory.xlsx") as writer:
            for sheet, rows in xlsx_sheets.items():
                if rows:
                    pd.DataFrame(rows).to_excel(writer, sheet_name=sheet[:31], index=False)
            if samples:
                pd.DataFrame(samples).to_excel(writer, sheet_name="samples", index=False)
        log(f"已写入 {notes / 'data_inventory.xlsx'}")
    except Exception as e:  # noqa: BLE001
        log(f"写入 xlsx 失败：{e}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
