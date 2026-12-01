#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""坐标轴：把数据值映射到像素，再从像素反算回数据。

反算（`p2d`）不是锦上添花，是本题的命门：
校验时拿图上真实的像素位置反推数值，再和源数据单元格比对，
任何"轴量级写错、基线不为零、对数当线性"的错都会在这里露出来。
"""

import math


def _nice(x):
    """取 1/2/5×10^k 里最接近的"整"数。"""
    if x <= 0:
        return 1.0
    e = math.floor(math.log10(x))
    f = x / (10.0 ** e)
    if f <= 1:
        return 1.0 * (10.0 ** e)
    if f <= 2:
        return 2.0 * (10.0 ** e)
    if f <= 5:
        return 5.0 * (10.0 ** e)
    return 10.0 * (10.0 ** e)


def nice_ticks(lo, hi, target=6):
    """返回 (刻度值列表, 轴下界, 轴上界)。范围一定覆盖数据，不截断。"""
    if lo is None or hi is None:
        return [0.0, 1.0], 0.0, 1.0
    if hi < lo:
        lo, hi = hi, lo
    if abs(hi - lo) < 1e-12:
        pad = abs(hi) * 0.1 or 1.0
        lo, hi = lo - pad, hi + pad
    step = _nice((hi - lo) / max(1, target - 1))
    a = math.floor(lo / step) * step
    b = math.ceil(hi / step) * step
    n = int(round((b - a) / step)) + 1
    if n > 40:                      # 刻度太密，放大步长
        step = _nice(step * 2)
        a = math.floor(lo / step) * step
        b = math.ceil(hi / step) * step
        n = int(round((b - a) / step)) + 1
    vals = [a + i * step for i in range(n)]
    return [round(v, 10) for v in vals], a, b


def fmt_tick(v, step):
    """刻度标签：按步长决定小数位，避免 0.30000000000000004 这种。"""
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e5 or a < 1e-3:
        return ("%.1e" % v)
    dec = 0
    s = step
    while s < 1 and dec < 4:
        s *= 10
        dec += 1
    txt = ("%." + str(dec) + "f") % v
    return txt.rstrip("0").rstrip(".") if "." in txt else txt


class Scale(object):
    """数据 ↔ 像素。竖直方向像素向下增大，所以 hi 对 p0、lo 对 p1。"""

    def __init__(self, lo, hi, p0, p1, log=False):
        self.log = bool(log)
        if self.log:
            lo = max(lo, 1e-12)
            hi = max(hi, lo * 10)
            self.lo, self.hi = math.log10(lo), math.log10(hi)
        else:
            self.lo, self.hi = lo, hi
        if abs(self.hi - self.lo) < 1e-12:
            self.hi = self.lo + 1.0
        self.p0, self.p1 = float(p0), float(p1)

    def d2p(self, v):
        """数据值 → 像素（p0 对应上界，p1 对应下界）。"""
        if v is None:
            return None
        x = math.log10(max(v, 1e-12)) if self.log else v
        t = (x - self.lo) / (self.hi - self.lo)
        return self.p0 + (1.0 - t) * (self.p1 - self.p0)

    def p2d(self, p):
        """像素 → 数据值。校验用：拿画出来的位置反推数值。"""
        t = (p - self.p0) / (self.p1 - self.p0) if self.p1 != self.p0 else 0.0
        x = self.lo + (1.0 - t) * (self.hi - self.lo)
        return 10.0 ** x if self.log else x

    def ticks(self, target=6):
        if self.log:
            lo, hi = 10 ** self.lo, 10 ** self.hi
            vals = []
            e = math.floor(math.log10(lo))
            while 10 ** e <= hi * 1.0001:
                v = 10.0 ** e
                if v >= lo * 0.9999:
                    vals.append(v)
                e += 1
            return vals or [lo, hi]
        vals, a, b = nice_ticks(self.lo, self.hi, target)
        return vals

    def fmt(self, v):
        if self.log:
            return ("%.0e" % v) if v >= 1e5 or v < 1e-3 else ("%g" % v)
        step = (self.hi - self.lo) / max(1, len(self.ticks()) - 1)
        return fmt_tick(v, step)


def should_log(values):
    """量级跨 3 个数量级且全正 → 建议对数轴（只建议，不擅自改）。"""
    vs = [abs(v) for v in values if v not in (None, 0)]
    if len(vs) < 3 or any(v < 0 for v in values if v is not None):
        return False
    return max(vs) / min(vs) >= 1000.0
