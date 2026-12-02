#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""材料 → 图形摘要中间表示（四要素 / 实体 / 方法节点 / 数值 / 结论）。

设计原则只有一条：**图上出现的每一样东西都要能指回材料里的一句原话**。
所以这里不"生成"内容，只做三件事——切句、按节分桶、把桶里的原句原样带下去。
桶里空着就空着，交给 figure 层画一个诚实的空态，绝不拿模板话填坑。
"""

import re

import core

# ---------------------------------------------------------------- 线索词

# 四要素的线索词。只在材料没有章节标题时才用得上（论文体靠标题定节）。
CUES = {
    "problem": ["为揭示", "旨在", "针对", "面向", "尚不清楚", "尚不明确", "仍不明确",
                "难点", "挑战", "瓶颈", "问题在于", "亟需", "限制了", "受限于",
                "如何", "能否", "unknown", "remains unclear", "challenge", "we ask"],
    "method": ["采用", "通过", "结合", "利用", "构建", "搭建", "开展", "进行", "测试",
               "表征", "模拟", "拟合", "计算", "实验", "观测", "采样", "培养", "制备",
               "注入", "驱替", "浸泡", "加热", "加压", "扫描", "测序", "染色", "标定",
               "we used", "we performed", "we combined", "method"],
    "result": ["提高", "降低", "增加", "减少", "提升", "下降", "达到", "升至", "降至",
               "显示", "表明", "发现", "观察到", "高于", "低于", "相差", "倍",
               "we found", "we observed", "increase", "decrease", "showed"],
    "conclusion": ["因此", "综上", "由此可见", "这说明", "证明", "揭示", "意味着",
                   "有助于", "为…提供", "提供了", "可用于", "指导", "启示",
                   "therefore", "these results suggest", "we conclude", "implications"],
}

ORDER = ["problem", "method", "result", "conclusion"]

# 实体中心词：中文按"尾字"认，西文按大写缩写/化学式认。
# 实体 = 可选修饰语 + 中心词。两头都得在原文里原样出现，
# 否则"低渗岩心"会被切出"但低渗岩心""中的溶解会使原油"这种句子碎片。
ENT_MOD = ["低渗", "特低渗", "高渗", "致密", "地层", "储层", "超临界", "液态", "气态",
           "页岩", "砂岩", "碳酸盐", "束缚", "残余", "注入", "产出", "生产"]
ENT_TAIL = ["原油", "地层水", "束缚水", "产出气", "二氧化碳", "CO₂", "CO2",
            "砂岩岩心", "岩心", "方解石", "石英", "长石", "黏土", "沥青质",
            "孔隙", "喉道", "裂缝", "盖层", "储层", "乳液", "颗粒", "纳米颗粒",
            "水凝胶", "催化剂", "电极", "膜", "蛋白", "细胞", "菌株"]

# 方法动词分两档，这是"方法节点压成一坨名词"的根子。
#   STRONG：动作明确，拿它当节点准没错；
#   WEAK  ：在中文学术句里泰半是名词或套话（"组分分析""岩心驱替实验""采用"），
#           只有当整句找不到一个 STRONG 时才退而用它。
VERBS_STRONG = ["测定", "确定", "拟合", "复现", "还原", "饱和", "浸泡", "加热", "加压",
                "升压", "降压", "建立", "评价", "验证", "对比", "观测", "采样", "制备",
                "合成", "染色", "成像", "扫描", "培养", "分离", "提取", "纯化", "标定",
                "测试", "离心", "干燥", "混合", "称量", "煅烧", "沉积", "刻蚀", "测序",
                "压汞", "反演", "层析", "老化",
                "判断", "识别", "区分", "量化", "预测", "推导", "构建", "评估",
                "诊断", "校正", "优化"]
# 弱动词分两拨：
#   SHELL —— 只是"用了某套东西"的外壳（采用/使用/进行），真正的动作在它后面；
#   REAL  —— 动作不假，但在中文里常被当名词用（"组分分析""岩心驱替实验""数值模拟"）。
# 分不清这两拨，就会出现"采用泡点压力与混相压力""实验位置"这种节点。
VERBS_SHELL = ["采用", "使用", "结合", "利用", "开展", "进行", "研究"]
VERBS_REAL = ["分析", "模拟", "计算", "表征", "实验", "考察", "驱替", "注入"]
VERBS_WEAK = VERBS_SHELL + VERBS_REAL

# 英文材料走同一套逻辑，只是词表换成英文。STRONG 是实义动作，
# WEAK 是 "used / performed" 这类套话——真正做过什么在它后面。
VERBS_EN_STRONG = ["measure", "perform", "investigate", "analyz", "analys",
                   "simulat", "fit", "estimat", "evaluat", "prepar", "synthesiz",
                   "synthesis", "observ", "imag", "scan", "saturat", "age",
                   "inject", "flood", "test", "determin", "calculat", "extract",
                   "purif", "cultur", "stain", "sequenc", "characteriz",
                   "characteris", "compar", "validat", "reproduc", "model",
                   "collect", "sampl", "heat", "pressuriz"]
VERBS_EN_WEAK = ["used", "applied", "combined", "conducted", "carried", "adopted"]

ENT_MOD_EN = ["tight", "low-permeability", "supercritical", "formation", "residual",
              "irreducible", "injected", "produced", "shale", "sandstone",
              "carbonate", "liquid", "gaseous"]
ENT_TAIL_EN = ["crude oil", "oil", "formation water", "irreducible water", "water",
               "brine", "cores", "core", "sandstone cores", "shale", "calcite",
               "quartz", "feldspar", "clay", "asphaltene", "pores", "pore",
               "throat", "throats", "fracture", "fractures", "caprock",
               "reservoir", "CO2", "methane", "kerogen", "bitumen", "emulsion",
               "nanoparticles", "hydrogel", "catalyst"]

# 英文里这些词不可能是"研究对象"，是形容词或功能词
ADJ_EN = {"tight", "poor", "high", "low", "higher", "lower", "large", "small",
          "new", "different", "significant", "clear", "main", "same", "such",
          "first", "second", "third", "present", "recent", "several", "many",
          "more", "most", "less", "least", "due", "based", "using", "shows",
          "shown", "increase", "increased", "decrease", "decreased"}

# 英文指标名：取数值前面 1–3 个词，剔掉这些功能词
METRIC_LEX_EN = ["recovery", "miscibility pressure", "bubble point pressure",
                 "breakthrough time", "permeability", "porosity", "viscosity",
                 "pressure", "temperature", "rate", "yield", "purity", "error",
                 "concentration", "time", "mmp"]
METRIC_STOP_EN = {"from", "to", "of", "the", "a", "an", "at", "and", "or", "in",
                  "on", "by", "with", "was", "were", "is", "are", "than", "then",
                  "within", "about", "reached", "showed", "decreased", "increased"}

# 单位按长度倒序拼进正则：否则 "0.86 mD" 会被 "m" 抢走，
# 单位就变成米，"由 A 至 B" 的配对也跟着错。
UNITS_N = sorted(["wt%", "vol%", "mS/cm", "S/m", "ppm", "ppb", "mmol", "mol",
                  "MPa", "kPa", "GPa", "Pa", "mL", "μL", "nm", "μm", "um",
                  "mm", "cm", "mD", "min", "h", "s", "d", "K", "mg", "g", "kg",
                  "pH", "PV", "%", "‰", "℃", "°C", "L", "m", "天", "小时",
                  "分钟", "秒", "年", "倍",
                  # 比表面/吸附量这类专用单位：少了它们，图上会把 "2.8 m³/t"
                  # 读成 "2.8 m"，单位栏凭空变成"米"
                  "m³/t", "cm³/g", "m²/g", "mg/g", "g/cm³", "m³", "cm³", "m²"],
                 key=len, reverse=True)
NUM_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(" + "|".join(
    re.escape(u) for u in UNITS_N) + r")(?![A-Za-z])")

# 成对数值之间的连接词："由 A 降至 B""由 A 提高至 B""由 A 推迟至 B"
PAIR_WORDS = ("至", "到", "→", "->", "升为", "降至", "上升为", "下降为", "提高至",
              "降低至", "推迟至", "提前至", "延至", "增至", "减至", "变为",
              " to ", " from ", "increased", "decreased", "reduced", "raised")

CAP_RE = re.compile(r"\b([A-Z][A-Za-z0-9]{1,7}(?:[₂₃₄]|\d)?)\b")

STOP_EN = {"THE", "AND", "FOR", "WITH", "FROM", "THIS", "THAT", "THESE", "THOSE",
           "FIG", "TABLE", "WE", "OUR", "RESULTS", "METHOD", "METHODS", "ABSTRACT"}

LEAD_CONC = ("因此", "综上", "由此可见", "这说明", "据此", "故 ", "so ", "therefore",
             "in conclusion", "these results suggest", "we conclude")

# 指标名：用来给数值起名字。取数值前面最靠后的最长名字，
# 否则 "₂ 后采收率由水驱的" 这种句子碎片会被当成指标名。
METRIC_LEX = ["采收率", "混相压力", "泡点压力", "突破时间", "孔隙度", "渗透率",
              "黏度", "粘度", "降幅", "升幅", "误差", "偏差", "转化率", "选择性",
              "吸附量", "比表面积", "孔径", "产率", "纯度", "回收率",
              "压力", "温度", "流量", "速率", "产量", "含量", "浓度"]

# 数值若是"量程/条件"而非结果，扣分；单值兜底时才用得上
COND_WORDS = ("量程", "范围", "最高", "最低", "控温", "工作压力", "条件", "上限", "下限")

# 指标名左拼接时的断路字：撞上就停，别把整个分句搬成指标名
NAME_STOP = "的了在由从自和与及对为该其此本原新后前中下上内外各所把将是有"

# 这些量本身就是"实验条件"：材料写"温度由 30 ℃ 升到 60 ℃"是在扫参数，
# 不是在报结果。给它画一对前后柱，等于把自变量当成了因变量的结论。
COND_METRIC_NAMES = {"温度", "压力", "流量", "速率", "时间", "围压", "流速", "转速",
                     "时长", "注入速率", "升温速率", "加载速率",
                     "temperature", "pressure", "rate", "time", "flow rate",
                     "temperature.", "confining pressure"}

# 实验条件（画在方法面板底部那一行）：只认物理量，不认长度/时间等描述性参数
COND_UNITS = (r"MPa", r"kPa", r"GPa", r"mL/min", r"mL/h", r"℃", r"°C", r"K",
              r"mD", r"mm", r"cm", r"PV", r"rpm", r"bar", r"min", r"h", r"d", r"%")
COND_RE = re.compile(
    r"(-?\d+(?:\.\d+)?(?:\s*[–\-~—]\s*-?\d+(?:\.\d+)?)?)\s*(" +
    "|".join(COND_UNITS) + r")(?![A-Za-z])")


def _score(sent, bucket):
    s = sent.lower()
    n = 0
    for c in CUES[bucket]:
        if c in sent or c.lower() in s:
            n += 1
    return n


def classify(sentences):
    """分桶：先看这句属于哪一节，再看线索词。

    节内线索词只用来做两件事——句首"因此/综上"一律归结论；
    没有节信息（材料不是论文体）时才回落到纯线索词打分。
    """
    buckets = {k: [] for k in ORDER}
    pairs = [(t, sec) for t, sec in sentences] if sentences and \
        isinstance(sentences[0], tuple) else [(t, None) for t in sentences]
    for s, sec in pairs:
        if any(s.startswith(c) for c in LEAD_CONC):
            buckets["conclusion"].append(s)
            continue
        if sec:
            buckets[sec].append(s)
            continue
        best, best_n = None, 0
        for k in ORDER:
            n = _score(s, k)
            if n >= best_n and n > 0:
                best, best_n = k, n
        if best:
            buckets[best].append(s)
    return buckets


# ---------------------------------------------------------------- 实体

def entities_from(sentences, limit=6):
    """实体：修饰语 + 中心词的组合，且**整串必须原样出现在材料里**。

    首版是"中心词往前带 6 个字"，于是切出 "但低渗岩心" "中的溶解会使原油"
    这类句子碎片当实体——图上出现这种词，评审第一眼就知道没读懂材料。
    现在只认 修饰语+中心词 或 中心词本身，组合不在原文里就退到中心词。
    英文同理：整块词组要在原文里出现，单词兜底时剔掉形容词（"tight""poor"）。
    """
    text = "\n".join(sentences)
    tl = text.lower()
    found, seen = [], set()

    def add(name):
        name = name.strip()
        key = name.lower()
        if len(name) < 2 or key in seen or key not in tl:
            return
        seen.add(key)
        found.append({"name": name, "type": "对象", "src": _first_src(sentences, key)})

    for tail in sorted(ENT_TAIL, key=len, reverse=True):
        for mod in ENT_MOD:
            if mod + tail in text:
                add(mod + tail)
        add(tail)

    # 英文：完整词组（tight sandstone cores）优先，单词兜底
    for tail in sorted(ENT_TAIL_EN, key=len, reverse=True):
        for mod in ENT_MOD_EN:
            if ("%s %s" % (mod, tail)) in tl:
                add(("%s %s" % (mod, tail)))
        add(tail)
    # 这一带原本还有一条"任意词 + cores/oil/water"的正则，
    # 结果是切出 "with formation water""the cores" 这种句子碎片——
    # 实体只能来自 修饰语+中心词 或中心词本身，别贪"多认出几个"。

    # 词表兜不住的新领域：退回"出现两次以上的高频词组"
    if len(found) < 3:
        for w in core.keyword_scores(text, top=12):
            wl = w.lower()
            if len(w) < 2 or wl in ADJ_EN or wl in METRIC_STOP_EN:
                continue
            if any(wl in f["name"].lower() for f in found):
                continue
            if w.isascii() and tl.count(wl) < 2:
                continue          # 英文只出现一次的多半是句子里的临时组合
            add(w)
            if len(found) >= limit:
                break

    # 被更长的实体包含的短实体去掉（"岩心" vs "砂岩岩心"）
    out = [e for e in found
           if not any(e["name"].lower() != o["name"].lower()
                      and e["name"].lower() in o["name"].lower() for o in found)]
    # 出现次数多的优先，同频取更长的（"地层原油"胜过"原油"）
    out.sort(key=lambda e: (-tl.count(e["name"].lower()), -len(e["name"]), e["name"]))
    return out[:limit]


def _first_src(sentences, name):
    """找第一句提到它的原话。英文实体是小写存下来的，所以按小写比对。"""
    key = name.lower()
    for s in sentences:
        if key in s.lower():
            return s
    return ""


# ---------------------------------------------------------------- 方法节点

CLAUSE_RE = re.compile(r"[，,、；;。]")


def _object_after(rest):
    """动词后面那截 → "对象"。

    先切到分句边界，再剔数字与单位（那是条件不是对象），
    然后取最后一个"的"之后的中心词——"泡点压力与混相压力"比
    "CO₂ 与地层原油体系在不同温度下的泡点压力与混相压力"更像一个节点。
    """
    rest = CLAUSE_RE.split(rest)[0]
    rest = re.sub(r"\d+(?:\.\d+)?\s*(?:%|‰|℃|°C|MPa|kPa|mL|min|h|PV|mD|mm|cm|K|天|小时)?"
                  r"(?:\s*/\s*(?:min|h|s|d))?", "", rest)
    # 只从左端剥虚词：右端若也拿 "的是为" 去 strip，
    # "相态行为" 会被啃成 "相态行"
    rest = rest.lstrip(" ，,、：:的是为").rstrip(" ，,、：:")
    # 只在这种情况下砍到"的"后面：整串太长、砍完还剩个像样的中心词。
    # "优势通道的位置" 只有 7 个字也去砍，就成 "判断位置"——为了短把意思砍没了
    if "的" in rest and len(rest) > 12:
        tail = rest.rsplit("的", 1)[1].strip()
        if len(tail) >= 2:
            rest = tail
    # 位置短语与连词：留着头会读出"测定下的……""干燥以去除……"这种半句话
    rest = re.sub(r"^(?:下的|中的|后的|前的|内的|外的|上的)", "", rest)
    rest = re.sub(r"^[了的着至到入进为与和及用后把将以并而]", "", rest).strip()
    return rest


def _is_latin(s):
    """没有汉字就算英文句。混排材料里英文句子走英文通道，别让中文词表去套。"""
    return not any("\u4e00" <= ch <= "\u9fa5" for ch in s)


EN_CLAUSE_RE = re.compile(r"[,.;:]")


def _clip_words(txt, n):
    """按词边界截断：英文不能像中文那样一刀切在半个单词上。"""
    if len(txt) <= n:
        return txt
    cut = txt[:n]
    if " " in cut:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,.;:") + "…"


EN_PREP = {"with", "on", "in", "at", "to", "from", "for", "of", "by", "into",
           "onto", "under", "over", "as", "and", "or", "using", "via"}


def _steps_en(sent):
    """英文方法句几乎都是 "used/applied X to <verb> Y"，取实义动词 + 3 个词的对象。

    动词按词干匹配（measure / measured / measures 都算），
    否则材料写 "to measure" 而词表里只有 "measured"，一个步骤都抽不出来——
    英文方法面板整块空着，却因为"没有判据管这一步"而自检全绿。
    """
    out = []
    for clause in EN_CLAUSE_RE.split(sent):
        low = clause.lower()
        best = None
        for stem in VERBS_EN_STRONG:
            m = re.search(r"\b%s(?:d|ed|s|es|ing)?\b" % re.escape(stem), low)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), m.group(0))
        if best is None:
            continue
        j, word = best
        words = [w for w in clause[j + len(word):].split() if w]
        while words and words[0].lower() in EN_PREP:
            words.pop(0)
        keep = []
        for w in words:
            if re.fullmatch(r"[\d.,%]+", w) or w.lower() in METRIC_STOP_EN \
                    or w.lower() in EN_PREP:
                break
            keep.append(w)
            if len(keep) >= 3:
                break
        txt = ("%s %s" % (word, " ".join(keep))).strip()
        if len(txt) < 6:
            continue
        out.append({"verb": word, "text": _clip_words(txt, 34)})
    return out


# 条件重要性：同一个节点最多挂 3 个量，先挂"能说明怎么做的"那些
COND_PRIORITY = ["MPa", "kPa", "GPa", "bar", "mL/min", "mL/h", "℃", "°C", "K",
                 "mm", "mD", "%", "PV", "cm", "h", "d", "min", "rpm"]

# 阶段词：句子在说"什么时候做"，光留时长（48 h）读者不知道在说什么
PHASE_WORDS = (("实验前", "实验前"), ("实验之前", "实验前"), ("预处理", "预处理"),
               ("预先", "预处理"), ("事先", "预处理"), ("此前", "预处理"),
               ("实验后", "实验后"), ("结束后", "实验后"))

# 条件句没有动词时，用句首的实验/装置名词当节点标题
EXP_NOUNS = ("实验", "装置", "测试", "测量", "驱替", "评价", "模拟")


def _pick_verb(clause):
    """一个分句里选一个动词：返回 (位置, 动词, 是否弱动词)。

    规则不是"词表里谁排前面用谁"，而是三档投票：
      1) 句首（位置 ≤2）的实义弱动词最可信——"分析注入水……"主干是"分析"；
      2) 其次是最早出现的强动词——"采用 PVT 装置测定……"主干是"测定"；
      3) 句首的外壳动词（采用/使用/进行）兜底——"采用岩心尺度的水驱实验"。
    """
    strong = sorted((clause.find(v), v) for v in VERBS_STRONG if v in clause)
    real = sorted((clause.find(v), v) for v in VERBS_REAL if v in clause)
    shell = sorted((clause.find(v), v) for v in VERBS_SHELL if v in clause)
    if real and real[0][0] <= 2 and (not strong or strong[0][0] > real[0][0]):
        return real[0][0], real[0][1], True
    if strong:
        return strong[0][0], strong[0][1], False
    if shell and shell[0][0] <= 2:
        return shell[0][0], shell[0][1], True
    if real:
        return real[0][0], real[0][1], True
    return None


def _clause_phrase(clause):
    """分句 → "动词 + 对象"短语（≤14 字），判为条件句或抽不出对象时返回 None。"""
    pick = _pick_verb(clause)
    if pick is None:
        return None
    pos, v, is_weak = pick
    if is_weak and NUM_RE.search(clause):
        return None                      # 带数字的弱动词分句是条件
    mn = NUM_RE.search(clause, pos + len(v))
    if mn and len(clause[pos + len(v):mn.start()].strip(" ，,、的了着")) <= 3 \
            and len(clause[mn.end():].strip(" ，,、。；")) <= 2 \
            and not any(t in clause for t in ENT_TAIL):
        # "指标 数值 单位"报的是参数；但"经地层水饱和 48 h"里 48 h 是时长、
        # 地层水才是对象，分句里有专业名词就说明这是动作不是参数表
        return None
    obj = _object_after(clause[pos + len(v):])
    if len(obj) < 2 and "对" in clause[:pos]:
        seg = re.sub(r"(进行|做|开展|加以|予以)$", "",
                     clause[:pos].rsplit("对", 1)[1].strip())
        obj = _object_after(seg)
    if len(obj) < 2:
        # 对象既可能在动词后面，也可能在动词前面（"经地层水饱和 48 h"）。
        # 只往后找，"饱和"这种动宾倒装的句子就抽不出对象，整条被丢掉。
        tail = clause[pos + len(v):]
        head = clause[:pos]
        cand = [(tail.find(t), t) for t in ENT_TAIL if t in tail]
        if not cand:
            cand = [(-head.rfind(t), t) for t in ENT_TAIL if t in head]
        if cand:
            obj = min(cand)[1]
    txt = (v + (" " if obj[:1].isascii() and obj[:1].isalnum() else "") + obj).strip()
    txt = txt.strip(" ，,、")
    return txt if len(txt) >= 3 else None


def _exp_head(s):
    """条件句里没有动作，就用句首那个实验/装置名词当节点标题。

    "岩心驱替实验采用长度 68 mm 的低渗砂岩岩心……"这一整句在报条件，
    可它恰恰是整套实验最核心的一步，不能因为"没有动词"就从图上消失。
    """
    for noun in EXP_NOUNS:
        j = s.find(noun)
        if j < 0:
            continue
        left = j + len(noun)
        while left > 0 and left > j - 4 and "\u4e00" <= s[left - 1] <= "\u9fa5":
            left -= 1
        head = s[left:j + len(noun)]
        head = re.sub(r"^(采用|通过|使用|利用|进行|开展)", "", head)
        if 2 <= len(head) <= 8:
            return head
    return ""


MEANS_LEAD = ("通过", "采用", "使用", "利用", "借助", "结合", "基于", "用", "以")
MEANS_TAIL = ("装置", "仪", "系统", "方法", "分析", "模拟", "方程", "模型", "技术",
              "色谱", "光谱", "软件", "平台", "算法", "理论")
CLAUSE_LEAD = ("并", "同时", "再", "然后", "另外", "还", "以及", "和", "且")


def _means_of(s, limit=3):
    """方法句里"用什么做的"：通过 X、采用 X、结合 X 里的 X。

    只给"确定组分 / 拟合相态 / 复现驱替"还是没交代手段；材料里明明写了
    "通过组分分析""用状态方程""结合数值模拟"，这些正是"怎么做"的答案，
    抽出来挂在节点下面那行小字里（跟温压、流速同一行，都是"条件"）。
    """
    out, seen = [], set()
    for clause in CLAUSE_RE.split(s):
        t = clause.strip()
        for w in CLAUSE_LEAD:
            if t.startswith(w) and len(t) > len(w) + 1:
                t = t[len(w):]
                break
        lead = next((w for w in MEANS_LEAD if t.startswith(w)), "")
        if not lead:
            continue
        rest = re.sub(r"^(对|把|将|在|于|了|其)", "", t[len(lead):].strip())
        # 手段短语以名词性词尾收束（"组分分析""状态方程""岩心尺度数值模拟"），
        # 从最长前缀往回找第一个落在词尾表上的切口，比列举动词切口稳得多
        cand = rest[:16]
        ph = ""
        for k in range(len(cand), 1, -1):
            if cand[:k].endswith(MEANS_TAIL):
                ph = cand[:k].strip(" 的")
                break
        if not (2 <= len(ph) <= 12) or any(c in ph for c in "对把将的了为在"):
            continue
        if ph in seen:
            continue
        seen.add(ph)
        out.append(ph)
        if len(out) >= limit:
            break
    return out


def _cond_of(s, limit=3):
    """该句里能说明"怎么做的"的东西：先阶段（什么时候），再手段（用什么），最后量。

    阶段词必须留：只写"48 h"读者根本不知道这 48 小时在干什么，
    "实验前 · 48 h"才说得通——这是作者原话点出来的"完全不能理解什么意思"。
    """
    hits = []
    for m in COND_RE.finditer(s):
        u = m.group(2)
        val = ("%s %s" if u[:1].isalnum() else "%s%s") % (m.group(1).replace(" ", ""), u)
        rank = COND_PRIORITY.index(u) if u in COND_PRIORITY else len(COND_PRIORITY)
        hits.append((rank, m.start(), val))
    hits.sort()
    out, seen = [], set()
    for w, lab in PHASE_WORDS:
        if w in s and lab not in seen:
            seen.add(lab)
            out.append(lab)
            break
    for ph in _means_of(s):
        if ph in seen:
            continue
        seen.add(ph)
        out.append(ph)
    for _r, _p, val in hits:
        if val in seen:
            continue
        seen.add(val)
        out.append(val)
        if len(out) >= limit + 1:
            break
    return " · ".join(out[:limit + 1])


def steps_from(bucket, limit=4):
    """方法节点：**一句一个节点**，节点里放"做什么（1–2 行）+ 在什么条件下做"。

    首版只给"动词+对象"，图上就是"测定泡点压力与混相压力"四个干巴巴的短语，
    读者看不出用了什么装置、什么温压、多长的岩心——这正是"没说具体怎么做"。
    现在每个节点带一行条件（来自同一句的数字+单位），条件句则用句首的实验名词当标题，
    保证"岩心驱替实验"这种只有条件、没有动词的核心步骤不会从图上消失。
    """
    out = []
    for s in bucket:
        if _is_latin(s):
            phrases = [it["text"] for it in _steps_en(s)]
        else:
            phrases = []
            for clause in CLAUSE_RE.split(s):
                ph = _clause_phrase(clause)
                if ph and ph not in phrases:
                    phrases.append(ph)
                if len(phrases) >= 3:
                    break
        if not phrases:
            head = _exp_head(s)
            phrases = [head] if head else []
        lines = phrases[:1]
        if len(phrases) >= 3:
            # 一句里塞了三四个动作（"确定组成、状态方程拟合、模拟复现"），
            # 挤成一行会超框，第二行放后两个，用间隔点分开——两行并列动作，
            # 不加间隔点会被读成"标题 + 副标题"，语义就变了
            lines.append(" · ".join(phrases[1:3]))
        elif len(phrases) == 2:
            # 两个动作能排成一行就排一行（"饱和地层水 · 还原束缚水条件"）；
            # 排不下还硬排，末尾会被截成"… · 分析…"，看着像话说一半
            joined = " · ".join(phrases)
            if len(joined) <= (48 if _is_latin(joined) else 17):
                lines = [joined]
            else:
                lines = [phrases[0], phrases[1]]
        cond = _cond_of(s)
        if not lines or not lines[0]:
            continue
        out.append({"n": len(out) + 1,
                    "lines": [core.clip(x, 56 if _is_latin(x) else 20) for x in lines],
                    "cond": cond, "text": " / ".join(lines), "src": s})
        if len(out) >= limit:
            break
    # 预处理步骤（"实验前经地层水饱和 48 h"）按实验先后要排在最前：
    # 留在最后，方法路线读起来像倒着走的（作者："我都弄明白啥意思"）
    out.sort(key=lambda nd: 0 if (nd.get("cond") or "").startswith(("实验前", "预处理"))
             else 1)
    for i, nd in enumerate(out):
        nd["n"] = i + 1
    return out


def _node_en(s):
    """英文方法句 → (标题行, 条件)。"""
    items = _steps_en(s)
    lines = [it["text"] for it in items[:2]]
    return lines, _cond_of(s)


def conditions_from(bucket, limit=6):
    """实验条件：方法句里的物理量，压成一行小字放在方法面板底部。

    这些数在材料里是"条件"而不是"结果"，硬画成数值条就是拿长度编码
    一个没被比较过的量；但直接丢掉又浪费——放在面板底部最合适。
    """
    out, seen = [], set()
    for s in bucket:
        for m in COND_RE.finditer(s):
            u = m.group(2)
            v = ("%s %s" if u[:1].isalnum() else "%s%s") % (m.group(1).replace(" ", ""), u)
            if v in seen:
                continue
            seen.add(v)
            out.append(v)
            if len(out) >= limit:
                return out
    return out


# ---------------------------------------------------------------- 数值

def _pair_of(s, ms):
    """在句子里找"由 A 至 B"的成对数值：中间只允许连接词，且单位要一致。"""
    for i in range(len(ms) - 1):
        a, b = ms[i], ms[i + 1]
        gap = s[a.end():b.start()]
        if len(gap) > 14:
            continue
        if a.group(2) != b.group(2):
            continue
        if any(w in gap for w in PAIR_WORDS):
            return a, b
    return None


def _name_near(s, pos):
    """数值前面最靠后的最长指标名。

    只比"最靠后"是不够的：head 里同时有 "混相压力" 和它肚子里的 "压力"，
    两者右端重合，比 j 会选中短的 "压力"，指标名就降级成了泛称。
    所以先比右端（离数值最近），右端相同再比长度。
    """
    head = s[max(0, pos - 28):pos]
    best, best_end, best_len = "", -1, 0
    # 英文：多词说法比中文长（"miscibility pressure"20 字符），窗口得放宽，
    # 否则窗口一截断就只剩 "pressure"，指标名降级成泛称
    low = s[max(0, pos - 52):pos].lower()
    for w in METRIC_LEX_EN:
        j = low.rfind(w)
        if j < 0:
            continue
        e = j + len(w)
        if e > best_end or (e == best_end and len(w) > best_len):
            best, best_end, best_len = w, e, len(w)
    if best:
        return best
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]+", head)
             if w.lower() not in METRIC_STOP_EN]
    if len(head.strip()) and len(words) >= 1 and _is_latin(head.strip()[-1:] or "a"):
        return " ".join(words[-2:])
    for w in METRIC_LEX:
        j = head.rfind(w)
        if j < 0:
            continue
        e = j + len(w)
        if e > best_end or (e == best_end and len(w) > best_len):
            best, best_end, best_len = w, e, len(w)
    if not best:
        # 词表里没有这个量（"兰氏体积""疏水角"这类专用指标）：
        # 退回"由/从 前面的那个名词短语"，总比在图上写个"数值"强
        m2 = re.search(r"([\u4e00-\u9fa5][\u4e00-\u9fa5A-Za-z]{1,9})(?:由|从|自)\s*$", head)
        if m2:
            cand = m2.group(1)
            cut = max([cand.rfind(c) for c in NAME_STOP if c in cand] or [-1])
            cand = cand[cut + 1:]
            if 2 <= len(cand) <= 10:
                return cand
        return "数值"
    # 词表里是"体积"，材料写的是"兰氏体积"：把紧贴在前面、成分干净的两三个字
    # 并进来。遇到"的/在/由"这类虚词就停——"注 CO₂ 后体系的混相压力"不能整串搬。
    i = head.rfind(best)
    j = i
    while j > 0 and (i - j) < 3:
        ch = head[j - 1]
        if not ("\u4e00" <= ch <= "\u9fa5") or ch in NAME_STOP:
            break
        j -= 1
    return head[j:i] + best


def _score_match(s, m):
    """单值兜底时的取舍：带 % 的更像结果，紧挨"量程/范围"的是条件。"""
    sc = 0.0
    if m.group(2) in ("%", "‰", "倍"):
        sc += 2.0
    elif m.group(2):
        sc += 0.5
    before = s[max(0, m.start() - 8):m.start()]
    after = s[m.end():m.end() + 6]
    if any(w in before for w in COND_WORDS) or any(w in after for w in ("量程", "范围")):
        sc -= 3.0
    return sc


def metrics_from(bucket, sentences, limit=4):
    """数值：优先取"由 A 至 B"的变化对，取不到才取单值。

    两个口径必须同时带着走，否则图上不是错数就是自相矛盾的数：
      · delta_pct —— 材料原述的变化幅度（"降幅 18.3%""提高 12.4%"），图上写这个；
      · rel_pct   —— 自己按 |Δ|/原值 算的相对变化率，**条长只按它画**。
    材料自己常常混用两种口径（18.3% 是相对变化，12.4% 是百分点差），
    若拿 delta_pct 当条长，两根条的长度就不可比，图上看着像同一把尺子其实不是。
    条的右端写材料原述值，条下写原值 → 两个口径都摊在明面上，谁也糊弄不了谁。
    """
    src = bucket if bucket else sentences
    out, seen = [], set()
    for s in src:
        ms = list(NUM_RE.finditer(s))
        if not ms:
            continue
        pair = _pair_of(s, ms)
        if pair:
            a, b = pair
            x, y, unit = float(a.group(1)), float(b.group(1)), b.group(2)
            name = _name_near(s, a.start())
            if name in seen or name in COND_METRIC_NAMES:
                continue
            tail = s[b.end():b.end() + 16]
            pm = re.search(r"(-?\d+(?:\.\d+)?)\s*(%|‰)", tail)
            rel = round((y - x) / x * 100.0, 1) if x else None
            if pm:
                # 材料自己写了百分比就以材料为准，绝不重算：
                # "采收率由 34.5% 提高至 46.9%，提高 12.4%" 里的 12.4 是百分点差，
                # 重算成 35.9% 的"相对增幅"虽然数学没错，却和原文对不上。
                delta, how = float(pm.group(1)), "stated"
            else:
                delta, how = rel, "computed"
            seen.add(name)
            out.append({"name": name, "unit": unit, "from": x, "to": y,
                        "delta_pct": delta, "delta_how": how,
                        "rel_pct": rel if rel is not None else 0.0,
                        "value": abs(rel) if rel is not None else abs(y),
                        "raw": "%s→%s%s" % (a.group(1), b.group(1), unit),
                        "src": s})
        else:
            best, best_sc = None, -99.0
            for m in ms:
                sc = _score_match(s, m)
                if sc > best_sc:
                    best, best_sc = m, sc
            if best is None or best_sc <= 0:
                continue
            name = _name_near(s, best.start())
            if name.lower() not in METRIC_LEX_EN and name not in METRIC_LEX:
                # "The model reproduced the flooding result within 1.4%"：
                # 名字取的是 "flooding result"，读者看不懂这是个什么量
                if any(w in s.lower() for w in ("within", "error", "deviation",
                                                "accuracy", "相差", "误差")):
                    name = "error" if _is_latin(s) else "误差"
            key = (name, best.group(1))
            if name in seen or key in seen:
                continue
            seen.add(name)
            seen.add(key)
            out.append({"name": name, "unit": best.group(2),
                        "from": None, "to": float(best.group(1)),
                        "delta_pct": None, "delta_how": "none", "rel_pct": None,
                        "value": abs(float(best.group(1))),
                        "raw": "%s%s" % (best.group(1), best.group(2)), "src": s})
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- 研究问题

# "具体研究什么"通常是引言最后那句"卡点句"：某件事尚不明确 / 尚不清楚 / 受限于什么。
# 第一句往往是领域背景（"低渗油藏注气开发中……直接决定驱替效率"），把它当问题句放上去，
# 读者看完还是不知道这篇到底解决什么。
GAP_WORDS = ("尚不明确", "尚不清楚", "尚无", "尚未", "仍不明确", "不清楚", "不明确",
             "缺乏", "缺少", "亟需", "限制了", "受限于", "难以准确", "相差较大",
             "存在争议", "有待", "unknown", "unclear", "remains", "lack",
             "limited", "poorly understood")


def problem_of(bucket):
    """从问题桶里挑"最具体"的那句：卡点词最多的胜出，同分取靠后的。"""
    if not bucket:
        return {"text": "", "bg": [], "src": ""}
    bucket = [re.sub(r"^(但|但是|然而|而|不过|可是|同时|此外|另外)[，,、]?", "", x)
              for x in bucket]
    best, best_sc = bucket[0], -1
    for s in bucket:
        sc = sum(1 for w in GAP_WORDS if w in s or w.lower() in s.lower())
        if sc >= best_sc:
            best, best_sc = s, sc
    # 背景句：不含卡点词、也不是选中那句的一截，按原顺序最多取两句。
    # 只放卡点句（"……尚不明确，这限制了……"）时读者不知道这事为什么关键；
    # 只放背景句（"能否达到混相直接决定驱替效率"）又变成没说问题——两段一上一下。
    bg = []
    for s in bucket:
        if s == best or best in s or s in best:
            continue
        if any(w in s or w.lower() in s.lower() for w in GAP_WORDS):
            continue
        if len(s) < 14:
            continue
        if len(bg) >= 2:
            break
        bg.append(core.clip_sentence(s, 76))
    return {"text": core.clip_sentence(best, 96),
            "bg": bg, "src": best}


# ---------------------------------------------------------------- 结论与标题

def conclusion_of(bucket, result_bucket, sentences):
    if bucket:
        return {"text": core.clip_sentence(bucket[0], 90), "src": bucket[0], "kind": "stated"}
    if result_bucket:
        # 材料没有明确结论句：把最强的一句结果原样搬上去，并标清"这是结果不是结论"
        return {"text": core.clip_sentence(result_bucket[0], 90),
                "src": result_bucket[0], "kind": "derived_from_result"}
    return {"text": "", "src": "", "kind": "missing"}


LEAD_STRIP = re.compile(r"^(因此|综上|由此可见|所以|故|据此|thus|therefore|in conclusion)"
                         r"[，,、：:\s]*", re.I)


def takeaway(conclusion, metrics):
    """标题下面那一句话：优先用结论，其次用"最大的那个数"。

    直接 clip_sentence(结论, 46) 会把"因此，超临界 CO₂ 通过……"截成"因此"两个
    字——按句界截断的规则遇上"一句到底的长结论"就只能退到第一个逗号前。
    这里先剥掉开头的连接词，再按逗号累加到字数上限，保证拿走的是主体的第一个分句。
    """
    if conclusion.get("text"):
        t = LEAD_STRIP.sub("", conclusion["text"]).strip()
        out = ""
        for part in re.split(r"[，,;；]" if not _is_latin(t) else r"[,;]", t):
            if not part:
                continue
            if out and len(out) + len(part) + 1 > 44:
                break
            out = (out + "，" + part) if out else part
            if len(out) >= 30:
                break
        return out or core.clip(t, 44)
    if metrics:
        m = max(metrics, key=lambda x: abs(x["value"]))
        return core.clip("%s %s%s" % (m["name"], m["raw"], m["unit"]), 46)
    return ""


# ---------------------------------------------------------------- 切句与定节

SECTION_KEYS = [
    ("problem", ("背景", "引言", "前言", "问题", "现状", "摘要", "abstract",
                 "introduction", "background")),
    ("method", ("方法", "实验", "材料", "装置", "手段", "流程", "method",
                "experiment", "material")),
    ("result", ("结果", "发现", "result", "finding")),
    ("conclusion", ("结论", "总结", "小结", "意义", "conclusion", "summary")),
]


def _section_of(line):
    """标题行 → 这是哪一类章节。真论文里这是最可靠的信号。"""
    t = line.lstrip("#").strip().lower()
    for key, words in SECTION_KEYS:
        if any(w in t for w in words):
            return key
    return None


END_MARK = ("。", "！", "？", "；", ";", ".", "!", "?")
HEAD_PUNCT = "。！？；：，,;!?:"


def _is_heading(ln):
    """只有真标题才算标题。

    首版把 `_section_of(ln)` 直接挂在正文上判标题，于是
    "采用高温高压 PVT 装置测定……"（命中"装置"）、
    "岩心驱替实验采用……"（命中"实验"）整段被判成 HEAD，
    正文被拦腰截断，方法桶里塞满半句，结果句反而漏到了别处。
    标题的特征很明确：要么带 #，要么短、且不带句读。
    """
    t = ln.strip()
    if t.startswith("#"):
        return True
    if not t or len(t) > 26:
        return False
    if any(c in t for c in HEAD_PUNCT):
        return False
    return _section_of(t) is not None


def _paragraphs(text):
    """把硬换行拼回段落，再把标题行单独留下。

    材料里的正文常按 40–60 字硬换行，逐行切句会把一句实验记录拦腰截断：
    "岩心驱替实验采用……低渗砂岩岩心，" / "孔隙度 12.4%，渗透率 0.86 mD……"
    第二行于是成了没有主语、没有谓语的碎片，还被分到别的桶里。
    规则：上一行没以句末标点结尾就接着拼；遇到标题、表格、代码块先 flush。
    """
    out, buf = [], ""
    for line in (text or "").splitlines():
        ln = line.strip()
        if not ln or ln.startswith("```") or ln.startswith("|"):
            if buf:
                out.append(("TEXT", buf))
                buf = ""
            continue
        if _is_heading(ln):
            if buf:
                out.append(("TEXT", buf))
                buf = ""
            out.append(("HEAD", ln))
            continue
        if buf:
            # 中文拼行直接接上；英文两行之间原本有个空格，不补就会拼出
            # "lowerinjection" 这种连体词，图上看着像错字
            buf = (buf + (" " if (buf[-1].isascii() and buf[-1].isalnum()
                                  and ln[0].isascii() and ln[0].isalnum()) else "")
                   + ln)
        else:
            buf = ln
        if buf.endswith(END_MARK):
            out.append(("TEXT", buf))
            buf = ""
    if buf:
        out.append(("TEXT", buf))
    return out


def _sentences(text):
    """句子池：(句子, 所属节)。节的判定来自标题行，而不是句子里的线索词。"""
    out, section = [], None
    for kind, body in _paragraphs(text):
        if kind == "HEAD":
            # 认不出的标题也要把节清空，否则"## 4 讨论"会被算进上一节"方法"
            section = _section_of(body)
            continue
        for sent in core.sentence_split(body):
            sent = core.norm_ws(sent)
            if len(sent) >= 8:
                out.append((sent, section))
    return out[:400]


# ---------------------------------------------------------------- 组装

def _latin_doc(text):
    """材料主体是西文吗？图上的栏头、图例、空态提示要跟着材料语言走，
    否则英文论文配一圈中文栏头，专业度立刻掉一档。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fa5")
    lat = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return lat > 200 and cjk * 6 < lat


