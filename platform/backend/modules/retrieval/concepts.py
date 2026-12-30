"""Literal concept spans for the editable draft. No inferred synonyms or approvals."""
import re

# Complete measures, chemical names and mechanisms take precedence over their parts.
TERMS = {
    "材料": ("陶瓷", "氧化铝", "氧化锆", "碳化钛", "碳化硅", "氮化硅", "赛隆"),
    "部件": ("刀片", "刀具", "工件"),
    "工序": ("切削加工", "切削", "车削", "铣削", "切槽", "磨削", "钻削", "镗削", "刨削", "拉削"),
    "加工特征": ("外圆", "端面", "仿形", "槽"),
    "材料结构": ("晶须", "增强", "混合"),
    "表面处理": ("涂层",),
    "换刃方式": ("可转位",),
    "工件状态": ("硬化",),
    "工件材料": ("灰铸铁", "镍基高温合金", "金属"),
    "制备工艺": ("烧结", "热压"),
    "工况": ("高速", "切削速度", "进给量", "切削深度"),
    "性能指标": ("耐磨性", "刀具寿命", "使用寿命", "后刀面磨损", "断裂韧性", "硬度"),
    "机制": ("铁死亡", "自噬"),
    "疾病": ("癌症", "食管鳞癌", "食管鳞状细胞癌", "肺癌"),
    "分子": ("PSMB5", "LSD1", "PRMT5", "KDM1A", "TP53"),
    "人群": ("患者",),
    "模型": ("肿瘤模型", "细胞模型"),
    "干预": ("放疗", "照射"),
    "结局": ("放疗抵抗", "放疗敏感性", "细胞存活率"),
}
TERMS["材料"] += ("ceramic", "alumina", "zirconia", "silicon nitride", "silicon carbide", "titanium carbide")
TERMS["部件"] += ("insert", "inserts")
TERMS["工序"] += ("cutting", "turning", "milling", "grooving", "machining")
TERMS["性能指标"] += ("tool life", "wear resistance", "flank wear")
TERMS["制备工艺"] += ("sintering",)
TERMS["机制"] += ("ferroptosis",)
TERMS["结局"] += ("radioresistance", "radiosensitivity")
TERMS["干预"] += ("radiotherapy",)
ROLES = {word: role for role, terms in TERMS.items() for word in terms}
JOINERS = re.compile(
    r"如何影响|有什么关系|之间|是否|如何|导致|介导|通过|抑制|促进|调控|影响|"
    r"的研究|的作用|研究|与|和|及|、|[？?，,。；;：:（）()\s]+|的"
)


def split_concepts(value, keywords):
    """Return non-overlapping spans. Unrecognized phrases remain reviewable as a unit."""
    words = set(ROLES)
    words.update(k for k in keywords if k and not JOINERS.search(k)
                 and not any(word.casefold() in k.casefold() for word in ROLES))
    patterns = [re.escape(w) if not w.isascii() else r"(?<![A-Za-z0-9])" + re.escape(w) + r"(?![A-Za-z0-9])"
                for w in sorted(words, key=lambda w: (-len(w), w))]
    pattern = re.compile("|".join(patterns), re.I)
    parts = []
    start = 0
    while start < len(value):
        separator = JOINERS.match(value, start)
        if separator:
            start = separator.end()
            continue
        match = pattern.match(value, start)
        end = match.end() if match else start + 1
        if not match:
            while end < len(value) and not JOINERS.match(value, end) and not pattern.match(value, end):
                end += 1
        word = value[start:end]
        if word in ("-", "–", "—", "/", "基", "类", "型", "工艺", "过程", "方法"):
            start = end
            continue
        if word and word not in ("什么", "关系", "作用", "问题", "吗", "是", "有", "对", "在"):
            role = ROLES.get(word, ROLES.get(word.lower(), "待核对"))
            if word == "硬" and value.startswith("车削", end):
                role = "工件状态"
            parts.append({"term": word, "role": role, "start": start, "end": end})
        start = end
    return parts


def draft_concepts(scope):
    keywords = scope["core_keywords"]
    result = {field: split_concepts(scope.get(field, ""), keywords)
              for field in ("core_object", "main_question")}
    for parts in result.values():
        for part in parts:
            if part["term"] in ("放疗抵抗", "放疗敏感性"):
                part["context"] = {"term": "放疗", "role": "干预"}
    return result
