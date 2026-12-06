"""Rule-based draft extraction: material text -> candidate entities and edges.

This is a *drafting aid*, not an oracle.  It deliberately optimises for
recall/transparency over precision: it proposes candidates and, more
importantly, emits a coverage report that names every sentence carrying a
relation cue that it could not resolve, and every entity candidate that never
ended up in an edge.  The agent must account for each of those before the
figure is considered finished, which is what stops silent omissions.

The final model.json is always curated (by the agent or a human); draft output
is written to draft_model.json so the two can be diffed.
"""

from __future__ import annotations

import json
import re
from collections import Counter

from .semantics import RELATIONS

STOP = {
    "DNA", "RNA", "MRNA", "PCR", "WB", "FIG", "TABLE", "MIN", "H", "N", "P", "WT", "KO",
    "SD", "SEM", "NS", "TBS", "PBS", "SDS", "PAGE", "IP", "COIP", "CHIP", "QPCR", "FC",
    "THE", "AND", "FOR", "WITH", "THIS", "THAT", "WAS", "WERE", "ARE", "FROM", "INTO",
}

SYM_RE = re.compile(r"\b[A-Z][A-Za-z0-9]{1,7}\b")
CN_TERM_RE = re.compile(r"[\u4e00-\u9fa5]{2,10}(?:蛋白|受体|因子|激酶|磷酸酶|连接酶|复合物|通道|转运体)")
CUE_INDEX = []
for rel, info in RELATIONS.items():
    for cue in info["cues"]:
        CUE_INDEX.append((cue, rel))
CUE_INDEX.sort(key=lambda x: -len(x[0]))

COMPARTMENT_HINTS = [
    (("细胞外", "胞外", "分泌到", "外源", "配体"), "extracellular"),
    (("质膜", "细胞膜", "膜上", "跨膜", "受体"), "membrane"),
    (("细胞核", "核内", "入核", "染色质", "启动子", "转录"), "nucleus"),
    (("细胞质", "胞质", "胞浆", "线粒体"), "cytosol"),
]

ROLE_HINTS = [
    (("激酶", "kinase", "磷酸化酶"), "kinase"),
    (("磷酸酶", "phosphatase"), "phosphatase"),
    (("受体", "receptor"), "receptor"),
    (("转录因子", "transcription factor"), "tf"),
    (("连接酶", "ligase"), "e3_ligase"),
    (("交换因子", "GEF"), "gef"),
    (("GTP酶", "GTPase", "RAS"), "gtpase"),
    (("接头", "adaptor"), "adaptor"),
    (("配体", "ligand"), "ligand"),
]

DOC_SKIP = ("task.md", "case.json", "model.json", "draft_model.json")


def sentences(lines):
    out = []
    for ln, text in lines:
        if not text.strip():
            continue
        if text.lstrip().startswith("#"):
            continue
        for chunk in re.split(r"(?<=[。；;!?！？])", text):
            c = chunk.strip()
            if len(c) >= 6:
                out.append((ln, c))
    return out


def candidates(sents):
    cnt = Counter()
    examples = {}
    for ln, s in sents:
        for m in SYM_RE.findall(s):
            if m.upper() in STOP or len(m) < 2:
                continue
            if m.isdigit():
                continue
            cnt[m] += 1
            examples.setdefault(m, (ln, s))
        for m in CN_TERM_RE.findall(s):
            cnt[m] += 1
            examples.setdefault(m, (ln, s))
    return cnt, examples


def guess(text):
    comp, role = "cytosol", "other"
    for keys, c in COMPARTMENT_HINTS:
        if any(k in text for k in keys):
            comp = c
            break
    for keys, r in ROLE_HINTS:
        if any(k in text for k in keys):
            role = r
            break
    return comp, role


