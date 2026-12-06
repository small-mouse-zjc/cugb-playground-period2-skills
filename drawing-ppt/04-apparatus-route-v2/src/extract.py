"""Read an arbitrary case and build the structured intermediate representation.

The extractor is schema-tolerant on purpose: no key names, component names or
example-specific strings are hard-coded.  It recognises four families of
structures anywhere in the JSON tree (entities, connections, steps, flows) plus
stage blocks, and falls back to the task prose when the JSON is sparse.  Every
record keeps a provenance pointer and a verbatim quote so the self-check can
prove traceability back to the input.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------- vocabularies
ENTITY_KEYS = re.compile(
    r"(apparatus|equipment|device|devices|component|components|instrument|instruments|"
    r"module|modules|unit_?list|units|vessel|reactor|hardware|fixture|parts|"
    r"装置|设备|部件|器材|仪器|器件|组件|单元|硬件)", re.I)
MATERIAL_KEYS = re.compile(
    r"(reagent|reagents|material|materials|sample|samples|medium|media|gas|gases|liquid|feed|feedstock|"
    r"stock|consumable|substrate|solvent|试剂|材料|样品|物料|介质|气体|液体|底物|溶剂|耗材|进料)", re.I)
MATERIAL_CONTAINER = re.compile(
    r"(reagents?|materials?|samples?|substrates?|solvents?|consumables?|stock|feedstock|media_list|"
    r"试剂|材料|样品|物料|底物|溶剂|耗材|进料)", re.I)
CONN_KEYS = re.compile(
    r"(connection|connections|connect|edge|edges|link|links|pipe|pipes|piping|tubing|"
    r"interface|interfaces|wiring|routing|连接|管路|管线|接口|通路|连线|接管)", re.I)
STEP_KEYS = re.compile(
    r"(steps|step|procedure|protocol|operations|operation|workflow|actions|action|"
    r"instructions|steps_?list|步骤|操作|工序|流程|程序|动作)", re.I)
STAGE_KEYS = re.compile(
    r"(stage|stages|phase|phases|milestone|milestones|route|roadmap|"
    r"阶段|里程碑|路线|环节|分期)", re.I)
FLOW_KEYS = re.compile(
    r"(flow|flows|stream|streams|flux|effluent|feedstream|流向|物流|气流|液流|出料|尾气)", re.I)

FROM_ALIASES = ("from", "source", "src", "upstream", "start", "origin", "inlet",
                "from_unit", "source_unit", "start_unit", "起点", "上游", "入口", "进")
TO_ALIASES = ("to", "target", "dst", "downstream", "end", "destination", "outlet",
              "to_unit", "target_unit", "end_unit", "终点", "下游", "出口", "出")
LABEL_ALIASES = ("label", "medium", "material", "media", "name", "description", "note",
                 "condition", "conditions", "via", "through", "role", "说明", "介质", "备注", "条件")
TITLE_ALIASES = ("title", "name", "action", "operation", "step_name", "label", "task", "标题", "名称", "动作")
DETAIL_ALIASES = ("detail", "details", "description", "desc", "text", "content", "instruction",
                  "note", "notes", "params", "parameters", "condition", "细节", "描述", "说明", "参数")

KIND_RULES = [
    ("reactor", r"反应釜|反应器|发酵罐|生物反应器|光反应器|电解池|电化学池|培养罐|reactor|fermenter|flask|烧瓶|反应管|酶解罐|水解罐"),
    ("reservoir", r"气瓶|储罐|储液|料罐|液罐|试剂瓶|样品瓶|进料罐|收集罐|储气|tank|cylinder|reservoir|bottle|bag|料仓|罐"),
    ("pump", r"泵|pump|注射器|syringe|进样|feeder|蠕动|计量"),
    ("valve", r"阀|valve|cock|三通|四通|manifold|分流器"),
    ("conduit", r"管路|管线|管道|软管|tubing|pipe|hose|柱|column|毛细管"),
    ("sensor", r"传感器|sensor|探头|probe|电极|electrode|热电偶|thermocouple|ph计|do计|溶氧|压力表|gauge|流量计|flow\s?meter"),
    ("instrument", r"色谱|gc\b|hplc|质谱|\bms\b|光谱|spectrometer|spectrophotometer|分析仪|analyzer|检测器|detector|显微镜|microscope|xrd|nmr|滴定|titrator|计数仪|counter"),
    ("thermal", r"恒温|水浴|油浴|加热|bath|heater|incubator|培养箱|烘箱|oven|干燥箱|鼓风|冷冻|chiller|cooler|控温|温度"),
    ("separator", r"冷凝|condenser|冷阱|trap|分离|separator|离心|centrifuge|过滤|filter|膜|membrane|萃取|extract|干燥|dryer|除湿"),
    ("control", r"控制|controller|plc|电源|power|supply|采集|datalogger|daq|计算机|computer|软件|software|上位机"),
    ("waste", r"废液|废气|尾气|waste|vent|排空|effluent|流出|排放"),
]

ARROW = re.compile(r"\s*(?:→|->|—>|⇒|➜|-->|＝>|=>)\s*")
BAD_NAME = re.compile(r"[，。；、,;：:\s\t]|^\d+(\.\d+)?\s*(?:mL|L|g|mg|h|min|s|°C|rpm|Da)$")
NUMBERED = [
    re.compile(r"^\s*(?:步骤|step|s)?\s*[（(]?(\d{1,2})[）)]?\s*[.、．:：)）]\s*(.+)$", re.I),
    re.compile(r"^\s*第\s*(\d{1,2})\s*步\s*[：:，,、\.]?\s*(.+)$"),
    re.compile(r"^\s*[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮]\s*(.+)$"),
]
BULLET = re.compile(r"^\s*[-*•·]\s+(.+)$")
REQ_HEAD = re.compile(r"(要求|约束|交付|判据|评分|检查清单|requirement|deliverab|checklist|rubric)", re.I)
STAGE_WORD = re.compile(r"(阶段|phase|stage|环节|步骤组)\s*[一二三四五六七八九十\d]*", re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s)).strip()
    s = re.sub(r"[\s\u3000]+", "", s)
    return s.lower()


def esc(ptr: str) -> str:
    return ptr.replace("~", "~0").replace("/", "~1")


@dataclass
class Entity:
    id: str
    name: str
    kind: str
    origin: str  # "explicit" | "connection_mention" | "prose_list"
    attrs: dict = field(default_factory=dict)
    pointers: list[str] = field(default_factory=list)
    quote: str = ""
    confidence: float = 1.0

    def to_dict(self):
        return {"id": self.id, "name": self.name, "kind": self.kind, "origin": self.origin,
                "attrs": self.attrs,
                "provenance": {"pointers": self.pointers, "quote": self.quote},
                "confidence": self.confidence}


@dataclass
class Connection:
    id: str
    src: str
    dst: str
    label: str = ""
    medium: str = ""
    kind: str = "process"  # process | material | signal
    pointer: str = ""
    quote: str = ""
    confidence: float = 1.0
    inferred: bool = False

    def to_dict(self):
        return {"id": self.id, "src": self.src, "dst": self.dst, "label": self.label,
                "medium": self.medium, "kind": self.kind,
                "provenance": {"pointer": self.pointer, "quote": self.quote},
                "confidence": self.confidence, "inferred": self.inferred}


@dataclass
class Step:
    id: str
    no: int
    title: str
    detail: str = ""
    stage: str = ""
    refs: list[str] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    pointer: str = ""
    quote: str = ""
    confidence: float = 1.0

    def to_dict(self):
        return {"id": self.id, "no": self.no, "title": self.title, "detail": self.detail,
                "stage": self.stage, "apparatus_refs": self.refs, "params": self.params,
                "provenance": {"pointer": self.pointer, "quote": self.quote},
                "confidence": self.confidence}


@dataclass
class Flow:
    id: str
    src: str
    dst: str
    material: str
    connection: str = ""
    note: str = ""
    pointer: str = ""
    quote: str = ""
    confidence: float = 1.0

    def to_dict(self):
        return {"id": self.id, "from": self.src, "to": self.dst, "material": self.material,
                "connection": self.connection, "note": self.note,
                "provenance": {"pointer": self.pointer, "quote": self.quote},
                "confidence": self.confidence}


@dataclass
class Stage:
    id: str
    name: str
    goal: str
    step_ids: list[str]
    pointer: str = ""
    quote: str = ""
    inferred: bool = False

    def to_dict(self):
        return {"id": self.id, "name": self.name, "goal": self.goal,
                "step_ids": self.step_ids,
                "provenance": {"pointer": self.pointer, "quote": self.quote},
                "inferred": self.inferred}


@dataclass
class IR:
    case_id: str
    title: str
    entities: list[Entity] = field(default_factory=list)
    connections: list[Connection] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    flows: list[Flow] = field(default_factory=list)
    stages: list[Stage] = field(default_factory=list)
    constraints: dict = field(default_factory=dict)
    output_contract: dict = field(default_factory=dict)
    warnings: list[dict] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)

    # ------------------------------------------------------------- serialisation
    def to_dict(self):
        return {
            "case_id": self.case_id,
            "title": self.title,
            "inputs": self.inputs,
            "tables": {
                "entities": [e.to_dict() for e in self.entities],
                "connections": [c.to_dict() for c in self.connections],
                "steps": [s.to_dict() for s in self.steps],
                "flows": [f.to_dict() for f in self.flows],
                "stages": [s.to_dict() for s in self.stages],
            },
            "constraints": self.constraints,
            "output_contract": self.output_contract,
            "warnings": self.warnings,
            "counts": {
                "entities": len(self.entities), "connections": len(self.connections),
                "steps": len(self.steps), "flows": len(self.flows), "stages": len(self.stages),
            },
        }

    def warn(self, code, msg, where=""):
        self.warnings.append({"code": code, "message": msg, "where": where})


# ------------------------------------------------------------------- utilities
def walk(node, ptr=""):
    yield ptr, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{ptr}/{esc(str(k))}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{ptr}/{i}")


def first_of(d: dict, keys) -> str:
    for k in keys:
        for kk, vv in d.items():
            if kk.lower() == k and isinstance(vv, (str, int, float)) and str(vv).strip():
                return str(vv).strip()
    return ""


def classify(name: str) -> str:
    low = name.lower()
    for kind, pat in KIND_RULES:
        if re.search(pat, low, re.I):
            return kind
    return "device"


def split_names(s: str) -> list[str]:
    parts = re.split(r"[、,，;；/]|(?:\s+和\s+)|(?:\band\b)", s)
    return [p.strip(" \t。.;；:：") for p in parts if p and p.strip(" \t。.;；:：")]


# -------------------------------------------------------------------- extractor
class Extractor:
    def __init__(self, case: dict | None, case_text: str, task_text: str, case_path: str, task_path: str):
        self.case = case or {}
        self.case_text = case_text
        self.task_text = task_text
        self.case_path = case_path
        self.task_path = task_path
        self.raw_blob = case_text + "\n" + task_text
        self.entities: dict[str, Entity] = {}
        self.connections: list[Connection] = []
        self.steps: list[Step] = []
        self.flows: list[Flow] = []
        self.stages: list[Stage] = []
        self.warnings: list[dict] = []
        self.constraints: dict = {}
        self.output_contract: dict = {}
        self._seen_nodes: set[int] = set()

    # -------------------------------------------------------------- entity utils
    def add_entity(self, name: str, ptr: str, quote: str, origin: str, attrs: dict | None = None,
                   kind: str | None = None, conf: float = 1.0) -> Entity:
        key = norm(name)
        if not key:
            raise ValueError("empty entity name")
        if key in self.entities:
            ent = self.entities[key]
            if ptr and ptr not in ent.pointers:
                ent.pointers.append(ptr)
            if attrs:
                ent.attrs.update({k: v for k, v in attrs.items() if k not in ent.attrs})
            return ent
        ent = Entity(id=f"E{len(self.entities) + 1:02d}", name=name.strip(), kind=kind or classify(name),
                     origin=origin, attrs=attrs or {}, pointers=[ptr] if ptr else [],
                     quote=quote or name, confidence=conf)
        self.entities[key] = ent
        return ent

    def resolve(self, ref, ptr: str, quote: str, conf: float) -> Entity | None:
        if isinstance(ref, dict):
            name = first_of(ref, ("name", "id", "label", "unit", "device", "unit_id", "名称"))
            if not name and isinstance(ref.get("value"), str):
                name = ref["value"]
            if not name:
                return None
        else:
            name = str(ref).strip()
        if not name:
            return None
        key = norm(name)
        if key in self.entities:
            return self.entities[key]
        # allow "E03"/id-style references to match an existing id
        for ent in self.entities.values():
            if norm(ent.id) == key:
                return ent
        # prefix / containment match (avoid inventing a new component on a typo)
        cands = [e for k, e in self.entities.items() if key and (key in k or k in key) and min(len(key), len(k)) >= 2]
        if len(cands) == 1:
            ent = cands[0]
            ent.pointers.append(ptr)
            return ent
        if len(cands) > 1:
            self.warnings.append({"code": "AMBIGUOUS_REF", "message": f"reference {name!r} matches several entities; kept literal",
                                  "where": ptr})
        return None

    # ------------------------------------------------------------------ entities
    def collect_entities(self):
        if not self.case:
            return
        for ptr, node in walk(self.case):
            key = ptr.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
            if not key:
                continue
            is_material = bool(MATERIAL_KEYS.fullmatch(key) or MATERIAL_KEYS.search(key))
            if key.strip().lower() in ("material", "medium", "media", "gas", "liquid", "carrier", "species"):
                is_material = False
            if is_material and not MATERIAL_CONTAINER.search(key):
                is_material = False  # "medium"/"gas" values describe a stream, not a listed reagent
            if not (ENTITY_KEYS.search(key) or is_material):
                continue
            if STEP_KEYS.search(key) or CONN_KEYS.search(key):
                continue
            if isinstance(node, list):
                for i, item in enumerate(node):
                    ip = f"{ptr}/{i}"
                    if isinstance(item, str):
                        for nm in split_names(item):
                            self.add_entity(nm, ip, item, "explicit", kind="material" if is_material else None)
                    elif isinstance(item, dict):
                        nm = first_of(item, ("name", "label", "id", "unit", "device", "title", "名称"))
                        if not nm:
                            continue
                        attrs = {k: v for k, v in item.items() if isinstance(v, (str, int, float)) and k != nm}
                        kind = "material" if is_material else None
                        if not is_material:
                            t = first_of(item, ("type", "kind", "category", "class", "类型"))
                            if t:
                                kind = classify(t + " " + nm)
                        self.add_entity(nm, ip, nm, "explicit", attrs=attrs, kind=kind)
            elif isinstance(node, dict):
                nm = first_of(node, ("name", "label", "id", "title", "名称"))
                if nm and not any(isinstance(v, (list, dict)) for v in node.values()):
                    attrs = {k: v for k, v in node.items() if isinstance(v, (str, int, float)) and k != nm}
                    self.add_entity(nm, ptr, nm, "explicit", attrs=attrs,
                                    kind="material" if is_material else None)
                elif not nm:
                    for k, v in node.items():
                        if isinstance(v, (str, int, float)) and len(str(k)) <= 40:
                            nm2 = str(k).strip()
                            if ENTITY_KEYS.fullmatch(key) and nm2 and not nm2.isdigit():
                                self.add_entity(nm2, f"{ptr}/{esc(nm2)}", nm2, "explicit",
                                                attrs={"spec": str(v)},
                                                kind="material" if is_material else None)
            elif isinstance(node, str):
                for nm in split_names(node):
                    self.add_entity(nm, ptr, node, "explicit", kind="material" if is_material else None)

    # ------------------------------------------------------------- connections
    def collect_connections(self):
        if self.case:
            for ptr, node in walk(self.case):
                key = ptr.rsplit("/", 1)[-1]
                if isinstance(node, dict):
                    self._conn_from_dict(node, ptr, force=bool(CONN_KEYS.search(key)))
                elif isinstance(node, list) and CONN_KEYS.search(key):
                    for i, item in enumerate(node):
                        ip = f"{ptr}/{i}"
                        if isinstance(item, dict):
                            self._conn_from_dict(item, ip, force=True)
                        elif isinstance(item, str):
                            self._conn_from_string(item, ip, conf=0.9)
                elif isinstance(node, str) and CONN_KEYS.search(key):
                    self._conn_from_string(node, ptr, conf=0.85)

    def _conn_from_dict(self, node: dict, ptr: str, force: bool):
        src = first_of(node, FROM_ALIASES)
        dst = first_of(node, TO_ALIASES)
        if not (src and dst):
            if force:
                self.warnings.append({"code": "CONN_MISSING_ENDPOINT", "message": "connection record lacks from/to",
                                      "where": ptr})
            return
        label = first_of(node, LABEL_ALIASES)
        medium = first_of(node, ("medium", "material", "media", "carrier", "gas", "liquid", "介质", "载气", "物料"))
        kind = "material" if medium else "process"
        conf = 1.0 if node.get("confidence") is None else float(node.get("confidence") or 1.0)
        self._add_conn(src, dst, label, medium, kind, ptr, json.dumps(node, ensure_ascii=False), conf,
                       inferred=not force)

    def _conn_from_string(self, s: str, ptr: str, conf: float):
        if not ARROW.search(s):
            return
        chunks = ARROW.split(s)
        chunks = [c.strip(" .。;；") for c in chunks if c.strip(" .。;；")]
        if len(chunks) < 2:
            return
        for a, b in zip(chunks, chunks[1:]):
            a2, b2 = self._clean_endpoint(a), self._clean_endpoint(b)
            if not (self._plausible_name(a2) and self._plausible_name(b2)):
                continue
            self._add_conn(a2, b2, "", "", "process", ptr, s, conf, inferred=True)

    @staticmethod
    def _plausible_name(s: str) -> bool:
        return bool(s) and 2 <= len(s) <= 24 and not BAD_NAME.search(s)

    @staticmethod
    def _clean_endpoint(s: str) -> str:
        s = s.strip()
        if "由" in s[1:]:
            s = s.split("由")[-1]
        s = re.sub(r"^(?:由|从|经|通过|将|把|在|取|用)\s*", "", s)
        s = re.sub(r"(?:中|内|里)?(?:取出|泵入|流入|通入|进入|送入|排出|流出|进入|连接到|接至)$", "", s)
        return s.strip(" 。.;；:：")

    STREAMISH = re.compile(r"(液|溶液|上清液|滤液|气体|混合气|样品|产物|尾气|冷凝液)$")

    def _mention_kind(self, name: str) -> str:
        return "material" if self.STREAMISH.search(name) else None

    def _add_conn(self, src, dst, label, medium, kind, ptr, quote, conf, inferred):
        a = self.resolve(src, ptr, src if isinstance(src, str) else "", conf)
        b = self.resolve(dst, ptr, dst if isinstance(dst, str) else "", conf)
        if a is None:
            nm = src if isinstance(src, str) else str(src)
            a = self.add_entity(nm, ptr, quote or nm, "connection_mention", kind=self._mention_kind(nm), conf=min(conf, 0.9))
        if b is None:
            nm = dst if isinstance(dst, str) else str(dst)
            b = self.add_entity(nm, ptr, quote or nm, "connection_mention", kind=self._mention_kind(nm), conf=min(conf, 0.9))
        if a.id == b.id:
            self.warnings.append({"code": "SELF_LOOP", "message": f"connection {a.name}->{b.name} is a self loop; kept for review",
                                  "where": ptr})
            return
        for c in self.connections:
            if c.src == a.id and c.dst == b.id:
                return
        self.connections.append(Connection(id=f"C{len(self.connections) + 1:02d}", src=a.id, dst=b.id,
                                           label=label, medium=medium, kind=kind, pointer=ptr,
                                           quote=quote or label, confidence=conf, inferred=inferred))

    def connections_from_text(self, text: str, source: str):
        """Verb patterns that state a direction without an arrow glyph."""
        verbs = r"(?:流入|流入到|通入|进入|送入|转入|装入|移入|泵入|滴入|导入|接入|连接到|连接至|接至|通向|流经|排出至|流出至)"
        pat = re.compile(rf"([\u4e00-\u9fa5A-Za-z0-9（）()\-·]+?)\s*{verbs}\s*([\u4e00-\u9fa5A-Za-z0-9（）()\-·]+)")
        for m in pat.finditer(text):
            a, b = self._clean_endpoint(m.group(1)), self._clean_endpoint(m.group(2))
            if self._plausible_name(a) and self._plausible_name(b):
                self._add_conn(a, b, "", "", "process", source, m.group(0), 0.75, inferred=True)

    # -------------------------------------------------------------------- steps
    def collect_steps(self):
        ptrs = set()
        if self.case:
            for ptr, node in walk(self.case):
                key = ptr.rsplit("/", 1)[-1]
                if not STEP_KEYS.search(key) or STAGE_KEYS.search(key):
                    continue
                if isinstance(node, list) and node:
                    if all(isinstance(x, str) and re.fullmatch(r"S?\d{1,2}", x.strip()) for x in node):
                        continue  # stage -> step-id index, not a new step list
                    items = []
                    for i, item in enumerate(node):
                        ip = f"{ptr}/{i}"
                        if isinstance(item, dict):
                            items.append(self._step_from_dict(item, ip, len(self.steps) + len(items) + 1))
                        elif isinstance(item, str):
                            items.append(Step(id="", no=len(self.steps) + len(items) + 1,
                                              title=item.strip(), pointer=ip, quote=item.strip(), confidence=0.9))
                    if items:
                        for s in items:
                            s.id = f"S{len(self.steps) + 1:02d}"
                            s.no = len(self.steps) + 1
                            self.steps.append(s)
                        ptrs.add(ptr)
                elif isinstance(node, dict):
                    for k, v in node.items():
                        if isinstance(v, str) and len(v) > 3:
                            s = Step(id=f"S{len(self.steps) + 1:02d}", no=len(self.steps) + 1,
                                     title=str(k), detail=v, pointer=f"{ptr}/{esc(str(k))}", quote=v, confidence=0.9)
                            self.steps.append(s)
                            ptrs.add(ptr)
        text_steps = self.steps_from_text(self.task_text, self.task_path)
        if len(text_steps) < 2:
            text_steps = []  # a single numbered line is usually a requirement item, not a procedure
        if text_steps:
            if len(self.steps) >= 2:
                if len(text_steps) != len(self.steps):
                    self.warnings.append({"code": "STEP_COUNT_MISMATCH",
                                          "message": f"JSON lists {len(self.steps)} steps, task.md lists {len(text_steps)}; JSON kept, prose order checked",
                                          "where": self.task_path})
                # prose order must agree with JSON order; report disagreement, keep JSON numbering
                for js, ts in zip(self.steps, text_steps):
                    if norm(ts.title)[:6] not in norm(js.title + js.detail):
                        self.warnings.append({"code": "STEP_ORDER_SUSPECT",
                                              "message": f"prose step {ts.no} {ts.title[:18]!r} not found near JSON step {js.no}",
                                              "where": js.pointer})
            else:
                self.steps = text_steps
                for i, s in enumerate(self.steps, 1):
                    s.id, s.no = f"S{i:02d}", i

    def _step_from_dict(self, item: dict, ptr: str, fallback_no: int) -> Step:
        raw_no = first_of(item, ("no", "number", "order", "index", "step", "seq", "序号", "步骤"))
        no = fallback_no
        m = re.search(r"\d+", raw_no or "")
        if m:
            no = int(m.group())
        title = first_of(item, TITLE_ALIASES)
        detail = first_of(item, DETAIL_ALIASES)
        if not title and detail:
            title, detail = detail, ""
        if not title:
            title = f"步骤{no}"
        stage = first_of(item, ("stage", "phase", "group", "阶段", "环节"))
        params = {k: v for k, v in item.items()
                  if isinstance(v, (str, int, float)) and k.lower() in
                  ("temp", "temperature", "time", "duration", "rate", "ph", "pressure", "rpm", "concentration", "温度", "时间", "转速", "压力", "浓度")}
        return Step(id="", no=no, title=title, detail=detail, stage=stage, params=params,
                    pointer=ptr, quote=json.dumps(item, ensure_ascii=False), confidence=1.0)

    def steps_from_text(self, text: str, source: str) -> list[Step]:
        if not text:
            return []
        out: list[Step] = []
        lines = text.splitlines()
        req = False
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            st = line.strip()
            if st.startswith("#") or (len(st) < 28 and st.endswith(("：", ":"))):
                req = bool(REQ_HEAD.search(st))
                continue
            if req:
                continue
            for pat in NUMBERED:
                m = pat.match(line)
                if not m:
                    continue
                if len(m.groups()) == 2:
                    no, body = int(m.group(1)), m.group(2)
                else:
                    no, body = len(out) + 1, m.group(1)
                body = re.sub(r"^\s*[（(]?[a-zA-Z][）)]\s*", "", body).strip()
                if len(body) < 4:
                    continue
                # continuation lines belong to the previous step
                j = i + 1
                extra = []
                while j < len(lines) and lines[j].strip() and not any(p.match(lines[j]) for p in NUMBERED):
                    extra.append(lines[j].strip())
                    j += 1
                out.append(Step(id="", no=no, title=body, detail=" ".join(extra), pointer=f"{source}:L{i+1}",
                                quote=line.strip(), confidence=0.85))
                break
        # keep document order, renumber duplicates
        if out:
            out.sort(key=lambda s: s.no)
            for k, s in enumerate(out, 1):
                s.no = k
        return out

    # -------------------------------------------------------------------- flows
    def collect_flows(self):
        if self.case:
            for ptr, node in walk(self.case):
                key = ptr.rsplit("/", 1)[-1]
                if not FLOW_KEYS.search(key):
                    continue
                items = node if isinstance(node, list) else [node]
                for i, item in enumerate(items):
                    if not isinstance(item, dict):
                        continue
                    src = first_of(item, FROM_ALIASES)
                    dst = first_of(item, TO_ALIASES)
                    mat = first_of(item, ("material", "medium", "media", "species", "gas", "liquid", "物料", "介质"))
                    if not (src and dst):
                        continue
                    a = self.resolve(src, ptr, src, 0.9) or self.add_entity(src, ptr, src, "connection_mention")
                    b = self.resolve(dst, ptr, dst, 0.9) or self.add_entity(dst, ptr, dst, "connection_mention")
                    self.flows.append(Flow(id=f"F{len(self.flows) + 1:02d}", src=a.id, dst=b.id,
                                           material=mat or "未标注", pointer=f"{ptr}/{i}" if isinstance(node, list) else ptr,
                                           quote=json.dumps(item, ensure_ascii=False), confidence=1.0))
        seen = {(f.src, f.dst, f.material) for f in self.flows}
        for c in self.connections:
            mat = c.medium or c.label or "未标注介质"
            key = (c.src, c.dst, mat)
            if key in seen:
                continue
            seen.add(key)
            self.flows.append(Flow(id=f"F{len(self.flows) + 1:02d}", src=c.src, dst=c.dst,
                                   material=mat, connection=c.id,
                                   pointer=c.pointer, quote=c.quote, confidence=c.confidence))

    # ------------------------------------------------------------------- stages
    def collect_stages(self):
        if self.case:
            for ptr, node in walk(self.case):
                key = ptr.rsplit("/", 1)[-1]
                if not STAGE_KEYS.search(key) or not isinstance(node, list) or not node:
                    continue
                for i, item in enumerate(node):
                    if isinstance(item, dict):
                        nm = first_of(item, ("name", "title", "stage", "phase", "label", "名称", "阶段"))
                        goal = first_of(item, ("goal", "objective", "aim", "description", "target", "目标", "说明"))
                        ids = item.get("steps") or item.get("step_ids") or item.get("includes") or []
                        refs = []
                        if isinstance(ids, list):
                            for r in ids:
                                s = self.resolve_step(r)
                                if s:
                                    refs.append(s.id)
                        self.stages.append(Stage(id=f"G{len(self.stages) + 1:02d}", name=nm or f"阶段{len(self.stages) + 1}",
                                                 goal=goal, step_ids=refs, pointer=f"{ptr}/{i}",
                                                 quote=json.dumps(item, ensure_ascii=False)))
                    elif isinstance(item, str):
                        self.stages.append(Stage(id=f"G{len(self.stages) + 1:02d}", name=item.strip(), goal="",
                                                 step_ids=[], pointer=f"{ptr}/{i}", quote=item.strip()))
                if self.stages:
                    break
        if self.stages:
            # map steps to stages: explicit ids first, then stage field, then order
            for s in self.steps:
                if s.stage:
                    for g in self.stages:
                        if norm(g.name) == norm(s.stage):
                            g.step_ids.append(s.id)
            assigned = {sid for g in self.stages for sid in g.step_ids}
            rest = [s for s in self.steps if s.id not in assigned]
            if rest:
                per = max(1, (len(rest) + len(self.stages) - 1) // len(self.stages))
                for k, g in enumerate(self.stages):
                    g.step_ids.extend(s.id for s in rest[k * per:(k + 1) * per])
        elif self.steps:
            n = len(self.steps)
            size = 3 if n > 6 else max(1, n)
            groups = [self.steps[i:i + size] for i in range(0, n, size)]
            for k, grp in enumerate(groups):
                self.stages.append(Stage(id=f"G{k + 1:02d}", name=f"阶段{k + 1}",
                                         goal=f"步骤 S{grp[0].no:02d}–S{grp[-1].no:02d} · {len(grp)} 步（按顺序自动分段）",
                                         step_ids=[s.id for s in grp], pointer="", quote="", inferred=True))

    def resolve_step(self, ref):
        if isinstance(ref, dict):
            ref = ref.get("id") or ref.get("no") or ref.get("step")
        s = str(ref).strip()
        for st in self.steps:
            if s == st.id or s == str(st.no) or norm(s) == norm(st.title):
                return st
        m = re.search(r"\d+", s)
        if m:
            for st in self.steps:
                if st.no == int(m.group()):
                    return st
        return None

    # ---------------------------------------------------------- prose fallback
    def entities_from_prose(self):
        if self.entities:
            return
        txt = self.task_text
        for line in txt.splitlines():
            m = re.match(r"^\s*(?:装置|设备|器材|仪器|部件|所需|主要)(?:包括|清单|列表)?\s*[:：]?\s*(.+)$", line)
            if m:
                for nm in split_names(m.group(1)):
                    if 2 <= len(nm) <= 30:
                        self.add_entity(nm, f"{self.task_path} (prose list)", line.strip(), "prose_list", conf=0.7)

    # ------------------------------------------------------------------- driver
    def run(self) -> IR:
        cid, title = self.find_identity()
        self.collect_entities()
        self.collect_connections()
        self.collect_steps()
        self.entities_from_prose()
        if not self.connections and self.task_text:
            for line in self.task_text.splitlines():
                if ARROW.search(line) or re.search(r"(流入|通入|进入|送入|泵入|接入|连接到|排出)", line):
                    self._conn_from_string(line, f"{self.task_path}", 0.8)
                    self.connections_from_text(line, self.task_path)
        self.collect_flows()
        self.collect_stages()
        self.link_steps()
        self.find_constraints()
        ir = IR(case_id=cid, title=title, entities=list(self.entities.values()),
                connections=self.connections, steps=self.steps, flows=self.flows, stages=self.stages,
                constraints=self.constraints, output_contract=self.output_contract,
                warnings=list(self.warnings),
                inputs={"case_json": os.path.basename(self.case_path), "task_md": os.path.basename(self.task_path),
                        "case_bytes": len(self.case_text.encode()), "task_bytes": len(self.task_text.encode())})
        if not ir.entities:
            ir.warn("NO_ENTITY", "no apparatus entity could be extracted from case.json or task.md")
        if not ir.steps:
            ir.warn("NO_STEP", "no ordered step could be extracted")
        if not ir.connections:
            ir.warn("NO_CONNECTION", "no connection could be extracted; schematic will show isolated units")
        return ir

    def find_identity(self):
        cid, title = "", ""
        for ptr, node in walk(self.case):
            if isinstance(node, dict):
                if not cid:
                    for k in ("case_id", "caseId", "id", "task_id"):
                        if isinstance(node.get(k), str) and node.get(k).strip():
                            cid = node[k].strip()
                            break
                if not title:
                    for k in ("title", "case_name", "name", "题目", "标题"):
                        if isinstance(node.get(k), str) and node.get(k).strip():
                            title = node[k].strip()
                            break
        if not cid:
            base = os.path.basename(os.path.dirname(os.path.abspath(self.case_path))) or "case"
            cid = base if base not in ("", "input") else "unidentified-case"
        if not title:
            for line in self.task_text.splitlines():
                if line.strip():
                    title = line.strip().lstrip("#").strip()[:80]
                    break
        return cid, title

    def link_steps(self):
        if not self.steps:
            return
        names = sorted(((e.name, e.id) for e in self.entities.values()), key=lambda x: -len(x[0]))
        for s in self.steps:
            blob = s.title + " " + s.detail
            for nm, eid in names:
                if nm and nm in blob and eid not in s.refs:
                    s.refs.append(eid)

    def find_constraints(self):
        for ptr, node in walk(self.case):
            if isinstance(node, dict):
                for k, v in node.items():
                    low = str(k).lower()
                    if "output_contract" in low or low in ("contract", "deliverables"):
                        self.output_contract = v if isinstance(v, dict) else {"value": v}
                    if any(t in low for t in ("constraint", "constraints", "figure", "canvas", "export", "requirement", "约束", "图面", "画布")):
                        self.constraints[str(k)] = v


def build_ir(case: dict | None, case_text: str, task_text: str, case_path: str, task_path: str) -> IR:
    return Extractor(case, case_text, task_text, case_path, task_path).run()
