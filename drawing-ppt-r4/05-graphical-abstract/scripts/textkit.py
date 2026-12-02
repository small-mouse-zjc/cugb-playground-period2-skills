#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文字度量与排版：中英混排宽度、上下标、按字宽切段。

三个渲染器（SVG / 手写 PDF / PIL）都从这里取宽高，
所以"盒宽够不够、字压不压线"在三个文件里是同一套判据，不会各说各话。
"""

CJK_W = 1.0
ASCII_W = 0.5   # 仅作 PDF 侧兜底；SVG/PNG 用下面的实测表
LINE_H = 1.35

# ---- 实测字宽表（em，1000px 微软雅黑量出来的）----
# 早先按"ASCII 一律 0.5em"估宽，结果 "SMAD" 实际 3.02em 只留了 2.0em，
# 标题里 "D" 被后面的"通"整个盖住 —— 这是"字压字"的根因，不是渲染器的错。
# 现在按真值估：M=0.98、W=1.02、i=0.27，宽窄差 4 倍，一刀切必然出错。
_W_TABLE = [
    (0.241, ",.:;"), (0.256, "'"), (0.266, "il"), (0.267, "j"),
    (0.269, "|"), (0.294, "I"), (0.295, "`"), (0.313, "!"),
    (0.334, "()[]{}"), (0.347, "f"), (0.373, "t"), (0.382, "r"),
    (0.396, "J"), (0.416, "\\"), (0.427, "/"), (0.433, "-"),
    (0.436, '"'), (0.448, "_"), (0.455, "*"), (0.463, "s"),
    (0.483, "?"), (0.492, "z"), (0.501, "c"), (0.507, "x"),
    (0.513, "L"), (0.525, "v"), (0.529, "y"), (0.531, "F"),
    (0.544, "k"), (0.550, "E"), (0.553, "a"), (0.567, "e"),
    (0.573, "T"), (0.577, "S"), (0.586, "0123456789$"), (0.604, "Y"),
    (0.612, "P"), (0.616, "hnu"), (0.620, "Z"), (0.627, "B"),
    (0.635, "K"), (0.636, "o"), (0.638, "#"), (0.639, "bp"),
    (0.640, "dgq"), (0.645, "X"), (0.653, "R"), (0.669, "C"),
    (0.676, "V"), (0.704, "A"), (0.742, "+<=>^~"), (0.744, "G"),
    (0.747, "U"), (0.762, "D"), (0.773, "H"), (0.790, "w"),
    (0.813, "N"), (0.815, "OQ"), (0.870, "&"), (0.890, "%"),
    (0.937, "m"), (0.977, "M"), (1.018, "W"), (1.031, "@"),
]
ASC_W = {}
for _w, _cs in _W_TABLE:
    for _c in _cs:
        ASC_W[_c] = _w

# 希腊字母在雅黑里是**半角**（β=0.60），早先当全角 1.0 估反而把标题撑开了
GREEK_W = {"α": 0.666, "β": 0.601, "γ": 0.566, "δ": 0.634, "ε": 0.580,
           "ζ": 0.50, "η": 0.60, "θ": 0.636, "κ": 0.572, "λ": 0.544,
           "μ": 0.628, "ξ": 0.52, "π": 0.685, "ρ": 0.60, "σ": 0.550,
           "τ": 0.470, "φ": 0.600, "χ": 0.55, "ψ": 0.68, "ω": 0.720,
           "Δ": 0.680, "Σ": 0.700, "Π": 0.685, "Ω": 0.817}

# GB2312 符号：℃ → ← ↑ 是全角，± × ≤ ≈ 是 0.742 半角，↑↓ 只有 0.5
SYM_W = {"℃": 1.0, "℉": 1.0, "→": 1.0, "←": 1.0, "～": 1.0, "％": 1.0,
         "↑": 0.5, "↓": 0.5, "‰": 1.313, "±": 0.742, "×": 0.742,
         "÷": 0.742, "≤": 0.742, "≥": 0.742, "≠": 0.742, "≈": 0.743,
         "°": 0.408, "µ": 0.629, "μ": 0.628, "Ω": 0.817, "′": 0.255,
         "″": 0.421, "※": 0.842, "§": 0.488}

WIDE_SYM = SYM_W             # 兼容旧调用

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


# 中日韩字体里这些区段是**全角**：中文标点、全角括号
# 但希腊字母、箭头、数学符号是半角——所以只对 0x2E80 以上、0xFF00 以下判全角，
# 其余按下表的实测值走，不再"整段按 1em 估"
WIDE_RANGE = [(0x3000, 0x303F), (0xFE30, 0xFE4F), (0xFF00, 0xFF60)]


def is_wide(ch):
    o = ord(ch)
    if 0x2E80 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF:
        return True                    # 汉字与 CJK 部首：1em
    return any(a <= o <= b for a, b in WIDE_RANGE)


# WinAnsi（cp1252）里能装下的西文标点：走 base-14 Times 才有正确的窄字宽。
# 之前这些字被当成"非 ASCII"塞进 STSong，en dash 按 1em 走字，
# "0–70 MPa" 在 PDF 里变成 "0– 70 MPa"，看着像多打了个空格。
WIN_PUNCT = {"\u2013": 500, "\u2014": 1000, "\u2018": 333, "\u2019": 333,
             "\u201c": 444, "\u201d": 444, "\u2022": 350, "\u2026": 1000,
             "\u20ac": 500, "\u2020": 500, "\u2021": 500, "\u2030": 1000,
             "\u2039": 333, "\u203a": 333, "\u2122": 980}


def is_win_punct(ch):
    return ch in WIN_PUNCT


def char_w(ch, font, size_factor=1.0):
    if ch in WIN_PUNCT:
        k = WIN_PUNCT[ch] / 1000.0
    elif ch in SYM_W:
        k = SYM_W[ch]
    elif ch in ASC_W:
        k = ASC_W[ch]
    elif ch in GREEK_W:
        k = GREEK_W[ch]
    elif is_wide(ch):
        k = CJK_W
    elif 0x0370 <= ord(ch) <= 0x04FF:
        k = 0.62                       # 未收录的希腊/西里尔字母
    elif 0x2000 <= ord(ch) <= 0x206F:
        k = 0.55                       # – — ‘ ’ “ ” …
    elif 0x2190 <= ord(ch) <= 0x21FF:
        k = 0.75
    elif 0x2200 <= ord(ch) <= 0x22FF:
        k = 0.742
    else:
        k = 0.55
    return font * size_factor * k


def text_w(s, font):
    return sum(char_w(ch, font, k) for ch, k, _dy in segments(s))


# PDF 的 STSong-Light 里拉丁字母是**有宽窄的**（'i' 只有 'm' 的三分之一）。
# 先前一律声明 500/1000，结果 "sapiens" 的 i 白占半个字宽，渲染出来像 "sapi ens"。
# 实测 cid = code-31（把 /W 从 1-95 改成 1-95+96-255 试出来的：'a' 仍是 5.00pt，
# 说明小写字母的 CID 落在 1..95），所以可以按 CID 逐字给真值，见 PDF_LATIN_W。
PDF_LATIN_W = {
    " ": 250, "!": 333, '"': 408, "#": 500, "$": 500, "%": 833, "&": 778,
    "'": 333, "(": 333, ")": 333, "*": 500, "+": 564, ",": 250, "-": 333,
    ".": 250, "/": 278, ":": 278, ";": 278, "<": 564, "=": 564, ">": 564,
    "?": 444, "@": 921, "[": 333, "\\": 278, "]": 333, "^": 469, "_": 500,
    "`": 333, "{": 480, "|": 200, "}": 480, "~": 541,
    "A": 722, "B": 667, "C": 667, "D": 722, "E": 611, "F": 556, "G": 722,
    "H": 722, "I": 333, "J": 389, "K": 722, "L": 611, "M": 889, "N": 722,
    "O": 722, "P": 556, "Q": 722, "R": 667, "S": 556, "T": 611, "U": 722,
    "V": 722, "W": 944, "X": 722, "Y": 722, "Z": 611,
    "a": 444, "b": 500, "c": 444, "d": 500, "e": 444, "f": 333, "g": 500,
    "h": 500, "i": 278, "j": 278, "k": 500, "l": 278, "m": 778, "n": 500,
    "o": 500, "p": 500, "q": 500, "r": 333, "s": 389, "t": 278, "u": 500,
    "v": 500, "w": 722, "x": 500, "y": 500, "z": 444,
}
for _d in "0123456789":
    PDF_LATIN_W[_d] = 500


def text_w_pdf(s, font):
    """PDF 用的字宽：拉丁按 STSong 的真实字宽表，汉字 1em。"""
    tot = 0.0
    for ch, k, _dy in segments(s):
        o = ord(ch)
        if o < 0x80:
            tot += font * k * PDF_LATIN_W.get(ch, 500) / 1000.0
        elif ch in WIN_PUNCT:
            tot += font * k * WIN_PUNCT[ch] / 1000.0
        elif o < 0x2000:
            tot += font * k * 0.5
        else:
            tot += font * k * 1.0
    return tot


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
        kind = "cjk" if (ord(ch) > 0x2E80 and ch not in WIN_PUNCT) else "lat"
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
    out = out or s[:1]
    # 西文按字母逐个截会切出 "pressu…" 这种半个单词，退到最后一个空格处再补省略号
    if out[-1:].isascii() and out[-1:].isalnum():
        j = out.rfind(" ")
        if j >= max(3, len(out) - 14):
            out = out[:j].rstrip(" ,;:，、")
    return out + "…"


def chem(s):
    """把 CO2/H2O 这类化学式改成带下标的规范写法；不认得的原样返回。"""
    import re
    t = s or ""
    for k, v in CHEM.items():
        t = re.sub(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % k, v, t)
    return t
