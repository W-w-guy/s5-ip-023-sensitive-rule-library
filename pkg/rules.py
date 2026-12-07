# -*- coding: utf-8 -*-
"""detect_sensitive_rules(segments, project_config) -> flags[]

三类规则：
  1) third_party_personal 他人信息：手机号/邮箱/身份证号格式命中；第三人私事
     提示词；主持人与已授权嘉宾以外的人名（本地 NER，按词表匹配）。
  2) unpublished_business 未公开商业数据：指标词与数字在同一句共现。
  3) unlicensed_brand 未授权品牌：在品牌词库中但不在项目已授权白名单里。

规则只负责标红，删不删由员工决定——所以本模块**不做任何改写**，只返回 span。

segments 形态（工单原文的 ip_segments 结构，只用到两个字段）：
    [{"segment_id": "S001", "text": "..."}, ...]
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import engine as E
from lexicon import Lexicon


def _segments_of(segments):
    """归一化入参：接受 [{"segment_id","text"}] 或 [(sid, text)]。"""
    out = []
    for i, s in enumerate(segments or []):
        if isinstance(s, dict):
            sid = s.get("segment_id", "S%03d" % (i + 1))
            text = s.get("text") or ""
        else:
            sid, text = s[0], s[1]
        out.append((sid, text or ""))
    return out


def detect_sensitive_rules(segments, project_config=None, lexicon=None):
    """主入口。纯函数：同样输入 + 同样词表 -> 同样输出。

    project_config 可覆盖词表项（项目维度的白名单优先于全局词表）：
        {"authorized_brands": [...], "authorized_people": [...]}
    这样同一份词表可以服务多个项目，不必为每个项目复制一份。
    """
    cfg = project_config or {}
    lex = lexicon or Lexicon()
    if hasattr(lex, "refresh"):
        lex.refresh()                       # 热加载：文件变了先重解析
        data = lex.data
    else:
        data = lex

    # ★ 一律用 `is None` 判断，不能用 `cfg.get(x) or 默认` ——
    #   空列表是 falsy，`or` 会把它当成「没给」而回落到全局词表，
    #   于是「传 [] 关掉一路规则」物理上做不到。
    #   这个缺陷是 2026-12-07 写召回率报告的逐类消融时抓到的：
    #   四档消融全部 60/60 不变，看着像「规则不影响召回」，
    #   实际是 cfg 里的空列表被 or 吞掉了，消融根本没生效。
    def _pick(key, fallback):
        v = cfg.get(key)
        return list(fallback) if v is None else list(v)

    brand_library = _pick("brand_library", data.get("brand_library") or [])
    authorized_brands = _pick("authorized_brands", data.get("authorized_brands") or [])
    name_library = _pick("third_party_names", data.get("third_party_names") or [])
    authorized_people = _pick("authorized_people", data.get("authorized_people") or [])
    metric_words = _pick("business_metric_words",
                         data.get("business_metric_words") or E.BUSINESS_METRIC_WORDS)
    hints = _pick("private_topic_hints",
                  data.get("private_topic_hints") or E.PRIVATE_TOPIC_HINTS)

    flags = []
    for sid, text in _segments_of(segments):
        flags.extend(_scan_one(sid, text, brand_library, authorized_brands,
                               name_library, authorized_people, metric_words, hints))
    return E.dedupe_flags(flags)


def _scan_one(sid, text, brand_library, authorized_brands, name_library,
              authorized_people, metric_words, hints):
    flags = []

    # ---- 1. 格式命中（手机号/邮箱/身份证号）----
    for flag_type, kind, start, end in E.iter_format_hits(text):
        flags.append(E.make_flag(
            sid, start, end, flag_type,
            "命中%s格式：%s" % ({"mobile": "手机号", "email": "邮箱",
                                "idcard": "身份证号"}.get(kind, kind),
                               text[start:end])))

    # ---- 2. 第三人私事提示词 ----
    for hint in hints:
        start = 0
        while True:
            i = text.find(hint, start)
            if i < 0:
                break
            flags.append(E.make_flag(
                sid, i, i + len(hint), E.FLAG_PERSONAL,
                "涉及第三人私事的提示词：%s" % hint))
            start = i + 1

    # ---- 3. 未授权人名 ----
    for name, start, end in E.find_names(text, name_library, authorized_people):
        flags.append(E.make_flag(
            sid, start, end, E.FLAG_PERSONAL,
            "主持人与已授权嘉宾以外的人名：%s" % name))

    # ---- 4. 未公开商业数据（指标词与数字同句共现）----
    for sent_start, sent in E.split_sentences(text):
        word = E.sentence_has_metric_and_number(sent, metric_words)
        if not word:
            continue
        # span 覆盖整句：判定依据是「同一句里指标词与数字共现」，
        # 只标指标词或只标数字都会让复核人看不出因果。
        flags.append(E.make_flag(
            sid, sent_start, sent_start + len(sent), E.FLAG_BUSINESS,
            "未公开商业数据：指标词「%s」与本句数字共现" % word))

    # ---- 5. 未授权品牌 ----
    for brand, start, end in E.find_brands(text, brand_library, authorized_brands):
        flags.append(E.make_flag(
            sid, start, end, E.FLAG_BRAND,
            "品牌词库中但不在项目已授权白名单：%s" % brand))

    return flags
