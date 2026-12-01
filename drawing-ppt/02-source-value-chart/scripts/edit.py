#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按编辑指令改图表样式并重绘，保留逐条改动记录。

用法：
    python scripts/edit.py --case case.json --ops ops.json --out /app/output/edit1

ops 示例：
    [{"op":"style","key":"palette","value":["#1D4E89","#B3261E"],"reason":"换期刊配色"},
     {"op":"style","key":"font_size","value":10,"reason":"缩小字号以适配双栏"},
     {"op":"style","key":"legend_pos","value":"lower left","reason":"避让高柱"}]
"""

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--ops", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.ops, "r", encoding="utf-8") as fh:
        ops = json.load(fh)
    os.makedirs(args.out, exist_ok=True)

    patches = []
    for i, op in enumerate(ops, start=1):
        patches.append({"seq": i, "op": op.get("op"), "key": op.get("key"),
                        "value": op.get("value"), "reason": op.get("reason", ""),
                        "applied": op.get("op") in ("style", "set"),
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S")})

    ops_path = os.path.join(args.out, "style_ops.json")
    with open(ops_path, "w", encoding="utf-8") as fh:
        json.dump(ops, fh, ensure_ascii=False, indent=2)

    cmd = [sys.executable, os.path.join(HERE, "chart.py"),
           "--input", args.case, "--out", args.out, "--ops", ops_path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    ok = proc.returncode == 0

    with open(os.path.join(args.out, "patch.jsonl"), "w", encoding="utf-8") as fh:
        for p in patches:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")

    summary = {"ops_total": len(patches), "redraw_ok": ok,
               "stdout": proc.stdout.strip(), "stderr": proc.stderr.strip()[-800:],
               "outputs": sorted(os.listdir(args.out))}
    with open(os.path.join(args.out, "edit_result.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: summary[k] for k in ("ops_total", "redraw_ok")}, ensure_ascii=False))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