def build(index, docs, case_id="draft"):
    all_sents = []
    for doc in docs:
        d = index.docs.get(doc)
        if not d:
            continue
        for pi, lines in enumerate(d["pages"]):
            page = pi + 1 if d["kind"] == "pdf" else None
            all_sents += [(doc, page, ln, s) for ln, s in sentences(list(enumerate(lines, start=1)))
                          if True]
    # sentences() expects (lineno, text)
    sents = [(doc, page, ln, s) for doc, page, ln, s in all_sents]
    plain = [(ln, s) for _, _, ln, s in sents]
    cnt, examples = candidates(plain)

    names = [n for n, c in cnt.most_common() if c >= 1]
    ids, look = {}, {}
    for i, n in enumerate(names, start=1):
        eid = "ENT_" + re.sub(r"[^A-Za-z0-9_]", "", n)[:18].upper()
        eid = eid if eid not in ids.values() else f"{eid}_{i}"
        ids[n] = eid
        look[eid] = n

    entities, edges, unresolved, matched_sent, cue_sents = [], [], [], set(), []
    for doc, page, ln, s in sents:
        raw = [(s.find(c), c, r) for c, r in CUE_INDEX if c in s]
        if not raw:
            continue
        # "磷酸化的 EGFR" / "活化的 HRAS" are adjectival states, not relations:
        # a cue immediately followed by 的 describes the noun, so skip it
        cue_hits = [(p, c, r) for p, c, r in sorted(raw)
                    if not (s[p + len(c):p + len(c) + 1] == "的")]
        if not cue_hits:
            cue_hits = sorted(raw)
        pos, cue, rel = cue_hits[0]
        cue_sents.append({"doc": doc, "page": page, "line": ln, "cue": cue,
                          "relation": rel, "sentence": s})
        left = [n for n in names if n in s[:pos]]
        right = [n for n in names if n in s[pos + len(cue):]]
        if not right and len(left) >= 2:
            # "A 与 B 结合" / "A 对 B 进行泛素化": both operands precede the cue
            ordered = sorted(left, key=lambda n: s.rfind(n, 0, pos))
            src, tgt = ordered[-2], ordered[-1]
            left, right = [src], [tgt]
        if not left or not right:
            unresolved.append({"doc": doc, "page": page, "line": ln, "cue": cue,
                               "relation": rel, "sentence": s})
            continue
        src = max(left, key=lambda n: s[:pos].rfind(n))
        tgt = min(right, key=lambda n: s[pos + len(cue):].find(n))
        if src == tgt and len(left) >= 2:
            ordered = sorted(set(left), key=lambda n: s.rfind(n, 0, pos))
            if len(ordered) >= 2:
                src, tgt = ordered[-2], ordered[-1]
        if src == tgt:
            unresolved.append({"doc": doc, "page": page, "line": ln, "cue": cue,
                               "relation": rel, "sentence": s, "why": "source==target"})
            continue
        matched_sent.add((doc, ln))
        edges.append({
            "id": f"EDG_{len(edges) + 1:03d}", "source": ids[src], "target": ids[tgt],
            "relation": rel, "direction": "forward", "strength": "moderate",
            "evidence_type": "direct",
            "evidence": {"doc": doc, "page": page, "line": ln, "quote": s},
            "note": "draft: 规则抽取，需人工确认方向与关系",
        })

    used = {e["source"] for e in edges} | {e["target"] for e in edges}
    for n in names:
        if ids[n] not in used:
            continue
        ln, s = examples.get(n, (None, ""))
        comp, role = guess(s)
        entities.append({
            "id": ids[n], "label": n, "canonical": n, "aliases": [], "molecule": "protein",
            "role": role, "compartment": "CMP_" + comp.upper(), "sublabel": "",
            "evidence": {"doc": "material", "line": ln, "quote": s},
        })

    model = {
        "schema_version": "1.1", "case_id": case_id, "title": "（草稿）机制图",
        "compartments": [
            {"id": "CMP_EXTRACELLULAR", "label": "细胞外", "kind": "extracellular"},
            {"id": "CMP_MEMBRANE", "label": "质膜", "kind": "membrane"},
            {"id": "CMP_CYTOSOL", "label": "细胞质", "kind": "cytosol"},
            {"id": "CMP_NUCLEUS", "label": "细胞核", "kind": "nucleus"},
        ],
        "entities": entities, "edges": edges,
        "sources": [{"doc": d} for d in docs],
        "notes": ["由 extract.build 生成的草稿：未经过人工/模型确认，不得直接提交"],
    }
    report = {
        "sentences_with_cue": len(cue_sents),
        "cue_sentences": cue_sents,
        "edges_drafted": len(edges),
        "unresolved": unresolved,
        "candidate_entities": [{"name": n, "mentions": c, "used_in_edge": ids[n] in used}
                               for n, c in cnt.most_common()],
        "documents": docs,
    }
    return model, report


def render_report(report, path):
    L = ["# 抽取覆盖报告（draft）", "",
         f"- 候选实体：{len(report['candidate_entities'])} 个",
         f"- 已草拟边：{report['edges_drafted']} 条",
         f"- 未解析的关系句：{len(report['unresolved'])} 条", "",
         "## 未解析的关系句（必须在 model.json 中显式处理）", ""]
    if not report["unresolved"]:
        L.append("（无）")
    for u in report["unresolved"][:60]:
        L.append(f"- `{u['doc']}:{u.get('line')}` [{u['relation']} via「{u['cue']}」] {u['sentence'][:120]}")
    L += ["", "## 候选实体及是否进入边", ""]
    for c in report["candidate_entities"][:80]:
        L.append(f"- `{c['name']}` ×{c['mentions']} — {'已用' if c['used_in_edge'] else '**未进入任何边**'}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
    return path
