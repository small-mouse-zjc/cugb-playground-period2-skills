#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""六组形态不同的材料跑同一条管线：一组退化就算没修好。

为什么要有这个文件：本题的材料形态差异极大——论文体有章节标题，
实验记录只有编号段落，会议摘要既无标题也无结论句，还有全英文的。
解析层只要对某一种形态偏心，换一份材料就出碎片词或空图。
这六组各打一个最容易翻车的点，跑通 6/6 才算没退化。

跑法：  python scripts/selfcheck.py [-k 关键字]
"""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUN = os.path.join(HERE, "run.py")

CASE_JSON = {
    "case_id": "SELFCHECK-%s",
    "title": "%s",
    "figure_id": "Graphical Abstract",
    "output_contract": {
        "graphical_abstract.svg": "", "graphical_abstract.pdf": "",
        "graphical_abstract.png": "", "ga_model.json": "", "panels.csv": "",
        "elements.csv": "", "encoding.csv": "", "checks.json": "",
        "export_report.md": "", "revision_log.md": "", "result.json": ""},
}

# ---------------------------------------------------------------- 六组材料

PAPER = """# 超临界 CO₂ 驱替低渗油藏：相态调控与采收率评价

## 1 研究背景

低渗油藏注气开发中，注入气与地层原油能否在储层条件下达到混相，直接决定驱替效率。
超临界 CO₂ 在原油中的溶解会使原油体积膨胀、黏度下降，从而降低最小混相压力。
但低渗岩心的孔隙尺度非均质性强，混相压力的实测值与状态方程预测值往往相差较大，
CO₂ 与地层原油在储层温压条件下的真实混相压力尚不明确，这限制了注气方案的现场设计。

## 2 实验与模拟方法

采用高温高压 PVT 装置测定 CO₂ 与地层原油体系在不同温度下的泡点压力与混相压力，
最高工作压力 70 MPa，控温范围 20–180 ℃。岩心驱替实验采用长度 68 mm 的低渗砂岩岩心，
孔隙度 12.4%，渗透率 0.86 mD，围压 32 MPa，注入速率 0.1 mL/min。

通过组分分析确定地层原油的 C₁–C₅ 组成，用状态方程对相态行为进行拟合，
并结合岩心尺度数值模拟复现驱替过程。岩心在实验前经地层水饱和 48 h，
用以还原束缚水条件。

## 3 结果

在 80 ℃ 条件下，注 CO₂ 后体系的混相压力由 18.6 MPa 降至 15.2 MPa，降幅 18.3%。
岩心驱替中，注入 1.2 PV 的 CO₂ 后采收率由水驱的 34.5% 提高至 46.9%，提高 12.4%。
产出气中 CO₂ 突破时间由 0.62 PV 推迟至 0.78 PV。数值模拟复现的采收率与实验值相差 1.1%，
表明所建相态模型可用于该油藏的条件预测。

## 4 讨论

原油中 CO₂ 溶解引起的体积膨胀与黏度下降是采收率提高的主要机理。
岩心孔隙中碳酸盐胶结物的溶解会形成新的连通通道，但同时析出的沥青质可能堵塞喉道，
这一竞争关系在低渗储层中尤为明显。

## 5 结论

因此，超临界 CO₂ 通过降低混相压力与原油黏度，可以在较低注入压力下实现混相驱替，
为低渗油藏的注气方案设计提供了可量化的依据。
"""

# 有结果句、没有结论句 → 结论面板必须搬用结果句并标注
NO_CONC = """# 页岩储层吸附气解吸特征

## 1 引言

页岩储层的甲烷吸附能力受有机质丰度与孔隙结构控制，解吸行为决定了可采性。
深层页岩的温压条件与浅层差异很大，现有等温吸附模型的适用性尚不清楚。

## 2 实验方法

采用重量法高压吸附仪测定 60 ℃ 下的甲烷吸附等温线，压力点 2–30 MPa。
样品经粉碎至 60–80 目，在 110 ℃ 下真空干燥 24 h 以去除吸附水。

