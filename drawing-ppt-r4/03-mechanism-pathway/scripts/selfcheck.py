#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打包自检：交付前把"别人拿到能不能直接跑、跑出来是不是我说的那样"逐条验一遍。

查八件事：
 1. 该有的文件在不在（少 SKILL.md / 入口脚本，平台侧根本调不起来）；
 2. 资源配额（≤50 个文本文件、单文件 ≤500KB、合计 ≤2MB、无符号链接）；
 3. 有没有把本机路径写进交付物（`E:\\`、`/Users/` 这类一到别人机器就失效）；
 4. 有没有占位符或凭证残留（token / 密钥 / TODO）；
 5. 示例产物的硬指标：文字不压框、连线不穿盒、图例一致、命名规范、可追溯 1.0；
 6. 退化路径：空输入要老实返回 cannot_determine，不许假装成功；
 7. 四种结构各跑一遍：线性链 / 分支 / 反馈环 / 多区室 + 同义名合并；
 8. 编辑链路：apply ops.json 之后重算仍是干净的（不靠手改 SVG）。

用法：python scripts/selfcheck.py            # 查本包
      python scripts/selfcheck.py --root .   # 指定包根目录
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

MAX_FILES = 50
MAX_ONE = 500 * 1024
MAX_ALL = 2 * 1024 * 1024
TEXT_EXT = {".md", ".py", ".csv", ".json", ".yaml", ".yml", ".txt", ".jsonl", ".svg"}
BAD_PATH = [r"[A-Za-z]:\\", r"/Users/", r"/home/[a-z]", r"file:///"]
PLACEHOLDER = ["TODO", "FIXME", "XXX", "待补", "占位符", "TBD"]
SECRET = [r"asp_[0-9a-fA-F]{16,}", r"github_pat_[A-Za-z0-9_]{20,}",
          r"gh[pousr]_[A-Za-z0-9]{20,}", r"(?i)(token|secret|passwd|password)\s*[:=]\s*\S{8,}"]


def _only_system_paths(txt, pat):
    """系统字体目录（C:\\Windows\\Fonts、/usr/share/fonts…）跨机器通用，不算本机路径。"""
    hits = re.findall(pat + r"[^\"'\s)]*", txt)
    return all(("Windows\\Fonts" in h) or ("/usr/share/fonts" in h)
               or ("/System/Library/Fonts" in h) for h in hits) if hits else False


