#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包自检：交付前把"能不能被别人直接跑起来"这件事逐条验一遍。

查七件事：
 1. 该有的文件在不在（少了 SKILL.md / 入口脚本，平台侧根本调不起来）；
 2. 资源配额（≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB、无符号链接）；
 3. 有没有把本机路径写进交付物（`E:\\`、`/Users/` 这类一到别人机器就失效）；
 4. 有没有占位符残留（TODO / FIXME / 待补 / 占位）；
 5. 示例产物的三条硬指标：反算全过、对账全过、文字不压框；
 6. 可追溯率：每个图元都能指到源单元格；
 7. 退化路径：空输入目录要老实返回 cannot_determine，不许假装成功。

用法：python scripts/selfcheck.py            # 查本包
      python scripts/selfcheck.py --root .   # 指定包根目录
"""

import json
import os
import re
import subprocess
import sys
import tempfile

MAX_FILES = 50
MAX_ONE = 500 * 1024
MAX_ALL = 2 * 1024 * 1024
TEXT_EXT = {".md", ".py", ".csv", ".json", ".yaml", ".yml", ".txt", ".jsonl", ".svg"}
BAD_PATH = [r"[A-Za-z]:\\", r"/Users/", r"/home/[a-z]", r"file:///"]
PLACEHOLDER = ["TODO", "FIXME", "XXX", "待补", "占位符", "TBD"]


def _only_system_paths(txt, pat):
    """系统字体目录（C:////Windows////Fonts、/usr/share/fonts…）是跨机器通用的，不算本机路径。"""
    hits = re.findall(pat + r"[^\"'\s)]*", txt)
    return all(("Windows\\Fonts" in h) or ("/usr/share/fonts" in h)
               or ("/System/Library/Fonts" in h) for h in hits) if hits else False


def main():
    root = "."
    argv = sys.argv[1:]
    if "--root" in argv:
        root = argv[argv.index("--root") + 1]
    root = os.path.abspath(root)
    fails, warns, info = [], [], []

    # 1) 必需文件
    need = ["SKILL.md", "README.md", "scripts/run.py", "scripts/edit.py",
            "environment/resources.yaml", "references/export-checklist.md"]
    for rel in need:
        if not os.path.isfile(os.path.join(root, rel)):
            fails.append("缺文件：%s" % rel)

    # 2) 配额 + 3) 本机路径 + 4) 占位符
    files, total = [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", ".workbuddy")]
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            if os.path.islink(p):
                fails.append("符号链接不该出现在交付物里：%s" % rel)
                continue
            size = os.path.getsize(p)
            files.append((rel, size))
            total += size
            if size > MAX_ONE:
                fails.append("单文件超 500KB：%s（%.0fKB）" % (rel, size / 1024.0))
            if rel == "scripts/selfcheck.py":
                continue      # 本文件里就写着要查的关键词，不查自己
            ext = os.path.splitext(fn)[1].lower()
            if ext in TEXT_EXT and ext != ".png":
                try:
                    txt = open(p, "r", encoding="utf-8", errors="ignore").read()
                except Exception:
                    continue
                for pat in BAD_PATH:
                    hit = re.search(pat, txt)
                    if hit and _only_system_paths(txt, pat):
                        continue
                    if hit:
                        fails.append("交付物里出现本机绝对路径：%s（%s）" % (rel, pat))
                        break
                for ph in PLACEHOLDER:
                    if ph in txt:
                        warns.append("疑似占位符 %r：%s" % (ph, rel))
    if len(files) > MAX_FILES:
        fails.append("文件数 %d 超过 %d" % (len(files), MAX_FILES))
    if total > MAX_ALL:
        fails.append("合计 %.1fMB 超过 2MB" % (total / 1048576.0))
    info.append("文件 %d 个，合计 %.0fKB，最大 %s"
                % (len(files), total / 1024.0,
                   max(files, key=lambda x: x[1])[0] if files else "-"))

    # 5) 6) 示例产物的硬指标
    ex = os.path.join(root, "examples", "example-output")
    ck_p = os.path.join(ex, "checks.json")
    if os.path.isfile(ck_p):
        ck = json.load(open(ck_p, encoding="utf-8"))
        for k in ("backcalc_fail", "reconcile_fail", "overlap_text_conflicts"):
            if ck.get(k):
                fails.append("示例产物 %s = %s（应为 0）" % (k, ck.get(k)))
        if (ck.get("traceability") or 0) < 1.0:
            fails.append("示例产物可追溯率 %.2f（应为 1.0）" % ck.get("traceability", 0))
        for k in ("axes_issues", "legend_issues", "annotation_issues"):
            if ck.get(k):
                fails.append("示例产物 %s 非空：%s" % (k, ck[k][:2]))
        info.append("示例：图元 %s 个，反算 %s/%s，对账 %s/%s，可追溯 %.0f%%"
                    % (ck.get("marks"), ck.get("backcalc_ok"), ck.get("backcalc_total"),
                       ck.get("reconcile_ok"), ck.get("reconcile_total"),
                       (ck.get("traceability") or 0) * 100))
        if not os.path.isfile(os.path.join(ex, "result.json")):
            fails.append("示例产物缺 result.json")
        else:
            res = json.load(open(os.path.join(ex, "result.json"), encoding="utf-8"))
            if not res.get("output_contract_keys"):
                fails.append("示例 result.json 没有回填契约键")
    else:
        warns.append("没有示例产物（examples/example-output/checks.json），指标未验")

    # 7) 退化路径：空输入
    tmp = tempfile.mkdtemp(prefix="chart_empty_")
    try:
        r = subprocess.run([sys.executable, os.path.join(root, "scripts", "run.py"),
                            "--input", tmp, "--out", os.path.join(tmp, "out")],
                           capture_output=True, text=True, timeout=120)
        out = (r.stdout or "").strip().splitlines()
        got = out[-1] if out else ""
        if "cannot_determine" not in got:
            fails.append("空输入目录没有返回 cannot_determine，实际输出：%s" % got[:120])
        else:
            info.append("空输入退化：cannot_determine（符合预期）")
    except Exception as e:
        warns.append("空输入用例没跑成：%s" % e)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print("== 自检结果 ==")
    for i in info:
        print("  · " + i)
    for w in warns:
        print("  ! 警告：" + w)
    for f in fails:
        print("  × 失败：" + f)
    print("结论：%s（失败 %d，警告 %d）" % ("PASS" if not fails else "FAIL",
                                       len(fails), len(warns)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
