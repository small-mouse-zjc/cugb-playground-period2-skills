"""Model loading, structural validation and pathway-depth computation.

The model (``model.json``) is the contract between the reasoning step and the
drawing step: entities, edges, compartments and evidence locators, no layout
coordinates.  Anything that is not expressible in this schema cannot reach the
figure, which is what keeps the drawing verifiable.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict, deque

from .semantics import (COMPARTMENT_KINDS, MOLECULE_STYLE, RELATIONS, ROLES,
                        STRENGTHS, EVIDENCE_TYPE)

ID_RE = {
    "entity": re.compile(r"^ENT_[A-Za-z0-9_]+$"),
    "compartment": re.compile(r"^CMP_[A-Za-z0-9_]+$"),
    "edge": re.compile(r"^EDG_[A-Za-z0-9_]+$"),
}

TOPOLOGIES = {
    "soluble", "secreted", "single_pass", "multi_pass",
    "peripheral_outer", "peripheral_inner", "cytosolic", "nuclear",
}

DEFAULT_DOCK = {
    "single_pass": "membrane_span",
    "multi_pass": "membrane_span",
    "peripheral_inner": "membrane_inner",
    "peripheral_outer": "membrane_outer",
}


class Issue(dict):
    def __init__(self, level, code, message, ref=None):
        super().__init__(level=level, code=code, message=message, ref=ref or [])

    def __str__(self):
        return f"[{self['level']}] {self['code']}: {self['message']}"


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check_structure(model):
    """Return a list of Issue for everything that can be judged without pixels."""
    issues = []
    ents = model.get("entities") or []
    edges = model.get("edges") or []
    comps = model.get("compartments") or []

    if not comps:
        issues.append(Issue("error", "E_NO_COMPARTMENT", "模型没有定义任何区室，无法生成区室带"))
    comp_ids = set()
    for c in comps:
        cid = c.get("id", "")
        if not ID_RE["compartment"].match(cid):
            issues.append(Issue("error", "E_ID_FORMAT", f"区室 id 不合规：{cid}", [cid]))
        if cid in comp_ids:
            issues.append(Issue("error", "E_DUP_ID", f"区室 id 重复：{cid}", [cid]))
        comp_ids.add(cid)
        if c.get("kind") not in COMPARTMENT_KINDS:
            issues.append(Issue("error", "E_COMP_KIND", f"区室 {cid} 的 kind 未知：{c.get('kind')}", [cid]))

    ent_ids, by_id = set(), {}
    for e in ents:
        eid = e.get("id", "")
        if not ID_RE["entity"].match(eid):
            issues.append(Issue("error", "E_ID_FORMAT", f"实体 id 不合规（需 ENT_ 前缀）：{eid}", [eid]))
        if eid in ent_ids:
            issues.append(Issue("error", "E_DUP_ID", f"实体 id 重复：{eid}", [eid]))
        ent_ids.add(eid)
        by_id[eid] = e
        if not (e.get("label") or "").strip():
            issues.append(Issue("error", "E_NO_LABEL", f"实体 {eid} 缺少 label", [eid]))
        if e.get("compartment") not in comp_ids:
            issues.append(Issue("error", "E_UNKNOWN_COMPARTMENT",
                                f"实体 {eid} 的区室 {e.get('compartment')} 未定义", [eid]))
        if e.get("role") not in ROLES:
            issues.append(Issue("error", "E_ROLE", f"实体 {eid} 的 role 未知：{e.get('role')}", [eid]))
        if e.get("molecule", "protein") not in MOLECULE_STYLE:
            issues.append(Issue("error", "E_MOLECULE", f"实体 {eid} 的 molecule 未知：{e.get('molecule')}", [eid]))
        topo = e.get("topology", "soluble")
        if topo not in TOPOLOGIES:
            issues.append(Issue("error", "E_TOPOLOGY", f"实体 {eid} 的 topology 未知：{topo}", [eid]))
        ckind = next((c.get("kind") for c in comps if c.get("id") == e.get("compartment")), None)
        if topo in ("single_pass", "multi_pass") and ckind != "membrane":
            issues.append(Issue("error", "E_TRANSMEMBRANE_NOT_ON_MEMBRANE",
                                f"跨膜实体 {eid}（topology={topo}）必须放在 kind=membrane 的区室，"
                                f"当前为 {ckind}", [eid]))
        if topo in ("peripheral_inner", "peripheral_outer") and ckind not in ("membrane", "cytosol"):
            issues.append(Issue("warning", "W_PERIPHERAL_DOCK",
                                f"周边膜蛋白 {eid} 位于 {ckind}，将按最近膜面靠泊绘制", [eid]))
        if e.get("dock") is None and topo in DEFAULT_DOCK:
            e["dock"] = DEFAULT_DOCK[topo]
        if not e.get("evidence"):
            issues.append(Issue("error", "E_NO_EVIDENCE", f"实体 {eid} 没有证据定位（无法回溯到材料）", [eid]))

    edge_ids = set()
    for e in edges:
        gid = e.get("id", "")
        if not ID_RE["edge"].match(gid):
            issues.append(Issue("error", "E_ID_FORMAT", f"边 id 不合规（需 EDG_ 前缀）：{gid}", [gid]))
        if gid in edge_ids:
            issues.append(Issue("error", "E_DUP_ID", f"边 id 重复：{gid}", [gid]))
        edge_ids.add(gid)
        rel = e.get("relation")
        if rel not in RELATIONS:
            issues.append(Issue("error", "E_RELATION", f"边 {gid} 的关系 {rel} 不在箭头字典中", [gid]))
        src, tgt = e.get("source"), e.get("target")
        if src not in ent_ids:
            issues.append(Issue("error", "E_UNKNOWN_ENDPOINT", f"边 {gid} 的 source {src} 不存在", [gid]))
        if rel == "transports":
            if not str(tgt).startswith("CMP_"):
                issues.append(Issue("error", "E_TRANSPORT_TARGET",
                                    f"转运边 {gid} 的目标必须是区室（CMP_*），当前 {tgt}", [gid]))
            elif tgt not in comp_ids:
                issues.append(Issue("error", "E_UNKNOWN_ENDPOINT", f"转运边 {gid} 的目标区室 {tgt} 不存在", [gid]))
        else:
            if tgt not in ent_ids:
                issues.append(Issue("error", "E_UNKNOWN_ENDPOINT", f"边 {gid} 的 target {tgt} 不存在", [gid]))
        if src and src == tgt:
            issues.append(Issue("error", "E_SELF_EDGE",
                                f"边 {gid} 是自环（{src}->{src}）；同一实体的自修饰请拆成修饰关系或单独标注", [gid]))
        if e.get("direction", "forward") not in ("forward", "feedback", "retrograde"):
            issues.append(Issue("error", "E_DIRECTION", f"边 {gid} 的 direction 未知", [gid]))
        if e.get("strength", "moderate") not in STRENGTHS:
            issues.append(Issue("error", "E_STRENGTH", f"边 {gid} 的 strength 未知", [gid]))
        if e.get("evidence_type", "direct") not in EVIDENCE_TYPE:
            issues.append(Issue("error", "E_EVIDENCE_TYPE", f"边 {gid} 的 evidence_type 未知", [gid]))
        if not e.get("evidence"):
            issues.append(Issue("error", "E_NO_EVIDENCE", f"边 {gid} 没有证据定位（无法回溯到材料）", [gid]))
    return issues


def compute_depth(model):
    """Longest-path depth over forward edges; returns (depth, cycles, dropped).

    Only entity->entity forward edges participate.  Feedback, retrograde,
    binding-only and transport edges are excluded from the ordering, which is
    what lets the validator later test 'declared forward edges really point
    downstream' without circularity.
    """
    ents = [e["id"] for e in model["entities"]]
    depth = {e: 0 for e in ents}
    adj = defaultdict(list)
    indeg = {e: 0 for e in ents}
    usable = []
    for ed in model["edges"]:
        if ed.get("direction", "forward") != "forward":
            continue
        if ed.get("relation") == "transports":
            continue
        s, t = ed.get("source"), ed.get("target")
        if s not in depth or t not in depth or s == t:
            continue
        usable.append(ed)

    def topo(edge_list):
        a = defaultdict(list)
        ind = {e: 0 for e in ents}
        for ed in edge_list:
            a[ed["source"]].append(ed["target"])
            ind[ed["target"]] += 1
        q = deque([e for e in ents if ind[e] == 0])
        order, seen = [], 0
        while q:
            u = q.popleft()
            order.append(u)
            seen += 1
            for v in a[u]:
                ind[v] -= 1
                if ind[v] == 0:
                    q.append(v)
        return order, seen, a

    order, seen, a = topo(usable)
    dropped = []
    if seen != len(ents):
        # A cycle among forward edges: drop binding edges first (they carry no
        # direction), then report what is left.
        keep = [ed for ed in usable if ed.get("relation") != "binds"]
        dropped = [ed["id"] for ed in usable if ed.get("relation") == "binds"]
        order, seen, a = topo(keep)
        usable = keep
    cycles = [] if seen == len(ents) else [e for e in ents if e not in set(order)]

    for u in order:
        for v in a[u]:
            depth[v] = max(depth[v], depth[u] + 1)
    return depth, cycles, dropped


def resolve(model):
    """Attach derived fields the layout needs; returns model (mutated) + issues."""
    issues = check_structure(model)
    depth, cycles, dropped = compute_depth(model)
    if cycles:
        issues.append(Issue("error", "E_FORWARD_CYCLE",
                            "正向边中存在环，无法确定上下游：" + ",".join(cycles), cycles))
    if dropped:
        issues.append(Issue("warning", "W_BIND_DROPPED",
                            "结合类边参与成环，已从上下游排序中剔除：" + ",".join(dropped), dropped))
    for e in model["entities"]:
        e["depth"] = depth.get(e["id"], 0)
        e.setdefault("molecule", "protein")
        e.setdefault("topology", "soluble")
        e.setdefault("dock", "band_center")
        e.setdefault("aliases", [])
        e.setdefault("sublabel", "")
    for ed in model["edges"]:
        ed.setdefault("direction", "forward")
        ed.setdefault("strength", "moderate")
        ed.setdefault("evidence_type", "direct")
        ed.setdefault("label", RELATIONS.get(ed.get("relation"), {}).get("zh", ""))
    model.setdefault("sources", [])
    model.setdefault("notes", [])
    return model, issues
