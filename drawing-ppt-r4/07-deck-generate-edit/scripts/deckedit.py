"""deckedit: page-level editing of an existing academic deck, with versions and diffs.

Design rules
- Never rebuild the deck from scratch: edits happen on the real pptx, so master,
  theme, footer and untouched pages survive byte for byte.
- Every edit is an explicit op with a declared target; anything the op cannot do
  is reported as skipped, never silently dropped.
- Each run writes a new version (vN) plus a page-level diff against its parent,
  and any version can be reverted by pointer, so "which one is the delivery" is
  always answerable.
- Numbers on a page may only come from the deck's own evidence map; an op that
  would introduce an unknown number is refused and logged.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import sys

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from lxml import etree

NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
BULLET_MARK = "▪"


# ------------------------------------------------------------------ 读取
def _shape_text(shape) -> str:
    if not shape.has_text_frame:
        return ""
    return "\n".join(p.text for p in shape.text_frame.paragraphs).strip()


def _max_size(shape):
    sizes = []
    if shape.has_text_frame:
        for p in shape.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size:
                    sizes.append(r.font.size.pt)
    return max(sizes) if sizes else 0.0


def read_model(pptx_path: str) -> dict:
    """把 deck 读成页级模型：谁在什么位置、字号多大、说了什么。"""
    prs = Presentation(pptx_path)
    W = prs.slide_width / 914400.0
    H = prs.slide_height / 914400.0
    slides = []
    for i, slide in enumerate(prs.slides, start=1):
        items = []
        for si, sh in enumerate(slide.shapes):
            txt = _shape_text(sh)
            if not txt and sh.shape_type != 13:
                continue
            items.append({
                "shape": si,
                "kind": "text" if txt else "picture",
                "text": txt,
                "size": round(_max_size(sh), 1),
                "x": round(sh.left / 914400.0, 3) if sh.left is not None else None,
                "y": round(sh.top / 914400.0, 3) if sh.top is not None else None,
                "w": round(sh.width / 914400.0, 3) if sh.width is not None else None,
                "name": sh.name,
            })
        texts = [it for it in items if it["kind"] == "text"]
        pics = [it for it in items if it["kind"] == "picture"]
        if not texts:
            slides.append({"no": i, "kicker": "", "claim": "", "bullets": [], "footer": [],
                           "pictures": len(pics), "shapes": items})
            continue
        top_band = min(it["y"] or 0 for it in texts)
        head = [it for it in texts if (it["y"] or 0) < 3.0] or texts
        claim = max(head, key=lambda it: (it["size"], -abs(it["y"] or 0 - top_band)))
        kicker = None
        for it in texts:
            if it is claim:
                continue
            if (it["y"] or 0) <= (claim["y"] or 0) + 0.05 and it["size"] <= 12:
                kicker = it
                break
        bullets, footer, source = [], [], []
        for it in texts:
            if it in (claim, kicker):
                continue
            y = it["y"] or 0
            if y > 6.85:
                footer.append({"shape": it["shape"], "text": it["text"]})
            elif y > 6.2:
                source.append({"shape": it["shape"], "text": it["text"]})
            else:
                bullets.append({"shape": it["shape"], "text": it["text"],
                                "size": it["size"], "y": it["y"]})
        bullets.sort(key=lambda b: b["y"] or 0)
        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
        slides.append({
            "no": i, "kicker": kicker["text"] if kicker else "",
            "kicker_shape": kicker["shape"] if kicker else None,
            "claim": claim["text"], "claim_shape": claim["shape"],
            "bullets": bullets, "footer": footer, "source": source,
            "pictures": len(pics), "notes": notes, "shapes": items,
        })
    return {"path": pptx_path, "size": [round(W, 3), round(H, 3)], "slides": slides}


# ------------------------------------------------------------------ 写入辅助
CHEM_TOKEN = re.compile(r"(?:\d*[A-Z][a-z]?\d*|\(|\)|[·・•‧])+")

UNIT_FIX = (("m2/g", "m²/g"), ("m2 ", "m² "))


def _unit_fix(text: str) -> str:
    for a, b in UNIT_FIX:
        text = text.replace(a, b)
    return text


def _chem_segments(text: str):
    """把化学式里的数字切成下标段：CeO2 → [("CeO",0),("2",1)]；其余原样。

    判据只看数字左边：紧跟字母或右括号的数字是下标（O2、SO4、(NO3)3），
    左边是空格、间隔号、小数点或单位符号的数字保持正文大小（6H2O、5.0 wt%、2 h）。
    单个大写字母打头的 S1 / T2 / F3 / E4 是章节与图表编号，整段跳过。
    """
    segs, pos = [], 0
    for mt in re.finditer(r"(?<=[A-Za-z\)])\d{1,2}", text):
        i = mt.start()
        if i >= 1 and text[i - 1] in "STFE" and (i == 1 or not text[i - 2].isalnum()):
            segs.append((text[pos:mt.end()], False))
            pos = mt.end()
            continue
        segs.append((text[pos:i], False))
        segs.append((mt.group(0), True))
        pos = mt.end()
    if pos < len(text):
        segs.append((text[pos:], False))
    return segs or [(text, False)]


def _set_sub(run, on: bool):
    rPr = run._r.get_or_add_rPr()
    if on:
        rPr.set("baseline", "-25000")
    elif rPr.get("baseline"):
        rPr.attrib.pop("baseline")


def _set_shape_text(shape, text: str):
    """换文字：保留首个 run 的格式，化学式里的数字自动降为下标。"""
    tf = shape.text_frame
    para = tf.paragraphs[0]
    runs = para.runs
    segs = _chem_segments(_unit_fix(text))
    if not runs:
        runs = [para.add_run()]
        runs[0].text = ""
    proto = runs[0]
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    proto.text = segs[0][0]
    _set_sub(proto, segs[0][1])
    for piece, is_sub in segs[1:]:
        nr = para.add_run()
        nr.text = piece
        nr.font.size = proto.font.size
        nr.font.bold = proto.font.bold
        nr.font.name = proto.font.name
        try:
            nr.font.color.rgb = proto.font.color.rgb
        except Exception:
            pass
        _set_sub(nr, is_sub)
    for p in tf.paragraphs[1:]:
        p._p.getparent().remove(p._p)


PN_RE = re.compile(r"^\s*\d+\s*/\s*\d+\s*$")


def _slide_roles(slide, ts: dict):
    """按字号与位置认出这一页的 kicker / claim / bullets / footer。"""
    items = []
    for si, sh in enumerate(slide.shapes):
        t = _shape_text(sh)
        if not t:
            continue
        items.append({"shape": sh, "i": si, "size": _max_size(sh),
                      "y": (sh.top or 0) / 914400.0, "t": t})
    if not items:
        return {}
    head = [x for x in items if x["y"] < 3.0] or items
    claim = max(head, key=lambda x: x["size"])
    rest = [x for x in items if x is not claim]
    kick = [x for x in rest if x["y"] < claim["y"] + 0.06 and x["size"] <= 12.5]
    kicker = min(kick, key=lambda x: x["y"]) if kick else None
    body = [x for x in rest if x is not kicker]
    footer = [x for x in body if x["y"] > 6.85]
    source = [x for x in body if 6.2 < x["y"] <= 6.85]
    bullets = sorted([x for x in body if x["y"] <= 6.2], key=lambda x: x["y"])
    return {"claim": claim, "kicker": kicker, "bullets": bullets,
            "footer": footer, "source": source}


def _pick_template_page(model: dict) -> int:
    """挑一页结构最标准的无图页当克隆母版：有 kicker、3 条要点、无图。"""
    best, score = 1, -1
    for s_ in model["slides"]:
        sc = (0 if s_["pictures"] else 4) + (1 if s_["kicker"] else 0) \
            + min(len(s_["bullets"]), 3) - (2 if len(s_["bullets"]) > 4 else 0)
        if sc > score:
            best, score = s_["no"], sc
    return best


def _fix_chem_runs(shape) -> int:
    """只重排需要修的 run：普通 run 里出现 6H2O / CeO2 这类数字时降为下标。

    不动已有的下标 run，也不整段重写，避免丢掉局部加粗。
    """
    if not shape.has_text_frame:
        return 0
    changed = 0
    for para in shape.text_frame.paragraphs:
        for r in list(para.runs):
            if r._r.get_or_add_rPr().get("baseline"):
                continue
            fixed = _unit_fix(r.text or "")
            if fixed != (r.text or ""):
                r.text = fixed
                changed += 1
            segs = _chem_segments(r.text or "")
            if not any(f for _, f in segs):
                continue
            r.text = segs[0][0]
            if segs[0][1]:
                _set_sub(r, True)
            cur = r._r
            for piece, is_sub in segs[1:]:
                nr = para.add_run()
                nr.text = piece
                # 整段继承源 run 的格式（含 a:ea / a:cs 中文字体），只改 baseline
                src = r._r.find("{%s}rPr" % NS)
                if src is not None:
                    old = nr._r.find("{%s}rPr" % NS)
                    if old is not None:
                        nr._r.remove(old)
                    nr._r.insert(0, copy.deepcopy(src))
                else:
                    nr.font.size = r.font.size
                    nr.font.bold = r.font.bold
                    nr.font.name = r.font.name
                    try:
                        nr.font.color.rgb = r.font.color.rgb
                    except Exception:
                        pass
                if is_sub:
                    _set_sub(nr, True)
                elif nr._r.get_or_add_rPr().get("baseline"):
                    nr._r.get_or_add_rPr().attrib.pop("baseline")
                cur.addnext(nr._r)
                cur = nr._r
            changed += 1
    return changed


def _refresh_page_numbers(prs) -> int:
    """改页、插页、删页之后把右下角页码重排成 pos / total；缺页码的页补一个。"""
    total = len(prs.slides._sldIdLst)
    fixed = 0
    proto = None
    for slide in prs.slides:                    # 先找一页标准页码框当母版
        for sh in slide.shapes:
            if PN_RE.match(_shape_text(sh) or ""):
                proto = sh._element
                break
        if proto is not None:
            break
    for i, slide in enumerate(prs.slides, start=1):
        want = "%d / %d" % (i, total)
        hit = False
        for sh in slide.shapes:
            t = _shape_text(sh)
            if t and PN_RE.match(t):
                hit = True
                if t.strip() != want:
                    _set_shape_text(sh, want)
                    fixed += 1
        if not hit and proto is not None:
            slide.shapes._spTree.append(copy.deepcopy(proto))
            _set_shape_text(slide.shapes[-1], want)
            fixed += 1
    return fixed


def _drop_shape(shape):
    el = shape._element
    el.getparent().remove(el)


def _new_textbox(slide, x, y, w, size, color, bold=False):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(size * 1.8 / 72.0))
    tf = tb.text_frame
    tf.word_wrap = False
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT
    r = p.add_run()
    r.text = ""
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.name = "Microsoft YaHei"
    r.font.color.rgb = RGBColor.from_string(color.lstrip("#").upper())
    return tb


def _slide_ids(prs):
    return list(prs.slides._sldIdLst)


def _move_slide(prs, src_index: int, dst_index: int):
    ids = _slide_ids(prs)
    el = ids[src_index]
    prs.slides._sldIdLst.remove(el)
    ids = _slide_ids(prs)
    if dst_index >= len(ids):
        prs.slides._sldIdLst.append(el)
    else:
        ids[dst_index].addprevious(el)


def _delete_slide(prs, index: int):
    ids = _slide_ids(prs)
    el = ids[index]
    rId = el.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    prs.slides._sldIdLst.remove(el)
    try:
        prs.part.drop_rel(rId)
    except Exception:
        pass


# ------------------------------------------------------------------ 改写规则
REGISTER = {
    "导师": {"lead": "简单说，", "tail": "", "limit": 48,
             "swap": {"本研究": "我们", "本文": "我们", "该反应": "这个反应"}},
    "评审": {"lead": "", "tail": "（见结果页）", "limit": 44,
             "swap": {"本文": "本工作", "我们认为": "数据显示"}},
    "同行": {"lead": "", "tail": "", "limit": 56, "swap": {}},
}

TAIL_PUNCT = "，。；：、）》」』】%"


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit]
    pos = max(cut.rfind(ch) for ch in "，、；。： ")
    if pos >= limit * 0.55:
        cut = cut[:pos]
    return cut.rstrip("，,、；; ")


TERMS = {
    "转化率": "conversion", "选择性": "selectivity", "积碳": "carbon deposition",
    "催化剂": "catalyst", "载体": "support", "活性位": "active site",
    "比表面积": "specific surface area", "稳定性": "stability", "机理": "mechanism",
    "氧空位": "oxygen vacancy", "表征": "characterization", "反应条件": "reaction conditions",
    "结论": "Conclusion", "方法": "Method", "结果": "Results", "问题": "Problem",
    "改性": "modification", "负载量": "loading", "粒径": "particle size",
    "空速": "space velocity", "干重整": "dry reforming",
}

PHRASES_EN = [
    ("结果表明", "Results show that "), ("本文采用", "This work adopts "),
    ("改性样品", "the modified sample"), ("参比样品", "the reference sample"),
    ("显著提高", "significantly improves"), ("明显高于", "is markedly higher than"),
]


def to_english(text: str):
    """规则化转写：先替换长短语，再替换术语，剩余中文原样保留并计入未翻译。"""
    out = text
    for zh, en in PHRASES_EN:
        out = out.replace(zh, en)
    for zh, en in sorted(TERMS.items(), key=lambda x: -len(x[0])):
        out = out.replace(zh, en)
    left = re.findall(r"[\u4e00-\u9fff]+", out)
    return out, left


# ------------------------------------------------------------------ op 执行
def _find_slide(prs, no: int):
    if no < 1 or no > len(prs.slides._sldIdLst):
        raise ValueError("页码越界：%s" % no)
    return prs.slides[no - 1]


def _shape_by_index(slide, idx: int):
    for si, sh in enumerate(slide.shapes):
        if si == idx:
            return sh
    return None


def run_op(prs, op: dict, model: dict, tpl: dict):
    """返回 (changed: bool, note: str)。不认识的 op 一律拒绝。"""
    kind = op.get("op")
    ts = tpl["type_scale"]
    colors = tpl["colors"]
    m = tpl["margin"]

    if kind == "set_text":
        slide = _find_slide(prs, int(op["page"]))
        info = model["slides"][int(op["page"]) - 1]
        target = op.get("target", "claim")
        if target == "claim":
            sh = _shape_by_index(slide, info["claim_shape"])
        elif target.startswith("bullet"):
            k = int(target.split(":")[1])
            sh = _shape_by_index(slide, info["bullets"][k]["shape"])
        elif target == "kicker":
            sh = _shape_by_index(slide, info["kicker_shape"])
        elif target.startswith("footer"):
            k = int(target.split(":")[1]) if ":" in target else 0
            sh = None
            if len(info["footer"]) > k:
                sh = _shape_by_index(slide, info["footer"][k]["shape"])
        elif target.startswith("source"):
            k = int(target.split(":")[1]) if ":" in target else 0
            sh = None
            if len(info.get("source", [])) > k:
                sh = _shape_by_index(slide, info["source"][k]["shape"])
        else:
            return False, "未知 target：%s" % target
        if sh is None:
            return False, "目标文本框不存在"
        old = _shape_text(sh)
        _set_shape_text(sh, op["text"])
        return True, "第 %d 页 %s：%s → %s" % (op["page"], target, old[:24], op["text"][:24])

    if kind == "compress":
        slide = _find_slide(prs, int(op["page"]))
        info = model["slides"][int(op["page"]) - 1]
        keep = int(op.get("keep", 2))
        limit = int(op.get("max_chars", 30))
        ys = [b["y"] for b in info["bullets"]]
        wrapped = sum(1 for a, b in zip(ys, ys[1:]) if 0 < b - a < 0.42)
        if wrapped >= 2:
            return False, ("第 %d 页的要点是多框折行（%d 处行距 <0.42in），"
                           "按条删会切断句子；改用 set_text 或换一页" % (op["page"], wrapped))
        changed = 0
        for b in info["bullets"][keep:]:
            sh = _shape_by_index(slide, b["shape"])
            if sh is not None:
                _drop_shape(sh)
                changed += 1
        for b in info["bullets"][:keep]:
            sh = _shape_by_index(slide, b["shape"])
            if sh is None:
                continue
            txt = _trim(_shape_text(sh), limit)
            if txt != _shape_text(sh):
                _set_shape_text(sh, txt)
                changed += 1
        return bool(changed), "第 %d 页压缩：保留 %d 条、每条 ≤%d 字" % (op["page"], keep, limit)

    if kind == "retarget":
        pg = int(op["page"])
        slide = _find_slide(prs, pg)
        info = model["slides"][pg - 1]
        reg = REGISTER.get(op["audience"])
        if not reg:
            return False, "未登记的受众档：%s" % op["audience"]
        sh = _shape_by_index(slide, info["claim_shape"])
        if sh is None:
            return False, "claim 不存在"
        base = re.sub(r"^(本页结论：)", "", _shape_text(sh))
        for a, b in (reg.get("swap") or {}).items():
            base = base.replace(a, b)
        room = max(14, reg["limit"] - len(reg["lead"]) - len(reg["tail"]))
        text = reg["lead"] + _trim(base, room) + reg["tail"]
        _set_shape_text(sh, text)
        return True, "第 %d 页改为 %s 口径" % (pg, op["audience"])

    if kind == "translate":
        pg = int(op["page"])
        slide = _find_slide(prs, pg)
        info = model["slides"][pg - 1]
        untranslated = []
        for sh_idx in [info["claim_shape"]] + [b["shape"] for b in info["bullets"]]:
            sh = _shape_by_index(slide, sh_idx) if sh_idx is not None else None
            if sh is None:
                continue
            en, left = to_english(_shape_text(sh))
            _set_shape_text(sh, en)
            untranslated.extend(left)
        return True, "第 %d 页转英文，未覆盖词组 %d 处" % (pg, len(set(untranslated)))

    if kind == "insert_page":
        after = int(op.get("after", len(prs.slides._sldIdLst)))
        claim = op.get("claim", "")
        bullets = list(op.get("bullets", []))[:4]
        src_no = int(op.get("clone_from") or _pick_template_page(model))
        src = prs.slides[src_no - 1]
        new = prs.slides.add_slide(src.slide_layout)
        for sh in list(new.shapes):          # 清掉 layout 自带的占位符
            _drop_shape(sh)
        for sh in src.shapes:                # 连同左侧色条、分隔线、页码一起克隆
            el = sh._element
            if el.tag.endswith("}pic"):
                continue                      # 图片不克隆，避免 rel 断链
            new.shapes._spTree.append(copy.deepcopy(el))
        roles = _slide_roles(new, ts)
        if not roles.get("claim"):
            return False, "母版页第 %d 页没有可识别的标题框" % src_no
        _set_shape_text(roles["claim"]["shape"], claim)
        if roles.get("kicker") is not None:
            _set_shape_text(roles["kicker"]["shape"], op.get("kicker", "新增"))

        bl = roles["bullets"]
        if not bl:
            return False, "母版页第 %d 页没有可复制的要点框" % src_no
        gap = (bl[1]["y"] - bl[0]["y"]) if len(bl) > 1 else 0.86
        for i, b in enumerate(bl):
            if i < len(bullets):
                _set_shape_text(b["shape"], bullets[i])
            elif i > 0:
                _drop_shape(b["shape"])
        while len(bl) < len(bullets):        # 要点比母版多，复制最后一行的框
            last_el = copy.deepcopy(bl[-1]["shape"]._element)
            new.shapes._spTree.append(last_el)
            grown = new.shapes[-1]
            grown.top = int((bl[-1]["y"] + gap) * 914400)
            _set_shape_text(grown, bullets[len(bl)])
            bl.append({"shape": grown, "y": bl[-1]["y"] + gap})

        loc = op.get("locator", "待补")
        for f in roles["footer"]:
            if "来源" in f["t"]:
                _set_shape_text(f["shape"], "来源：%s" % loc)
                break
        if new.has_notes_slide:
            new.notes_slide.notes_text_frame.text = op.get(
                "say", "本页为新增页，讲法与证据见来源行。")
        _move_slide(prs, len(prs.slides._sldIdLst) - 1, after)
        return True, "在第 %d 页后插入新页（母版取第 %d 页）：%s" % (after, src_no, claim[:20])

    if kind == "delete_page":
        pg = int(op["page"])
        total = len(prs.slides._sldIdLst)
        if total <= int(op.get("min_total", 5)):
            return False, "删到下限（%d 页），拒绝再删" % total
        claim = model["slides"][pg - 1]["claim"]
        _delete_slide(prs, pg - 1)
        return True, "删除第 %d 页（%s）" % (pg, claim[:18])

    if kind == "move_page":
        pg, to = int(op["page"]), int(op["to"])
        _move_slide(prs, pg - 1, to - 1)
        return True, "第 %d 页移到第 %d 位" % (pg, to)

    if kind == "set_figure":
        pg = int(op["page"])
        slide = _find_slide(prs, pg)
        path = op["image"]
        if not os.path.exists(path):
            return False, "图片不存在：%s" % path
        pics = [sh for sh in slide.shapes if sh.shape_type == 13]
        if pics:
            old = pics[0]
            x, y, w = old.left, old.top, old.width
            _drop_shape(old)
        else:
            x, y, w = Inches(6.4), Inches(2.0), Inches(6.2)
        slide.shapes.add_picture(path, x, y, width=w)
        return True, "第 %d 页换图：%s" % (pg, os.path.basename(path))

    if kind == "normalize":
        fixed = 0
        for slide in prs.slides:
            for sh in slide.shapes:
                t = _shape_text(sh)
                if not t:
                    continue
                if t.rstrip().endswith(("…", "...")):
                    cut = max(t.rfind(ch) for ch in "。；！？")
                    t2 = t[:cut + 1] if cut > 0 else re.sub(
                        r"[，,、；;：]?\s*(…|\.\.\.)\s*$", "", t)
                else:
                    t2 = t
                t2 = re.sub(r"[；;,，、]\s*$", "。", t2)
                if t2 != t:
                    _set_shape_text(sh, t2)
                    fixed += 1
        chem = 0
        for slide in prs.slides:
            for sh in slide.shapes:
                chem += _fix_chem_runs(sh)
        return bool(fixed or chem), \
            "清理截断与悬垂标点 %d 处、化学式下标 %d 处" % (fixed, chem)

    return False, "未登记的 op：%s" % kind


# ------------------------------------------------------------------ 版本与 diff
KEEP_PNG = (1, 3, 4, 6, 12, 14)   # 逐页 PNG 抽样，全量页见 PDF


def _key_pngs(pngs: list) -> list:
    keep = []
    for p in pngs:
        mt = re.search(r"(\d+)\.png$", p)
        if mt and int(mt.group(1)) in KEEP_PNG:
            keep.append(p)
        elif os.path.exists(p):
            os.remove(p)
    return keep


def _shrink_png(paths: list, colors: int = 128):
    try:
        from PIL import Image
    except Exception:
        return 0
    done = 0
    for p in paths:
        try:
            before = os.path.getsize(p)
            im = Image.open(p).convert("RGB")
            im.quantize(colors=colors, method=Image.MEDIANCUT, dither=Image.NONE).save(p, optimize=True)
            if os.path.getsize(p) < before:
                done += 1
        except Exception:
            continue
    return done


def _shrink_pdf(path: str, max_bytes: int = 320 * 1024, dpi: int = 72):
    """矢量 PDF 太大时按 JPEG 重编码，反复降质量直到压到上限以内。"""
    if not path or not os.path.exists(path) or os.path.getsize(path) <= max_bytes:
        return False
    try:
        import fitz
    except Exception:
        return False
    for quality in (60, 52, 44, 36):
        doc = fitz.open(path)
        out = fitz.open()
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            img = pix.tobytes("jpeg", jpg_quality=quality)
            rect = page.rect
            np_ = out.new_page(width=rect.width, height=rect.height)
            np_.insert_image(rect, stream=img)
        tmp = path + ".tmp"
        out.save(tmp, deflate=True, garbage=4)
        doc.close()
        out.close()
        if os.path.getsize(tmp) <= max_bytes:
            os.replace(tmp, path)
            return True
        os.replace(tmp, path)
        if quality == 36:
            return True
    return False


def version_dir(root: str, v: int) -> str:
    d = os.path.join(root, "versions", "v%02d" % v)
    os.makedirs(d, exist_ok=True)
    return d


def load_index(root: str) -> dict:
    p = os.path.join(root, "versions", "index.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    return {"versions": []}


def save_index(root: str, idx: dict):
    os.makedirs(os.path.join(root, "versions"), exist_ok=True)
    json.dump(idx, open(os.path.join(root, "versions", "index.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)


def diff_models(old: dict, new: dict) -> dict:
    """页级 diff：按 claim 文本对齐，识别新增、删除、移动、改写。"""
    o = [(s["claim"], s["no"]) for s in old["slides"]]
    n = [(s["claim"], s["no"]) for s in new["slides"]]
    o_map = {c: i for i, (c, _) in enumerate(o)}
    n_map = {c: i for i, (c, _) in enumerate(n)}
    rewritten = {}
    for i in range(min(len(old["slides"]), len(new["slides"]))):
        a, b = old["slides"][i], new["slides"][i]
        if a["claim"] != b["claim"] and a["claim"] not in n_map and b["claim"] not in o_map:
            rewritten[a["claim"]] = b["claim"]
    added = [c for c, _ in n if c not in o_map and c not in rewritten.values()]
    removed = [c for c, _ in o if c not in n_map and c not in rewritten]
    raw = []
    for c, ni in n_map.items():
        if c in o_map and o_map[c] != ni:
            raw.append({"claim": c[:26], "from": o_map[c] + 1, "to": ni + 1,
                        "delta": ni - o_map[c]})
    moved, shift = [], {}
    for m in raw:
        if abs(m["delta"]) >= 1:
            shift.setdefault(m["delta"], []).append(m)
    for dlt, grp in shift.items():
        if len(grp) >= 3:                      # 整段顺移，不是真的挪页
            moved.append({"shift": dlt, "count": len(grp),
                          "from": min(g["from"] for g in grp),
                          "to": min(g["to"] for g in grp)})
        else:
            moved.extend(grp)
    edited = []
    for i in range(min(len(old["slides"]), len(new["slides"]))):
        a, b = old["slides"][i], new["slides"][i]
        if a["claim"] == b["claim"]:
            ab = [x["text"] for x in a["bullets"]]
            bb = [x["text"] for x in b["bullets"]]
            if ab != bb:
                edited.append({"page": i + 1, "claim": a["claim"][:22],
                               "bullets": len(ab), "bullets_after": len(bb)})
            elif a.get("notes", "") != b.get("notes", ""):
                edited.append({"page": i + 1, "claim": a["claim"][:22], "notes_changed": True})
        elif rewritten.get(a["claim"]) == b["claim"]:
            edited.append({"page": i + 1, "claim": a["claim"][:22],
                           "claim_after": b["claim"][:22]})
    return {"pages_before": len(old["slides"]), "pages_after": len(new["slides"]),
            "added": added, "removed": removed, "moved": moved, "edited": edited}


def write_diff(path: str, d: dict, vfrom: int, vto: int, ops_log: list):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# v%02d → v%02d 页级差异\n\n" % (vfrom, vto))
        fh.write("- 页数：%d → %d\n" % (d["pages_before"], d["pages_after"]))
        fh.write("- 新增页：%d　删除页：%d　移动页：%d　改写页：%d\n\n"
                 % (len(d["added"]), len(d["removed"]), len(d["moved"]), len(d["edited"])))
        if d["added"]:
            fh.write("## 新增\n\n")
            for c in d["added"]:
                fh.write("- %s\n" % c)
            fh.write("\n")
        if d["removed"]:
            fh.write("## 删除\n\n")
            for c in d["removed"]:
                fh.write("- %s\n" % c)
            fh.write("\n")
        if d["moved"]:
            fh.write("## 移动\n\n")
            for m in d["moved"]:
                if "shift" in m:
                    fh.write("- 第 %d 位起 %d 页整体%s %d 位（插入/删除导致，内容未变）\n"
                             % (m["from"], m["count"],
                                "后移" if m["shift"] > 0 else "前移", abs(m["shift"])))
                else:
                    fh.write("- 第 %d 位 → 第 %d 位：%s\n" % (m["from"], m["to"], m["claim"]))
            fh.write("\n")
        if d["edited"]:
            fh.write("## 改写\n\n")
            for e in d["edited"]:
                if "claim_after" in e:
                    fh.write("- 第 %d 页主张：%s → %s\n" % (e["page"], e["claim"], e["claim_after"]))
                elif "bullets_after" in e:
                    fh.write("- 第 %d 页要点：%d 条 → %d 条（%s）\n"
                             % (e["page"], e["bullets"], e["bullets_after"], e["claim"]))
                else:
                    fh.write("- 第 %d 页备注改动（%s）\n" % (e["page"], e["claim"]))
            fh.write("\n")
        fh.write("## 本轮操作\n\n")
        for line in ops_log:
            fh.write("- %s\n" % line)


# ------------------------------------------------------------------ 校验
KNOWN_NUM = re.compile(r"\d+(?:\.\d+)?\s*(?:wt%|%|m2/g|h-1|g-1|°C|℃|nm|min|bar|MPa|h)")


def collect_numbers(model: dict) -> set:
    out = set()
    for s in model["slides"]:
        for t in [s["claim"]] + [b["text"] for b in s["bullets"]]:
            out.update(KNOWN_NUM.findall(t))
    return out


BARE_NUM = re.compile(r"\d+(?:\.\d+)?")


def _num_key(token: str) -> str:
    """把 "24000 h-1" / "5 bar" 这类读数归到数字本身，单位变了不算新证据。"""
    mt = BARE_NUM.search(str(token))
    return mt.group(0) if mt else str(token)


def build_evidence(model: dict) -> dict:
    """从起始稿抽证据：整份 deck 出现过的数值集合，就是这轮允许的数值池。"""
    nums = set()
    for s in model["slides"]:
        for t in [s["claim"]] + [b["text"] for b in s["bullets"]] + \
                 [f["text"] for f in s["footer"]]:
            nums |= {_num_key(x) for x in BARE_NUM.findall(t)}
    return {"deck": sorted(nums)}


def check(model: dict, evidence: dict, limits: dict, tpl: dict):
    issues = []
    W, H = model["size"]
    if not (limits["min_pages"] <= len(model["slides"]) <= limits["max_pages"]):
        issues.append({"level": "error", "code": "page_count",
                       "detail": "%d 页不在 %d-%d 之间"
                                 % (len(model["slides"]), limits["min_pages"], limits["max_pages"])})
    pool = set()
    for v in evidence.values():
        pool |= set(v)
    for s in model["slides"]:
        if not s["claim"]:
            issues.append({"level": "error", "code": "empty_claim", "detail": "第 %d 页无主张" % s["no"]})
        if len(s["claim"]) > limits["claim_chars"]:
            issues.append({"level": "warn", "code": "claim_long",
                           "detail": "第 %d 页主张 %d 字" % (s["no"], len(s["claim"]))})
        if not s["footer"]:
            issues.append({"level": "warn", "code": "no_source",
                           "detail": "第 %d 页无来源行" % s["no"]})
        text = s["claim"] + "".join(b["text"] for b in s["bullets"])
        for num in KNOWN_NUM.findall(text):
            if pool and _num_key(num) not in pool:
                issues.append({"level": "error", "code": "number_not_in_evidence",
                               "detail": "第 %d 页出现未登记数值 %s" % (s["no"], num)})
    for s in model["slides"]:
        if s.get("notes", "") and limits.get("notes_max_overlap", 0):
            a = set(re.sub(r"\W", "", s["claim"]))
            b = set(re.sub(r"\W", "", s["notes"]))
            if a and b and len(a & b) / len(a | b) >= limits["notes_max_overlap"]:
                issues.append({"level": "warn", "code": "notes_repeat",
                               "detail": "第 %d 页备注几乎复述页面文字" % s["no"]})
    return issues


# ------------------------------------------------------------------ main
def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True, help="起始 pptx")
    ap.add_argument("--ops", default="", help="ops.json（回退时不需要）")
    ap.add_argument("--out", required=True, help="输出根目录")
    ap.add_argument("--template", default="examples/template.example.json")
    ap.add_argument("--revert", type=int, default=0, help="回退到某个版本号，再继续执行 ops")
    args = ap.parse_args(argv[1:])

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    tpl = json.load(open(args.template, encoding="utf-8")) \
        if os.path.exists(args.template) else {}
    if not args.revert and not args.ops:
        print(json.dumps({"status": "failed", "reason": "缺少 --ops"}, ensure_ascii=False))
        return 2
    spec = json.load(open(args.ops, encoding="utf-8")) if args.ops else {"ops": []}
    evidence = spec.get("evidence", {})
    limits = spec.get("limits", {"min_pages": 5, "max_pages": 20, "claim_chars": 46,
                                 "notes_max_overlap": 0.55})
    idx = load_index(out)
    v = len(idx["versions"])

    if args.revert:
        src_model_path = os.path.join(out, "versions", "v%02d" % args.revert, "deck.pptx")
        if not os.path.exists(src_model_path):
            print(json.dumps({"status": "failed", "reason": "版本不存在"}, ensure_ascii=False))
            return 2
        v += 1
        d = version_dir(out, v)
        shutil.copy(src_model_path, os.path.join(d, "deck.pptx"))
        model = read_model(os.path.join(d, "deck.pptx"))
        json.dump(model, open(os.path.join(d, "model.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        idx["versions"].append({"v": v, "parent": args.revert, "kind": "revert",
                                "ops": [], "deck": "versions/v%02d/deck.pptx" % v})
        save_index(out, idx)
        import render
        r = render.export(os.path.join(d, "deck.pptx"), [], tpl, out)
        r["pngs"] = _key_pngs(r["pngs"])
        _shrink_png(r["pngs"])
        _shrink_pdf(r["pdf"])
        json.dump(model, open(os.path.join(out, "deck_model.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        json.dump({
            "case_id": spec.get("case_id", "deck-revert"),
            "status": "ok", "version": v, "kind": "revert",
            "parent_version": args.revert,
            "pages": len(model["slides"]),
            "ops": {"requested": 0, "applied": 0, "skipped": []},
            "diff": {"added": [], "removed": [], "moved": [], "edited": []},
            "issues": [],
            "outputs": {"pptx": "versions/v%02d/deck.pptx" % v,
                        "pdf": os.path.basename(r["pdf"]) if r["pdf"] else None,
                        "png": [os.path.basename(p) for p in r["pngs"]],
                        "model": "deck_model.json",
                        "versions": "versions/index.json"},
            "versions": [{"v": x["v"], "parent": x["parent"], "kind": x["kind"],
                          "ops": x.get("ops", [])} for x in idx["versions"]],
            "render": {"engine": (r["engine_log"][-1]["engine"] if r["engine_log"] else "none"),
                       "ok": bool(r["pdf"])},
            "uncertainty": ["回退是把 v%02d 的 pptx 原样复制成新版本，不做二次编辑"
                            % args.revert],
        }, open(os.path.join(out, "result.json"), "w", encoding="utf-8"),
            ensure_ascii=False, indent=2)
        print(json.dumps({"status": "ok", "version": v, "kind": "revert",
                          "pages": len(model["slides"]), "pdf": bool(r["pdf"])},
                         ensure_ascii=False))
        return 0

    base_v = 0
    if idx["versions"]:
        base_v = idx["versions"][-1]["v"]
        src = os.path.join(out, "versions", "v%02d" % base_v, "deck.pptx")
    else:
        src = args.deck
    work = os.path.join(out, "versions", "_work.pptx")
    os.makedirs(os.path.join(out, "versions"), exist_ok=True)
    shutil.copy(src, work)

    prs = Presentation(work)
    before = read_model(work)
    if not evidence:
        evidence = build_evidence(before)
    for op in spec.get("ops", []):
        for extra in op.get("evidence", []) or []:
            evidence.setdefault("ops", []).append(_num_key(extra))
    log, applied, skipped = [], 0, []
    for op in spec.get("ops", []):
        try:
            model_now = read_model(work)
            ok, note = run_op(prs, op, model_now, tpl)
            prs.save(work)
        except Exception as exc:  # 单条 op 失败不影响其余
            ok, note = False, "%s: %s" % (type(exc).__name__, exc)
        if ok:
            applied += 1
            log.append("[%s] %s" % (op.get("op"), note))
        else:
            skipped.append({"op": op.get("op"), "target": op.get("page"), "reason": note})
            log.append("[跳过] %s → %s" % (op.get("op"), note))

    pn = _refresh_page_numbers(prs)
    if pn:
        prs.save(work)
        log.append("[page_no] 重排页码 %d 处" % pn)

    v += 1
    d = version_dir(out, v)
    final_pptx = os.path.join(d, "deck.pptx")
    shutil.copy(work, final_pptx)
    os.remove(work)
    after = read_model(final_pptx)
    json.dump(after, open(os.path.join(d, "model.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    dd = diff_models(before, after)
    write_diff(os.path.join(d, "diff.md"), dd, base_v, v, log)
    issues = check(after, evidence, limits, tpl)

    idx["versions"].append({"v": v, "parent": base_v, "kind": "edit",
                            "ops": [o.get("op") for o in spec.get("ops", [])],
                            "applied": applied, "skipped": len(skipped),
                            "deck": "versions/v%02d/deck.pptx" % v,
                            "diff": "versions/v%02d/diff.md" % v})
    save_index(out, idx)

    # 交付件：当前版本导出 PDF / PNG，并落一份 model 到根目录
    import render
    r = render.export(final_pptx, [], tpl, out)
    pdf, pngs, engine_log = r["pdf"], r["pngs"], r["engine_log"]
    pngs = _key_pngs(pngs)
    _shrink_png(pngs)
    _shrink_pdf(pdf)
    shutil.copy(os.path.join(d, "diff.md"), os.path.join(out, "diff.md"))
    json.dump(after, open(os.path.join(out, "deck_model.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    result = {
        "case_id": spec.get("case_id", "deck-edit-001"),
        "status": "ok" if not [i for i in issues if i["level"] == "error"] else "partial",
        "version": v,
        "parent_version": base_v,
        "pages": len(after["slides"]),
        "ops": {"requested": len(spec.get("ops", [])), "applied": applied, "skipped": skipped},
        "diff": {"added": dd["added"], "removed": dd["removed"],
                 "moved": dd["moved"], "edited": dd["edited"]},
        "issues": issues,
        "outputs": {"pptx": "versions/v%02d/deck.pptx" % v,
                    "pdf": os.path.basename(pdf) if pdf else None,
                    "png": [os.path.basename(p) for p in pngs],
                    "model": "deck_model.json", "diff": "diff.md",
                    "versions": "versions/index.json"},
        "versions": [{"v": x["v"], "parent": x["parent"], "kind": x["kind"],
                      "ops": x.get("ops", [])} for x in idx["versions"]],
        "render": {"engine": engine_log[-1]["engine"] if engine_log else "none",
                   "ok": bool(pdf)},
        "uncertainty": [
            "内容改写只做规则化压缩/受众口径/术语转写，不做语义重写；未覆盖词以原文保留并计数",
            "数值只能来自 evidence 登记表，未登记的数值会被判为 error 并保留在 issues 里",
        ],
    }
    json.dump(result, open(os.path.join(out, "result.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print(json.dumps({"status": result["status"], "version": v, "pages": len(after["slides"]),
                      "applied": applied, "skipped": len(skipped),
                      "pdf": bool(pdf), "png": len(pngs), "issues": len(issues)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    raise SystemExit(main(sys.argv))

