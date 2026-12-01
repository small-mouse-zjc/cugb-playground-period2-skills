#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文字度量与排版：中英混排宽度、上下标、按字宽切段。

三个渲染器（SVG / 手写 PDF / PIL）都从这里取宽高，
所以"盒宽够不够、字压不压线"在三个文件里是同一套判据，不会各说各话。
"""

CJK_W = 1.0
ASCII_W = 0.5   # 与 PDF 里 /W 95 500 的 ASCII 半角宽一致，免得字距被撑开
LINE_H = 1.35

# GB2312 里的符号（℃ ± × ≈ 等）在 STSong-Light 里是**全角**，
# 按半角估宽会让后面的字压上来（"温度 (℃)" 的 ℃ 盖住了右括号）。
WIDE_SYM = {c: 1.0 for c in "℃℉→←↑↓※§Ω′″～％±×÷≤≥≠≈‰"}
WIDE_SYM["‰"] = 1.35        # 雅黑里 ‰ 比一个字还宽

SUB_MAP = {chr(0x2080 + i): str(i) for i in range(10)}
SUB_CH = {str(i): chr(0x2080 + i) for i in range(10)}
# 常见化学式的规范写法：CO2 要写成 CO₂，正文与图上一致
CHEM = {"CO2": "CO₂", "H2O": "H₂O", "CH4": "CH₄", "N2": "N₂", "O2": "O₂",
        "SO2": "SO₂", "H2S": "H₂S", "NO2": "NO₂", "NH3": "NH₃", "CO3": "CO₃"}
SUP_MAP = {chr(0x2070 + i): str(i) for i in range(10)}
SUP_MAP.update({"\u00b2": "2", "\u00b3": "3", "\u00b9": "1"})
SUB_SCALE = 0.72
SUP_SCALE = 0.72


def segments(s):
    """[(char, size_factor, dy_factor)]；上下标换成等宽数字并缩小位移。"""
    out = []
    for ch in (s or ""):
        if ch in SUB_MAP:
            out.append((SUB_MAP[ch], SUB_SCALE, 0.22))
        elif ch in SUP_MAP:
            out.append((SUP_MAP[ch], SUP_SCALE, -0.36))
        else:
            out.append((ch, 1.0, 0.0))
    return out


def char_w(ch, font, size_factor=1.0):
    if ch in WIDE_SYM:
        return font * size_factor * WIDE_SYM[ch]
    if ord(ch) > 0x2E80:
        k = CJK_W
    else:
        k = ASCII_W
        if ch in " -–—":
            k = 0.34 if ch != " " else 0.30
        elif ch in ".,:;'`!|":
            k = 0.30
        elif ch in "()[]{}":
            # 括号按 0.5 走：PDF 的 ASCII 前沿固定 500/1000，估 0.38 会把后面的字
            # 压到括号墨迹上（"(mol/kg)" 挤成一团）。宁可多留白，不许压字。
            k = 0.5
        elif ch in "/\\+=":
            k = 0.5
    return font * size_factor * k


def text_w(s, font):
    return sum(char_w(ch, font, k) for ch, k, _dy in segments(s))


TRACK = 0.14    # 竖排中文字距（em）：汉字字形几乎填满字身，按 1.0em 走字会贴成一片


def track_of(sg):
    """该段在竖排（旋转 90°）时要额外加的字距（pt）。只给汉字加，西文不加。"""
    return sum(1 for ch in sg["text"] if ord(ch) > 0x2E80) * sg["size"] * TRACK


def v_total(s, font):
    """竖排占位总长 = 字宽和 + 额外字距。三个渲染器与版面检查共用这一个数。"""
    return text_w(s, font) + sum(track_of(sg) for sg in runs(s, font))


def runs(s, font):
    """按「字号/基线/字符集/字宽档位」切段，PDF 每段各自做 Tz 补偿。"""
    out = []
    for ch, k, dy in segments(s):
        kind = "cjk" if ord(ch) > 0x2E80 else "lat"
        wclass = round(char_w(ch, 1.0, k), 4)
        sig = (round(k, 4), round(dy, 4), kind, wclass)
        if out and out[-1][0] == sig:
            out[-1] = (sig, out[-1][1] + ch)
        else:
            out.append((sig, ch))
    res = []
    for (k, dy, kind, _wc), txt in out:
        res.append({"text": txt, "size": font * k, "dy": dy * font, "kind": kind})
    return res


def anchor_x(x, total, anchor):
    if anchor == "middle":
        return x - total / 2.0
    if anchor == "end":
        return x - total
    return x


def text_box(x, y, s, size, anchor="start"):
    """文字占位盒：上界 0.86em、下界 0.24em。用于"文字压不压线"的判定。"""
    w = text_w(s or "", size)
    x0 = anchor_x(x, w, anchor)
    return {"x0": x0, "y0": y - size * 0.86, "x1": x0 + w, "y1": y + size * 0.24}


def ellipsis(s, font, max_w):
    """放不下就截断加省略号——绝不靠缩字号硬挤，那会让同级标签大小不一。"""
    s = s or ""
    if text_w(s, font) <= max_w:
        return s
    out = ""
    for ch in s:
        if text_w(out + ch + "…", font) > max_w:
            break
        out += ch
    return (out or s[:1]) + "…"


def chem(s):
    """把 CO2/H2O 这类化学式改成带下标的规范写法；不认得的原样返回。"""
    import re
    t = s or ""
    for k, v in CHEM.items():
        t = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % k, v, t)
    return t
