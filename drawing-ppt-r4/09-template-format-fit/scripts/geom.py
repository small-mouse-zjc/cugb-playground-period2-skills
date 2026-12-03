# -*- coding: utf-8 -*-
"""版式几何：版心计算、字号阶梯、文本容量估算、断行、图表等比适配。

所有长度对外用 EMU（1/914400 英寸），字号用 pt。
设计约束：任何文本都必须能在给定容器内以阶梯内字号完整放下；
放不下时先裁句子，再降一档字号，最低 12pt，绝不无限压字。
"""
from math import ceil

EMU_IN = 914400
PT_PER_IN = 72.0

# 字号阶梯，从大到小；正文最小 12pt，标题最小 20pt
LADDER_BODY = (22, 20, 18, 16, 14, 12)
LADDER_TITLE = (32, 28, 24, 20)
LADDER_FOOT = (12, 11, 10)

MIN_BODY_PT = 12
MIN_TITLE_PT = 20

# 行距倍数（相对字号）
SPACING = 1.30


def emu(v):
    return int(round(v))


def pt_to_emu(pt):
    return emu(pt / PT_PER_IN * EMU_IN)


def emu_to_pt(v):
    return float(v) / EMU_IN * PT_PER_IN


def box(shape):
    """返回占位符/形状的 (x, y, w, h)，单位 EMU。缺尺寸时返回 None。"""
    try:
        x, y, w, h = shape.left, shape.top, shape.width, shape.height
    except AttributeError:
        return None
    if None in (x, y, w, h) or w <= 0 or h <= 0:
        return None
    return (int(x), int(y), int(w), int(h))


def inset(b, dx_pt=7.2, dy_pt=3.6):
    """容器内边距（PowerPoint 默认左右 0.1in、上下 0.05in）。"""
    if not b:
        return (0, 0, pt_to_emu(400), pt_to_emu(200))
    dx, dy = pt_to_emu(dx_pt), pt_to_emu(dy_pt)
    x, y, w, h = b
    return (x + dx, y + dy, max(w - 2 * dx, 1), max(h - 2 * dy, 1))


def char_width(ch, size):
    """按字号估算单字符宽度（pt）。CJK 全角 1.0em，西文 0.52em，窄标点 0.30em。"""
    o = ord(ch)
    if o < 128:
        if ch in " .,:;'|!il":
            return size * 0.28
        if ch in "mwMW@%":
            return size * 0.86
        return size * 0.52
    if ch in "，。、；：！？（）【】《》“”‘’…—·":
        return size * 0.95
    return size * 1.0


def text_width(s, size):
    return sum(char_width(c, size) for c in s)


def wrap(s, width_pt, size):
    """按可用宽度贪心断行；优先在空格或中文标点后断，避免行首标点与行尾虚词。"""
    if width_pt <= 0:
        return [s]
    lines, cur, cur_w = [], "", 0.0
    no_head = "，。、；：！？）》”’…—"
    for ch in s:
        cw = char_width(ch, size)
        if cur_w + cw > width_pt and cur:
            cut = len(cur)
            for k in range(len(cur) - 1, max(len(cur) - 6, -1), -1):
                if cur[k] in " ，。、；：！？）":
                    cut = k + 1
                    break
            head, tail = cur[:cut], cur[cut:]
            lines.append(head.rstrip())
            cur = tail.lstrip()
            cur_w = text_width(cur, size)
        cur += ch
        cur_w += cw
    if cur.strip():
        lines.append(cur.strip())
    # 行首禁则
    fixed = []
    for ln in lines:
        if fixed and ln and ln[0] in no_head:
            fixed[-1] += ln[0]
            ln = ln[1:]
        if ln.strip():
            fixed.append(ln)
    return fixed or [""]


def est_height(s, width_pt, size, spacing=SPACING):
    return len(wrap(s, width_pt, size)) * size * spacing


def fits(s, width_pt, height_pt, size, spacing=SPACING):
    return est_height(s, width_pt, size, spacing) <= height_pt + 0.5


def pick_size(s, b, ladder, min_pt):
    """在容器 b 内为文本 s 选阶梯内最大可用字号。返回 (size, ok, lines)。"""
    if not b:
        size = max(min(ladder), min_pt)
        return size, False, 1
    ib = inset(b)
    w_pt, h_pt = emu_to_pt(ib[2]), emu_to_pt(ib[3])
    for size in ladder:
        if size < min_pt:
            break
        if fits(s, w_pt, h_pt, size):
            return size, True, len(wrap(s, w_pt, size))
    size = max(min(ladder), min_pt)
    return size, False, len(wrap(s, w_pt, size))


def trim_to_fit(s, b, size, spacing=SPACING):
    """按句子边界裁剪，直到在 size 下放得下；返回 (text, dropped_chars)。"""
    ib = inset(b)
    w_pt, h_pt = emu_to_pt(ib[2]), emu_to_pt(ib[3])
    if fits(s, w_pt, h_pt, size, spacing):
        return s, 0
    parts, buf = [], ""
    for ch in s:
        buf += ch
        if ch in "。；;.!？":
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    keep = ""
    for p in parts:
        trial = (keep + p).strip()
        if fits(trial, w_pt, h_pt, size, spacing):
            keep = trial
        else:
            break
    if not keep:
        # 句子过长：退化为按行装填
        lines = wrap(s, w_pt, size)
        max_lines = max(1, int(h_pt // (size * spacing)))
        keep = "".join(lines[:max_lines]).rstrip("，。、；：,!;:")
    return keep, max(len(s) - len(keep), 0)


def contain(sw, sh, bw, bh, align="center"):
    """等比 contain：返回 (w, h, scale, dx, dy, letterbox)。绝不拉伸变形。"""
    if sw <= 0 or sh <= 0:
        return 0, 0, 0.0, 0, 0, False
    scale = min(bw / sw, bh / sh)
    w, h = emu(sw * scale), emu(sh * scale)
    dx = emu((bw - w) / 2) if align == "center" else 0
    dy = emu((bh - h) / 2) if align == "center" else 0
    letterbox = (bw - w) > bw * 0.18 or (bh - h) > bh * 0.18
    return w, h, scale, dx, dy, letterbox


def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return (x0, y0, x1 - x0, y1 - y0)


def shrink_to(b, max_w, max_h, anchor="left"):
    """把盒子收进给定尺寸，保持左上锚点。"""
    x, y, w, h = b
    w, h = min(w, max_w), min(h, max_h)
    if anchor == "center":
        x = x + (b[2] - w) // 2
    return (x, y, w, h)


def lines_needed(s, width_pt, size):
    return len(wrap(s, width_pt, size))


def overflow_ratio(s, b, size, spacing=SPACING):
    ib = inset(b)
    w_pt, h_pt = emu_to_pt(ib[2]), emu_to_pt(ib[3])
    return est_height(s, w_pt, size, spacing) / max(h_pt, 1)
