# -*- coding: utf-8 -*-
"""生成一组可复现的最小示例：一份带母版装饰与主题字体/配色的模板、一篇源材料、四张结果图。

示例资产在运行时现场生成，不随包提交二进制文件；因此任何人拿到本 Skill 都能
一条命令复跑出与文档一致的示例，而不是依赖作者机器上的某个 pptx。

    python make_demo.py --outdir examples/demo
"""
import argparse
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
INK = "#1F4E5F"
ACC = "#B4542A"
SUB = "#5B6B72"
RULE = "#C9D2D6"

PAPER = """甲烷二氧化碳干重整镍基催化剂的抗积碳改性

摘要
甲烷二氧化碳干重整可在同一反应中转化两种温室气体，但镍基催化剂在高温下快速积碳失活，限制了工业应用。本文通过铈改性镍基催化剂，考察其在常压、750 ℃、空速 24000 h-1 条件下的转化率、稳定性与积碳行为。结果表明，改性催化剂甲烷转化率达到 71.2%，二氧化碳转化率达到 78.5%，氢气与一氧化碳比值稳定在 1.05。在 50 小时连续运行中，改性催化剂的活性衰减低于 3.0%，而参比催化剂衰减 18.4%。反应后积碳量由 6.4 wt% 降至 2.1 wt%，镍晶粒尺寸由 11.2 nm 减小至 4.8 nm。表征显示改性催化剂比表面积达到 168 m2/g，表面 Ce3+ 占比约 32%。

1 引言
干重整反应为强吸热过程，需在 700 ℃ 以上运行才能获得可接受的转化率。高温下甲烷裂解与一氧化碳歧化两条副反应并行，积碳会覆盖活性位并堵塞孔道。已有工作多通过引入碱金属或贵金属抑制积碳，但碱金属在高温水热条件下易流失，贵金属成本高昂。铈基助剂具备储放氧能力，可在界面处消碳，是一条成本可控的路线。

2 实验方法
催化剂采用共沉淀法制备，镍负载量为 5.0 wt%，氧化铈添加量为 8.0 wt%。前驱体经 110 ℃ 干燥 12 小时，600 ℃ 焙烧 4 小时，反应前在氢气气氛下 700 ℃ 还原 2 小时。活性评价在固定床反应器中进行，反应温度 750 ℃，压力为常压，空速 24000 h-1。产物经气相色谱在线分析，转化率按碳平衡计算。积碳量采用热重分析测定，镍晶粒尺寸由谢乐公式从衍射峰半高宽估算。

3 结果与讨论
3.1 转化率与选择性
改性催化剂在 750 ℃ 下甲烷转化率为 71.2%，二氧化碳转化率为 78.5%，均高于参比催化剂的对应值。氢气与一氧化碳比值由参比的 0.92 提升至 1.05，说明逆水煤气变换副反应受到抑制。

Fig.1 两种催化剂的甲烷与二氧化碳转化率对比（750 ℃，常压，24000 h-1）

3.2 稳定性
50 小时连续运行中，改性催化剂活性衰减低于 3.0%，参比催化剂同期衰减 18.4%。衰减曲线的斜率在前 10 小时快速下降后趋于平缓，说明改性催化剂在初期完成表面重构后进入稳定阶段。

Fig.2 50 小时稳定性测试中的活性衰减曲线

3.3 积碳与粒径
反应后改性催化剂积碳量为 2.1 wt%，参比催化剂为 6.4 wt%。改性催化剂反应后镍晶粒尺寸为 4.8 nm，参比催化剂为 11.2 nm，新鲜催化剂晶粒尺寸为 6.2 nm。积碳量与晶粒尺寸同向变化，说明烧结与积碳存在耦合。

Fig.3 反应后积碳量与镍晶粒尺寸对比

3.4 表面化学
氮气吸附测试显示改性催化剂比表面积为 168 m2/g，参比催化剂为 142 m2/g。X 射线光电子能谱拟合得到表面 Ce3+ 占比约 32%，氧空位峰面积显著高于参比样品。铈的引入提高了表面氧流动性，为积碳提供了额外的氧化路径。

Fig.4 表面铈价态与氧空位峰面积

4 结论
铈改性镍基催化剂在常压、750 ℃ 条件下将甲烷转化率提高到 71.2%，50 小时活性衰减控制在 3.0% 以内。积碳量降至 2.1 wt%，镍晶粒尺寸稳定在 4.8 nm。改性效果来自表面氧流动性的提升，而非活性位数量的增加。本文未考察加压条件与长周期再生性能，这两点是工业放大前必须补做的验证。"""