def build(input_dir, docs, blocks, case, task_text):
    unc = []
    text = "\n".join(d.get("text") or "" for d in docs)
    sents = _sentences(text)

    buckets = classify(sents)
    plain = [t for t, _ in sents]
    ents = entities_from([t for t, sec in sents if sec in (None, "problem", "method")] or plain)
    steps = steps_from(buckets["method"])
    conds = conditions_from(buckets["method"])
    mets = metrics_from(buckets["result"], plain[:200])
    concl = conclusion_of(buckets["conclusion"], buckets["result"], plain)

    for k in ORDER:
        if not buckets[k]:
            unc.append("材料里没有识别到「%s」类句子，图上该面板按空态处理（不编内容）"
                       % _CN[k])
    if buckets["method"] and not steps:
        unc.append("方法句识别到 %d 句，但没从中抽出「动词+对象」形式的步骤，"
                   "方法面板按空态处理（不拿条件句充数）" % len(buckets["method"]))
    if not mets:
        unc.append("材料里没有识别到「数值+单位」，结果面板退化为定性描述，不做视觉通道编码")
    if concl["kind"] == "derived_from_result":
        unc.append("材料没有明确的结论句，结论面板搬用了最强的一句结果句，并在图上标注")
    if not ents:
        unc.append("没有识别到明确的科学实体，研究对象面板只列要点")

    title = (case.get("title") or "").strip() or core.guess_title(docs, task_text)
    model = {
        "lang": "en" if _latin_doc(text) else "zh",
        "case_id": case.get("case_id") or "",
        "figure_id": case.get("figure_id") or "Graphical Abstract",
        "title": title,
        "takeaway": takeaway(concl, mets),
        "problem": problem_of(buckets["problem"]),
        "elements": [{"key": k, "cn": _CN[k], "sentences": buckets[k][:5],
                      "count": len(buckets[k])} for k in ORDER],
        "entities": ents,
        "steps": steps,
        "conditions": conds,
        "metrics": mets,
        "conclusion": concl,
        "sources": sorted({s for e in ents for s in [e["src"]]} |
                          {s["src"] for s in steps} |
                          {m["src"] for m in mets} |
                          ({concl["src"]} if concl["src"] else set())),
    }
    return model, unc


_CN = {"problem": "研究问题", "method": "方法路线",
       "result": "核心结果", "conclusion": "结论与意义"}