## 3 结果

龙马溪组页岩的兰氏体积由 2.8 m³/t 增至 4.6 m³/t，增加 64.3%。
温度由 30 ℃ 升至 60 ℃ 时兰氏体积下降 21.5%。有机碳含量与兰氏体积呈正相关。
"""

# 没有数值 → 结果面板退化为定性列表，不做视觉编码
NO_NUM = """# 碳酸盐岩裂缝性储层的水驱规律

## 背景

裂缝性碳酸盐岩储层的非均质性强，注水开发中水沿裂缝窜进，基质中的油难以采出。
现存开发方案多沿用砂岩油藏的经验，缺少针对裂缝系统的调整依据。

## 方法

采用岩心尺度的水驱实验结合裂缝网络建模，分析注入水在不同裂缝开度下的推进路径。
通过示踪剂实验判断优势通道的位置，并用数值模拟对注采井网进行对比评价。

## 结果

裂缝开度较大的样品水驱前缘推进速度明显更快，见水时间更早。
基质岩心的采出程度显著低于含裂缝样品，但最终采收率受润湿性影响更大。
示踪剂曲线呈双峰特征，说明存在两条并联的优势通道。

## 结论

因此，裂缝性储层的水驱调控应以封堵优势通道为主，而非单纯提高注水强度。
"""

# 无标题、无分节 → 只能靠线索词分桶
NO_HEAD = """本次工作针对低渗砂岩油藏的注气混相问题展开。低渗油藏的孔隙尺度非均质性使
混相压力难以准确预测，这限制了注气方案的现场设计。研究采用高温高压 PVT 装置
测定了不同温度下的泡点压力，并用状态方程对相态行为进行拟合，同时结合岩心尺度
数值模拟复现了驱替过程。结果表明，混相压力由 21.4 MPa 降至 17.8 MPa，降幅 16.8%；
采收率由 28.6% 提高至 39.2%，提高 10.6%。因此，超临界 CO₂ 可以在较低注入压力下
实现混相驱替，为低渗油藏的注气方案设计提供了依据。
"""

# 全英文 → 分节、线索词、实体兜底都要能认
EN = """# CO2 huff-n-puff in tight oil reservoirs

## Introduction

Tight oil reservoirs often show poor sweep efficiency because the injected gas
cannot reach miscibility at reservoir conditions. Whether supercritical CO2 can
lower the minimum miscibility pressure remains unclear for low-permeability cores.

## Methods

We used a high-pressure PVT cell to measure bubble point pressures from 40 to
120 C, and performed core flooding on tight sandstone cores. The cores were
saturated with formation water for 48 h to restore irreducible water.

## Results

The minimum miscibility pressure decreased from 24.6 MPa to 19.3 MPa, a
reduction of 21.5%. Oil recovery increased from 31.2% to 44.8%, an increase of
13.6%. The numerical model reproduced the core flooding result within 1.4%.

## Conclusion