def _set_theme(prs, major_ea="SimHei", minor_ea="Microsoft YaHei", accent=INK, accent2=ACC, west="Times New Roman"):
    for part in prs.part.package.iter_parts():
        if not str(part.partname).startswith("/ppt/theme/"):
            continue
        el = getattr(part, "_element", None)
        root = el if el is not None else etree.fromstring(part.blob)
        ns = {"a": A}
        for role, ea in (("major", major_ea), ("minor", minor_ea)):
            node = root.find(f".//a:fontScheme/a:{role}Font", ns)
            if node is None:
                continue
            for tag, face in (("a:latin", west), ("a:ea", ea), ("a:cs", west)):  # 西文/数字 Times，中文按角色分工
                el = node.find(tag, ns)
                if el is None:
                    el = etree.SubElement(node, f"{{{A}}}{tag.split(':')[1]}")
                el.set("typeface", face)
        scheme = root.find(".//a:clrScheme", ns)
        if scheme is not None:
            for slot, val in (("accent1", accent.lstrip("#")), ("accent2", accent2.lstrip("#")), ("dk2", "1B2A30")):
                el = scheme.find(f"a:{slot}", ns)
                if el is None:
                    continue
                for ch in list(el):
                    el.remove(ch)
                c = etree.SubElement(el, f"{{{A}}}srgbClr")
                c.set("val", val)
        if getattr(part, "_element", None) is None:
            part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        break


def _rescale(prs, sx, sy):
    """页面改宽后，母版与版式的占位符不会自动跟随；按比例缩放，让版心铺满新幅面。"""
    from pptx.util import Emu

    shapes = []
    for m in prs.slide_masters:
        shapes.extend(list(m.shapes))
        for lay in m.slide_layouts:
            shapes.extend(list(lay.shapes))
    n = 0
    for sh in shapes:
        try:
            x, y, w, h = sh.left, sh.top, sh.width, sh.height
        except Exception:
            continue
        if None in (x, y, w, h):
            continue
        el = sh._element
        spPr = el.find(qn("p:spPr"))
        if spPr is None or spPr.find(qn("a:xfrm")) is None:
            continue
        try:
            sh.left, sh.top = Emu(int(x * sx)), Emu(int(y * sy))
            sh.width, sh.height = Emu(int(w * sx)), Emu(int(h * sy))
            n += 1
        except Exception:
            pass
    return n


def _master_decor(prs):
    """母版级装饰：顶部色条 + 底部细线 + 右下页码锚点。所有页继承，作为套版生效的可见证据。"""
    m = prs.slide_masters[0]
    W, H = prs.slide_width, prs.slide_height
    try:
        bar = m.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, Inches(0.14))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor.from_string(INK.lstrip("#"))
        bar.line.fill.background()
        bar.shadow.inherit = False
        rule = m.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.62), H - Inches(0.52), W - Inches(1.24), Pt(0.9))
        rule.fill.solid()
        rule.fill.fore_color.rgb = RGBColor.from_string(RULE.lstrip("#"))
        rule.line.fill.background()
        rule.shadow.inherit = False
    except Exception:
        tree = m.shapes._spTree
        for y0, h, color in ((0, Inches(0.14), INK), (H - Inches(0.52), Pt(0.9), RULE)):
            sp = etree.SubElement(tree, qn("p:sp"))
            nv = etree.SubElement(sp, qn("p:nvSpPr"))
            etree.SubElement(nv, qn("p:cNvPr"), {"id": str(900 + y0 % 7), "name": f"decor_{y0}"})
            etree.SubElement(nv, qn("p:cNvSpPr"))
            etree.SubElement(nv, qn("p:nvPr"))
            spPr = etree.SubElement(sp, qn("p:spPr"))
            xfrm = etree.SubElement(spPr, qn("a:xfrm"))
            etree.SubElement(xfrm, qn("a:off"), {"x": str(Inches(0.62)), "y": str(int(y0))})
            etree.SubElement(xfrm, qn("a:ext"), {"cx": str(int(W - Inches(1.24))), "cy": str(int(h))})
            geom_el = etree.SubElement(spPr, qn("a:prstGeom"), {"prst": "rect"})
            etree.SubElement(geom_el, qn("a:avLst"))
            fill = etree.SubElement(spPr, qn("a:solidFill"))
            etree.SubElement(fill, qn("a:srgbClr"), {"val": color.lstrip("#")})
            etree.SubElement(spPr, qn("a:ln")).append(etree.Element(qn("a:noFill")))


def _chrome_positions(prs):
    """页脚与页码统一到版心底线与右下角，母版与各版式同步，避免继承到越界位置。"""
    W, H = prs.slide_width, prs.slide_height
    for m in prs.slide_masters:
        for owner in [m] + list(m.slide_layouts):
            for ph in owner.placeholders:
                kind = str(ph.placeholder_format.type)
                try:
                    if "FOOTER" in kind:
                        ph.left, ph.top = Inches(0.67), H - Inches(0.58)
                        ph.width, ph.height = Inches(9.0), Inches(0.36)
                    elif "SLIDE_NUMBER" in kind:
                        ph.left, ph.top = W - Inches(1.45), H - Inches(0.58)
                        ph.width, ph.height = Inches(0.78), Inches(0.36)
                except Exception:
                    pass


