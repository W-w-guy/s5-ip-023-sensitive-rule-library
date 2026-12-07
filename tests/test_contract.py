# -*- coding: utf-8 -*-
"""契约测试：三类定义的边界、span 语义、优先级、纯函数性。

这些不是四条 AC 的原文要求，但都是工单【本单范围】写明的行为：
  · 手机号/邮箱/身份证号格式命中
  · 涉及第三方私事的提示词表
  · 主持人与已授权嘉宾以外的人名（本地 NER）
  · 指标词与数字在**同一句**共现才命中
  · 品牌在词库中但不在项目已授权白名单
  · 规则只负责标红，删除与否由员工决定（本模块不做任何改写）
"""
from __future__ import annotations

import copy


def test_metric_word_and_number_must_be_in_same_sentence(det):
    """★ 同句共现的边界：指标词在第一句、数字在第二句 -> 不得命中。

    这是「同一句」这条限定词的唯一判据。若用「同一段」做范围，这里会误报，
    而本夹具（一段两句）正好能分开两种实现。
    """
    segs = [{"segment_id": "C01", "text": "去年营收表现不错。今年我们招了 30 个人。"}]
    assert [f for f in det(segs) if f["flag_type"] == "unpublished_business"] == []


def test_metric_word_alone_without_number_not_flagged(det):
    """只有指标词没有数字 -> 不命中（否则「营收」这个词本身就被禁用了）。"""
    segs = [{"segment_id": "C02", "text": "客户名单已经整理好了，回头给你。"}]
    assert det(segs) == []


def test_metric_and_number_in_same_sentence_flagged(det):
    """同一句里既有指标词又有数字 -> 命中，span 覆盖整句。"""
    text = "去年营收是 3800 万元。"
    segs = [{"segment_id": "C03", "text": text}]
    out = det(segs)
    biz = [f for f in out if f["flag_type"] == "unpublished_business"]
    assert len(biz) == 1
    assert biz[0]["span_start"] == 0
    assert biz[0]["span_end"] == len(text.rstrip("。")), biz[0]


def test_idcard_not_split_into_mobile_like_fragments(det):
    """★ 18 位身份证号里不得切出 11 位手机号片段（span 必须是整段）。

    注意这里断言的是「结果」而不是「规则顺序」：实测两条规则本来就不冲突
    ——18 位连续数字里不存在「前后都不紧邻数字」的 11 位片段，所以把
    idcard/mobile 的顺序对调并不会改变输出。原先那条「顺序敏感」的注释是错的，
    已改正：真正要守的是「整段一个 span」，不是「谁先跑」。
    """
    text = "身份证号 990101199001011234 已登记。"
    segs = [{"segment_id": "C04", "text": text}]
    out = [f for f in det(segs) if f["flag_type"] == "third_party_personal"]
    kinds = [text[f["span_start"]:f["span_end"]] for f in out]
    assert kinds == ["990101199001011234"], kinds
    assert "身份证号" in out[0]["reason"]


def test_mobile_requires_no_adjacent_digits(det):
    """手机号前后紧邻数字时不算（防订单号/时间戳误判）。"""
    segs = [{"segment_id": "C05", "text": "订单号 913000000000 已生成。"}]
    assert [f for f in det(segs) if "手机号" in f["reason"]] == []
    segs2 = [{"segment_id": "C06", "text": "电话 13000000000 可以打。"}]
    assert len([f for f in det(segs2) if "手机号" in f["reason"]]) == 1


def test_module_does_not_modify_input(det):
    """纯函数：不改写入参（segments 与 text 都原样）。"""
    segs = [{"segment_id": "C07", "text": "营收 3800 万，赞助方示例饮品。"}]
    before = copy.deepcopy(segs)
    det(segs)
    assert segs == before


def test_same_input_same_output(det):
    segs = [{"segment_id": "C08", "text": "他离婚了，赞助方是示例饮品。"}]
    a = det(segs)
    b = det(segs)
    assert a == b
    assert len(a) == 2


def test_empty_and_none_safe(det):
    """空段、空文本、None 都不许抛。"""
    assert det([]) == []
    assert det([{"segment_id": "C09", "text": ""}]) == []
    assert det([{"segment_id": "C10", "text": None}]) == []


