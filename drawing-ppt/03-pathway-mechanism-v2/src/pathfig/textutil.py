"""Font resolution, text measurement and CJK-aware wrapping.

Measurement uses reportlab's stringWidth against the *same* fonts the PDF
writer embeds, so SVG and PDF agree on text extents (the SVG is laid out with
those numbers, it does not rely on the viewer's fallback metrics).

Font choice constraints that matter for the export check:
  * reportlab can only embed TrueType (glyf) outlines, not CFF/OTF;
  * Noto Sans CJK ships as CFF, so CJK text is embedded from a TrueType CJK
    face (Droid Sans Fallback or WenQuanYi) while Latin text uses Noto Sans;
  * if no TrueType CJK face is found the renderer degrades explicitly: labels
    are written in Latin transliteration and the run is flagged, never tofu.
"""

from __future__ import annotations

import os
import subprocess
import unicodedata

FONT_CANDIDATES = {
    "latin": [
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ],
    "latin_bold": [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ],
    "cjk": [
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        "/usr/share/fonts/truetype/droid/DroidSansFallback.ttf",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/truetype/unfonts-core/UnDotum.ttf",
    ],
    "cjk_bold": [
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    ],
}

_FC_MATCH = {"cjk": "Noto Sans CJK SC", "latin": "Noto Sans", "latin_bold": "Noto Sans:bold"}


def _fc_match(pattern: str):
    try:
        out = subprocess.run(
            ["fc-match", "-f", "%{file}", pattern],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout.strip()
        return out if out and os.path.exists(out) else None
    except Exception:
        return None


def resolve_fonts():
    """Return {role: path} for the four font roles, plus a diagnostics list."""
    found, notes = {}, []
    for role, cands in FONT_CANDIDATES.items():
        for path in cands:
            if os.path.exists(path):
                found[role] = path
                break
        else:
            alt = _fc_match(_FC_MATCH[role])
            if alt:
                found[role] = alt
                notes.append(f"font {role}: 未命中候选路径，改用 fc-match -> {alt}")
    if "latin" not in found:
        raise RuntimeError("找不到可嵌入的拉丁字体（Noto Sans / DejaVu / Liberation 均缺失）")
    found.setdefault("latin_bold", found["latin"])
    if "cjk" in found:
        found.setdefault("cjk_bold", found["cjk"])
        notes.append(f"cjk font: {found['cjk']}")
    else:
        notes.append("cjk font: 缺失，图面文字将退化为拉丁转写（result.json 会标注 degraded_text）")
    return found, notes


# --------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------
_registered = {}
_metrics_ok = True


def _register(fonts):
    global _metrics_ok
    if _registered:
        return
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except Exception:
        _metrics_ok = False
        return
    for role, path in fonts.items():
        name = "pf_" + role
        try:
            pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
            _registered[role] = name
        except Exception:
            _metrics_ok = False


def setup(fonts):
    _register(fonts)


def is_wide(ch: str) -> bool:
    return unicodedata.east_asian_width(ch) in ("W", "F")


def measure(text: str, size: float, role: str = "latin") -> float:
    """Advance width in px for a (possibly mixed CJK/Latin) string."""
    if not text:
        return 0.0
    if _metrics_ok and role in _registered:
        from reportlab.pdfbase import pdfmetrics
        total = 0.0
        for seg, seg_role in split_runs(text):
            name = _registered.get(seg_role, _registered.get("latin"))
            try:
                total += pdfmetrics.stringWidth(seg, name, size)
            except Exception:
                total += _heuristic(seg, size)
        return total
    return _heuristic(text, size)


def _heuristic(text: str, size: float) -> float:
    w = 0.0
    for ch in text:
        w += size * (1.0 if is_wide(ch) else 0.56)
    return w


def split_runs(text: str):
    """Split into (segment, font_role) runs: CJK vs. non-CJK."""
    runs, cur, cur_wide = [], "", None
    for ch in text:
        wide = is_wide(ch) and not ch.isspace()
        if cur_wide is None:
            cur, cur_wide = ch, wide
        elif wide == cur_wide:
            cur += ch
        else:
            runs.append((cur, "cjk" if cur_wide else "latin"))
            cur, cur_wide = ch, wide
    if cur:
        runs.append((cur, "cjk" if cur_wide else "latin"))
    return runs


def wrap(text: str, size: float, max_w: float, max_lines: int = 3):
    """Greedy wrap that breaks between CJK characters and at spaces in Latin."""
    text = text.strip()
    if not text:
        return [""]
    tokens, buf = [], ""
    for ch in text:
        if is_wide(ch) or ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        else:
            buf += ch
    if buf:
        tokens.append(buf)

    lines, cur = [], ""
    for tok in tokens:
        trial = cur + tok
        if measure(trial, size) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur.rstrip())
            cur = "" if tok == " " else tok
    if cur.strip():
        lines.append(cur.rstrip())
    if len(lines) > max_lines:
        head = lines[: max_lines - 1]
        rest = "".join(lines[max_lines - 1:])
        while rest and measure(rest + "…", size) > max_w:
            rest = rest[:-1]
        head.append(rest + "…")
        lines = head
    return lines


# --------------------------------------------------------------------------
# Text normalisation used by the provenance checker
# --------------------------------------------------------------------------
_DROP = dict.fromkeys(map(ord, " \t\u00a0\u200b\u3000,.;:()（）[]【】<>《》\"'“”‘’·、，。；：！？-—_/\\|"), None)


def norm(s: str) -> str:
    """Case-folded, NFKC-normalised, punctuation-stripped form for matching."""
    s = unicodedata.normalize("NFKC", s or "").lower()
    return s.translate(_DROP)


def fit_size(text: str, size: float, max_w: float, floor: float) -> float:
    """Shrink font size until the text fits, never below floor."""
    s = size
    while s > floor and measure(text, s) > max_w:
        s -= 0.5
    return max(s, floor)