def build_template(path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    _rescale(prs, 13.333 / 10.0, 1.0)
    _set_theme(prs)
    _master_decor(prs)
    _chrome_positions(prs)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    prs.save(path)
    return path


def build_paper(path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(PAPER)
    return path


def _style(ax, title="", ylab=""):
    ax.set_title(title, fontsize=11, color=INK, pad=8)
    ax.set_ylabel(ylab, fontsize=9, color=SUB)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#8FA0A8")
    ax.tick_params(labelsize=9, colors="#36474D")
    ax.grid(axis="y", color=RULE, linewidth=0.7, alpha=0.8)
    ax.set_axisbelow(True)


def build_figures(outdir):
    from matplotlib import font_manager

    for cand in (r"C:\Windows\Fonts\msyh.ttc", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
        if os.path.exists(cand):
            font_manager.fontManager.addfont(cand)
            plt.rcParams["font.sans-serif"] = [font_manager.FontProperties(fname=cand).get_name()]
            break
    plt.rcParams["axes.unicode_minus"] = False

    os.makedirs(outdir, exist_ok=True)
    made = []

    fig, ax = plt.subplots(figsize=(5.4, 3.0), dpi=220)
    xs = [0, 0.62]
    ax.bar([x - 0.14 for x in xs], [71.2, 63.5], width=0.26, color=ACC, label=r"CH$_4$")
    ax.bar([x + 0.14 for x in xs], [78.5, 68.1], width=0.26, color=INK, label=r"CO$_2$")
    for x, v in zip([x - 0.14 for x in xs], [71.2, 63.5]):
        ax.text(x, v + 1.2, f"{v}", ha="center", fontsize=9, color="#36474D")
    for x, v in zip([x + 0.14 for x in xs], [78.5, 68.1]):
        ax.text(x, v + 1.2, f"{v}", ha="center", fontsize=9, color="#36474D")
    ax.set_xticks(xs)
    ax.set_xticklabels(["改性", "参比"])
    ax.set_ylim(0, 92)
    _style(ax, "转化率（750 ℃，常压）", "%")
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    p = os.path.join(outdir, "Fig1.png")
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    made.append(p)

    fig, ax = plt.subplots(figsize=(5.4, 3.0), dpi=220)
    h = [0, 5, 10, 20, 30, 40, 50]
    ax.plot(h, [100, 99.4, 99.0, 98.6, 98.1, 97.6, 97.2], color=ACC, marker="o", ms=3.5, lw=1.6, label="改性")
    ax.plot(h, [100, 94.2, 90.6, 86.3, 84.1, 82.6, 81.6], color=SUB, marker="s", ms=3.2, lw=1.4, label="参比")
    ax.set_xlabel("时间 / h", fontsize=9, color=SUB)
    ax.set_ylim(76, 102)
    _style(ax, "50 小时活性衰减", "相对活性 / %")
    ax.legend(frameon=False, fontsize=9, loc="lower left")
    p = os.path.join(outdir, "Fig2.png")
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    made.append(p)

    fig, ax = plt.subplots(figsize=(5.4, 3.0), dpi=220)
    ax.barh([0.34], [6.4], height=0.30, color=SUB, label="参比")
    ax.barh([0], [2.1], height=0.30, color=ACC, label="改性")
    ax.barh([1], [11.2], height=0.30, color=SUB)
    ax.barh([1.34], [4.8], height=0.30, color=ACC)
    ax.text(6.5, 0.34, "6.4", va="center", fontsize=9, color="#36474D")
    ax.text(2.3, 0, "2.1", va="center", fontsize=9, color="#36474D")
    ax.text(11.3, 1, "11.2", va="center", fontsize=9, color="#36474D")
    ax.text(5.0, 1.34, "4.8", va="center", fontsize=9, color="#36474D")
    ax.set_yticks([0.17, 1.17])
    ax.set_yticklabels(["积碳 / wt%", "粒径 / nm"])
    ax.set_xlim(0, 13)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=RULE, linewidth=0.7, alpha=0.8)
    ax.set_title("反应后积碳与镍晶粒尺寸", fontsize=11, color=INK, pad=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    p = os.path.join(outdir, "Fig3.png")
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    made.append(p)

    fig, ax = plt.subplots(figsize=(5.4, 3.0), dpi=220)
    ax.bar([0, 0.66], [32, 18], width=0.34, color=[ACC, SUB])
    ax.text(0, 33.5, "32%", ha="center", fontsize=9, color="#36474D")
    ax.text(0.66, 19.5, "18%", ha="center", fontsize=9, color="#36474D")
    ax.set_xticks([0, 0.66])
    ax.set_xticklabels(["改性", "参比"])
    ax.set_ylim(0, 40)
    _style(ax, r"表面 Ce$^{3+}$ 占比", "%")
    p = os.path.join(outdir, "Fig4.png")
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    made.append(p)
    return made


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default="examples/demo")
    a = ap.parse_args()
    t = build_template(os.path.join(a.outdir, "template.pptx"))
    s = build_paper(os.path.join(a.outdir, "paper.txt"))
    figs = build_figures(os.path.join(a.outdir, "figures"))
    print({"template": t, "source": s, "figures": len(figs)})


if __name__ == "__main__":
    main()