def test_duplicate_overlapping_flags_are_deduped(det):
    """同一区间同一类型只留一条（词表里重复写同一个词不该报两次）。"""
    segs = [{"segment_id": "C11", "text": "赞助方是示例饮品。"}]
    cfg = {"brand_library": ["示例饮品", "示例饮品"]}
    out = det(segs, cfg)
    brands = [f for f in out if f["flag_type"] == "unlicensed_brand"]
    assert len(brands) == 1


def test_flags_sorted_by_segment_and_span(det):
    segs = [{"segment_id": "C12", "text": "营收 100 万，他离婚了，赞助方示例饮品。"}]
    out = det(segs)
    keys = [(f["segment_id"], f["span_start"]) for f in out]
    assert keys == sorted(keys)
    assert len(out) == 3


def test_each_format_kind_is_detected_separately(det):
    """三种格式规则各自独立生效：手机号 / 邮箱 / 身份证号都要能单独命中。

    ★ 为什么单独测：AC1 的召回阈值是 90%，20 条里容得下 2 条漏检，
      所以「某一种格式规则整体失效」不会把召回压到阈值以下（18/20 = 0.90）。
      必须逐类立断言，否则一条规则挂了 AC1 仍绿。
    """
    cases = [
        ("电话 13000000000 可联系。", "手机号", "third_party_personal"),
        ("邮箱 abc@example.com 有效。", "邮箱", "third_party_personal"),
        ("证件 990101199001011234 已录。", "身份证号", "third_party_personal"),
    ]
    for text, keyword, ftype in cases:
        out = det([{"segment_id": "F01", "text": text}])
        hits = [f for f in out if f["flag_type"] == ftype and keyword in f["reason"]]
        assert len(hits) == 1, (text, keyword, [f["reason"] for f in out])


def test_authorized_people_are_in_the_name_library(lex):
    """★ 让「排除已授权」那道守卫成为活代码：已授权的人必须也在人名词典里。

    若词典里没有他们，`if name in authorized_people: continue` 永远走不到，
    是死代码 —— 那条防线等于不存在，而变异测试也抓不到。
    这条断言把这个前提锁住（上面那个用例才有意义）。
    """
    names = set(lex.get("third_party_names") or [])
    auth = set(lex.get("authorized_people") or [])
    assert auth, "authorized_people 不能为空"
    assert auth <= names, "已授权的人必须在人名词典里，否则排除逻辑是死代码：%s" % (auth - names)


def test_empty_list_in_config_really_disables_that_rule_family(det):
    """传空列表必须真的关掉对应那一路规则 —— 不能被 `or 默认` 吞掉。

    ★ 这条是 2026-12-07 写召回率报告时抓到的真实缺陷：
      原实现是 `cfg.get("brand_library") or data.get(...)`，
      空列表是 falsy，于是「传 [] 关掉品牌规则」物理上做不到——
      四档消融全部 60/60 不变，看着像「规则不影响召回」，
      实际是消融根本没生效。用户按 README 传 [] 想禁用某类规则时同样静默失效。

    判据分两半，缺一不可：
      ① 空列表 -> 该类规则不再命中（证明 [] 真的生效）；
      ② 不传该键 -> 仍然命中（证明默认值没被一起破坏）。
    """
    seg = [{"segment_id": "T1", "text": "这次和示例饮品合作，去年营收是 3800 万元。"}]
    base = det(seg)
    assert any(f["flag_type"] == "unlicensed_brand" for f in base), base
    assert any(f["flag_type"] == "unpublished_business" for f in base), base

    only_brands_off = det(seg, {"brand_library": []})
    assert not any(f["flag_type"] == "unlicensed_brand" for f in only_brands_off), \
        "传 brand_library=[] 后品牌规则仍在命中：空列表被当成「没给」了"
    assert any(f["flag_type"] == "unpublished_business" for f in only_brands_off), \
        "关品牌时把商业数据规则一起关掉了（两者必须独立）"

    only_metric_off = det(seg, {"business_metric_words": []})
    assert not any(f["flag_type"] == "unpublished_business" for f in only_metric_off), \
        "传 business_metric_words=[] 后商业数据规则仍在命中"
    assert any(f["flag_type"] == "unlicensed_brand" for f in only_metric_off)

    # ② 不传键时默认值仍须生效（防把默认值一起改坏）
    assert det(seg) == base, "不带 project_config 时结果必须与基线一致"
