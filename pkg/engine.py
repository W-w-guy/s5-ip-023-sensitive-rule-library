# -*- coding: utf-8 -*-
"""规则中心：所有可被改坏的判定常量与纯逻辑都在这里。

为什么集中在一处：变异测试只改 pkg/engine.py，规则分散到别的文件后，
变异锚点常常「没命中」，于是看起来变异无效、实际那条防线从没被验证过。

契约（工单原文）：
    detect_sensitive_rules(segments, project_config) -> flags[]
    每条命中输出 segment_id / span_start / span_end / flag_type / reason /
    confidence（规则命中为 1.0）/ detector=rule
"""
from __future__ import annotations

import re

# ============================ 可变异开关 ============================
# 规则命中时给多少置信度（工单：规则命中为 1.0）
RULE_CONFIDENCE = 1.0
DETECTOR_NAME = "rule"

# 三类标记名（下游按这三个值分流，不能改名）
FLAG_PERSONAL = "third_party_personal"
FLAG_BUSINESS = "unpublished_business"
FLAG_BRAND = "unlicensed_brand"

# 手机号：1 开头 3~9，共 11 位；前后不得紧邻数字（防订单号/时间戳误判）
MOBILE_PATTERN = r"(?<!\d)1[3-9]\d{9}(?!\d)"
# 邮箱
EMAIL_PATTERN = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
# 身份证号：18 位，含出生日期与校验位形态
IDCARD_PATTERN = (r"(?<![\dA-Za-z])[1-9]\d{5}(?:19|20)\d{2}"
                  r"(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?![\dA-Za-z])")

# 只在这些形态上做「格式命中」，顺序即优先级
FORMAT_RULES = (
    (FLAG_PERSONAL, "idcard", IDCARD_PATTERN),
    (FLAG_PERSONAL, "mobile", MOBILE_PATTERN),
    (FLAG_PERSONAL, "email", EMAIL_PATTERN),
)

# 未公开商业数据：指标词与数字必须在**同一句**共现才命中
BUSINESS_METRIC_WORDS = (
    "营收", "营业收入", "利润", "净利润", "毛利", "毛利率", "融资额", "融资",
    "估值", "客单价", "复购率", "市占率", "客户名单", "签约额", "回款额",
)
# 数字形态：阿拉伯数字（含千分位/小数/百分号）与中文数字
NUMBER_PATTERN = (r"(?:\d[\d,，]*(?:\.\d+)?\s*(?:%|％|万|亿|元|万元|亿元)?"
                  r"|[一二三四五六七八九十百千万亿两]+(?:点[一二三四五六七八九]+)?"
                  r"(?:%|％|万|亿|元|万元|亿元)?)")

# 句子切分：中文句末标点。共现判定以「句」为单位，不是以「段」为单位
SENTENCE_SPLIT = r"[。！？；!?;\n]"

# 第三人私事提示词：命中即算他人信息（不要求出现具体人名）
PRIVATE_TOPIC_HINTS = (
    "他家孩子", "她家孩子", "他孩子", "她孩子",
    "他离婚", "她离婚", "离婚了", "正在打离婚",
    "他老婆", "他老公", "她老公", "她老婆",
    "他住院", "她住院", "生病住院", "得的病",
    "他家老人", "她家老人",
)

# 人名判定的最小长度与最大长度（中文人名一般 2~4 字）
NAME_MIN_LEN = 2
NAME_MAX_LEN = 4


def split_sentences(text):
    """按句末标点切句，返回 [(起点下标, 句子文本)]，下标对**原文**。"""
    out = []
    start = 0
    for m in re.finditer(SENTENCE_SPLIT, text):
        seg = text[start:m.start()]
        if seg:
            out.append((start, seg))
        start = m.end()
    tail = text[start:]
    if tail:
        out.append((start, tail))
    return out


def iter_format_hits(text):
    """按格式规则找命中，返回 [(flag_type, kind, start, end)]。

    ★ 关于顺序：实测把 idcard 与 mobile 的顺序对调**不会**改变输出——
      18 位连续数字里不存在「前后都不紧邻数字」的 11 位片段，两条规则本来
      就不冲突。原先这里写过「顺序敏感」是错的，已在变异测试中证伪。
      真正要守的是「整段 18 位数字算一个 span」，由测试断言 kinds 等于整段。
    """
    hits = []
    for flag_type, kind, pat in FORMAT_RULES:
        for m in re.finditer(pat, text):
            hits.append((flag_type, kind, m.start(), m.end()))
    hits.sort(key=lambda x: (x[2], -(x[3] - x[2])))
    return hits


def overlaps(a_start, a_end, b_start, b_end):
    """半开区间是否重叠。"""
    return a_start < b_end and b_start < a_end


def sentence_has_metric_and_number(sentence, metric_words):
    """同一句里既有指标词又有数字 -> 返回命中的指标词；否则 None。

    ★ 以「句」为界，不是以段为界：工单原文就是「指标词与数字在同一句共现」。
      用段做范围会把相邻两句拼起来，误报率极高。
    """
    hit_word = None
    for w in metric_words:
        if w in sentence:
            hit_word = w
            break
    if hit_word is None:
        return None
    if not re.search(NUMBER_PATTERN, sentence):
        return None
    return hit_word


def find_brands(text, brand_library, authorized_brands):
    """未授权品牌：出现在品牌词库、但不在项目白名单里。返回 [(品牌, start, end)]。

    白名单优先：同一段文本里既是库存品牌又在白名单，判为已授权、不标红。
    """
    out = []
    for brand in brand_library:
        if brand in authorized_brands:
            continue
        start = 0
        while True:
            i = text.find(brand, start)
            if i < 0:
                break
            out.append((brand, i, i + len(brand)))
            start = i + 1
    out.sort(key=lambda x: x[1])
    return out


def find_names(text, name_library, authorized_people):
    """本地 NER 的替代：按人名词典匹配，排除主持人与已授权嘉宾。

    为什么不用通用 NER：交付件要求零依赖可复跑，通用 NER 需要模型文件。
    词典法在本单范围内是可复核的——词表本身就是交付物之一，买家能直接数。
    """
    out = []
    for name in name_library:
        if name in authorized_people:
            continue
        if not (NAME_MIN_LEN <= len(name) <= NAME_MAX_LEN):
            continue
        start = 0
        while True:
            i = text.find(name, start)
            if i < 0:
                break
            out.append((name, i, i + len(name)))
            start = i + 1
    out.sort(key=lambda x: x[1])
    return out


def make_flag(segment_id, start, end, flag_type, reason, detector=None,
              confidence=None):
    """统一构造一条命中。字段名按工单原文，不要改名。"""
    return {
        "segment_id": segment_id,
        "span_start": int(start),
        "span_end": int(end),
        "flag_type": flag_type,
        "reason": reason,
        "confidence": RULE_CONFIDENCE if confidence is None else confidence,
        "detector": DETECTOR_NAME if detector is None else detector,
    }


def dedupe_flags(flags):
    """同一区间被多条规则命中时只留一条（保留先出现的），避免同一处标两次。

    不同 flag_type 的重叠保留：例如一句话里既有手机号又有未授权品牌，
    这是两个不同的问题，都该报。
    """
    seen = set()
    out = []
    for f in flags:
        key = (f["segment_id"], f["span_start"], f["span_end"], f["flag_type"])
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    out.sort(key=lambda f: (f["segment_id"], f["span_start"], f["flag_type"]))
    return out