Therefore supercritical CO2 can achieve miscible displacement at a lower
injection pressure, which provides a quantitative basis for tight oil design.
"""

# 空材料 → 必须 cannot_determine，且不出图
EMPTY = """"""

CASES = [
    ("paper", "论文体：五节齐全，三组成对数值", "超临界 CO₂ 驱替低渗油藏",
     PAPER, "success"),
    ("no_conc", "有结果无结论：结论面板搬用结果句并标注", "页岩储层吸附气解吸特征",
     NO_CONC, "partial"),
    ("no_num", "纯定性：无数值可编码，结果面板退化", "碳酸盐岩裂缝性储层的水驱规律",
     NO_NUM, "partial"),
    ("no_head", "无标题无分节：只靠线索词分桶（四桶仍齐 → success）", "低渗砂岩油藏注气混相",
     NO_HEAD, "success"),
    ("en", "全英文材料：分节/线索词/实体全走英文通道", "CO2 huff-n-puff in tight oil",
     EN, "success"),
    ("empty", "空材料：不出图，status=cannot_determine", "空材料",
     EMPTY, "cannot_determine"),
]

KEYS = ["graphical_abstract.svg", "graphical_abstract.pdf", "ga_model.json",
        "panels.csv", "elements.csv", "encoding.csv", "checks.json",
        "export_report.md", "revision_log.md", "result.json"]

ZERO = ["text_frame_conflicts", "text_overlap", "canvas_overflow", "orphan_arrows",
        "encoding_legend_missing", "number_not_in_source", "entity_not_in_source",
        "min_font_violation"]


def _write_case(tmp, tag, title, body):
    inp = os.path.join(tmp, "input")
    os.makedirs(os.path.join(inp, "materials"), exist_ok=True)
    case = json.loads(json.dumps(CASE_JSON))
    case["case_id"] = CASE_JSON["case_id"] % tag
    case["title"] = title
    with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as f:
        f.write("请根据材料生成一页图形摘要（Graphical Abstract），"
                "单页横向，四要素齐备，数值须可回溯到材料。\n")
    with open(os.path.join(inp, "materials", "material.md"), "w", encoding="utf-8") as f:
        f.write(body)
    return inp


def _check(tag, want, out):
    """返回 (ok, [问题描述])"""
    bad = []
    rj = os.path.join(out, "result.json")
    if not os.path.isfile(rj):
        return False, ["没有 result.json"]
    with open(rj, encoding="utf-8") as f:
        res = json.load(f)
    if res.get("case_id") != "SELFCHECK-%s" % tag:
        bad.append("case_id 没回填：%r" % res.get("case_id"))
    if res.get("status") != want:
        bad.append("status=%r，期望 %r" % (res.get("status"), want))
    if want != "cannot_determine":
        for k in KEYS:
            if k == "graphical_abstract.png":
                continue
            if not os.path.isfile(os.path.join(out, k)):
                bad.append("缺产物 %s" % k)
        ck_path = os.path.join(out, "checks.json")
        if os.path.isfile(ck_path):
            with open(ck_path, encoding="utf-8") as f:
                ck = json.load(f)
            for k in ZERO:
                if ck.get(k):
                    bad.append("%s=%s" % (k, ck[k]))
            if ck.get("traceability", 0) < 0.999:
                bad.append("traceability=%.3f" % ck.get("traceability", 0))
            # 图上的实体/数值必须都能在材料里找到，这条是零容忍
            if ck.get("number_not_in_source") or ck.get("entity_not_in_source"):
                bad.append("有图元无法回溯")
    else:
        if os.path.isfile(os.path.join(out, "graphical_abstract.svg")):
            bad.append("空材料不该出图")
        if not res.get("uncertainties"):
            bad.append("空材料没有写明 uncertainties")
    return (not bad), bad


def main():
    only = None
    for i, a in enumerate(sys.argv[1:]):
        if a in ("-k", "--key") and i + 2 <= len(sys.argv) - 1:
            only = sys.argv[i + 2]
    passed, total = 0, 0
    tmp_root = tempfile.mkdtemp(prefix="ga_selfcheck_")
    try:
        for tag, desc, title, body, want in CASES:
            if only and only not in tag:
                continue
            total += 1
            tmp = os.path.join(tmp_root, tag)
            inp = _write_case(tmp, tag, title, body)
            out = os.path.join(tmp, "out")
            work = os.path.join(tmp, "work")
            p = subprocess.run([sys.executable, RUN, "--input", inp, "--out", out,
                                "--work", work],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if p.returncode != 0:
                print("[FAIL] %-8s %s\n       run.py 退出码 %d\n%s"
                      % (tag, desc, p.returncode,
                         p.stderr.decode("utf-8", "replace")[-600:]))
                continue
            ok, bad = _check(tag, want, out)
            if ok:
                passed += 1
                print("[ ok ] %-8s %s" % (tag, desc))
            else:
                print("[FAIL] %-8s %s" % (tag, desc))
                for b in bad:
                    print("       - %s" % b)
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    print("\n%d/%d 通过" % (passed, total))
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
