#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_review_workbook.py — Batch 6.5 任务 4：人工精校 Excel 工作簿导出

Sheet1 被删因果复核(49)  Sheet2 Q1-Test(233)  Sheet3 Q1-Dev(116)  Sheet4 速查规则
- IAA-60 子集行以「★IAA」标记；ssee_00763/00569/00729 黄色高亮（非标准类待裁定）
- 下拉校验：复核动作 / 校对结论；列宽+自动换行+冻结首行
输出 outputs/ssee_v1_0_annotation_pack/manual_review_workbook.xlsx
"""
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "outputs" / "ssee_v1_0_annotation_pack"
OUT = PACK / "manual_review_workbook.xlsx"
FLAG_IDS = {"ssee_00763", "ssee_00569", "ssee_00729"}

HEAD_FILL = PatternFill("solid", fgColor="D9E1F2")
FLAG_FILL = PatternFill("solid", fgColor="FFF2CC")
IAA_FILL = PatternFill("solid", fgColor="E2EFDA")
WRAP = Alignment(wrap_text=True, vertical="top")


def compact_events(fx):
    lines = []
    for e in fx.get("events", []):
        slots = e.get("slots") or {}
        t = (slots.get("hasOccurrenceTime") or "")[:10]
        objs = []
        for k in ("involvesObject", "affectsObject", "hasPrimaryObject", "hasSecondaryObject"):
            v = slots.get(k)
            for x in (v if isinstance(v, list) else [v] if v else []):
                objs.append(str(x))
        lines.append(f"[{e.get('local_id')}] {e.get('class')} @{t or '?'} "
                     f"obj={','.join(objs[:3]) or '-'} | {(e.get('evidence_quote') or '')[:80]}")
    return "\n".join(lines)


def compact_causals(fx):
    lines = []
    for c in fx.get("causal_assertions", []):
        lines.append(f"[{c.get('local_id')}] {c.get('class')} : {c.get('cause')}→{c.get('effect')}"
                     f" | {(c.get('evidence_quote') or '')[:80]}")
    return "\n".join(lines)


def style_header(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "A2"


def main() -> int:
    iaa = json.loads((PACK / "iaa_double_blind_60.json").read_text(encoding="utf-8"))
    iaa_ids = {x["ssee_id"] for x in (iaa if isinstance(iaa, list) else iaa.get("items", []))}
    q1 = [json.loads(l) for l in open(PACK / "Q1_gold_test_dev_full.jsonl", encoding="utf-8")]
    dropped = [json.loads(l) for l in open(PACK / "q_causal_dropped_56.jsonl", encoding="utf-8")]

    wb = Workbook()

    # ---- Sheet1 被删因果复核 ----
    ws = wb.active
    ws.title = "被删因果复核49"
    ws.append(["ssee_id", "split", "issue", "原因果类", "cause 事件", "effect 事件",
               "证据句(原文摘录)", "段落原文(截500)", "复核动作", "改判类别(若改)", "备注"])
    for r in dropped:
        cause = r.get("cause") or {}
        effect = r.get("effect") or {}
        c_txt = f"{cause.get('class','?')}: {str(cause.get('evidence',''))[:70]}" \
            if isinstance(cause, dict) else str(cause)[:80]
        e_txt = f"{effect.get('class','?')}: {str(effect.get('evidence',''))[:70]}" \
            if isinstance(effect, dict) else str(effect)[:80]
        ws.append([r["ssee_id"], r["split"], r.get("issue", ""), r["causal_class"],
                   c_txt, e_txt, r.get("evidence_quote", ""), r.get("text", "")[:500],
                   "", "", r.get("review_note", "")])
    style_header(ws, [12, 7, 12, 22, 40, 40, 55, 60, 12, 22, 24])
    dv = DataValidation(type="list",
                        formula1='"保留(真因果),删除(假因果),改判类别,待定"',
                        allow_blank=True, showDropDown=False)
    ws.add_data_validation(dv)
    dv.add(f"I2:I{ws.max_row}")
    dv2 = DataValidation(type="list",
                         formula1='"DirectCausalAssertion,IndirectCausalAssertion,'
                                  'PromotingCausalAssertion,InhibitingCausalAssertion,'
                                  'MultiCauseAssertion"',
                         allow_blank=True, showDropDown=False)
    ws.add_data_validation(dv2)
    dv2.add(f"J2:J{ws.max_row}")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = WRAP

    # ---- Sheet2/3 Q1 Test/Dev ----
    for split, title in (("test", "Q1-Test233"), ("dev", "Q1-Dev116")):
        ws = wb.create_sheet(title)
        ws.append(["ssee_id", "标记", "issue", "段落原文", "预标注事件(紧凑)",
                   "预标注因果(紧凑)", "校对结论", "修改后事件JSON(可选)", "备注"])
        rows = [r for r in q1 if r.get("split") == split]
        rows.sort(key=lambda r: r["ssee_id"])
        for r in rows:
            sid = r["ssee_id"]
            fx = r.get("final_extraction") or r.get("extraction") or {}
            mark = ("★IAA " if sid in iaa_ids else "") + ("⚠非标准类" if sid in FLAG_IDS else "")
            ws.append([sid, mark.strip(), r.get("issue", ""), r.get("text", ""),
                       compact_events(fx), compact_causals(fx), "", "", ""])
            if sid in FLAG_IDS:
                for c in ws[ws.max_row]:
                    c.fill = FLAG_FILL
            elif sid in iaa_ids:
                ws.cell(row=ws.max_row, column=2).fill = IAA_FILL
        style_header(ws, [12, 12, 12, 70, 60, 50, 12, 45, 22])
        dv = DataValidation(type="list", formula1='"接受,修改,删除整段,待定"',
                            allow_blank=True, showDropDown=False)
        ws.add_data_validation(dv)
        dv.add(f"G2:G{ws.max_row}")
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = WRAP

    # ---- Sheet4 速查规则 ----
    ws = wb.create_sheet("标注速查")
    ws.append(["类别/规则", "定义与判定要点", "正例", "反例/注意"])
    rows = [
        ["OrbitManeuverEvent", "主动轨道机动（规避/抬轨/离轨/入库），须有主体+时间",
         "ISS conducted a debris avoidance maneuver on 11 May", "计划中的机动（未发生）不抽"],
        ["FragmentationEvent", "解体/爆炸/碰撞碎裂/反卫试验致碎，含历史回顾",
         "the ASAT test destroyed Cosmos 1408", "统计口吻提及的具体事件也抽"],
        ["DetectionEvent", "首次探测/新目标编目/再入观测确认",
         "S4S identified a breakup associated with ZQ-2E", "持续跟踪≠探测（见 Tracking）"],
        ["TrackingEvent", "对特定目标/碎片云的持续跟踪监视（独立成事件）",
         "initiated a 25-day study to monitor the debris cloud", "勿并入宿主事件证据句"],
        ["ApproachEvent", "交会接近过程（未达风险阈值的中性接近）", "closed to within 1 km", "有 pc/miss 数值多为 CollisionRisk"],
        ["CollisionRiskEvent", "高置信交会风险（有 pc/miss/hbr 或官方告警）",
         "conjunction with pc 3e-4 at TCA 12:40", "无原文数值禁填 pc/miss/hbr"],
        ["DebrisRiskEvent", "碎片云/密度升高带来的泛化风险", "debris population increases risk", "与 CollisionRisk 区分：无具体交会对象"],
        ["Direct", "A 物理机制直接引发 B", "collision created a debris cloud", "仅时序并列≠因果"],
        ["Indirect", "A 经中间环节引发 B", "未钝化→燃料爆炸→碎裂", "机制链须可陈述"],
        ["Promoting", "A 加剧 B 的风险/规模（非唯一成因）", "growing debris increases conjunction risk", "区别于 Direct 的充分性"],
        ["Inhibiting", "A 抑制/消除 B（含规避机动降风险）", "maneuver mitigated the risk", "机动时间须≤交会时间"],
        ["MultiCause", "≥2 事件共同导致同一结果", "both breakups raised the background", "单因勿用此类"],
        ["数值规则", "pc/miss/hbr 仅当原文明确数值才填；'发生碰撞'≠pc=1.0", "pc of 1 in 10,000 → 1e-4", "无出处一律省略"],
        ["时间规则", "ISO 8601；仅年份→YYYY-01-01 并在备注注明", "2021-11-15", "倒置因果对（果在因前）禁止"],
        ["⚠非标准类裁定", "ssee_00763(裸SpaceEvent,test)/ssee_00569(TestEvent,train)/ssee_00729(裸SpaceEvent,train)",
         "建议：00763→FragmentationEvent；00569→删除或 DetectionEvent；00729→FragmentationEvent(再入解体)",
         "裁定写入对应行备注"],
    ]
    for r in rows:
        ws.append(r)
    style_header(ws, [24, 55, 45, 40])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = WRAP

    wb.save(OUT)
    n_t = sum(1 for r in q1 if r.get("split") == "test")
    n_d = sum(1 for r in q1 if r.get("split") == "dev")
    print(f"-> {OUT}")
    print(f"Sheet1 被删因果 {len(dropped)} 行 | Sheet2 Test {n_t} 行 | "
          f"Sheet3 Dev {n_d} 行 | IAA 标记 {len(iaa_ids)} | 高亮 {len(FLAG_IDS)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