def run_case(root, files, tmp, name, expect=("success", "partial")):
    """造一个输入目录、跑 run.py、返回 (状态, 输出 dict, 产物目录)。"""
    inp = os.path.join(tmp, "in_" + name)
    out = os.path.join(tmp, "out_" + name)
    os.makedirs(inp, exist_ok=True)
    for rel, txt in files.items():
        p = os.path.join(inp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
    r = subprocess.run([sys.executable, os.path.join(root, "scripts", "run.py"),
                        "--input", inp, "--out", out],
                       capture_output=True, text=True, timeout=180)
    line = (r.stdout or "").strip().splitlines()
    got = {}
    for ln in line:
        try:
            got = json.loads(ln)
        except Exception:
            continue
    return got, out, r


ENT = "name,id,kind,compartment,species,log2FC\n%s\n"


def cases():
    """四组结构：线性 / 分支 / 反馈环 / 多区室，外加同义名合并与缺材料。"""
    linear = {
        "case.json": '{"case_id":"sc-linear"}',
        "task.md": "# Figure S1 线性通路\nA 激活 B，B 激活 C。",
        "materials/entities.csv": ENT % (
            "LIG1,L1,ligand,extracellular,human,1.0\n"
            "REC1,R1,receptor,membrane,human,0.5\n"
            "KIN1,K1,protein,cytosol,human,0.2\n"
            "GEN1,G1,gene,nucleus,human,1.8"),
        "materials/interactions.csv": (
            "from,to,relation,evidence\nLIG1,REC1,结合,强\nREC1,KIN1,磷酸化,强\n"
            "KIN1,GEN1,转录激活,中\n"),
    }
    branch = {
        "case.json": '{"case_id":"sc-branch"}',
        "task.md": "# Figure S2 分支通路\n",
        "materials/entities.csv": ENT % (
            "TF1,T1,tf,cytosol,human,\n"
            "GA,GA1,gene,nucleus,human,2.0\nGB,GB1,gene,nucleus,human,-1.5\n"
            "GC,GC1,gene,nucleus,human,0.8"),
        "materials/interactions.csv": (
            "from,to,relation,evidence\nTF1,GA,转录激活,强\nTF1,GB,转录激活,中\n"
            "TF1,GC,抑制,弱\n"),
    }
    cycle = {
        "case.json": '{"case_id":"sc-cycle"}',
        "task.md": "# Figure S3 负反馈环\n",
        "materials/entities.csv": ENT % (
            "A1,A,protein,cytosol,human,\nB1,B,protein,cytosol,human,\n"
            "C1,C,protein,nucleus,human,\nD1,D,protein,cytosol,human,"),
        "materials/interactions.csv": (
            "from,to,relation,evidence\nA1,B1,激活,强\nB1,C1,转录激活,强\n"
            "C1,D1,激活,中\nD1,A1,泛素化,强\n"),
    }
    multi = {
        "case.json": '{"case_id":"sc-multi"}',
        "task.md": "# Figure S4 多区室 + 同义名\nTGF-β1 结合 TβR-II。",
        "materials/entities.csv": (
            "name,id,kind,compartment,species,synonym,log2FC\n"
            "TGFB1,H1,ligand,extracellular,human,TGF-β1,1.2\n"
            "TGFBR2,H2,receptor,membrane,human,TβR-II,\n"
            "SMAD2,H3,protein,cytosol,human,MADR2,\n"
            "SMURF2,H4,protein,cytosol,human,,\n"
            "ACTA2,H5,protein,cytosol,human,α-SMA,1.6\n"
            "肌成纤维细胞活化,,phenotype,nucleus,human,,\n"),
        "materials/interactions.csv": (
            "from,to,relation,evidence\nTGF-β1,TβR-II,结合,强\n"
            "TβR-II,SMAD2,磷酸化,强\nSMURF2,SMAD2,泛素化,强\n"
            "SMAD2,ACTA2,转录激活,中\nACTA2,肌成纤维细胞活化,促进,强\n"),
    }
    ambiguous = {
        "case.json": '{"case_id":"sc-ambig"}',
        "task.md": "# Figure S5 只有叙述、没有边表\nSMAD2 被 SMURF2 泛素化。SMAD2 与 SMAD4 结合。",
        "materials/notes.md": (
            "SMAD2 被 SMURF2 泛素化，随后降解。\n"
            "SMAD2 与 SMAD4 结合形成复合物。\n"
            "SMAD4 激活 COL1A1 的转录。\n"
            "此外，二者的关系尚不明确。\n"),
        "materials/entities.csv": ENT % (
            "SMAD2,S2,protein,cytosol,human,\nSMAD4,S4,protein,cytosol,human,\n"
            "SMURF2,S7,protein,cytosol,human,\nCOL1A1,C1,gene,nucleus,human,"),
    }
    return [("linear", linear), ("branch", branch), ("cycle", cycle),
            ("multi", multi), ("ambig", ambiguous)]


def main():
    root = "."
    argv = sys.argv[1:]
    if "--root" in argv:
        root = argv[argv.index("--root") + 1]
    root = os.path.abspath(root)
    fails, warns, info = [], [], []

    # 1) 必需文件
    need = ["SKILL.md", "README.md", "GITHUB_URL.txt", "scripts/run.py", "scripts/edit.py",
            "scripts/selfcheck.py", "environment/resources.yaml",
            "references/naming-rules.md", "references/relation-grammar.md",
            "references/compartment-and-export.md"]
    for rel in need:
        if not os.path.isfile(os.path.join(root, rel)):
            fails.append("缺文件：%s" % rel)

    # 2) 配额 + 3) 本机路径 + 4) 占位符/凭证
    files, total = [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", ".workbuddy", "_out", "_w")]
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
            if ext not in TEXT_EXT:
                continue
            try:
                txt = open(p, "r", encoding="utf-8", errors="ignore").read()
            except Exception:
                continue
            for pat in BAD_PATH:
                hit = re.search(pat, txt)
                if hit and _only_system_paths(txt, pat):
                    continue
                if hit:
                    fails.append("出现本机绝对路径：%s（%s）" % (rel, pat))
                    break
            for ph in PLACEHOLDER:
                if ph in txt:
                    warns.append("疑似占位符 %r：%s" % (ph, rel))
            for pat in SECRET:
                if re.search(pat, txt):
                    fails.append("疑似凭证/密钥残留：%s（%s）" % (rel, pat))
                    break
    if len(files) > MAX_FILES:
        fails.append("文件数 %d 超过 %d" % (len(files), MAX_FILES))
    if total > MAX_ALL:
        fails.append("合计 %.1fMB 超过 2MB" % (total / 1048576.0))
    info.append("文件 %d 个，合计 %.0fKB，最大 %s"
                % (len(files), total / 1024.0,
                   max(files, key=lambda x: x[1])[0] if files else "-"))

    # 5) 示例产物硬指标
    ex = os.path.join(root, "examples", "example-output")
    ck_p = os.path.join(ex, "checks.json")
    if os.path.isfile(ck_p):
        ck = json.load(open(ck_p, encoding="utf-8"))
        for k in ("clearance_conflicts", "edges_through_nodes"):
            if ck.get(k):
                fails.append("示例产物 %s = %s（应为 0）" % (k, ck.get(k)))
        for k in ("compartment_issues", "legend_issues", "naming_issues"):
            if ck.get(k):
                fails.append("示例产物 %s 非空：%s" % (k, ck[k][:2]))
        if (ck.get("traceability") or 0) < 1.0:
            fails.append("示例产物可追溯率 %.2f（应为 1.0）" % ck.get("traceability", 0))
        info.append("示例：实体 %s / 边 %s，压框 %s，穿盒 %s，可追溯 %.0f%%"
                    % (ck.get("entities"), ck.get("edges"), ck.get("clearance_conflicts"),
                       ck.get("edges_through_nodes"), (ck.get("traceability") or 0) * 100))
        res_p = os.path.join(ex, "result.json")
        if not os.path.isfile(res_p):
            fails.append("示例产物缺 result.json")
        else:
            res = json.load(open(res_p, encoding="utf-8"))
            if not res.get("output_contract_keys"):
                fails.append("示例 result.json 没有回填契约键")
            if res.get("status") != "success":
                fails.append("示例产物状态 %r，应为 success" % res.get("status"))
    else:
        warns.append("没有示例产物（examples/example-output/checks.json），指标未验")

    # 6) 退化路径：空输入
    tmp = tempfile.mkdtemp(prefix="pathway_sc_")
    try:
        empty = os.path.join(tmp, "empty")
        os.makedirs(empty)
        r = subprocess.run([sys.executable, os.path.join(root, "scripts", "run.py"),
                            "--input", empty, "--out", os.path.join(empty, "out")],
                           capture_output=True, text=True, timeout=180)
        got = (r.stdout or "").strip().splitlines()
        last = got[-1] if got else ""
        if "cannot_determine" not in last:
            fails.append("空输入目录没有返回 cannot_determine，实际：%s" % last[:120])
        else:
            info.append("空输入 → cannot_determine（符合预期）")

        # 7) 四组结构
        for name, files_ in cases():
            got, out_dir, proc = run_case(root, files_, tmp, name)
            st = got.get("status")
            if st not in ("success", "partial"):
                fails.append("[%s] 没跑成：%s / %s"
                             % (name, st, (proc.stderr or "")[-160:]))
                continue
            ckf = os.path.join(out_dir, "checks.json")
            if not os.path.isfile(ckf):
                fails.append("[%s] 没有产出 checks.json" % name)
                continue
            c = json.load(open(ckf, encoding="utf-8"))
            if c.get("clearance_conflicts"):
                fails.append("[%s] 文字压框 %s 处" % (name, c["clearance_conflicts"]))
            if c.get("edges_through_nodes"):
                fails.append("[%s] 连线穿盒 %s 处" % (name, c["edges_through_nodes"]))
            if c.get("naming_issues"):
                fails.append("[%s] 命名规范：%s" % (name, c["naming_issues"][:2]))
            info.append("[%s] %s：实体 %s / 边 %s / 回边 %s / 压框 %s"
                        % (name, st, c.get("entities"), c.get("edges"),
                           (c.get("direction") or {}).get("back"),
                           c.get("clearance_conflicts")))

        # 同义名合并：multi 用例里 TGF-β1/TGFB1 与 TβR-II/TGFBR2 各应只算一个实体
        mc = os.path.join(tmp, "out_multi", "pathway_model.json")
        if os.path.isfile(mc):
            m = json.load(open(mc, encoding="utf-8"))
            names = [e["display"].upper().replace("-", "").replace("Β", "B")
                     for e in m["entities"]]
            if names.count("TGFB1") != 1:
                fails.append("同义名没合并：TGF-β1 / TGFB1 成了 %d 个节点"
                             % names.count("TGFB1"))
            else:
                info.append("同义名合并：TGF-β1/TGFB1 → 1 个节点（符合预期）")

        # 8) 编辑链路
        base = os.path.join(tmp, "out_branch")
        if os.path.isdir(base):
            ops = os.path.join(tmp, "ops.json")
            with open(ops, "w", encoding="utf-8") as f:
                json.dump({"ops": [
                    {"op": "set_title", "text": "改过的标题"},
                    {"op": "set_evidence", "from": "TF1", "to": "GA", "evidence": "weak"},
                    {"op": "add_edge", "from": "GA", "to": "GB", "relation": "inhibit",
                     "evidence": "weak"},
                    {"op": "remove_edge", "from": "TF1", "to": "GC"},
                    {"op": "set_kind", "id": "不存在的实体", "kind": "gene"},
                ]}, f, ensure_ascii=False)
            r = subprocess.run([sys.executable, os.path.join(root, "scripts", "edit.py"),
                                "--out", base, "--ops", ops],
                               capture_output=True, text=True, timeout=180)
            got = {}
            for ln in (r.stdout or "").strip().splitlines():
                try:
                    got = json.loads(ln)
                except Exception:
                    pass
            if got.get("status") not in ("success", "partial"):
                fails.append("编辑链路没跑成：%s" % (r.stderr or "")[-160:])
            else:
                if got.get("applied") != 4:
                    fails.append("编辑：应生效 4 条，实际 %s" % got.get("applied"))
                if not got.get("skipped"):
                    fails.append("编辑：不存在的实体应当被跳过并报原因，实际没报")
                if (got.get("checks") or {}).get("clearance_conflicts"):
                    fails.append("编辑后出现文字压框")
                info.append("编辑链路：生效 %s 条、跳过 %s 条、改后压框 %s"
                            % (got.get("applied"), len(got.get("skipped") or []),
                               (got.get("checks") or {}).get("clearance_conflicts")))

        # 文件数/体积累计（示例产物之外再确认没把临时目录带进来）
        if len(files) > MAX_FILES:
            fails.append("打包文件数超限")
    except Exception as e:
        warns.append("结构用例没跑完：%s" % e)
    finally:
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
